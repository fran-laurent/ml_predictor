# S3ConfigManager Usage Guide

This guide explains how to use the `S3ConfigManager` class in `alpha_storage_manager/s3_config_manager.py` for managing, validating, and comparing configuration files and data on S3 within the AlphaStorageManager project.

---

## Overview

`S3ConfigManager` provides a high-level interface for:
- Initializing S3 and AlphaDataManager adapters from a minimal config file
- Checking S3 for data/file availability
- Uploading and downloading YAML/JSON config files to/from S3 (bundle-aware)
- Comparing YAML/JSON config files recursively (missing/extra keys, value mismatches)
- Cleaning and normalizing manifest dictionaries

Bundle-aware data checks:
- When dataset folders contain an uploaded `.tar.zst` archive, availability checks prefer a sidecar `metadata.json`
  next to the archive to enumerate original member names. If the sidecar is missing, the archive is read directly.
  Otherwise, separate transport files (e.g., `*.feather.zst`) are listed.

> **Note:** The config file path provided to the constructor is used only for setting up S3/adapter connectivity, not for config file comparison.

---

## Initialization

```python
from alpha_storage_manager.s3_config_manager import S3ConfigManager

s3_cfg_path = "path/to/s3_adapter_settings.yaml"  # Minimal config for S3 connection

manager = S3ConfigManager(s3_cfg_path)
```

**Minimal S3 config example:**
```yaml
s3_adapter:
  bucket_name: "your-bucket"
downloader: {}
uploader: {}
logging:
  level: "INFO"
```

---

## Static Utility Methods

The following static methods are available for direct use without an instance:

### 1. `remove_unnecessary_keys_from_dict`
Removes unnecessary or environment-specific keys from a manifest/config dictionary. Does not mutate the input.

```python
from alpha_storage_manager.s3_config_manager import S3ConfigManager
import copy

manifest = {...}
manifest_copy = copy.deepcopy(manifest)
cleaned = S3ConfigManager.remove_unnecessary_keys_from_dict(manifest_copy)
print("Cleaned manifest:", cleaned)
```

### 2. `compare_cfg`
Compares two config dictionaries (deep, recursive, order-insensitive for lists):

```python
from alpha_storage_manager.s3_config_manager import S3ConfigManager

match = S3ConfigManager.compare_cfg(source_manifest, destination_cfg, key_list=None)
print("Configs match?", match)
```

### 3. `compare_cfg_against_file`
Compares a manifest dictionary with a YAML or JSON config file on disk. Supports both local layouts:
- Default (tag folder ON): base/symbol/tag/date/[extra_subfolders]/file
- Legacy (no tag folder): base/symbol/date/[extra_subfolders]/file

```python
from alpha_storage_manager.s3_config_manager import S3ConfigManager

# Default behavior (local path includes tag folder)
match, loaded_cfg = S3ConfigManager.compare_cfg_against_file(
    src_manifest=my_manifest,
    file_name="config.yaml",  # or "config.json"
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=None,
    key_list=None,
    use_local_tag_folder=True,
)
print("Manifest matches config file?", match)
print("Config loaded for comparison:", loaded_cfg)

# Legacy local layout (no tag folder under local_path)
match_legacy, _ = S3ConfigManager.compare_cfg_against_file(
    src_manifest=my_manifest,
    file_name="config.yaml",
    symbol="AAPL",
    tag="v1",  # still required; ignored when use_local_tag_folder=False
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=None,
    key_list=None,
    use_local_tag_folder=False,
)
print("Legacy layout matches?", match_legacy)
```

---

## Core Methods

### 1. `check_data_availability_in_s3`
Check if all expected files are present for a symbol and dates (bundle-aware):
```python
available = manager.check_data_availability_in_s3(
    symbol="AAPL",
    tag="v1",
    dates_list=["20230101", "20230102"],
    extra_subfolders=["subfolder1"],
    # Provide expected file names (base names recommended). The method normalizes them.
    expected_file_list=["file1", "file2"],
    # Optional tuning/compatibility knobs:
    expected_file_extension=".feather",   # default
    is_file_compressed=True,               # separate layout uses transport names like .feather.zst
    archive_bundle_name=None,              # prefer a specific <name>.tar.zst when multiple archives exist
    metadata_name=None,                    # sidecar metadata filename (defaults to 'metadata.json')
)
```

Notes:
- You can pass base names (recommended), names with the file extension, or even names with `.zst`; the method will
  normalize to compare correctly in both layouts.
- If a `.tar.zst` archive exists under the folder:
  - The manager prefers the sidecar metadata JSON (e.g., `metadata.json`) to enumerate original member names and compares
    them against your expected base names (with the configured `expected_file_extension`).
  - If the sidecar is missing, it falls back to reading the archive directly to obtain the list.
- If no archive is found, the manager lists separate transport objects in S3 and compares those (e.g., `*.feather.zst` when
  `is_file_compressed=True`).

### 2. `delete_data`
Delete all S3 data files for a symbol and list of dates:
```python
manager.delete_data(
    symbol="AAPL",
    tag="v1",
    date_list=["20230101", "20230102"],
    extra_subfolders=["subfolder1"]
)
```

### 3. `create_and_upload_cfg_file`
Create a YAML or JSON config file from the manifest and upload to S3:
```python
manager.create_and_upload_cfg_file(
    manifest=my_manifest,
    file_name="config.yaml",  # or "config.json"
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=None
)
```

Optional: control bundling and zstd for the config upload as needed (defaults preserved if omitted):
```python
manager.create_and_upload_cfg_file(
    manifest=my_manifest,
    file_name="config.yaml",
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=None,
    # Bundle-related knobs (forwarded to AlphaDataManager.upload_files when provided)
    archive_small_files=True,            # enable bundled upload of the config file (tar.zst)
    bundle_name="cfg_bundle",           # results in cfg_bundle.tar.zst
    metadata_name="metadata.json",      # embedded and uploaded as sidecar next to the archive
    archive_threshold_count=None,         # optional count threshold (AND with size if both set)
    archive_threshold_total_mb=None,      # optional size threshold in MB
    # Zstd tuning overrides
    zstd_level=3,                         # 1–19; defaults apply if omitted
    zstd_threads=0                        # 0=single, -1=all cores, N>0 specific threads
    ,
    # Stage 3.5: Upload pipelining (streaming multipart)
    streaming_multipart_enabled=True      # per-call override; takes precedence over config
)
```

### 4. `download_and_store_cfg_file`
Download a YAML or JSON config file from S3 and store it locally, returning both success and the loaded dict.

Minimal usage:
```python
success, downloaded_cfg = manager.download_and_store_cfg_file(
    file_name="config.yaml",  # or "config.json"
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=None,
)
print("Download success?", success)
print("Downloaded config:", downloaded_cfg)
```

Bundle-aware options (forwarded to `AlphaDataManager.download_files` when provided):
```python
success, downloaded_cfg = manager.download_and_store_cfg_file(
    file_name="config.yaml",
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=["foo", "bar"],
    # Bundle-related knobs
    use_archive=True,                 # prefer archive (.tar.zst) download path
    archive_bundle_name="cfg_bundle", # prefer cfg_bundle.tar.zst when multiple bundles exist
    metadata_name="metadata.json",    # metadata file name inside tar and/or sidecar next to it
    # Stage 3.5: Download streaming (from S3 body)
    streaming_archive_enabled=True     # per-call override; takes precedence over config
)
```

Notes:
- If `use_archive` is omitted (default), this method does not override AlphaDataManager’s default and layout detection.
- When bundle mode is used, `AlphaDataManager` will extract files from the `.tar.zst` into the resolved local directory.
- `metadata_name` defaults to `metadata.json` at the AlphaDataManager layer when not provided.
- The flags `streaming_multipart_enabled` (upload) and `streaming_archive_enabled` (download) are forwarded directly and override the corresponding config knobs when provided.

#### End-to-end: bundle upload + bundle-aware download

The following example shows how the upload-time bundling knobs pair with the download-time knobs for a consistent workflow.

```python
# Step 1 — Upload the config as a single archive (tar.zst) with a specific bundle/metadata name
manager.create_and_upload_cfg_file(
    manifest=my_manifest,
    file_name="config.yaml",
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=["foo", "bar"],
    # Upload-time bundling knobs
    archive_small_files=True,         # enable bundling
    bundle_name="cfg_bundle",        # will create cfg_bundle.tar.zst
    metadata_name="metadata.json",   # embedded and uploaded sidecar next to the archive
    # Optional thresholds and zstd overrides
    archive_threshold_count=None,
    archive_threshold_total_mb=None,
    zstd_level=3,
    zstd_threads=-1,
)

# Step 2 — Download the same config using the bundle-aware path
success, downloaded_cfg = manager.download_and_store_cfg_file(
    file_name="config.yaml",
    symbol="AAPL",
    tag="v1",
    date="20230101",
    local_path="/tmp/configs",
    extra_subfolders=["foo", "bar"],
    # Download-time bundle knobs (pair with upload)
    use_archive=True,                 # prefer archive path
    archive_bundle_name="cfg_bundle",# prefers cfg_bundle.tar.zst
    metadata_name="metadata.json",   # matches upload-time metadata file name
)

print("Downloaded OK?", success)
print("Loaded:", downloaded_cfg)
```

Notes:
- Use the same `bundle_name` and `metadata_name` across upload and download for predictability when multiple bundles exist.
- If you omit `use_archive` during download, `AlphaDataManager` can auto-detect layout and still fetch the config correctly.

---

## Tips
- Always provide a minimal but valid config YAML for S3 initialization.
- Both YAML and JSON config files are fully supported for upload, download, and comparison.
- Use mocks in tests to avoid real S3/network calls (see `tests/test_s3_config_manager.py`).
- Review method docstrings in `s3_config_manager.py` for detailed argument/return info.

---

## References
- [alpha_storage_manager/s3_config_manager.py](../alpha_storage_manager/s3_config_manager.py)
- [tests/test_s3_config_manager.py](../tests/test_s3_config_manager.py)
