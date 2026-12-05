# AlphaStorageManager

## Overview

AlphaStorageManager is a Python library designed to efficiently manage the storage and retrieval of alpha data for automated trading strategies. It provides a unified interface for uploading, downloading, and managing alpha data, primarily targeting AWS S3.

## Features

- **S3 Optimization Phases (as of v2.0.0):**
  - **Phase 1:** Pre-list once to avoid N x HEADs during upload (reduces S3 requests, increases speed).
  - **Phase 2:** Bundling many small files into a single archive (`tar.zst`) by default, with YAML/configurable thresholds (`archive_small_files`, `archive_threshold_count`, `archive_threshold_total_mb`).
  - **Phase 3:**
    - Multipart transfers with configurable thresholds/concurrency.
    - Increased HTTP connection pool, retries, and timeouts.
    - zstd compression tuning (level, threads) via config or per-call.
    - Streaming compression/decompression for upload and download (upload pipelining and streaming-from-body download), with method/config precedence.
  - **YAML configuration:** All of the above are configurable in YAML; method arguments always take precedence.
  - **Docs:** See `docs/CONFIGURATION.md` and `docs/mmgilly_data_manager/mmgilly_data_manager_usage.md` for configuration examples and advanced usage.

- **S3 Focused Storage**: Primarily focused on AWS S3, with a design allowing for future extensibility to other storage backends.
- **Multi-Alpha Flavor Support**: Upload and download multiple representations (flavors) of alpha data (e.g., raw, processed) for a given symbol, tag, and date.
- **Configuration-Driven**: Operations are guided by a user-specified YAML configuration file, allowing for flexible setup.
- **Alpha Upload**: Processes a folder of CSV files for each specified alpha flavor, merges them into a single compressed Feather file per flavor, and uploads these along with a symbol-specific JSON configuration file.
- **Alpha Download**: Retrieves specified alpha flavors and their associated configuration file.
- **Format Conversion**: Automatic merging and conversion of multiple CSV files from a directory into a single Feather file per alpha flavor during upload, using 'zstd' compression by default.
- **Robust Column Order Handling**: For ROOT_PARENT and RAW_ROOT_PARENT flavors, if a config JSON is provided, column order will follow the config's 'alpha_parameters' list for the symbol. If the config or list is missing/incomplete, the default column order is used silently (no error/warning). This fallback is intentional and ensures robust operation.
- **CSV to Feather Utility**: Includes a utility function (`process_csv_folder_to_feather`) to convert a folder of CSV files (each with a 'Timestamp' column in nanoseconds since epoch and value columns) into a single, merged Feather file for a specific alpha flavor.
- **Structured Storage**: Organized storage hierarchy on S3 based on an optional prefix, symbol, tag, and date.
- **MMGillyDataManager**: Generic upload/download of any file type (default `.feather`) to S3 using a standardized key structure. Supports compression and decompression, and is fully decoupled from flavor logic. See below for details.
- **Example Scripts**: Provides example scripts for common operations (see `examples/` directory, including new MMGillyDataManager examples).
- **Comprehensive Logging**: Detailed logging and error handling mechanisms.
- **Pydantic Validation**: Configuration and data models are validated using Pydantic.
- **S3ConfigManager**: High-level interface for S3 config validation, YAML/JSON upload/download, and manifest comparison. Both YAML and JSON config files are fully supported for upload, download, and comparison. The unified compare API requires a `tag` argument and supports both local layouts via the `use_local_tag_folder` flag (default True). See [S3ConfigManager Usage Guide](docs/s3_config_manager_usage.md) for examples and details.

## MMGillyDataManager (v1.0.1+)

`MMGillyDataManager` enables upload, download, listing, and deletion of any file type (default `.feather`) to S3, compressing files with `.zst` and using a standardized S3 key structure:

```
<optional_prefix>/<symbol>/<tag>/<date>/<extra_subfolders>/<filename>.<ext>[.zst]
```

- Supports `.feather`, `.csv`, `.parquet`, etc. via `file_extension` argument.
- Only files in the specified local path are handled (no recursion).
- Download recreates the full local directory structure.
- **New:** List and delete files in a specific S3 folder (non-recursive) with filtering by extension and compression flag.
- **New:** `list_s3_files_in_folder` supports a `return_file_names` parameter to return only file names instead of full S3 keys.
- Unified S3 key construction logic using `build_s3_path` helper for all S3 operations, ensuring no double slashes or empty folders.
- **New:** `upload_files` and `download_files` support a `file_names` parameter for robust filtering by base name (excluding extension and compression). This enables selective upload/download of files, including those with special characters or multiple dots in their names.
- **New:** `delete_s3_files_in_folder` supports a `file_names` parameter for robust, selective deletion by base name (excluding extension and compression), with the same edge-case handling as upload/download.
- **Edge Case Handling:** Filtering by `file_names` is robust to special characters (spaces, dashes, underscores, leading dots, double dots) and exact base name matching (e.g., `foo..` matches `foo..feather`).
- **Non-recursive:** Only files directly in the specified S3 folder are uploaded/downloaded. Files in subfolders are ignored.
- **Suffix Stripping:** Filtering by `file_names` strips both the file extension (e.g., `.feather`) and compression suffix `.zst` before matching base names, ensuring consistent behavior for compressed/uncompressed files.
- See test suite for comprehensive edge case coverage (e.g., base name collisions, compression variants, special characters).

Note on local layout:
- By default, MMGillyDataManager organizes local paths as `base/symbol/tag/date/...` (use_local_tag_folder=True). For legacy local layout without a tag folder (`base/symbol/date/...`), initialize `MMGillyDataManager(..., use_local_tag_folder=False)`.

**Basic Usage:**
```python
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.config import AppSettings

config = AppSettings.load_from_file('config.yaml')
s3_adapter = S3StorageAdapter(config)
manager = MMGillyDataManager(s3_adapter, config)

# Upload all .feather files in a directory
manager.upload_files(symbol='AAPL', tag='v1', date='2025-07-24', local_path='path/to/files', file_extension='.feather')

# Download all .feather files from S3
manager.download_files(symbol='AAPL', tag='v1', date='2025-07-24', local_path='download/dir', file_extension='.feather')
**Non-recursive:** Only files directly in the specified S3 folder are downloaded. Files in subfolders are ignored.

# List all .feather.zst files directly in a specific S3 folder (not subfolders)
keys = manager.list_s3_files_in_folder('AAPL', 'v1', '2025-07-24', extra_subfolders=['foo', 'bar'], file_extension='.feather', is_compressed=True)

# List only the file names (not full S3 keys)
file_names = manager.list_s3_files_in_folder('AAPL', 'v1', '2025-07-24', extra_subfolders=['foo', 'bar'], file_extension='.feather', is_compressed=True, return_file_names=True)

# Delete only specific base names from S3 (supports special characters and double dots)
deleted = manager.delete_s3_files_in_folder(
    symbol='AAPL', tag='v1', date='2025-07-24', extra_subfolders=['foo', 'bar'],
    file_extension='.feather', is_compressed=True,
    file_names=['foo', 'foo.', '.foo', 'foo-bar']
)

#### Selective Upload/Download Example (with file_names)
```python
# Upload only specific base names (supports special characters and double dots)
manager.upload_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='path/to/files',
    file_extension='.feather', file_names=['foo', 'foo..', '.foo', 'foo-bar']
)

# Download only specific base names
manager.download_files(
    symbol='AAPL', tag='v1', date='2025-07-24', local_path='download/dir',
    file_extension='.feather', file_names=['foo', 'foo..', '.foo', 'foo-bar']
)
```
**Note:**
- The `file_names` parameter expects a list of base names (excluding extension and `.zst`).
- Special characters, spaces, dashes, underscores, and leading dots are supported and tested.

See [`docs/mmgilly_data_manager/mmgilly_data_manager_usage.md`](docs/mmgilly_data_manager/mmgilly_data_manager_usage.md) for advanced usage and more examples.

## Project Structure

The project is organized into several components:
- Core storage interface (`BaseStorageInterface`) and S3 adapter (`S3StorageAdapter`).
- Alpha uploader (`AlphaUploader`) and downloader (`AlphaDownloader`) implementations.
- File format conversion utilities (`file_converter.py`).
- Enums for alpha flavors, storage types, etc. (`core/enums.py`).
- Custom exceptions (`core/exceptions.py`).
- Configuration management (`core/config.py`) and example scripts.

## Storage Organization

Alphas are stored on AWS S3 with the following structure:

```
s3://<your-bucket-name>/[optional_s3_path_prefix/]
├── <symbol>/                      # Trading symbol (e.g., AAPL, MSFT)
│   ├── <tag>/                     # Version tag (e.g., release_1.0, model_v2)
│       ├── <YYYY-MM-DD>/          # Date folder (e.g., 2023-10-20)
│           ├── <symbol>.json      # Configuration file for the symbol (e.g., AAPL.json)
│           ├── <flavor1_name>.feather # Alpha data for flavor 1 (e.g., RAW_ROOT_PARENT.feather)
│           └── <flavor2_name>.feather # Alpha data for flavor 2 (if multiple)
```

The `<flavor_name>.feather` files correspond to the `AlphaFlavor` enums defined in the project (e.g., `RAW_ROOT_PARENT`, `ROOT_PARENT`). The `optional_s3_path_prefix` can be configured in `config.yaml` and will be prepended to the `<symbol>/...` path.

## Current Status

The project has completed several development phases, including core uploader and downloader functionality, multi-alpha flavor support, and configuration management. For detailed current tasks and future plans, please refer to the [Project Plan](docs/alpha_storage_manager_plan.md).

## Requirements

- Python 3.8 or higher
- boto3 >= 1.26.0
- pandas >= 1.5.0
- pyarrow >= 10.0.0
- PyYAML >= 6.0
- pydantic >= 2.0.0
- `zstandard` (implicitly required by `pyarrow` for 'zstd' compression; ensure it's available in your environment if not automatically bundled or resolved by `pyarrow`)

## Installation

1.  **Clone the repository (if applicable):**
    If you have access to the repository, clone it first.
    ```bash
    # git clone <repository_url>
    # cd AlphaStorageManager
    ```

2.  **Set up a Python virtual environment (recommended):**
    ```bash
    python3 -m venv .venv
    source .venv/bin/activate  # On Windows, use: .venv\Scripts\activate
    ```

3.  **Install dependencies:**
    From the project root directory, install the required packages:
    ```bash
    python3 -m pip install -r requirements.txt
    ```

4.  **Install the package:**

    *   **For development (editable mode):**
        This installs the package in "editable" mode, meaning changes to the source code
        will be immediately effective without needing to reinstall.
        ```bash
        python3 -m pip install -e .
        ```

    *   **For standard use (non-editable mode):**
        This installs the package normally. Use this if you intend to use the library
        without making direct changes to its source code.
        ```bash
        python3 -m pip install .
        ```

## Configuration

AlphaStorageManager is configured via a YAML file. You must provide an explicit path to this file when loading the configuration.

### S3 Optimization Example (bundling knobs, streaming, etc.)

```yaml
s3_adapter:
  bucket_name: "your-s3-bucket-name-here"
  # ... other S3 knobs ...

uploader:
  archive_small_files: true
  archive_threshold_count: 100
  archive_threshold_total_mb: 200
  compression_level: 3       # 1–19. Lower=faster, less compression; higher=slower, more compression
  compression_threads: 0     # 0=single-thread, -1=all cores, N>0 explicit thread count
  streaming_multipart_enabled: false  # Enable streaming upload pipelining (see docs)

logging:
  level: "INFO"
  format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
```

- Both thresholds must be satisfied for bundling to occur (AND semantics). If either is omitted, only the other is checked. If both are omitted, default behavior applies (bundle all small files). If thresholds fail, upload falls back to per-file uploads with Phase 1 pre-list optimization.
- Per-call method arguments always override config values.
- See `docs/CONFIGURATION.md` and `docs/mmgilly_data_manager/mmgilly_data_manager_usage.md` for more advanced configuration options and usage.

2.  **Load Configuration in Your Application**: Use the `load_app_config` function from `alpha_storage_manager.core.config`, providing the full path to your YAML file.

    ```python
from pathlib import Path
from alpha_storage_manager.core.config import load_app_config, AppSettings, ConfigurationError
    from alpha_storage_manager.core.config import load_app_config, AppSettings, ConfigurationError

    # Define the path to your configuration file.
    # This must be an explicit path to a .yaml or .yml file.
    # The path can be provided as a string or a pathlib.Path object.
    # Example using a Path object:
    # config_file_location = Path("/path/to/your/app_config.yaml")
    # Example using a string:
    # config_file_location = "/path/to/your/app_config.yaml"
    config_file_location = Path("quick_start_config.yaml") # Assuming it's in the same dir as the script for this example

    try:
        app_settings: AppSettings = load_app_config(config_file_location)
    except ConfigurationError as e:
        print(f"Failed to load configuration: {e}")
        # Handle the error appropriately
    ```

See `CONFIGURATION.md` for a comprehensive guide to all configuration options and their default values if not specified in your YAML file.

## Quick Start

Here's a brief example of uploading and downloading alpha data. First, ensure you have created a YAML configuration file (e.g., `my_config.yaml`) with your S3 details and other settings.

> **Note on Column Order:**
> For ROOT_PARENT and RAW_ROOT_PARENT flavors, if you provide a config JSON (via `config_file_path`) and symbol, the column order in the merged Feather file will follow the config's 'alpha_parameters' list for that symbol. If the config or list is missing/incomplete, the default column order is used silently (no error/warning). This fallback is intentional and ensures robust operation.

```python
from pathlib import Path
from alpha_storage_manager import AlphaUploader, AlphaDownloader
from alpha_storage_manager.core.config import load_app_config
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# --- Setup ---
# 1. Define the path to your configuration file.
#    This file (e.g., 'quick_start_config.yaml') must exist and be configured.
#    Replace '/path/to/your/quick_start_config.yaml' with the actual path.
config_file_location = Path("quick_start_config.yaml") # Or an absolute path e.g., Path("/path/to/your/quick_start_config.yaml")

# For this example, let's create a dummy config file if it doesn't exist.
# In a real scenario, you would create this file manually with your actual settings.
if not config_file_location.exists():
    config_file_location.write_text(
        "s3_adapter:\n"
        "  bucket_name: \"your-s3-bucket-for-asm-quickstart\"\n"
        "  # Ensure AWS credentials are configured via IAM roles or environment variables.\n"
        "  # If needed, you can specify them here, but it's less secure:\n"
        "  # aws_access_key_id: \"YOUR_ACCESS_KEY\"\n"
        "  # aws_secret_access_key: \"YOUR_SECRET_KEY\"\n"
        "  # region_name: \"your-aws-region\"\n"
        "logging:\n"
        "  level: \"INFO\"\n"
        "  format: \"%(asctime)s - %(name)s - %(levelname)s - %(message)s\"\n"
    )
    print(f"Created a dummy configuration file at: {config_file_location.resolve()}\n"
          f"Please EDIT this file with your actual S3 bucket name and ensure AWS credentials are set up.")

# 2. Load configuration by providing the explicit path.
app_settings = load_app_config(config_file_location)

# 3. Initialize the S3 storage adapter using settings from the loaded config.
s3_adapter = S3StorageAdapter(config=app_settings.s3_adapter)

# --- Upload Example --- 
# Placeholder paths for data (replace with actual paths or ensure dummy data is created)
base_csv_path = Path("sample_data_for_examples/example_01/alpha_data/TESTSYM/v1.0/2023-10-21")
symbol_config_json_path = Path("sample_data_for_examples/example_01/TESTSYM_config.json")

uploader = AlphaUploader(storage_adapter=s3_adapter, app_settings=app_settings)

print(f"Attempting to upload with base_csv_path: {base_csv_path.resolve()}")
print(f"Attempting to upload with symbol_config_json_path: {symbol_config_json_path.resolve()}")

# Create dummy data files for the example if they don't exist
if not base_csv_path.exists():
    base_csv_path.mkdir(parents=True, exist_ok=True)
    (base_csv_path / "RAW_ROOT_PARENT_component1.csv").write_text("Timestamp,Value\n1679300000000000000,10.5")
if not symbol_config_json_path.exists():
    symbol_config_json_path.parent.mkdir(parents=True, exist_ok=True)
    symbol_config_json_path.write_text('{"param1": "value1", "description": "Test symbol config"}')

try:
    uploader.upload(
        symbol="TESTSYM",
        tag="v1.0",
        date="2023-10-21",
        base_alpha_data_path=base_csv_path,
        alpha_flavors=[AlphaFlavor.RAW_ROOT_PARENT],
        config_file_path=symbol_config_json_path,
        overwrite_existing=True
    )
    print(f"Successfully initiated upload for TESTSYM v1.0 2023-10-21.")
except Exception as e:
    print(f"An error occurred during upload: {e}")

# --- Download Example ---
downloader = AlphaDownloader(storage_adapter=s3_adapter, app_settings=app_settings)
# Example download destination path
dest_dir_name = "downloaded_alpha_data"
dest_dir_name.mkdir(parents=True, exist_ok=True) # ensure it exists
download_destination = Path(dest_dir_name) / "TESTSYM/v1.0/2023-10-21"
download_destination.mkdir(parents=True, exist_ok=True)

try:
    downloaded_files = downloader.download(
        symbol="TESTSYM",
        tag="v1.0",
        date="2023-10-21",
        destination_folder_path=str(download_destination),
        alpha_flavors=[AlphaFlavor.RAW_ROOT_PARENT],
        skip_existing=False
    )
    if downloaded_files:
        print(f"Successfully downloaded data to: {download_destination}")
        print(f"Files: {[str(f) for f in downloaded_files]}")
    else:
        print(f"Download attempt completed for TESTSYM, but no files were returned (check logs).")
except Exception as e:
    print(f"An error occurred during download: {e}")

```

**Notes for Quick Start:**
- You **must** create a YAML configuration file (e.g., `quick_start_config.yaml` or any other name ending in `.yaml`/`.yml`) and provide its path to `load_app_config`.
- Update the dummy `config_file_location` in the example to point to your actual configuration file, or edit the created dummy file with your S3 bucket and ensure AWS credentials are set up (preferably via IAM roles or environment variables).
- Replace other placeholder paths (e.g., for `base_csv_path`, `symbol_config_json_path`, `download_destination`) with actual paths suitable for your system, or ensure the dummy data creation part of the example works in your environment.
- The `base_alpha_data_path` for uploading should point to a directory. For `AlphaFlavor.RAW_ROOT_PARENT`, it expects CSVs directly in that folder. CSVs should have a 'Timestamp' column (nanoseconds since epoch) and at least one value column.
- The `config_file_path` for `uploader.upload` should point to a JSON configuration file relevant to the symbol being uploaded (this is different from the main YAML app config).
- See the `examples/` directory for more detailed and runnable scripts demonstrating various functionalities.

## Running Tests

The project uses `pytest` for testing. To run the complete test suite:

1.  Ensure you have installed development dependencies (including `pytest`) from `requirements.txt`.
2.  Navigate to the project root directory.
3.  Run `pytest`:

    ```bash
    pytest
    ```

This will discover and run all tests in the `tests/` directory.

## License

This project is intended for internal use within DeepR Analytics.

## Contributing
