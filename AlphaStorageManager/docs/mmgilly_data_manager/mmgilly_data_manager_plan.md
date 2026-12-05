# MMGillyDataManager Planning Document

## Purpose
Implement a new class, `MMGillyDataManager`, to handle the upload and download of files for the MMGilly data workflow. The main/default workflow is for feather files, but any file extension is supported via the `file_extension` argument (e.g., `.csv`, `.parquet`). This class will:
- Compress feather files by default before uploading (other file types also supported)
- Upload/download using a specific S3 key structure
- Not traverse subfolders; only handle files at the given path
- Support restoring the same structure on download
- Keep logic separate from AlphaUploader/AlphaDownloader

## S3 Key Structure
- **S3 Bucket root:** `deepr-cheetah`
- S3 path prefix: `MMGilly_Data/`
- Then: `<symbol>/<tag>/<date>/[extra_subfolders]/<filename.feather[.zst]>`
- All components except extra_subfolders and filename are required

### Visualization
```
deepr-cheetah (S3 bucket root)
└── MMGilly_Data/
    └── <symbol>/
        └── <tag>/
            └── <date>/
                └── [extra_subfolders]/
                    └── <filename.feather[.zst]>
```

## Main Features
- `upload_files`: Compress and upload all files with a given extension (default: `.feather`) at a specified local path to S3 using the above key structure
- `download_files`: Download and decompress all files with a given extension (default: `.feather`) from the specified S3 location to a local directory
- Both methods allow specifying extra subfolders after the date
- The default and primary use case is `.feather` files, but `.csv`, `.parquet`, and other extensions are supported via the `file_extension` argument


## Tasks
- [x] Design the `MMGillyDataManager` API (constructor, method signatures, docstrings)
- [x] Implement `upload_files`
- [x] Implement `download_files`
- [x] Add unit tests for both methods (feather and at least one other extension)
- [x] Document usage examples (feather and other extensions)
- [x] Run all tests with pytest and validate integration
- [x] Manual testing and user acceptance

## Open Questions
- Any metadata/tags to store with each upload (besides S3 key)?

## Performance Optimization Plan

- Goals
  - Reduce end-to-end transfer time by minimizing per-file request overhead and maximizing throughput.
  - Keep restore flows simple and predictable for users.

- Phase 1 (Completed)
  - [x] Pre-list once to avoid N x HEADs during upload
    - Implemented in `alpha_storage_manager/mmgilly_data_manager.py:MMGillyDataManager.upload_files()` by calling `list_s3_files_in_folder(..., return_file_names=True)` once and comparing basenames (with `.zst` when applicable).
    - Falls back to per-file `version_exists()` only if pre-list fails.
    - Verified by running full test suite: `pytest` → 340 passed.

- Phase 2 (Completed)
  - [x] Bundle many small files into a single archive (e.g., `tar.zst`) by default to reduce S3 request count.
    - Default behavior: `archive_small_files = true` (users can disable by setting to false).
    - Include thresholds to trigger bundling: `archive_threshold_count` (e.g., 100 files), `archive_threshold_total_mb` (e.g., 200 MB).
    - Maintain a metadata file (e.g., JSON) inside the archive to preserve original filenames and checksums.
    - On download, restore files by extracting the archive; document trade-offs (no random access; rebuild required for incremental updates).
    - Terminology update: replaced the term "manifest" with "metadata file" across code and docs to avoid confusion with other modules; API parameter renamed to `metadata_name` and default file to `metadata.json`.

- Phase 3 (In Progress)
  - [x] 3.1 Enable multipart transfers via `boto3.s3.transfer.TransferConfig` (tunable `multipart_threshold_mb`, `multipart_chunksize_mb`, `transfer_max_concurrency`).
  - [x] 3.2 Increase botocore HTTP connection pool (`max_pool_connections`) and configure retries/backoff/timeouts.
        Implemented knobs in `s3_adapter`: `max_pool_connections`, `retry_mode`, `retries_max_attempts`, `connect_timeout_seconds`, `read_timeout_seconds`.
        Behavior: When set, adapter builds a Botocore `Config` with these values; otherwise botocore defaults apply. Docs updated in `docs/CONFIGURATION.md` (includes recommended starting values); tests added in `tests/adapters/s3_adapter_tests/test_retry_timeout_config.py`.
  - [ ] 3.3 Parallelize across files using `ThreadPoolExecutor` with configurable `max_workers` — Deferred to Future Work (see below). (Most impactful when bundling is disabled or thresholds are not met.)
  - [x] 3.4 Tune zstd for speed (implemented): added `uploader.compression_level` (1–19) and `uploader.compression_threads` (0|-1|N), plus method overrides `zstd_level`/`zstd_threads` in `upload_files()`. Defaults remain level=3, threads=0.
  - [x] 3.5 Stream compression/decompression (zstd streaming) to avoid whole-file memory spikes
        - Stage A (Completed):
          - Upload: use zstd streaming compression (stream_writer with explicit size) to avoid loading the entire tar into memory.
          - Download: use zstd streaming decompression (stream_reader) and tarfile streaming mode ('r|') for extraction and archive listing.
        - Stage B (Upload pipelining): Completed — overlap compression and S3 multipart upload via producer/consumer (config gate: `uploader.streaming_multipart_enabled`, default: false). Includes low-level multipart (create/upload_part/complete/abort), ETag handling, bounded queue and worker threads, and unit tests for success/abort.
          - Method-argument precedence: `upload_files(streaming_multipart_enabled=...)` overrides the config knob when provided. `S3ConfigManager.create_and_upload_cfg_file(..., streaming_multipart_enabled=...)` forwards this flag to MMGilly.
        - Stage B (Download from S3 body): Completed — stream `.tar.zst` directly from S3 response body into zstd+tar readers; write to temp and atomically rename; method-arg precedence: `download_files(streaming_archive_enabled=...)` overrides the config knob; `S3ConfigManager.download_and_store_cfg_file(..., streaming_archive_enabled=...)` forwards the flag.
        - Expected impact: memory peak reduced from size of compressed archive to O(chunk); time improvement modest (0–20%) due to sequential tar.
  - [ ] 3.6 Optional: Additional heuristics for bundling (e.g., skip bundling if any file exceeds a size threshold).

### Impact ranking (guidance)
- With `archive_small_files = true` (default):
  1. Multipart transfers (TransferConfig)
  2. Increase HTTP connection pool
  3. zstd tuning
  4. Streaming compression/decompression
- With `archive_small_files = false` (many small files):
  1. Parallelize across files
  2. Increase HTTP connection pool
  3. zstd tuning
  4. Multipart transfers (less effect if files are below threshold)
  5. Streaming compression/decompression

### Thresholds explained (Phase 2)
- `archive_threshold_count` (minimum file count)
  - Bundle only when at least this many files are selected. Purpose: bundling pays off when there are many small files; if there are few, the archive overhead may not be worth it.
- `archive_threshold_total_mb` (maximum total size)
  - Bundle only when total size is at or below this value. Purpose: keep archives reasonably sized so incremental changes are not too expensive (rebuild/re-upload entire archive) and blast radius stays small.
- Logic (AND semantics)
  - We bundle only when BOTH conditions are satisfied. If a threshold is not provided (None), it does not block bundling.
- Examples
  - 1,000 files, 50 MB total; thresholds: count=100, total_mb=200 → bundle (classic many-small-files case).
  - 12 files, 5 MB total; thresholds: count=100, total_mb=200 → do not bundle (few files; minimal request overhead).
  - 1,000 files, 2,000 MB total; thresholds: count=100, total_mb=200 → do not bundle (too large; consider sharded bundling).

### Cost and operational notes
- Multipart transfers: No special surcharge, but large objects are uploaded in multiple part-requests; per-request charges apply as usual. The throughput gain typically outweighs the negligible extra request cost.
- Incomplete multipart uploads: configure an S3 lifecycle rule to abort incomplete multipart uploads after N days to avoid lingering part storage charges.
- HTTP connection pool: no pricing impact; it only allows more parallel sockets.
- zstd tuning and streaming: no S3 pricing impact; CPU/RAM trade-offs only.

### Future Work
  - [ ] Parallelize across files (Phase 3.3) — Deferred
    - Scope
      - Only in `MMGillyDataManager` per-file paths when bundling is OFF or thresholds are not met (upload and download).
    - API
      - Add optional `max_workers` to:
        - `upload_files(..., max_workers: Optional[int] = None, ...)`
        - `download_files(..., max_workers: Optional[int] = None, ...)`
    - Defaults
      - If `max_workers` is None, compute dynamically: `eff_max_workers = min(16, max(4, os.cpu_count() or 8))`.
      - Caller may pass a fixed integer to override.
    - Behavior
      - Uploads: fail-fast. On the first upload error, stop the batch, cancel remaining tasks where feasible, and propagate the error. Keep existing pre-list optimization to avoid N x HEADs.
      - Downloads: best-effort. Continue other downloads even if some fail; at the end, log a single aggregated error summarizing failures (e.g., "3 downloads failed: [f1, f2, f3]") and return the successfully downloaded file list. Do not raise for partial failures.
      - File safety: for downloads, write to temporary files (e.g., `*.tmp`) and atomically rename on success; clean up partials on failure.
    - Log-only recommendation (no auto-clamping)
      - Let `M = max_workers`, `C = transfer_max_concurrency` (if a `TransferConfig` is active; else assume 10), `P = max_pool_connections` (if set; else assume 10).
      - If `M * C > P`, log a recommendation to lower `max_workers` or increase `max_pool_connections` to reduce socket queuing. Do not auto-clamp; this is guidance only.
    - Implementation notes
      - Use `ThreadPoolExecutor` to parallelize the existing per-file loops.
      - Preserve existing listing logic and S3 key building; reuse the shared adapter/client and any configured `TransferConfig`.
      - Boto3 clients are safe to use across threads for individual requests; a single shared client is sufficient here.
    - Tests (high level)
      - Executor is instantiated with the expected effective `max_workers` (dynamic default vs explicit value).
      - Upload path: fail-fast semantics verified (first simulated error stops the batch; others are not attempted or are cancelled).
      - Download path: best-effort semantics with aggregated error logging; return list contains only successful files; temporary-file cleanup verified.
      - Recommendation log appears when `M * C > P`.
    - Docs
      - After implementation, extend `docs/CONFIGURATION.md` with optional `uploader.max_workers` and `downloader.max_workers` examples and tuning guidance alongside `transfer_max_concurrency` and `max_pool_connections`.
    - Out of scope for this task
      - No changes to `alpha_storage_manager/uploader.py` or `alpha_storage_manager/downloader.py` in this phase.
  - [ ] Sharded bundling
    - Instead of one large archive, create multiple archives (shards) per folder, each capped by size and/or file count (e.g., `shard_target_mb`, `shard_max_files`).
    - Example naming: `<bundle_name>_0001.tar.zst`, `<bundle_name>_0002.tar.zst`, ...
    - Benefits: limits rebuild/upload cost for incremental changes; smaller blast radius; can upload shards in parallel.
    - Downloader should support detecting/extracting all shards in a folder when `use_archive=True`.
    - Keep a per-shard metadata file; optionally generate an index metadata file listing shards and their contents.
  - [ ] S3 Transfer Acceleration (enable per-bucket; assess cost/benefit and long-haul latency profiles). This is configured outside this repository.
  - [ ] Data Integrity & Safety guardrails
    - Use S3 object checksums on upload and verify server-reported checksum.
    - Embed a metadata file (JSON) inside archives with per-file info (name, size, sha256), and verify on download before extraction finalizes.
    - Write downloads and extracted files to temporary paths first, verify checksums, then atomically rename to final filenames.
    - Do not delete any pre-existing per-file objects until archive verification succeeds and an optional retention period has elapsed.
    - Configure an S3 lifecycle rule to abort incomplete multipart uploads to avoid lingering part storage.
    - Keep overwrite=False by default; optionally enable S3 Bucket Versioning for additional protection against accidental overwrites.
    - Optionally write a small “.ok” marker (or object tag/metadata) after successful verification; consumers can check this as a readiness signal.
    - Add tests: corrupted archive or partial downloads must not create final files; metadata file mismatches must fail with clear errors.
  - [ ] Tests: Additional S3 adapter knobs coverage
    - TransferConfig knobs (Phase 3.1)
      - Only `multipart_threshold_mb` set → `TransferConfig` is created; uploads/downloads use `upload_fileobj`/`download_fileobj`. Default chunk/concurrency apply.
      - Only `multipart_chunksize_mb` set → `TransferConfig` is created; confirm method selection and byte conversion.
      - Only `transfer_max_concurrency` set → `TransferConfig` is created; verify `max_concurrency` honored (avoid asserting other boto3 defaults).
    - Retry/timeout/pool knobs (Phase 3.2)
      - Distinguish `standard` vs `adaptive` retry behavior under throttling mocks (log-driven and call pacing assertions where feasible).
      - Verify no Botocore `Config` is passed when knobs omitted; verify fields applied when present.
      - Keep tests resilient to SDK version differences in defaults.
  - [ ] Flexible bundling mode (per-extension vs directory-level)
    - Behavior:
      - When `file_extension` is set (e.g., `.feather`, `.csv`), keep current behavior: bundle matching files into one `bundle.tar.zst` (with `metadata.json`).
      - When `file_extension` is empty, bundle immediate subdirectories (not top-level files) under the target folder into separate `.tar.zst` archives.
      - Recursion semantics: For each immediate subdirectory, include its full subtree (all nested files and subdirectories). Top-level files under the target folder are ignored.
    - Naming:
      - Each subdirectory `<name>/` becomes `<name>.tar.zst` under the same S3 prefix.
    - Download support:
      - With `use_archive=True`, detect multiple `<name>.tar.zst` archives and extract each back into `<name>/` locally; skip the embedded `metadata.json`; respect `overwrite`.
    - Config knobs:
      - Introduce `bundle_scope: 'files' | 'subdirs_multi' | 'subdirs_single'` (default `'files'`).
      - Infer `'subdirs_multi'` or `'subdirs_single'` only when `file_extension` is empty (TBD); explicit override wins.
      - Define how thresholds apply: overall vs per-subdir (decision TBD; likely per-archive for `'subdirs'`).
    - Single-archive variant (optional):
      - Instead of one archive per subdir, create a single `<bundle_name>.tar.zst` containing all immediate subdirectories (tar preserves relative paths, e.g., `subA/file1`, `subB/file2`).
      - Trade-offs: simpler listing/cleanup; fewer S3 objects; larger single object; higher incremental update cost; larger blast radius on re-upload.
      - Download: extract while preserving relative paths into the target dir; implement safe path checks (reject absolute paths or `..` traversal).
      - Proposed usage (future API):
        ```python
        # Upload: single archive for all immediate subdirectories
        mmgilly_mgr.upload_files(
            symbol='AAPL', tag='v1', date='2025-07-24',
            local_path='/parent/dir',
            extra_subfolders=['research', 'signals'],
            file_extension='',                 # or None
            archive_small_files=True,
            bundle_scope='subdirs_single',
            bundle_name='AAPL_2025_07_24_full',
            metadata_name='metadata.json'
        )

        # Download: extract back into subdirectories under local target
        mmgilly_mgr.download_files(
            symbol='AAPL', tag='v1', date='2025-07-24',
            local_path='/local/download',
            extra_subfolders=['research', 'signals'],
            use_archive=True,
            archive_bundle_name='AAPL_2025_07_24_full'
        )
        ```
      - Alternative usage (multi-archive per subdirectory):
        ```python
        # Upload: one archive per immediate subdirectory
        mmgilly_mgr.upload_files(
            symbol='AAPL', tag='v1', date='2025-07-24',
            local_path='/parent/dir',
            extra_subfolders=['research', 'signals'],
            file_extension='',                 # or None
            archive_small_files=True,
            bundle_scope='subdirs_multi'
        )

        # Download: detect and extract all <subdir>.tar.zst archives
        mmgilly_mgr.download_files(
            symbol='AAPL', tag='v1', date='2025-07-24',
            local_path='/local/download',
            extra_subfolders=['research', 'signals'],
            use_archive=True
        )
        ```
    - Acceptance criteria:
      - No change in behavior when `file_extension` is non-empty.
      - With empty `file_extension`, top-level files are ignored; only immediate subdirectories are archived.
        - `'subdirs_multi'`: separate `<subdir>.tar.zst` per subdirectory.
        - `'subdirs_single'`: one `<bundle_name>.tar.zst` containing all subdirectories.
      - Round-trip upload+download restores the directory structure identically.
      - Unit tests cover mixed cases (some subdirs empty), overwrite logic, special characters, and `extra_subfolders`.
  - [ ] Tests: Additional S3 adapter knobs coverage
    - TransferConfig knobs (Phase 3.1)
      - Only `multipart_threshold_mb` set → `TransferConfig` is created; uploads/downloads use `upload_fileobj`/`download_fileobj`. Default chunk/concurrency apply.
      - Only `multipart_chunksize_mb` set → `TransferConfig` is created; confirm method selection and byte conversion.
      - Only `transfer_max_concurrency` set → `TransferConfig` is created; verify `max_concurrency` honored (avoid asserting other boto3 defaults).
    - Retry/timeout/pool knobs (Phase 3.2)
      - Distinguish `standard` vs `adaptive` retry behavior under throttling mocks (log-driven and call pacing assertions where feasible).
      - Verify no Botocore `Config` is passed when knobs omitted; verify fields applied when present.
      - Keep tests resilient to SDK version differences in defaults.
  - [ ] Download Stage B: Stream archive directly from S3 body (deferred)
    - Behavior:
      - Use `s3_client.get_object(...).Body` (StreamingBody) to feed `zstd.ZstdDecompressor().stream_reader(...)` and `tarfile.open(..., mode='r|')` directly, eliminating the need to materialize the compressed archive in memory.
    - Config knob:
      - `downloader.streaming_archive_enabled` (default: false).
    - Expected impact:
      - Maintain O(chunk) memory usage; modest wall-time reduction from overlapping network + decompression + disk writes. Limited benefit beyond Stage A due to sequential nature of tar.zst.
    - Status:
      - Defer until after upload Stage B is validated in production workloads.
  

- Proposed configuration knobs (for later phases)
  - `s3_adapter`:
    - `transfer_max_concurrency`, `multipart_threshold_mb`, `multipart_chunksize_mb`, `max_pool_connections`.
  - `uploader`:
    - `compression_level` (implemented in Phase 3.4), `compression_threads` (implemented in Phase 3.4), `max_workers`,
      `archive_small_files` (bool, default: true), `archive_threshold_count`, `archive_threshold_total_mb`.
  - `downloader`:
    - `max_workers`.

---

**Status:** All planned tasks for MMGillyDataManager are complete as of v1.0.0. The feature is fully implemented, documented, tested (unit and manual), and released. Monitor for user feedback and future enhancements.

# MMGillyDatamanager Times

## Old Setup (data until 09:41 AM)

### Upload
#### NVDA
2025-07-22: 41.74 seconds  (40.47 sec)
2025-09-05: 42.27 seconds  (46.23 sec)
2025-09-08: 38.96 seconds  (43.41 sec)
2025-09-09: 39.40 seconds  (40.83 sec)
### Download
#### NVDA  
All Together:: 133.69 seconds
2025-07-22: 34.80 seconds
2025-09-05: 34.46 seconds
2025-09-08: 31.59 seconds
2025-09-09: 34.37 seconds

## After Phase-2 Setup (data until 09:41 AM)

### Upload
#### NVDA
2025-07-22: 3.59 seconds
2025-09-05: 3.91 seconds
2025-09-08: 3.62 seconds
2025-09-09: 3.14 seconds
### Download
#### NVDA  
2025-07-22: 3.10 seconds
2025-09-05: 3.01 seconds
2025-09-08: 2.88 seconds
2025-09-09: 2.99 seconds

## After Phase-3.2 Setup (data until 09:41 AM)

### Upload
#### NVDA
2025-07-22: 3.32 seconds
2025-09-05: 3.61 seconds
2025-09-08: 3.60 seconds
2025-09-09: 3.17 seconds
### Download
#### NVDA  
2025-07-22: 2.64 seconds
2025-09-05: 2.85 seconds
2025-09-08: 2.89 seconds
2025-09-09: 2.48 seconds






