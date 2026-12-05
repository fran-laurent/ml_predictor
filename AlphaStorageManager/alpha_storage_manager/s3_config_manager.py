import os
import logging
import yaml
import json
from pathlib import Path
from copy import deepcopy
from typing import List, Optional, Union, Tuple

from alpha_storage_manager.core.config import load_app_config
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager
from alpha_storage_manager.core.logging_utils import setup_package_logging


class S3ConfigManager:
    """
    High-level orchestrator for S3 config files used alongside MMGilly data.

    Responsibilities:
    - Initialize S3 and data manager adapters from a single YAML settings file.
    - Check expected data availability across dates.
    - Create/upload configuration files (YAML/JSON) to S3.
    - Download, store locally, and compare configuration files against an in-memory source dict.

    Notes:
    - Internally wraps an `S3StorageAdapter` and an `MMGillyDataManager`.
    - Respects the `use_local_tag_folder` setting to control local path layout: `symbol[/tag]/date/...`.
    - Data availability checks are bundle-aware: when a `.tar.zst` archive is present, the manager prefers
      using the sidecar metadata JSON (default `metadata.json`) to enumerate original file names, falling
      back to reading the archive only if the sidecar is unavailable; otherwise it lists separate files.
    """
    def __init__(self, s3_adapter_setting_cfg_file_path: str, use_local_tag_folder: bool = True):
        """
        Initialize the S3ConfigManager and underlying adapters.

        Args:
            s3_adapter_setting_cfg_file_path: Path to YAML config used to initialize S3 and MMGilly adapters.
            use_local_tag_folder: Whether local paths include the tag segment (symbol/tag/date) when interacting with MMGilly data.

        Notes:
            - If the loaded app settings include `logging`, package logging is configured.
            - Exceptions from configuration loading or adapter initialization (e.g., S3 configuration) may propagate.
        """
        # initializing the alpha_storage_manager
        self.mmgilly_data_app_settings = load_app_config(s3_adapter_setting_cfg_file_path)
        if hasattr(self.mmgilly_data_app_settings, 'logging'):
            setup_package_logging(self.mmgilly_data_app_settings.logging)
        self.mmgilly_data_s3_adapter = S3StorageAdapter(config=self.mmgilly_data_app_settings)
        self.use_local_tag_folder = use_local_tag_folder
        self._mmgilly_data_manager = MMGillyDataManager(
            storage_adapter=self.mmgilly_data_s3_adapter,
            config=self.mmgilly_data_app_settings,
            use_local_tag_folder=self.use_local_tag_folder,
        )

    def check_data_availability_in_s3(
        self, 
        symbol: str, 
        tag: str,
        dates_list: list,
        extra_subfolders: Optional[List[str]] = None,
        expected_file_list: list = None,
        expected_file_extension: str = ".feather",
        is_file_compressed: bool = True,
        archive_bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
    ) -> bool:
        """
        Check if all files for the given symbol and dates exist in S3.

        Args:
            symbol (str): The symbol to check in S3.
            tag (str): The tag to check in S3.
            dates_list (list): List of date strings to check.
            extra_subfolders (Optional[List[str]]): Additional subfolders in S3 path.
            expected_file_list (list): List of expected filenames to check for each date.
            expected_file_extension (str): The expected file extension for dataset members (default: ".feather").
            is_file_compressed (bool): Whether the separate-file layout uses zstd transport compression (appends ".zst"). Default True.
            archive_bundle_name (Optional[str]): Preferred archive base name (without extension). If provided, prefer `<name>.tar.zst` when multiple bundles exist.
            metadata_name (Optional[str]): Sidecar metadata filename stored next to the archive (defaults to `metadata.json` when None).

        Behavior:
            - Uses `MMGillyDataManager.list_effective_dataset_files(...)` to detect layout and enumerate files.
              * layout == 'bundle': compares expected base names (e.g., `file.feather`) against the sidecar/embedded list.
              * layout == 'separate': compares expected transport names (e.g., `file.feather.zst`) against S3 listing.
            - If the new API is unavailable or returns an invalid result (e.g., due to mocks), falls back to the
              legacy non-bundle-aware listing (`list_s3_files_in_folder`) and compares directly to `expected_file_list`.

        Returns:
            bool: True if all expected files are present for all dates, False otherwise.
        """
        available_data_dates_in_s3 = self.mmgilly_data_s3_adapter.list_dates(symbol=symbol, tag=tag)
        set_available_data_dates_in_s3 = set(available_data_dates_in_s3)
        set_dates_list = set(dates_list)
        available = True
        if set_dates_list <= set_available_data_dates_in_s3:
            # Normalize extension once
            ext = expected_file_extension if expected_file_extension.startswith('.') else f".{expected_file_extension}"

            expected_file_list = expected_file_list or []
            expected_base_names = []
            expected_transport_names = []
            for name in expected_file_list:
                n = name[:-4] if name.endswith('.zst') else name
                if not n.endswith(ext):
                    n = f"{n}{ext}"
                expected_base_names.append(n)
                expected_transport_names.append(f"{n}.zst" if is_file_compressed else n)

            for date_str in dates_list:
                # Try the new bundle-aware API; if it fails (missing method, mock, or wrong shape), fall back.
                try:
                    files, layout = self._mmgilly_data_manager.list_effective_dataset_files(
                        symbol=symbol,
                        tag=tag,
                        date=date_str,
                        extra_subfolders=extra_subfolders,
                        expected_file_extension=expected_file_extension,
                        is_file_compressed=is_file_compressed,
                        archive_bundle_name=archive_bundle_name,
                        metadata_name=metadata_name,
                    )
                except Exception:
                    files, layout = None, None

                if isinstance(files, list) and layout in {"bundle", "separate"}:
                    if layout == 'bundle':
                        # Files are original names from metadata (e.g., '*.feather')
                        available = available and (set(expected_base_names) == set(files))
                    else:
                        # Files are transport names listed in S3 (e.g., '*.feather.zst')
                        available = available and (set(expected_transport_names) == set(files))
                else:
                    # Legacy/back-compat path: per-file listing from S3
                    available_files_in_s3 = self._mmgilly_data_manager.list_s3_files_in_folder(
                        symbol=symbol,
                        tag=tag,
                        date=date_str,
                        extra_subfolders=extra_subfolders,
                        file_extension=expected_file_extension,
                        is_compressed=is_file_compressed,
                        return_file_names=True,
                    )
                    available = available and (set(expected_file_list or []) == set(available_files_in_s3))
            return available
        else:
            return False

    def delete_data(
        self,
        symbol: str,
        tag: str,
        date_list: list,
        extra_subfolders: Optional[List[str]] = None
    ):
        """
        Delete all S3 data files for the specified symbol and dates.

        Args:
            symbol (str): The symbol whose data to delete.
            tag (str): The tag whose data to delete.
            date_list (list): List of dates for which to delete data.
            extra_subfolders (Optional[List[str]]): Additional subfolders in S3 path.
        """
        for date_str in date_list:
            deleted_files_in_s3 = self._mmgilly_data_manager.delete_s3_files_in_folder(
                symbol=symbol, tag=tag, date=date_str,
                extra_subfolders=extra_subfolders, is_compressed=True)

    def create_and_upload_cfg_file(
        self,
        manifest: dict,
        file_name: str,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[List[str]] = None,
        *,
        # Bundle-related knobs (forwarded to MMGillyDataManager.upload_files when provided)
        archive_small_files: Optional[bool] = None,
        archive_threshold_count: Optional[int] = None,
        archive_threshold_total_mb: Optional[int] = None,
        bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
        # Zstd tuning (forwarded when provided)
        zstd_level: Optional[int] = None,
        zstd_threads: Optional[int] = None,
        # Stage B (upload pipelining): method-level gate forwarded to MMGillyDataManager.upload_files
        streaming_multipart_enabled: Optional[bool] = None,
    ):
        """
        Create a YAML or JSON config file from the manifest and upload it to S3.

        Args:
            manifest (dict): The manifest/config dictionary to save.
            file_name (str): Name of the config file to create (should end with .yaml/.yml/.json).
            symbol (str): Symbol for S3 path.
            tag (str): Tag for S3 path.
            date (str): Date for S3 path.
            local_path (Union[str, Path]): Local directory to store the file before upload.
            extra_subfolders (Optional[List[str]]): Additional subfolders in S3 path.

            archive_small_files (Optional[bool]): If provided, overrides bundling behavior for this upload. When True,
                bundles the config file into an archive (tar.zst) instead of uploading per-file. When False, forces
                per-file upload regardless of uploader config. When None (default), this method does not override and
                MMGillyDataManager uses its own default/config.
            archive_threshold_count (Optional[int]): Minimum file count to trigger bundling (AND condition with size if set).
            archive_threshold_total_mb (Optional[int]): Maximum total size (MB) to allow bundling (AND condition with count if set).
            bundle_name (Optional[str]): Base name for the bundle (appends .tar.zst if missing) when bundling is enabled.
            metadata_name (Optional[str]): Embedded metadata filename inside the tar and the sidecar filename uploaded next to it.
                Defaults to 'metadata.json' at the MMGilly layer if not provided.
            zstd_level (Optional[int]): Zstd compression level override for this call (1–19).
            zstd_threads (Optional[int]): Zstd threads override for this call (0=single, -1=all cores, N>0 specific threads).
            streaming_multipart_enabled (Optional[bool]): If True, enable Stage B upload pipelining for the archive path
                (stream-compress + multipart). If False, force Stage A (upload-bytes) path. If None (default), this method
                does not override and MMGillyDataManager will fall back to its config knob `uploader.streaming_multipart_enabled`
                (default False). Method argument takes precedence over config.
        """
        manifest_copy = deepcopy(manifest)
        manifest_copy = S3ConfigManager.remove_unnecessary_keys_from_dict(manifest_copy)
        filepath = Path(local_path)
        if symbol:
            filepath = filepath / symbol
        if self.use_local_tag_folder and tag:
            filepath = filepath / tag
        if date:
            filepath = filepath / date
        if extra_subfolders:
            for sub in extra_subfolders:
                filepath = filepath / sub
        filepath.mkdir(parents=True, exist_ok=True)
        config_file = filepath / file_name
        S3ConfigManager._save_config_file(manifest_copy, str(config_file))
        if file_name.endswith('.yaml') or file_name.endswith('.yml'):
            file_extension = '.yaml'
        elif file_name.endswith('.json'):
            file_extension = '.json'
        else:
            raise ValueError(f"Unsupported config file extension: {file_name}")
        # Build kwargs for MMGilly upload and forward optional overrides only if provided,
        # to preserve prior defaults when users do not specify them here.
        mmgilly_kwargs = dict(
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=extra_subfolders,
            compress=True,
            overwrite=True,
            file_extension=file_extension,
            file_names=[file_name[:-len(file_extension)]]
        )
        if archive_small_files is not None:
            mmgilly_kwargs["archive_small_files"] = archive_small_files
        if archive_threshold_count is not None:
            mmgilly_kwargs["archive_threshold_count"] = archive_threshold_count
        if archive_threshold_total_mb is not None:
            mmgilly_kwargs["archive_threshold_total_mb"] = archive_threshold_total_mb
        if bundle_name is not None:
            mmgilly_kwargs["bundle_name"] = bundle_name
        if metadata_name is not None:
            mmgilly_kwargs["metadata_name"] = metadata_name
        if zstd_level is not None:
            mmgilly_kwargs["zstd_level"] = zstd_level
        if zstd_threads is not None:
            mmgilly_kwargs["zstd_threads"] = zstd_threads
        if streaming_multipart_enabled is not None:
            mmgilly_kwargs["streaming_multipart_enabled"] = streaming_multipart_enabled

        self._mmgilly_data_manager.upload_files(**mmgilly_kwargs)

    def download_and_store_cfg_file(
        self,
        file_name: str,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[List[str]] = None,
        *,
        # Bundle-aware knobs (forwarded to MMGillyDataManager.download_files when provided)
        use_archive: Optional[bool] = None,
        archive_bundle_name: Optional[str] = None,
        metadata_name: Optional[str] = None,
        # Stage B (download): stream archive directly from S3 body when enabled
        streaming_archive_enabled: Optional[bool] = None,
    ) -> Tuple[bool, Optional[dict]]:
        """
        Download a YAML or JSON config file from S3 and store it locally.

        Args:
            file_name (str): Name of the config file to download (should end with .yaml/.yml/.json).
            symbol (str): Symbol for S3 path.
            tag (str): Tag for S3 path.
            date (str): Date for S3 path.
            local_path (Union[str, Path]): Local directory to store the file.
            extra_subfolders (Optional[List[str]]): Additional subfolders in S3 path.
            use_archive (Optional[bool]): If True, prefer downloading from a bundled archive (.tar.zst). If False, force
                separate-file downloads. If None (default), do not override and let MMGillyDataManager decide based on
                layout detection and configuration.
            archive_bundle_name (Optional[str]): Preferred archive base name (without extension) if multiple bundles
                exist in the folder; e.g., 'cfg_bundle' prefers 'cfg_bundle.tar.zst'.
            metadata_name (Optional[str]): Metadata filename used in bundle mode (embedded inside the tar and/or a
                sidecar next to it). Defaults to 'metadata.json' at the MMGilly layer when not provided.
            streaming_archive_enabled (Optional[bool]): If True, stream the archive directly from S3 response body into
                zstd+tar readers. If False, force download-then-extract. If None (default), this method does not
                override and MMGillyDataManager falls back to its config knob `downloader.streaming_archive_enabled`.

        Returns:
            tuple: (bool, dict or None). True and loaded config dict if the file was downloaded and loaded successfully, False and None otherwise.
        """
        if file_name.endswith('.yaml') or file_name.endswith('.yml'):
            file_extension = '.yaml'
        elif file_name.endswith('.json'):
            file_extension = '.json'
        else:
            raise ValueError(f"Unsupported config file extension: {file_name}")
        file_name_without_extension = file_name[:-len(file_extension)]
        # Build kwargs for MMGilly download and forward optional overrides only if provided
        mmgilly_kwargs = dict(
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=extra_subfolders,
            decompress=True,
            overwrite=True,
            file_extension=file_extension,
            file_names=[file_name_without_extension],
        )
        if use_archive is not None:
            mmgilly_kwargs["use_archive"] = use_archive
        if archive_bundle_name is not None:
            mmgilly_kwargs["archive_bundle_name"] = archive_bundle_name
        if metadata_name is not None:
            mmgilly_kwargs["metadata_name"] = metadata_name
        if streaming_archive_enabled is not None:
            mmgilly_kwargs["streaming_archive_enabled"] = streaming_archive_enabled

        downloaded_files_list = self._mmgilly_data_manager.download_files(**mmgilly_kwargs)
        file_exist = False
        loaded_dict = None
        if len(downloaded_files_list) > 0:
            for file_path in downloaded_files_list:
                file_name_s = os.path.basename(file_path)
                if file_name == file_name_s:
                    file_exist = True
                    try:
                        loaded_dict = S3ConfigManager._load_config_file(file_path)
                    except Exception as e:
                        logging.error(f"Failed to load config file {file_path}: {e}")
                    break
        return file_exist, loaded_dict

    @staticmethod
    def compare_cfg_against_file(
        src_manifest: dict,
        file_name: str,
        symbol: str,
        tag: str,
        date: str,
        local_path: Union[str, Path],
        extra_subfolders: Optional[list] = None,
        key_list: Optional[list] = None,
        use_local_tag_folder: bool = True,
    ) -> Tuple[bool, Optional[dict]]:
        """
        Compare a source manifest dict against a config file (YAML or JSON) on disk.

        Args:
            src_manifest (dict): The manifest/config dictionary to compare against.
            file_name (str): Name of the config file to compare (should end with .yaml/.yml/.json).
            symbol (str): Symbol for local path.
            tag (str): Tag for local path (used when use_local_tag_folder=True).
            date (str): Date for local path.
            local_path (Union[str, Path]): Local directory where the file is stored.
            extra_subfolders (Optional[list]): Additional subfolders in path.
            key_list (Optional[list]): List of keys to compare; if None, compare all keys.
            use_local_tag_folder (bool): If True, include the tag folder in the local path resolution.

        Returns:
            tuple: (bool, dict or None). True and loaded config dict if they match, False and loaded config dict if not.
        """
        filepath = Path(local_path)
        if symbol:
            filepath = filepath / symbol
        if use_local_tag_folder and tag:
            filepath = filepath / tag
        if date:
            filepath = filepath / date
        if extra_subfolders:
            for sub in extra_subfolders:
                filepath = filepath / sub
        config_file = filepath / file_name
        if not config_file.exists():
            return False, None
        try:
            loaded_dict = S3ConfigManager._load_config_file(str(config_file))
        except Exception as e:
            logging.error(f"Failed to load config file {config_file}: {e}")
            return False, None
        match = S3ConfigManager.compare_cfg(src_manifest, loaded_dict, key_list=key_list)
        return match, loaded_dict

    @staticmethod
    def compare_cfg(
        source_manifest: dict,
        destination_cfg: dict,
        key_list: list = None
    ) -> bool:
        """
        Compare two configuration dictionaries (typically manifest vs. downloaded YAML config).

        Args:
            source_manifest (dict): The source manifest dictionary.
            destination_cfg (dict): The destination config dictionary (e.g., loaded from YAML).
            key_list (list, optional): Specific keys to compare. If None, compares all keys.

        Returns:
            bool: True if configs match for all specified keys, False otherwise.

        Notes:
            - Removes unnecessary keys before comparison using [remove_unnecessary_keys_from_dict].
            - Logs missing/extra keys and value mismatches.
        """
        try:
            src_manifest = deepcopy(source_manifest)
            dest_cfg = deepcopy(destination_cfg)
            src_manifest = S3ConfigManager.remove_unnecessary_keys_from_dict(src_manifest)
            dest_cfg = S3ConfigManager.remove_unnecessary_keys_from_dict(dest_cfg)
            missing_keys = []
            extra_keys = []
            value_mismatches = []
            match = True
            if not key_list:
                # Use recursive dict comparison for the whole structure
                match = S3ConfigManager._compare_yaml_dicts(
                    src_manifest, dest_cfg,
                    missing_keys=missing_keys,
                    extra_keys=extra_keys,
                    value_mismatches=value_mismatches
                )
            else:
                for key in key_list:
                    v1 = src_manifest.get(key)
                    v2 = dest_cfg.get(key)
                    if isinstance(v1, dict) and isinstance(v2, dict):
                        match_ret = S3ConfigManager._compare_yaml_dicts(
                            v1, v2, prefix=f"{key}.",
                            missing_keys=missing_keys,
                            extra_keys=extra_keys,
                            value_mismatches=value_mismatches
                        )
                    elif isinstance(v1, list) and isinstance(v2, list):
                        match_ret = S3ConfigManager._compare_yaml_lists(
                            v1, v2, prefix=f"{key}", value_mismatches=value_mismatches
                        )
                    else:
                        match_ret = v1 == v2
                        if not match_ret:
                            value_mismatches.append(key)
                    match = match and match_ret
            if missing_keys:
                logging.warning(f"Keys missing in s3 YAML file (present in manifest only): {missing_keys}")
            if extra_keys:
                logging.warning(f"Extra keys in s3 YAML file (not in manifest): {extra_keys}")
            if value_mismatches:
                logging.warning(f"Value mismatches at keys: {value_mismatches}")
            return match
        except Exception as e:
            logging.error(f"Error in compare_cfg : {e}")
            return False

    @staticmethod
    def remove_unnecessary_keys_from_dict(manifest: dict) -> dict:
        """
        Remove unnecessary keys from a config dictionary (static version).

        Args:
            manifest (dict): The manifest to process.

        Returns:
            dict: The processed config dictionary with unnecessary keys removed.
        """
        manifest = deepcopy(manifest)
        manifest.get("algo_config", {}).pop("log_dir", None)
        manifest.get("algo_config", {}).pop("docker", None)
        manifest.pop("paths", None)
        if "jobparameters" in manifest and "TRAIN_GYM_RL" in manifest["jobparameters"]:
            manifest["jobparameters"]["TRAIN_GYM_RL"].get("env_cfgs", {}).pop("seed", None)
            manifest["jobparameters"]["TRAIN_GYM_RL"].get("env_cfgs", {}).get("reward_cfgs", {}).get("marked_pnl_reward_init_params", {}).get("trading_cost_cfgs", {}).get("live_cost_ratio", {}).pop("order_dates", None)
            manifest["jobparameters"]["TRAIN_GYM_RL"].pop("s3_log_path", None)
        # manifest["jobparameters"]["TRAIN_GYM_RL"]["env_cfgs"]["ob_cfgs"]["alpha"].pop("start_time", None)
        # manifest["jobparameters"]["TRAIN_GYM_RL"]["env_cfgs"]["ob_cfgs"]["alpha"].pop("end_time", None)
        return manifest

    @staticmethod
    def _compare_yaml_dicts(
        src_dict: dict, dest_dict: dict, prefix="", missing_keys=None, extra_keys=None, value_mismatches=None
    ) -> bool:
        """
        Recursively compare two dictionaries, collecting missing/extra keys and value mismatches.

        Args:
            src_dict (dict): Source dictionary (typically manifest).
            dest_dict (dict): Destination dictionary (typically config file).
            prefix (str): Prefix for key paths in logs.
            missing_keys (list): Accumulates keys missing in dest_dict.
            extra_keys (list): Accumulates keys extra in dest_dict.
            value_mismatches (list): Accumulates key paths with value mismatches.

        Returns:
            bool: True if dicts match, False otherwise.
        """
        try:
            match = True
            if missing_keys is None:
                missing_keys = []
            if extra_keys is None:
                extra_keys = []
            if value_mismatches is None:
                value_mismatches = []
            for key in src_dict:
                if key not in dest_dict:
                    missing_keys.append(prefix + str(key))
                    match = False
                else:
                    v1 = src_dict[key]
                    v2 = dest_dict[key]
                    if isinstance(v1, dict) and isinstance(v2, dict):
                        match = match & S3ConfigManager._compare_yaml_dicts(v1, v2, prefix + str(key) + ".", missing_keys, extra_keys, value_mismatches)
                    elif isinstance(v1, list) and isinstance(v2, list):
                        match = match & S3ConfigManager._compare_yaml_lists(v1, v2, prefix + str(key), value_mismatches)
                    else:
                        if v1 != v2:
                            value_mismatches.append(prefix + str(key))
                            match = False
            for key in dest_dict:
                if key not in src_dict:
                    extra_keys.append(prefix + str(key))
                    match = False
            return match
        except Exception as e:
            logging.error(f"Error in _compare_yaml_dicts at {prefix}: {e}")
            return False

    @staticmethod
    def _compare_yaml_lists(src_list, dest_list, prefix, value_mismatches) -> bool:
        """
        Compare two lists in an order-insensitive way. Handles lists of dicts and lists of values.

        Args:
            src_list (list): Source list (from manifest).
            dest_list (list): Destination list (from config file).
            prefix (str): Prefix for key paths in logs.
            value_mismatches (list): Accumulates key paths with value mismatches.

        Returns:
            bool: True if lists match, False otherwise.
        """
        try:
            match = True
            # If both lists are empty, they're equal
            if not src_list and not dest_list:
                return True
            # If both lists are lists of dicts
            if all(isinstance(item, dict) for item in src_list) and all(isinstance(item, dict) for item in dest_list):
                # Try to match each dict in src_list with a dict in dest_list (order-insensitive)
                unmatched_dest = dest_list.copy()
                for idx1, item1 in enumerate(src_list):
                    found = False
                    for idx2, item2 in enumerate(unmatched_dest):
                        # Use recursive dict comparison, but only for equality (not collecting mismatches here)
                        if S3ConfigManager._compare_yaml_dicts(item1, item2, prefix="", missing_keys=[], extra_keys=[], value_mismatches=[]):
                            found = True
                            unmatched_dest.pop(idx2)
                            break
                    if not found:
                        value_mismatches.append(f"{prefix}[dict_no_match_{idx1}]")
                        match = False
                if unmatched_dest:
                    # There are unmatched dicts in dest_list
                    for idx2, _ in enumerate(unmatched_dest):
                        value_mismatches.append(f"{prefix}[extra_dict_{idx2}]")
                    match = False
            else:
                # Check if all elements are hashable (for set conversion)
                def is_hashable_list(lst):
                    try:
                        _ = set(lst)
                        return True
                    except TypeError:
                        return False
                if is_hashable_list(src_list) and is_hashable_list(dest_list):
                    set1 = set(src_list)
                    set2 = set(dest_list)
                    if set1 != set2:
                        value_mismatches.append(prefix)
                        match = False
                else:
                    # Fallback: compare sorted lists if possible, else element-wise
                    try:
                        if sorted(src_list) != sorted(dest_list):
                            value_mismatches.append(prefix)
                            match = False
                    except Exception:
                        # Fallback: compare element-wise (order matters in this rare case)
                        if len(src_list) != len(dest_list):
                            value_mismatches.append(prefix)
                            match = False
                        else:
                            for idx, (a, b) in enumerate(zip(src_list, dest_list)):
                                if a != b:
                                    value_mismatches.append(f"{prefix}[{idx}]")
                                    match = False
            return match
        except Exception as e:
            logging.error(f"Error in _compare_yaml_lists at {prefix}: {e}")
            return False

    @staticmethod
    def _load_config_file(file_path: str) -> dict:
        """
        Load a config file as a dict, supporting YAML and JSON.
        Args:
            file_path (str): Path to the config file (.yaml/.yml/.json)
        Returns:
            dict: Loaded config dictionary
        Raises:
            ValueError: If unsupported extension or load error
        """
        if file_path.endswith(('.yaml', '.yml')):
            with open(file_path, 'r') as f:
                return yaml.safe_load(f)
        elif file_path.endswith('.json'):
            with open(file_path, 'r') as f:
                return json.load(f)
        else:
            raise ValueError(f"Unsupported config file extension: {file_path}")

    @staticmethod
    def _save_config_file(config: dict, file_path: str):
        """
        Save a config dict to file as YAML or JSON.
        Args:
            config (dict): Config dictionary
            file_path (str): Path to save (.yaml/.yml/.json)
        Raises:
            ValueError: If unsupported extension or save error
        """
        if file_path.endswith(('.yaml', '.yml')):
            with open(file_path, 'w') as f:
                yaml.dump(config, f)
        elif file_path.endswith('.json'):
            with open(file_path, 'w') as f:
                json.dump(config, f, indent=4)
        else:
            raise ValueError(f"Unsupported config file extension: {file_path}")