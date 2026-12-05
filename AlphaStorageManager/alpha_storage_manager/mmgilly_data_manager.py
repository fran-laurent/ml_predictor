from pathlib import Path
from typing import List, Optional, Union, Tuple
from alpha_storage_manager.utils.s3_path import build_s3_path


from .core.base_storage_interface import BaseStorageInterface
from .core.config import AppSettings
from pathlib import Path
import pyarrow.feather as feather
import pyarrow as pa
import io
import os
import logging
import zstandard as zstd
import tarfile
import json
import hashlib
import tempfile
import threading
import queue

from alpha_storage_manager.core.logging_utils import setup_package_logging


class MMGillyDataManager:
    """
    High-level manager for MMGilly data uploads and downloads.

    Features:
    - Per-file uploads/downloads with optional Zstandard (zstd) compression (".zst").
    - Optional bundling of many small files into a single tar.zst archive that embeds a metadata.json file.
    - Uploads a sidecar metadata JSON (default: "metadata.json") next to the archive for fast availability checks.
    - Flexible S3 key structure: `symbol/tag/date[/extra_subfolders]/<object>`.
    - Pre-list optimization to avoid N HEAD requests when `overwrite=False`.
    - Non-recursive listing and filtering by extension and base names.
    """
    def __init__(self, storage_adapter: BaseStorageInterface, config: AppSettings, use_local_tag_folder: bool = True):
        """
        Initialize the manager with a storage adapter and application configuration.

        Args:
            storage_adapter: Instance implementing `BaseStorageInterface` (e.g., an S3 adapter).
            config: `AppSettings` with S3/uploader configuration and optional logging settings.
            use_local_tag_folder: If True, local filesystem paths include the `tag` segment
                (i.e., `symbol/tag/date/...`). If False, local paths omit `tag`.

        Notes:
            If `config` has a `logging` section, package logging is configured via
            `alpha_storage_manager.core.logging_utils.setup_package_logging`.
        """
        if hasattr(config, 'logging'):
            setup_package_logging(config.logging)
        self.storage_adapter = storage_adapter
        self.config = config
        # Whether to include the 'tag' segment in local filesystem paths (symbol/tag/date/...)
        self.use_local_tag_folder = use_local_tag_folder
        # Additional initialization if needed

    @staticmethod
    def _strip_all_suffixes_from_name(name: str, file_extension: str) -> str:
        """
        Remove both .zst and the file extension from a file name string.
        """
        if name.endswith('.zst'):
            name = name[:-4]
        if name.endswith(file_extension):
            name = name[:-(len(file_extension))]
        return name

    # ------------------------------
    # Helper methods for upload flow
    # ------------------------------
    def _resolve_local_upload_path(
        self,
        base_local_path: Union[str, Path],
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]] = None,
    ) -> Tuple[Path, str]:
        """
        Build the local directory path for uploads from `base_local_path` and path segments
        (`symbol[/tag]/date[/extra_subfolders]`).

        Args:
            base_local_path: Base directory under which files are stored locally.
            symbol: Symbol path segment. If empty, it is skipped.
            tag: Tag path segment. Included only when `use_local_tag_folder=True` and non-empty.
            date: Date path segment. If empty, it is skipped.
            extra_subfolders: Optional list of subfolders (kept as-is, including empty strings).

        Returns:
            A tuple `(local_dir, subfolder_path)` where:
            - `local_dir` is the resolved local directory that must already exist.
            - `subfolder_path` is the S3 object prefix derived from `extra_subfolders` (e.g., "foo/bar/").

        Raises:
            ValueError: If the resolved `local_dir` does not exist or is not a directory.
        """
        local_dir = Path(base_local_path)
        if symbol:
            local_dir = local_dir / symbol
        if self.use_local_tag_folder and tag:
            local_dir = local_dir / tag
        if date:
            local_dir = local_dir / date
        if extra_subfolders:
            for sub in extra_subfolders:
                local_dir = local_dir / sub
        if not local_dir.exists() or not local_dir.is_dir():
            raise ValueError(f"Provided local_path {local_dir} does not exist or is not a directory.")

        # Maintain previous behavior: do not filter out empty strings when building subfolder path
        subfolder_path = "/".join(extra_subfolders) + "/" if extra_subfolders else ""
        return local_dir, subfolder_path

    def _get_files_to_upload(
        self,
        local_dir: Path,
        file_extension: str,
        file_names: Optional[List[str]] = None,
    ) -> Tuple[List[Path], str]:
        """
        Discover files to upload from `local_dir` and normalize the file extension.

        Args:
            local_dir: Directory to search for files.
            file_extension: Desired extension (with or without a leading dot).
            file_names: Optional list of base names to include. Matching is performed
                on the base name after stripping both the extension and optional `.zst`.

        Returns:
            Tuple `(files_to_upload, normalized_extension)`.

        Notes:
            Logs a warning and returns an empty list if no files match.
        """
        logger = logging.getLogger(__name__)
        normalized_ext = file_extension if file_extension.startswith(".") else f".{file_extension}"
        files_to_upload = list(local_dir.glob(f"*{normalized_ext}"))
        if file_names is not None:
            files_to_upload = [
                f for f in files_to_upload
                if self._strip_all_suffixes_from_name(f.name, normalized_ext) in file_names
            ]
        if not files_to_upload:
            logger.warning(f"No {normalized_ext} files found in {local_dir} matching file_names filter.")
        return files_to_upload, normalized_ext

    def _resolve_zstd_config(
        self,
        zstd_level: Optional[int],
        zstd_threads: Optional[int],
    ) -> Tuple[int, int]:
        """
        Resolve effective Zstandard compression level and thread count.

        Precedence: method args > config (`uploader.compression_level`, `uploader.compression_threads`) > defaults.

        Args:
            zstd_level: Integer in [1, 19]. If None, falls back to config or default (3).
            zstd_threads: 0 (single-thread), -1 (all cores), or a positive integer. If None, falls back to config or default (0).

        Returns:
            `(effective_level, threads_for_compressor)` where `threads_for_compressor` maps `-1` to `os.cpu_count()`.

        Raises:
            ValueError: If `zstd_level` or `zstd_threads` is outside allowed values.
        """
        uploader_cfg = getattr(self.config, 'uploader', None)

        # Defaults (Phase 3.4 tuning baseline)
        effective_level = 3
        effective_threads = 0

        if zstd_level is not None:
            if not isinstance(zstd_level, int) or zstd_level < 1 or zstd_level > 19:
                raise ValueError("zstd_level must be an integer in [1, 19]")
            effective_level = zstd_level
        elif uploader_cfg is not None and getattr(uploader_cfg, 'compression_level', None) is not None:
            effective_level = int(getattr(uploader_cfg, 'compression_level'))

        if zstd_threads is not None:
            if not isinstance(zstd_threads, int) or not (zstd_threads == 0 or zstd_threads == -1 or zstd_threads > 0):
                raise ValueError("zstd_threads must be 0 (single-thread), -1 (all cores), or a positive integer")
            effective_threads = zstd_threads
        elif uploader_cfg is not None and getattr(uploader_cfg, 'compression_threads', None) is not None:
            effective_threads = int(getattr(uploader_cfg, 'compression_threads'))

        threads_for_compressor = (os.cpu_count() or 1) if effective_threads == -1 else effective_threads
        return effective_level, threads_for_compressor

    def _upload_archive(
        self,
        files_to_upload: List[Path],
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]],
        subfolder_path: str,
        overwrite: bool,
        bundle_name: Optional[str],
        metadata_name: Optional[str],
        effective_level: int,
        threads_for_compressor: int,
        streaming_multipart_enabled: Optional[bool] = None,
    ) -> Optional[List[str]]:
        """
        Create a tar archive with an embedded metadata file, compress with zstd, and upload as a single S3 object.

        Args:
            files_to_upload: Sequence of files to package.
            symbol, tag, date: S3 key path segments.
            extra_subfolders: Optional extra subfolder segments for S3 key under `date/`.
            subfolder_path: Precomputed S3 subfolder prefix (e.g., "foo/bar/").
            overwrite: If False and the archive already exists, upload is skipped.
            bundle_name: Base name for the archive (".tar.zst" is appended if missing).
            metadata_name: File name to embed for metadata (default: "metadata.json").
            effective_level: zstd compression level.
            threads_for_compressor: zstd threads argument.

        Returns:
            - `[archive_object_name, sidecar_object_name]` if uploaded (sidecar is uploaded next to the archive).
            - `[]` if skipped due to existing archive and `overwrite=False`.
        """
        logger = logging.getLogger(__name__)

        base = (bundle_name or "bundle").strip()
        archive_basename = base if base.endswith('.tar.zst') else f"{base}.tar.zst"
        archive_object_name = f"{subfolder_path}{archive_basename}"

        # Pre-existence check using list (avoid per-file head)
        if not overwrite:
            try:
                existing_archives = set(self.list_s3_files_in_folder(
                    symbol=symbol,
                    tag=tag,
                    date=date,
                    extra_subfolders=extra_subfolders,
                    file_extension=".tar",
                    is_compressed=True,
                    return_file_names=True,
                ))
            except Exception as e:
                logger.warning(f"Pre-listing archives failed; proceeding with upload. Reason: {e}")
                existing_archives = set()
            if archive_basename in existing_archives:
                logger.info(f"Archive {archive_basename} already exists in S3 and overwrite is False. Skipping upload.")
                return []

        uploaded_keys: List[str] = []

        # Build tar (uncompressed) with files and embedded metadata
        metadata_entries = []
        with tempfile.NamedTemporaryFile(suffix='.tar', delete=False) as tar_tmp:
            tar_tmp_path = Path(tar_tmp.name)
        try:
            with tarfile.open(tar_tmp_path, mode='w') as tar:
                for f in files_to_upload:
                    b = f.read_bytes()
                    sha256 = hashlib.sha256(b).hexdigest()
                    metadata_entries.append({
                        'name': f.name,
                        'size': len(b),
                        'sha256': sha256,
                    })
                    ti = tarfile.TarInfo(name=f.name)
                    ti.size = len(b)
                    tar.addfile(ti, io.BytesIO(b))
                # Add metadata file (default 'metadata.json')
                mname = (metadata_name or 'metadata.json').strip() or 'metadata.json'
                metadata_bytes = json.dumps({'files': metadata_entries}).encode('utf-8')
                mi = tarfile.TarInfo(name=mname)
                mi.size = len(metadata_bytes)
                tar.addfile(mi, io.BytesIO(metadata_bytes))

            # Decide whether to use streaming multipart upload (Stage B) or the existing upload-bytes path
            # Precedence: method argument > config knob > default False
            uploader_cfg = getattr(self.config, 'uploader', None)
            if streaming_multipart_enabled is not None:
                streaming_enabled = bool(streaming_multipart_enabled)
            else:
                streaming_enabled = bool(getattr(uploader_cfg, 'streaming_multipart_enabled', False))
            s3_client = getattr(self.storage_adapter, 's3_client', None)
            bucket = getattr(self.storage_adapter, 'bucket_name', None)

            if streaming_enabled and s3_client is not None and bucket:
                # Derive part size and concurrency from config.s3_adapter knobs when available
                s3_cfg = getattr(self.config, 's3_adapter', None)
                # Default part size 8 MiB, min 5 MiB as per S3 requirements for non-final parts
                default_part_mb = 8
                part_mb = None
                try:
                    part_mb = int(getattr(s3_cfg, 'multipart_chunksize_mb', None)) if s3_cfg is not None else None
                except Exception:
                    part_mb = None
                if part_mb is None:
                    part_mb = default_part_mb
                if part_mb < 5:
                    part_mb = 5
                part_size_bytes = part_mb * 1024 * 1024

                # Default concurrency 4
                default_conc = 4
                conc = None
                try:
                    conc = int(getattr(s3_cfg, 'transfer_max_concurrency', None)) if s3_cfg is not None else None
                except Exception:
                    conc = None
                if conc is None or conc < 1:
                    conc = default_conc

                queue_depth = max(2, min(2 * conc, 8))

                archive_key = build_s3_path(
                    symbol, tag, date,
                    build_s3_path(archive_object_name, trailing_slash=False),
                    prefix=getattr(self.storage_adapter, 's3_path_prefix', None),
                    trailing_slash=False
                )
                # Perform streaming multipart upload (compression + upload overlap)
                self._upload_archive_via_streaming_multipart(
                    tar_tmp_path=tar_tmp_path,
                    bucket=bucket,
                    key=archive_key,
                    part_size_bytes=part_size_bytes,
                    concurrency=conc,
                    queue_depth=queue_depth,
                    zstd_level=effective_level,
                    zstd_threads=threads_for_compressor,
                )
                uploaded_keys.append(archive_object_name)
            else:
                # Compress tar to zstd (Stage A path) and upload bytes via adapter
                # Stream-compress the tar file to avoid loading the entire tar into memory
                with open(tar_tmp_path, 'rb') as fin:
                    cctx = zstd.ZstdCompressor(level=effective_level, threads=threads_for_compressor)
                    out_buf = io.BytesIO()
                    # Important: prevent the writer from closing the underlying out_buf
                    tar_size = tar_tmp_path.stat().st_size
                    # Provide size so the frame has a content size, keeping compatibility with dctx.decompress()
                    with cctx.stream_writer(out_buf, size=tar_size, closefd=False) as compressor:
                        while True:
                            chunk = fin.read(8 * 1024 * 1024)
                            if not chunk:
                                break
                            compressor.write(chunk)
                    archive_bytes = out_buf.getvalue()

                # Upload single archive object
                self.storage_adapter.upload_data(
                    symbol, tag, date,
                    build_s3_path(archive_object_name, trailing_slash=False),
                    archive_bytes
                )
                uploaded_keys.append(archive_object_name)
            file_count = len(files_to_upload)
            total_bytes = sum(f.stat().st_size for f in files_to_upload)
            total_mb = total_bytes / (1024 * 1024) if total_bytes else 0.0
            logger.info(f"Uploaded archive to S3 as {archive_object_name} containing {file_count} files, total {total_mb:.2f} MB")
            
            # Upload sidecar metadata.json next to the archive for cheap availability checks
            try:
                mname = (metadata_name or 'metadata.json').strip() or 'metadata.json'
                sidecar_object_name = build_s3_path(subfolder_path, mname, trailing_slash=False)
                self.storage_adapter.upload_data(
                    symbol, tag, date,
                    sidecar_object_name,
                    metadata_bytes
                )
                uploaded_keys.append(sidecar_object_name)
            except Exception as e:
                logger.warning(f"Failed to upload sidecar metadata '{mname}': {e}")

            return uploaded_keys
        finally:
            try:
                os.remove(tar_tmp_path)
            except Exception:
                pass

    def _upload_archive_via_streaming_multipart(
        self,
        tar_tmp_path: Path,
        bucket: str,
        key: str,
        part_size_bytes: int,
        concurrency: int,
        queue_depth: int,
        zstd_level: int,
        zstd_threads: int,
    ) -> None:
        """
        Upload the tar archive using streaming Zstandard compression pipelined into S3 multipart upload.

        Args:
            tar_tmp_path: Path to the uncompressed tar file on disk to be streamed into the compressor.
            bucket: Target S3 bucket name.
            key: Full S3 object key (including any adapter `s3_path_prefix`).
            part_size_bytes: Chunk size for each uploaded part. Minimum 5 MiB (except the last part).
            concurrency: Number of concurrent upload worker threads (upload_part callers).
            queue_depth: Maximum number of compressed chunks buffered between producer and consumers.
            zstd_level: Zstd compression level (1–19).
            zstd_threads: Zstd compression threads (0 single-thread; -1 all cores; N>0 exact threads).

        Returns:
            None. Raises on error.

        Raises:
            RuntimeError: If the adapter lacks an `s3_client`, if no parts are produced, or if any part upload fails.
            Exception: Any underlying exception during multipart create/upload/complete triggers an abort and is re-raised.

        Notes:
            - Overlaps CPU compression with network transfer via a producer–consumer pipeline.
            - Memory usage is bounded by approximately `part_size_bytes * queue_depth`.
            - On any error, the in-flight multipart upload is aborted to avoid exposing partial data.
        """
        logger = logging.getLogger(__name__)
        s3_client = getattr(self.storage_adapter, 's3_client', None)
        if s3_client is None:
            raise RuntimeError("Storage adapter does not expose s3_client required for multipart upload.")

        upload_id = None
        stop_event = threading.Event()
        error: Optional[BaseException] = None
        error_lock = threading.Lock()
        parts: List[dict] = []
        parts_lock = threading.Lock()
        q: "queue.Queue[Tuple[int, bytes]]" = queue.Queue(maxsize=queue_depth)

        def set_error(err: BaseException):
            nonlocal error
            with error_lock:
                if error is None:
                    error = err
            stop_event.set()

        def worker():
            nonlocal parts
            try:
                while True:
                    item = q.get()
                    if item is None:
                        q.task_done()
                        break
                    part_number, chunk = item
                    try:
                        resp = s3_client.upload_part(
                            Bucket=bucket,
                            Key=key,
                            UploadId=upload_id,
                            PartNumber=part_number,
                            Body=chunk,
                        )
                        etag = resp.get('ETag')
                        if not etag:
                            raise RuntimeError(f"Missing ETag for uploaded part {part_number}")
                        with parts_lock:
                            parts.append({'ETag': etag, 'PartNumber': part_number})
                    except BaseException as e:
                        set_error(e)
                    finally:
                        q.task_done()
            except BaseException as e:
                set_error(e)

        try:
            # 1) Initiate multipart upload
            resp = s3_client.create_multipart_upload(Bucket=bucket, Key=key)
            upload_id = resp['UploadId']

            # 2) Start consumer threads
            threads: List[threading.Thread] = []
            for _ in range(concurrency):
                t = threading.Thread(target=worker, daemon=True)
                t.start()
                threads.append(t)

            # 3) Producer: compress and enqueue chunks
            cctx = zstd.ZstdCompressor(level=zstd_level, threads=zstd_threads)
            with open(tar_tmp_path, 'rb') as fin:
                with cctx.stream_reader(fin) as comp_reader:
                    part_number = 1
                    while not stop_event.is_set():
                        chunk = comp_reader.read(part_size_bytes)
                        if not chunk:
                            break
                        q.put((part_number, chunk))
                        part_number += 1

            # 4) Signal consumers to stop and wait for completion
            for _ in range(concurrency):
                q.put(None)
            q.join()
            for t in threads:
                t.join()

            if error is not None:
                raise error

            # 5) Complete multipart upload with parts sorted by PartNumber
            with parts_lock:
                parts_sorted = sorted(parts, key=lambda x: x['PartNumber'])
            if not parts_sorted:
                # Edge case: empty archive? Fall back to uploading a minimal empty frame
                raise RuntimeError("No parts were produced for multipart upload.")
            s3_client.complete_multipart_upload(
                Bucket=bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={'Parts': parts_sorted},
            )

        except BaseException as e:
            # Abort on any error
            if upload_id:
                try:
                    s3_client.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
                except Exception:
                    pass
            raise

    def _upload_individual_files(
        self,
        files_to_upload: List[Path],
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]],
        subfolder_path: str,
        overwrite: bool,
        compress: bool,
        file_extension: str,
        effective_level: int,
        threads_for_compressor: int,
    ) -> List[str]:
        """
        Upload files one-by-one to S3, optionally compressing them.

        Behavior:
        - Uses a pre-list (Phase 1) to avoid N HEAD checks when `overwrite=False`.
        - Falls back to per-file checks if listing fails.

        Args:
            files_to_upload: Files to upload.
            symbol, tag, date: S3 key path segments.
            extra_subfolders: Optional extra subfolder segments.
            subfolder_path: Precomputed S3 subfolder prefix (e.g., "foo/bar/").
            overwrite: Whether to overwrite remote files.
            compress: Whether to compress each file with zstd (`.zst`).
            file_extension: Normalized extension used for pre-list filtering.
            effective_level: zstd compression level.
            threads_for_compressor: zstd threads argument.

        Returns:
            List of uploaded S3 object names (relative to the computed folder).
        """
        logger = logging.getLogger(__name__)

        # Pre-list once to avoid N x HEADs when overwrite is False
        existing_remote_names = None
        if not overwrite:
            try:
                existing_remote_names = set(self.list_s3_files_in_folder(
                    symbol=symbol,
                    tag=tag,
                    date=date,
                    extra_subfolders=extra_subfolders,
                    file_extension=file_extension,
                    is_compressed=compress,
                    return_file_names=True,
                ))
            except Exception as e:
                logger.warning(
                    f"Pre-listing remote files failed; falling back to per-file existence checks. Reason: {e}"
                )
                existing_remote_names = None

        uploaded_keys: List[str] = []
        for file in files_to_upload:
            object_name = f"{subfolder_path}{file.name}"
            data_bytes = file.read_bytes()
            s3_object_name = object_name
            if compress:
                cctx = zstd.ZstdCompressor(level=effective_level, threads=threads_for_compressor)
                compressed_bytes = cctx.compress(data_bytes)
                s3_object_name += ".zst"
                upload_bytes = compressed_bytes
            else:
                upload_bytes = data_bytes

            if not overwrite:
                target_basename = file.name + (".zst" if compress else "")
                if existing_remote_names is not None:
                    if target_basename in existing_remote_names:
                        logger.info(
                            f"File {target_basename} already exists in S3 and overwrite is False. Skipping upload."
                        )
                        continue
                else:
                    exists = False
                    try:
                        exists = self.storage_adapter.version_exists(symbol, tag, date, s3_object_name)
                    except Exception:
                        pass
                    if exists:
                        logger.info(
                            f"File {s3_object_name} already exists in S3 and overwrite is False. Skipping upload."
                        )
                        continue

            self.storage_adapter.upload_data(
                symbol, tag, date,
                build_s3_path(s3_object_name, trailing_slash=False),
                upload_bytes
            )
            uploaded_keys.append(s3_object_name)
            logger.info(f"Uploaded {file} to S3 as {s3_object_name}")
        return uploaded_keys

    def upload_files(
        self,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[List[str]] = None,
        compress: bool = True,
        overwrite: bool = False,
        file_extension: str = ".feather",
        file_names: Optional[List[str]] = None,
        archive_small_files: Optional[bool] = True,
        archive_threshold_count: Optional[int] = None,
        archive_threshold_total_mb: Optional[int] = None,
        bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
        # Phase 3.4 (zstd tuning): optional per-call overrides; config provides defaults when omitted
        zstd_level: Optional[int] = None,
        zstd_threads: Optional[int] = None,
        # Stage B (upload pipelining): method-level gate; if None, falls back to config.uploader.streaming_multipart_enabled
        streaming_multipart_enabled: Optional[bool] = None,
    ) -> List[str]:
        """
        Upload and (optionally) compress files from a local directory to S3.

        Args:
            symbol: Symbol name (used in S3 key structure).
            tag: Tag/version (used in S3 key structure).
            date: Date string (used in S3 key structure).
            local_path: Base path that contains the per-symbol directory hierarchy.
            extra_subfolders: Optional list of subfolders for S3 key after `date/`.
            compress: If True, compress files with zstd before upload (appends `.zst`).
            overwrite: If False, skip upload when the corresponding remote object exists.
            file_extension: File extension to upload (default: `.feather`).
            file_names: Optional list of base names (without extension or compression). If provided, only these files are uploaded.
            archive_small_files: If True, bundle selected files into a single `*.tar.zst` and upload one object. If None, uses config.
            archive_threshold_count: Minimum file count required to trigger bundling (if set).
            archive_threshold_total_mb: Maximum total size (in MB) allowed to trigger bundling (if set).
            bundle_name: Base name for the archive (without extension). `.tar.zst` is appended if missing. Default "bundle".
            metadata_name: Metadata filename to embed inside the tar. Default: `metadata.json`.
            zstd_level: Integer [1,19], overrides config compression level for this call.
            zstd_threads: 0 (single), -1 (all cores), or positive integer; overrides config for this call.
            streaming_multipart_enabled: If True, enable Stage B upload pipelining (stream-compress + multipart).
                If False, disable and use Stage A upload path. If None, falls back to config
                (`uploader.streaming_multipart_enabled`, default False).

        Returns:
        List of S3 object names uploaded (relative to the resolved folder).
        In bundle mode, this includes both the archive object (e.g., `bundle.tar.zst`) and the
        sidecar metadata object (e.g., `metadata.json`).

        Raises:
            ValueError: If `local_path` resolution fails, or zstd parameters are invalid.
        """
        logger = logging.getLogger(__name__)

        # Resolve local source directory and S3 subfolder path
        local_dir, subfolder_path = self._resolve_local_upload_path(local_path, symbol, tag, date, extra_subfolders)

        # Discover files and normalize extension
        files_to_upload, normalized_ext = self._get_files_to_upload(local_dir, file_extension, file_names)
        if not files_to_upload:
            return []

        # Determine archive mode (Phase 2)
        eff_archive = archive_small_files
        uploader_cfg = getattr(self.config, 'uploader', None)
        if eff_archive is None and uploader_cfg is not None:
            eff_archive = getattr(uploader_cfg, 'archive_small_files', False)
        if eff_archive is None:
            eff_archive = False

        # Resolve thresholds from config if not provided
        if uploader_cfg is not None:
            if archive_threshold_count is None:
                archive_threshold_count = getattr(uploader_cfg, 'archive_threshold_count', None)
            if archive_threshold_total_mb is None:
                archive_threshold_total_mb = getattr(uploader_cfg, 'archive_threshold_total_mb', None)

        # Resolve zstd configuration (level and threads)
        effective_level, threads_for_compressor = self._resolve_zstd_config(zstd_level, zstd_threads)

        # If archiving is enabled, evaluate thresholds and optionally upload a single archive
        if eff_archive:
            file_count = len(files_to_upload)
            total_bytes = sum(f.stat().st_size for f in files_to_upload)
            total_mb = total_bytes / (1024 * 1024) if total_bytes else 0.0
            should_archive = True
            if archive_threshold_count is not None and file_count < archive_threshold_count:
                should_archive = False
            if archive_threshold_total_mb is not None and total_mb > archive_threshold_total_mb:
                should_archive = False

            if should_archive:
                uploaded = self._upload_archive(
                    files_to_upload=files_to_upload,
                    symbol=symbol,
                    tag=tag,
                    date=date,
                    extra_subfolders=extra_subfolders,
                    subfolder_path=subfolder_path,
                    overwrite=overwrite,
                    bundle_name=bundle_name,
                    metadata_name=metadata_name,
                    effective_level=effective_level,
                    threads_for_compressor=threads_for_compressor,
                    streaming_multipart_enabled=streaming_multipart_enabled,
                )
                if uploaded is not None:
                    return uploaded

        # Fallback: upload individual files
        return self._upload_individual_files(
            files_to_upload=files_to_upload,
            symbol=symbol,
            tag=tag,
            date=date,
            extra_subfolders=extra_subfolders,
            subfolder_path=subfolder_path,
            overwrite=overwrite,
            compress=compress,
            file_extension=normalized_ext,
            effective_level=effective_level,
            threads_for_compressor=threads_for_compressor,
        )

    def _resolve_local_download_path(
        self,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[List[str]] = None,
    ) -> Tuple[Path, str, str]:
        """
        Resolve the local target directory for downloads and construct S3 subfolder and prefix.

        Args:
            symbol, tag, date: S3 key path segments.
            local_path: Base directory where files will be downloaded.
            extra_subfolders: Optional extra subfolder segments.

        Returns:
            `(local_target_dir, subfolder_path, s3_prefix)` where `subfolder_path` matches `extra_subfolders` and
            `s3_prefix` includes any adapter `s3_path_prefix`.

        Raises:
            PermissionError: If the resolved path is `/` (to avoid writing to the root directory).
        """
        logger = logging.getLogger(__name__)
        local_target_dir = Path(local_path)
        appended = False
        segments = [symbol]
        if self.use_local_tag_folder:
            segments.append(tag)
        segments.append(date)
        for segment in segments:
            if segment:
                local_target_dir = local_target_dir / segment
                appended = True
        if extra_subfolders:
            for sub in extra_subfolders:
                if sub:
                    local_target_dir = local_target_dir / sub
                    appended = True
        if not appended:
            local_target_dir = Path(local_path)
        if str(local_target_dir.resolve()) == "/":
            raise PermissionError("Refusing to write files to the root directory '/'—check path logic and test setup.")
        local_target_dir.mkdir(parents=True, exist_ok=True)

        subfolder_path = build_s3_path(*(extra_subfolders or []), trailing_slash=False)
        s3_prefix = build_s3_path(
            symbol, tag, date, subfolder_path,
            prefix=getattr(self.storage_adapter, 's3_path_prefix', None),
            trailing_slash=True
        )
        return local_target_dir, subfolder_path, s3_prefix

    def _extract_archive_download(
        self,
        archive_bytes: bytes,
        local_target_dir: Path,
        overwrite: bool,
        metadata_name: Optional[str] = None,
    ) -> List[str]:
        """
        Decompress a `.tar.zst` archive and extract files to `local_target_dir`.

        Args:
            archive_bytes: Bytes of the compressed tar archive.
            local_target_dir: Directory to extract files to.
            overwrite: If False, existing files are not overwritten.
            metadata_name: Name of the embedded metadata file to skip (default `metadata.json`).

        Returns:
            List of local file paths that were written.
        """
        logger = logging.getLogger(__name__)
        dctx = zstd.ZstdDecompressor()
        downloaded_files: List[str] = []
        # Stream decompression and tar iteration to avoid loading whole tar into memory
        with dctx.stream_reader(io.BytesIO(archive_bytes)) as reader:
            # Use streaming tar mode 'r|' to iterate members sequentially
            with tarfile.open(fileobj=reader, mode='r|') as tar:
                for member in tar:
                    if not member.isfile():
                        continue
                    mname = (metadata_name or 'metadata.json').strip() or 'metadata.json'
                    if member.name == mname:
                        # Skip embedded metadata file during extraction
                        # Consume file content from stream even if skipping (required in 'r|' mode)
                        mf = tar.extractfile(member)
                        if mf is not None:
                            while mf.read(1024 * 1024):
                                pass
                        continue
                    member_file = tar.extractfile(member)
                    if member_file is None:
                        continue
                    local_file_path = local_target_dir / Path(member.name).name
                    if local_file_path.exists() and not overwrite:
                        logger.info(f"File {local_file_path} already exists and overwrite is False. Skipping extract.")
                        # Consume file content from stream even if skipping
                        _ = member_file.read()
                        continue
                    with open(local_file_path, 'wb') as f:
                        f.write(member_file.read())
                    downloaded_files.append(str(local_file_path))
        return downloaded_files

    def _extract_archive_streaming_from_body(
        self,
        streaming_body,
        local_target_dir: Path,
        overwrite: bool,
        metadata_name: Optional[str] = None,
    ) -> List[str]:
        """
        Stream-decompress a `.tar.zst` archive directly from an S3 response body and extract files.

        Args:
            streaming_body: File-like object supporting .read() (e.g., botocore StreamingBody) for the compressed archive.
            local_target_dir: Directory to extract files to.
            overwrite: If False, existing files are not overwritten.
            metadata_name: Name of the embedded metadata file to skip (default `metadata.json`).

        Returns:
            List of local file paths that were written.
        """
        logger = logging.getLogger(__name__)
        dctx = zstd.ZstdDecompressor()
        downloaded_files: List[str] = []
        # Use streaming decompression to avoid buffering the entire archive
        with dctx.stream_reader(streaming_body) as reader:
            # Use streaming tar mode 'r|' to iterate members sequentially
            with tarfile.open(fileobj=reader, mode='r|') as tar:
                for member in tar:
                    if not member.isfile():
                        continue
                    mname = (metadata_name or 'metadata.json').strip() or 'metadata.json'
                    if member.name == mname:
                        # Consume and skip metadata file
                        mf = tar.extractfile(member)
                        if mf is not None:
                            while mf.read(1024 * 1024):
                                pass
                        continue
                    member_file = tar.extractfile(member)
                    if member_file is None:
                        continue
                    basename = Path(member.name).name
                    local_file_path = local_target_dir / basename
                    if local_file_path.exists() and not overwrite:
                        logger.info(f"File {local_file_path} already exists and overwrite is False. Skipping extract.")
                        # Consume to keep stream aligned
                        while member_file.read(1024 * 1024):
                            pass
                        continue
                    tmp_path = None
                    try:
                        fd, tmp_name = tempfile.mkstemp(dir=str(local_target_dir), prefix=f".{basename}.", suffix=".part")
                        os.close(fd)
                        tmp_path = Path(tmp_name)
                        with open(tmp_path, 'wb') as out:
                            while True:
                                chunk = member_file.read(1024 * 1024)
                                if not chunk:
                                    break
                                out.write(chunk)
                        # Atomic rename to final
                        if local_file_path.exists():
                            os.remove(local_file_path)
                        os.rename(tmp_path, local_file_path)
                        downloaded_files.append(str(local_file_path))
                    finally:
                        if tmp_path is not None and tmp_path.exists():
                            try:
                                tmp_path.unlink()
                            except Exception:
                                pass
        return downloaded_files

    def _download_individual_files(
        self,
        s3_client,
        bucket: str,
        s3_prefix: str,
        symbol: str,
        tag: str,
        date: str,
        subfolder_path: str,
        local_target_dir: Path,
        file_extension: str,
        file_names: Optional[List[str]],
        decompress: bool,
        overwrite: bool,
    ) -> List[str]:
        """
        Download direct children objects under `s3_prefix`, filtered by extension and optional base names.

        Args:
            s3_client: Boto3-like S3 client used for listing.
            bucket: S3 bucket name.
            s3_prefix: Prefix to list under (non-recursive).
            symbol, tag, date: S3 key path segments used for download calls.
            subfolder_path: Precomputed S3 subfolder prefix (e.g., "foo/bar/").
            local_target_dir: Local directory to write files to.
            file_extension: Extension filter (with or without leading dot).
            file_names: Optional list of base names to include.
            decompress: If True, `.zst` files are decompressed after download.
            overwrite: If False, existing local files are skipped.

        Returns:
            List of local file paths that were written.
        """
        logger = logging.getLogger(__name__)

        s3_files = []
        normalized_ext = file_extension if file_extension.startswith(".") else f".{file_extension}"
        paginator = s3_client.get_paginator('list_objects_v2')
        page_iterator = paginator.paginate(Bucket=bucket, Prefix=s3_prefix)
        for page in page_iterator:
            for obj in page.get('Contents', []):
                key = obj['Key']
                if key.endswith(normalized_ext) or key.endswith(f"{normalized_ext}.zst"):
                    # Remove prefix including optional s3_path_prefix
                    if hasattr(self.storage_adapter, 's3_path_prefix') and getattr(self.storage_adapter, 's3_path_prefix', None):
                        prefix_to_strip = build_s3_path(
                            symbol, tag, date, subfolder_path,
                            prefix=getattr(self.storage_adapter, 's3_path_prefix', None),
                            trailing_slash=True
                        )
                    else:
                        prefix_to_strip = build_s3_path(symbol, tag, date, subfolder_path, trailing_slash=True)
                    key_norm = key.lstrip("/")
                    prefix_norm = prefix_to_strip.lstrip("/")
                    if key_norm.startswith(prefix_norm):
                        object_name = key_norm[len(prefix_norm):]
                    else:
                        object_name = key_norm
                    object_name = object_name.lstrip("/")
                    if '/' in object_name:
                        continue
                    s3_files.append((key, object_name))

        if file_names is not None:
            s3_files = [
                (k, o) for k, o in s3_files
                if self._strip_all_suffixes_from_name(o, normalized_ext) in file_names
            ]

        if not s3_files:
            logger.warning(f"No {normalized_ext} files found in S3 at {s3_prefix}.")
            return []

        downloaded_files: List[str] = []
        for key, object_name in s3_files:
            s3_object_name = build_s3_path(subfolder_path, object_name, trailing_slash=False)
            data_bytes = self.storage_adapter.download_data(symbol, tag, date, s3_object_name)
            local_filename = object_name
            if decompress and local_filename.endswith('.zst'):
                dctx = zstd.ZstdDecompressor()
                decompressed_bytes = dctx.decompress(data_bytes)
                local_filename = local_filename[:-4]
                data_to_write = decompressed_bytes
            else:
                data_to_write = data_bytes

            local_filename = local_filename.lstrip("/")
            local_file_path = local_target_dir / local_filename
            if local_file_path.exists() and not overwrite:
                logger.info(f"File {local_file_path} already exists and overwrite is False. Skipping download.")
                continue
            with open(local_file_path, 'wb') as f:
                f.write(data_to_write)
            downloaded_files.append(str(local_file_path))
            logger.info(f"Downloaded {key} to {local_file_path}")
        return downloaded_files

    def download_files(
        self,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[List[str]] = None,
        decompress: bool = True,
        overwrite: bool = False,
        file_extension: str = ".feather",
        file_names: Optional[List[str]] = None,
        use_archive: Optional[bool] = True,
        archive_bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
        # Stage B (download): method-level gate to stream directly from S3 body for archives
        streaming_archive_enabled: Optional[bool] = None,
    ) -> List[str]:
        """
        Download and optionally decompress files from S3 into a local directory.

        Args:
            symbol: Symbol name (used in S3 key structure).
            tag: Tag/version (used in S3 key structure).
            date: Date string (used in S3 key structure).
            local_path: Base path to write files into.
            extra_subfolders: Optional list of subfolders for S3 key after `date/`.
            decompress: If True, `.zst` files are decompressed after download.
            overwrite: If False, existing local files are skipped.
            file_extension: File extension to download (default: `.feather`).
            file_names: Optional list of base names (without extension or compression). If provided, only these files are downloaded.
            use_archive: If True, prefer downloading a single `.tar.zst` archive (if present) and extract locally. If None, auto-detect by listing.
            archive_bundle_name: Optional base name for the archive to prioritize when `use_archive=True`.
            metadata_name: Embedded metadata filename to skip when extracting archives (default: `metadata.json`).
            streaming_archive_enabled: If True, stream the archive directly from S3 response body into
                zstd + tar readers (overlap network, decompression, and disk). If False, download the
                entire archive via adapter and then extract. If None, falls back to
                `downloader.streaming_archive_enabled` (default False).

        Returns:
            List of local file paths for downloaded files.

        Raises:
            RuntimeError: If the storage adapter does not expose `s3_client` or `bucket_name`.
            PermissionError: If the resolved local directory is `/`.
        """
        logger = logging.getLogger(__name__)
        # Resolve local target directory and S3 path elements
        local_target_dir, subfolder_path, s3_prefix = self._resolve_local_download_path(
            symbol, tag, date, local_path, extra_subfolders
        )

        s3_client = getattr(self.storage_adapter, 's3_client', None)
        bucket = getattr(self.storage_adapter, 'bucket_name', None)
        if s3_client is None or bucket is None:
            raise RuntimeError("Storage adapter does not expose s3_client or bucket_name for listing.")

        paginator = s3_client.get_paginator('list_objects_v2')
        page_iterator = paginator.paginate(Bucket=bucket, Prefix=s3_prefix)

        # Auto-detect archive if not explicitly specified
        eff_use_archive = use_archive
        if eff_use_archive is None:
            # If uploader config indicates bundling, attempt to find an archive
            uploader_cfg = getattr(self.config, 'uploader', None)
            eff_use_archive = getattr(uploader_cfg, 'archive_small_files', False) if uploader_cfg is not None else False

        archive_key = None
        if eff_use_archive:
            desired_name = None
            if archive_bundle_name and archive_bundle_name.strip():
                base = archive_bundle_name.strip()
                desired_name = base if base.endswith('.tar.zst') else f"{base}.tar.zst"
            for page in page_iterator:
                for obj in page.get('Contents', []):
                    key = obj['Key']
                    # Only consider direct children .tar.zst
                    if not key.startswith(s3_prefix):
                        continue
                    key_remainder = key[len(s3_prefix):]
                    if '/' in key_remainder:
                        continue
                    if desired_name is not None:
                        if key_remainder == desired_name:
                            archive_key = key
                            break
                    else:
                        if key_remainder.endswith('.tar.zst'):
                            archive_key = key
                            break
                if archive_key:
                    break
            # If archive found, download and extract
            if archive_key:
                object_name = archive_key[len(s3_prefix):]
                # Decide streaming path: method arg > config knob > default False
                downloader_cfg = getattr(self.config, 'downloader', None)
                if streaming_archive_enabled is not None:
                    stream_enabled = bool(streaming_archive_enabled)
                else:
                    stream_enabled = bool(getattr(downloader_cfg, 'streaming_archive_enabled', False))
                if stream_enabled:
                    # Stream directly from S3 body
                    resp = s3_client.get_object(Bucket=bucket, Key=archive_key)
                    body = resp['Body']
                    return self._extract_archive_streaming_from_body(
                        streaming_body=body,
                        local_target_dir=local_target_dir,
                        overwrite=overwrite,
                        metadata_name=metadata_name,
                    )
                else:
                    data_bytes = self.storage_adapter.download_data(
                        symbol, tag, date, build_s3_path(subfolder_path, object_name, trailing_slash=False)
                    )
                    return self._extract_archive_download(
                        archive_bytes=data_bytes,
                        local_target_dir=local_target_dir,
                        overwrite=overwrite,
                        metadata_name=metadata_name,
                    )

        # Not using archive (or not found); download individual files
        return self._download_individual_files(
            s3_client=s3_client,
            bucket=bucket,
            s3_prefix=s3_prefix,
            symbol=symbol,
            tag=tag,
            date=date,
            subfolder_path=subfolder_path,
            local_target_dir=local_target_dir,
            file_extension=file_extension,
            file_names=file_names,
            decompress=decompress,
            overwrite=overwrite,
        )

    def list_effective_dataset_files(
        self,
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]] = None,
        expected_file_extension: str = ".feather",
        is_file_compressed: bool = True,
        archive_bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
    ) -> Tuple[List[str], str]:
        """
        List the effective dataset contents for a given folder, auto-detecting layout.

        Detection precedence:
        - If any .tar.zst archive exists in the folder (direct child), treat as bundled.
          Prefer a sidecar metadata JSON next to the archive to enumerate the original
          file names inside the bundle. If the sidecar is missing, fall back to reading
          the archive metadata directly.
        - Otherwise, treat as separate-files layout and list transport objects
          matching the requested extension/compression.

        Returns:
            Tuple (files, layout):
              - files: List[str] of names
                  - layout == 'bundle' -> original names inside the archive (e.g., '*.feather')
                  - layout == 'separate' -> transport names on S3 (e.g., '*.feather.zst')
              - layout: 'bundle' or 'separate'
        """
        logger = logging.getLogger(__name__)

        # Normalize expected extension once
        ext = expected_file_extension if expected_file_extension.startswith('.') else f".{expected_file_extension}"

        # Detect archives (non-recursive direct children)
        archives = self.list_s3_files_in_folder(
            symbol=symbol,
            tag=tag,
            date=date,
            extra_subfolders=extra_subfolders,
            file_extension=".tar",
            is_compressed=True,
            return_file_names=True,
        )

        subfolder_path = build_s3_path(*(extra_subfolders or []), trailing_slash=False)

        if archives:
            desired = None
            if archive_bundle_name and archive_bundle_name.strip():
                base = archive_bundle_name.strip()
                desired = base if base.endswith('.tar.zst') else f"{base}.tar.zst"
            selected = desired if (desired and desired in archives) else archives[0]

            # Try sidecar metadata first
            mname = (metadata_name or 'metadata.json').strip() or 'metadata.json'
            try:
                meta_bytes = self.storage_adapter.download_data(
                    symbol, tag, date, build_s3_path(subfolder_path, mname, trailing_slash=False)
                )
                meta = json.loads(meta_bytes.decode('utf-8'))
                files = [e['name'] for e in meta.get('files', []) if isinstance(e, dict) and 'name' in e]
                # Ensure names end with the expected extension
                files = [f if f.endswith(ext) else f"{f}{ext}" for f in files]
                return files, 'bundle'
            except Exception:
                try:
                    archive_bytes = self.storage_adapter.download_data(
                        symbol, tag, date, build_s3_path(subfolder_path, selected, trailing_slash=False)
                    )
                    dctx = zstd.ZstdDecompressor()
                    files: List[str] = []
                    # Stream listing of tar members without loading entire tar into memory
                    with dctx.stream_reader(io.BytesIO(archive_bytes)) as reader:
                        with tarfile.open(fileobj=reader, mode='r|') as tar:
                            for member in tar:
                                if not member.isfile():
                                    continue
                                if member.name == mname:
                                    # Consume content if present and skip (required in 'r|' mode)
                                    mf = tar.extractfile(member)
                                    if mf is not None:
                                        while mf.read(1024 * 1024):
                                            pass
                                    continue
                                fname = Path(member.name).name
                                if not fname.endswith(ext):
                                    fname = f"{fname}{ext}"
                                files.append(fname)
                    return files, 'bundle'
                except Exception as e:
                    logger.warning(f"Failed to read archive or metadata for {selected}: {e}")
                    # Fall through to separate layout listing

        # Separate-files layout: list transport names
        separate_files = self.list_s3_files_in_folder(
            symbol=symbol,
            tag=tag,
            date=date,
            extra_subfolders=extra_subfolders,
            file_extension=ext,
            is_compressed=is_file_compressed,
            return_file_names=True,
        )
        return separate_files, 'separate'

    def list_s3_files_in_folder(
        self,
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]] = None,
        file_extension: str = ".feather",
        is_compressed: bool = True,
        return_file_names: bool = False,
    ) -> list:
        """
        List direct children in the specified S3 folder filtered by extension and compression.

        Args:
            symbol, tag, date: S3 key path segments.
            extra_subfolders: Optional extra subfolder segments for S3 key under `date/`.
            file_extension: Extension filter (with or without a leading dot).
            is_compressed: If True, appends `.zst` to the extension when matching.
            return_file_names: If True, return only the file names (basenames); otherwise, return full S3 keys.

        Returns:
            List of S3 keys or basenames (depending on `return_file_names`).
        """
        logger = logging.getLogger(__name__)
        s3_client = getattr(self.storage_adapter, 's3_client', None)
        bucket = getattr(self.storage_adapter, 'bucket_name', None)
        if s3_client is None or bucket is None:
            raise RuntimeError("Storage adapter does not expose s3_client or bucket_name for listing.")

        # Normalize extension
        file_extension = file_extension if file_extension.startswith(".") else f".{file_extension}"
        if is_compressed:
            file_extension += ".zst"

        subfolder_path = build_s3_path(*(extra_subfolders or []), trailing_slash=False)
        s3_prefix = build_s3_path(
            symbol, tag, date, subfolder_path,
            prefix=getattr(self.storage_adapter, 's3_path_prefix', None),
            trailing_slash=True
        )

        paginator = s3_client.get_paginator('list_objects_v2')
        page_iterator = paginator.paginate(Bucket=bucket, Prefix=s3_prefix)
        found_files = []
        for page in page_iterator:
            for obj in page.get('Contents', []):
                key = obj['Key']
                # Only files directly in this folder (no further / after prefix)
                if not key.startswith(s3_prefix):
                    continue
                key_remainder = key[len(s3_prefix):]
                if '/' in key_remainder:
                    continue  # skip files in subfolders
                if key.endswith(file_extension):
                    found_files.append(key)
        if return_file_names:
            import os
            return [os.path.basename(k) for k in found_files]
        return found_files

    def delete_s3_files_in_folder(
        self,
        symbol: str,
        tag: str,
        date: str,
        extra_subfolders: Optional[List[str]] = None,
        file_extension: str = ".feather",
        is_compressed: bool = True,
        file_names: Optional[List[str]] = None,
    ) -> list:
        """
        Delete all files in the specified S3 folder (not recursively), filtered by extension, compression, and (optionally) base name.
        Returns a list of S3 keys that were successfully deleted. Logs errors and continues on failure.

        Args:
            symbol: Symbol name (used in S3 key structure).
            tag: Tag/version (used in S3 key structure).
            date: Date string (used in S3 key structure).
            extra_subfolders: Optional list of subfolders for S3 key after date.
            file_extension: File extension to delete (default: ".feather").
            is_compressed: If True, match files with .zst compression.
            file_names: Optional list of base file names (without extension or compression). If provided, only these files will be deleted.
        """
        logger = logging.getLogger(__name__)
        files_to_delete = self.list_s3_files_in_folder(
            symbol, tag, date, extra_subfolders, file_extension, is_compressed
        )
        if file_names is not None:
            files_to_delete = [
                k for k in files_to_delete
                if self._strip_all_suffixes_from_name(os.path.basename(k), file_extension) in file_names
            ]
        deleted_files = []
        for key in files_to_delete:
            # Extract object_name (relative to prefix)
            s3_prefix = build_s3_path(
                symbol, tag, date, build_s3_path(*(extra_subfolders or []), trailing_slash=False),
                prefix=getattr(self.storage_adapter, 's3_path_prefix', None),
                trailing_slash=True
            )
            object_name = key[len(s3_prefix):] if key.startswith(s3_prefix) else key
            try:
                self.storage_adapter.delete_data(symbol, tag, date, build_s3_path(*(extra_subfolders or []), object_name, trailing_slash=False))
                deleted_files.append(key)
            except Exception as e:
                logger.error(f"Failed to delete S3 key '{key}': {e}")
        return deleted_files
