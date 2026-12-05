# MMGillyDataManager Usage Examples

This document provides example code for using the `MMGillyDataManager` class to upload and download feather files to/from S3.

## Initialization
```python
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.config import AppSettings

# Load your AppSettings (see project docs for config loading)
config = AppSettings.load_from_file('config.yaml')

# Create an S3 storage adapter
s3_adapter = S3StorageAdapter(config)

# Initialize MMGillyDataManager (defaults to use_local_tag_folder=True)
mmgilly_mgr = MMGillyDataManager(s3_adapter, config)
# For legacy local layout without a tag folder (symbol/date), explicitly set:
# mmgilly_mgr = MMGillyDataManager(s3_adapter, config, use_local_tag_folder=False)
```

## Upload Files (Any Extension)

### Subfolder Support (`extra_subfolders`)
Both `upload_files` and `download_files` support an `extra_subfolders` argument (a list of strings) to add additional nested folders after the date in the S3 key structure (and local directory for download). This is useful for organizing files by additional criteria (e.g., data type, region, etc.).

- **S3 Key Example:**
  - With `extra_subfolders=['foo', 'bar']`, files are uploaded to:
    `MMGilly_Data/<symbol>/<tag>/<date>/foo/bar/<filename>.<ext>.zst`
- **Local Directory Example (download, default):**
  - With `use_local_tag_folder=True` (default), downloaded files will be saved to:
    `<local_path>/<symbol>/<tag>/<date>/foo/bar/<filename>.<ext>`
  - For legacy layout without tag folder, construct the manager with `use_local_tag_folder=False` and paths will be `<local_path>/<symbol>/<date>/...`.

**Usage:**
```python
# Upload with extra subfolders
# Files must be present in: /parent/dir/containing/symbol/tag/date/foo/bar/
mmgilly_mgr.upload_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/parent/dir/containing/',
    file_extension='.feather',
    extra_subfolders=['foo', 'bar']  # Adds foo/bar/ to S3 key and local path
)
```

> **Note:** When using `extra_subfolders`, files must be placed within those subfolders locally for upload (e.g., `/parent/dir/containing/symbol/tag/date/foo/bar/`).

```python
# Upload all .feather files (default)
mmgilly_mgr.upload_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/parent/dir/containing/',
    file_extension='.feather',                 # Default, can be omitted
    compress=True,
    overwrite=False
)

# Upload all .csv files (custom extension)
mmgilly_mgr.upload_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/parent/dir/containing/',
    file_extension='.csv',                     # Specify extension
    compress=True,
    overwrite=False
)
```

## Bundled Uploads and Downloads (Phase 2)

By default, MMGilly bundles many small files into a single archive per folder for efficiency.

- Default behavior:
  - Upload: `archive_small_files=True`
  - Download: `use_archive=True`
  - Archive format: uncompressed tar with a per-archive metadata file, compressed as `.tar.zst`
  - Default archive name: `bundle.tar.zst` (override via `bundle_name`)
  - Default embedded metadata filename: `metadata.json` (override via `metadata_name`)
  - A sidecar metadata JSON (same name, e.g., `metadata.json`) is uploaded next to the archive to enable fast
    availability checks without downloading the archive.

### YAML configuration for bundling (Phase 2)

You can now set bundling knobs in your YAML config under the `uploader` section. These will be respected as defaults unless overridden per call:

```yaml
uploader:
  archive_small_files: true
  archive_threshold_count: 100
  archive_threshold_total_mb: 200
```

- Both thresholds must be satisfied for bundling to occur (AND semantics). If either is omitted, only the other is checked. If both are omitted, default behavior applies (bundle all small files). If thresholds fail, upload falls back to per-file uploads with Phase 1 pre-list optimization.
- Per-call method arguments always override config values.

### Quick start: bundled upload (default ON)
```python
# Bundles all selected files (e.g., all .feather under symbol/tag/date[/...]) into bundle.tar.zst
result = mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather'
)
# In bundle mode, upload_files returns two object names: the archive and the sidecar metadata
# e.g., ['bundle.tar.zst', 'metadata.json'] (with any extra_subfolders prefixed in the path as applicable)
print(result)
```

### Customize bundle and metadata file names
```python
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    bundle_name='alpha_batch_2025_10_07',            # results in alpha_batch_2025_10_07.tar.zst
    metadata_name='alpha_metadata.json'               # stored inside the tar and also uploaded as sidecar next to it
)
```

### Thresholds: when to bundle
```python
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    archive_threshold_count=100,          # bundle only if at least 100 files
    archive_threshold_total_mb=200        # and total size <= 200 MB
)
```

- AND semantics: both conditions (when provided) must pass for bundling. If a threshold is None, it does not block bundling.
- If thresholds fail (or `archive_small_files=False`), upload falls back to per-file uploads with Phase 1 pre-list optimization.

### Disable bundling (per-file uploads)
```python
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    archive_small_files=False
)
```

### Download from archive (default ON)
```python
# Auto-detects a `.tar.zst` archive directly under the folder and extracts it
mmgilly_mgr.download_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/local/download/dir',
    file_extension='.feather'
)

# If you named the archive explicitly during upload, you can request it:
mmgilly_mgr.download_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/local/download/dir',
    archive_bundle_name='alpha_batch_2025_10_07',     # looks for alpha_batch_2025_10_07.tar.zst
    metadata_name='alpha_metadata.json'               # used to skip extracting the metadata file
)
```

### Notes
- The metadata file (`metadata.json` by default) stores per-file information: name, size (bytes), sha256 checksum.
- We currently skip extracting the metadata file by default, but it can be parsed to verify integrity prior to extraction.
- If no archive is present, `download_files` falls back to per-file downloads.
- For performance tuning (multipart transfers, HTTP connection pool, retries/backoff, and timeouts), see `docs/CONFIGURATION.md` under the `s3_adapter` Phase 3 knobs.

## Bundle-Aware Dataset Listing

Use `list_effective_dataset_files(...)` to enumerate a folder’s dataset members in a layout-aware way:

```python
files, layout = mmgilly_mgr.list_effective_dataset_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    extra_subfolders=None,
    expected_file_extension='.feather',  # default
    is_file_compressed=True,             # separate layout uses transport names like .feather.zst
    archive_bundle_name=None,            # prefer a specific <name>.tar.zst if multiple archives exist
    metadata_name=None,                  # sidecar metadata filename (defaults to 'metadata.json')
)
```

- If a `.tar.zst` archive exists under the folder:
  - MMGilly prefers the sidecar metadata JSON (e.g., `metadata.json`) to enumerate the original member names
    inside the bundle and returns `layout == 'bundle'` and names like `['a.feather', 'b.feather']`.
  - If the sidecar is unavailable, it falls back to downloading and reading the archive to get the list.
- If no archive is found, it returns the per-file transport objects in S3 with `layout == 'separate'`,
  e.g., `['a.feather.zst', 'b.feather.zst']` when `is_file_compressed=True`.

## Zstd compression tuning (Phase 3.4)

By default, MMGilly uses zstd level=3 and single-thread compression (threads=0). You can tune both via config or per-call overrides.

- Config (applies by default to all MMGilly uploads; see `docs/CONFIGURATION.md`):

```yaml
uploader:
  # Defaults preserve current behavior when omitted
  compression_level: 3       # 1–19. Lower=faster, less compression; higher=slower, more compression
  compression_threads: 0     # 0=single-thread, -1=all cores, N>0 explicit thread count
```

- Per-call overrides (take precedence over config):

```python
# Use faster compression and all cores for this specific call
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    zstd_level=1,               # overrides config/default level=3
    zstd_threads=-1             # overrides config/default threads=0 (use all cores)
)
```

Notes:
- Method arguments (`zstd_level`, `zstd_threads`) override config when provided; otherwise config values apply; otherwise defaults (level=3, threads=0).
- zstd multithreading provides the most benefit for larger payloads (e.g., bundled `.tar` before compression); tiny files may see limited gains.

## Stage 3.5: Streaming upload (pipelined multipart)

To overlap compression with network upload for archives, enable the streaming multipart pipeline. This reduces end-to-end wall time for large bundles and bounds memory to roughly `part_size × queue_depth`.

- Enable per-call (preferred when you need explicit control):
```python
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    archive_small_files=True,
    streaming_multipart_enabled=True,   # enable Stage B pipeline for this call
)
```

- Disable per-call (force Stage A upload-bytes path even if config enables pipeline):
```python
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather',
    archive_small_files=True,
    streaming_multipart_enabled=False,  # disable pipeline
)
```

- Config (applies when method arg is omitted): see `uploader.streaming_multipart_enabled` in `docs/CONFIGURATION.md`.

Notes:
- Method argument `streaming_multipart_enabled` overrides the config knob when provided.
- Part size and concurrency derive from `s3_adapter.multipart_chunksize_mb` (min 5 MiB; default 8 MiB) and `s3_adapter.transfer_max_concurrency` (default 4). Queue depth defaults to `min(2 × concurrency, 8)`.
- On any error during multipart, the upload is aborted to avoid exposing partial data; completion is atomic.

## Download Files (Any Extension)
```python
# Download all .feather files (default)
mmgilly_mgr.download_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/local/download/dir',
    file_extension='.feather',                 # Default, can be omitted
    decompress=True,
    overwrite=False
)

# Download all .csv files (custom extension)
mmgilly_mgr.download_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/local/download/dir',
    file_extension='.csv',                     # Specify extension
    decompress=True,
    overwrite=False
)
```

- The `local_path` argument for both upload and download should point to the parent directory containing the `symbol` folder. With the default `use_local_tag_folder=True`, MMGillyDataManager will then create/use `symbol/tag/date/...`. For legacy `symbol/date/...` layout, initialize the manager with `use_local_tag_folder=False`.
- The `file_extension` argument allows you to upload or download any file type (e.g., `.feather`, `.csv`, `.parquet`).
- By default, `.feather` is used if not specified.
- Compression and decompression apply to any file type (adds/removes `.zst`).
- Directory structure and overwrite logic remain the same as before.

**Non-recursive:**
The `download_files` method only downloads files directly in the specified S3 folder. Files in subfolders are ignored.

### Stage 3.5: Streaming download (from S3 body)

To reduce peak memory and overlap network + decompression + disk, you can stream the archive directly from S3 into zstd+tar readers.

```python
mmgilly_mgr.download_files(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    local_path='/local/download/dir',
    # Stream directly from S3 response body when an archive is present
    streaming_archive_enabled=True,
)
```

Notes:
- Method argument `streaming_archive_enabled` overrides the config knob when provided.
- When `True` and an archive is detected, the manager uses `get_object(...).Body` → zstd stream → tar streaming ('r|').
- Files are written via temp paths and atomically renamed on success; the embedded `metadata.json` is skipped.

## Selective Upload/Download with file_names Filtering

The `file_names` parameter allows you to upload or download only specific files by their base name (excluding extension and compression suffix). This supports robust filtering even for files with special characters, spaces, dashes, underscores, leading dots, and double dots.

**Example:**
```python
# Upload only specific base names (supports special characters and double dots)
mmgilly_mgr.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/parent/dir/containing/',
    file_extension='.feather', file_names=['foo', 'foo..', '.foo', 'foo-bar']
)

# Download only specific base names
mmgilly_mgr.download_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='/local/download/dir',
    file_extension='.feather', file_names=['foo', 'foo..', '.foo', 'foo-bar']
)
```

**Notes:**
- The `file_names` parameter expects a list of base names (excluding extension and `.zst`).
- Filtering is exact: `'foo..'` matches `foo..feather` and `foo..feather.zst`, but not `foo.feather` or `foo.bar.feather`.
- Filtering is robust to special characters, spaces, dashes, underscores, and leading dots.
- Suffix stripping is applied before matching: both the file extension and `.zst` are stripped before comparing base names.
- See the test suite for comprehensive coverage of edge cases (base name collisions, compression variants, special characters).

## List and Delete Files in S3 Folders (Non-Recursive)

The following methods allow you to list and delete files directly within a specified S3 folder (not recursively), filtered by file extension and compression status. Files in subfolders are ignored.

### List Files in a Folder (non-recursive)

```python
# List all .feather.zst files directly in a folder (not subfolders)
files = mmgilly_mgr.list_s3_files_in_folder(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    extra_subfolders=['foo', 'bar'],
    file_extension='.feather',
    is_compressed=True
)

# List only the file names (not full S3 keys)
file_names = mmgilly_mgr.list_s3_files_in_folder(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    extra_subfolders=['foo', 'bar'],
    file_extension='.feather',
    is_compressed=True,
    return_file_names=True
)
```

- **Non-recursive:** Only files directly in the specified folder are returned. Files in subfolders are skipped.
- **Filtering:** You can filter by file extension (e.g., `.feather`, `.csv`) and by compression status (`is_compressed=True` for `.zst` files).
- **Return file names:** Set `return_file_names=True` to get only file names instead of full S3 keys.

### Delete Files in a Folder (non-recursive)

```python
# Delete all .feather.zst files directly in a folder (not subfolders)
deleted = mmgilly_mgr.delete_s3_files_in_folder(
    symbol='AAPL',
    tag='v1',
    date='2025-07-24',
    extra_subfolders=['foo', 'bar'],
    file_extension='.feather',
    is_compressed=True
)
```
- Returns a list of S3 keys that were successfully deleted.
- Logs errors and continues if a file cannot be deleted.

## Selective Delete with file_names Filtering

The `file_names` parameter can also be used with `delete_s3_files_in_folder` to delete only specific files by their base name (excluding extension and compression suffix). This enables robust and safe selective deletion, including for files with special characters, spaces, dashes, underscores, leading dots, and double dots.

**Example:**
```python
# Delete only specific base names (supports special characters and double dots)
mmgilly_mgr.delete_s3_files_in_folder(
    symbol='AAPL', tag='v1', date='2025-07-24', extra_subfolders=['foo', 'bar'],
    file_extension='.feather', is_compressed=True,
    file_names=['foo', 'foo..', '.foo', 'foo-bar']
)
```

**Notes:**
- The `file_names` parameter expects a list of base names (excluding extension and `.zst`).
- Filtering is exact and robust, using the same logic as upload/download.
- Only files whose base name matches an entry in `file_names` will be deleted; all others are ignored.
- Supports all edge cases covered by upload/download filtering.

**Note:**
- Both methods use the canonical S3 path helper for robust and consistent key construction, skipping empty segments and avoiding double slashes.
- These methods are useful for managing files in partitioned S3 folders, such as deleting or listing all files for a given symbol/tag/date/extra_subfolders combination without affecting files in deeper subfolders.
