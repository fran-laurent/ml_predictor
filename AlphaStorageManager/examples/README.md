# AlphaStorageManager Example Scripts

This directory contains example scripts demonstrating how to use the AlphaStorageManager package for common workflows like uploading, downloading, and searching for alpha data.

## Prerequisites

Before running these examples, ensure you have the following set up:

1.  **Python Environment**: A Python 3.8+ environment with `pip`.
2.  **Package Installation**: `AlphaStorageManager` and its dependencies installed. Navigate to the project root and run one of the following:
    *   **For regular usage** (installs the package):
        ```bash
        python3 -m pip install .
        ```
    *   **For development** (installs the package in editable mode, allowing you to test changes immediately):
        ```bash
        python3 -m pip install -e .
        ```
    *   Additionally, **for development**, to install tools for testing and other development tasks:
        ```bash
        python3 -m pip install -r requirements.txt 
        ```
3.  **Configuration Files (`example_config.yaml`)**:
    *   Each example script requires a configuration file, typically named `example_config.yaml`, containing settings like AWS credentials, S3 bucket details, and paths. These are located in example-specific subdirectories (e.g., `sample_data_for_examples/example_01/example_config.yaml`).
    *   **To run an example**:
        1.  Locate the `example_config.yaml` for the specific example you want to run (e.g., `sample_data_for_examples/example_01/example_config.yaml`).
        2.  Update this file with your AWS credentials, S3 bucket name, and desired S3 path prefix.
        3.  Most example scripts (Examples 3, 4, 5, and 6) are pre-configured to automatically load their respective `example_config.yaml` from their subdirectory within `sample_data_for_examples/`. For these, no script modification is needed for configuration paths.
        4.  For older scripts (Examples 1 and 2), you will need to ensure the `config_file_path` variable within the script correctly points to its respective `example_config.yaml` (e.g., `sample_data_for_examples/example_01/example_config.yaml` for `01_basic_upload.py`).
    *   Refer to the "How to Run" section for each specific example script in this README for detailed instructions on its configuration.

4.  **Sample Data**: The example scripts rely on sample data files (CSVs, JSONs). The specific paths for these are now located within example-specific subdirectories under `sample_data_for_examples/` (e.g., `sample_data_for_examples/example_01/`, `sample_data_for_examples/example_02/`, etc.). Ensure these files and directories exist as per each script's docstring and internal path configurations before running.

## Core AlphaStorageManager Examples

This section contains the main example scripts demonstrating the core workflows of AlphaStorageManager. These examples cover uploading, downloading, multi-flavor support, search/list operations, and custom config usage.

### Local Directory Layouts and Tag Folder

By default, modules that manage generic files (e.g., `MMGillyDataManager`) organize local paths as `base/<symbol>/<tag>/<date>/...` because `use_local_tag_folder=True` by default. This means:

- When uploading via `MMGillyDataManager.upload_files(...)`, your `local_path` should point to the parent directory that contains the `<symbol>` folder. The manager will then resolve to `<symbol>/<tag>/<date>/...` before reading files. Example: `local_path=/parent/dir/containing/` and files placed under `/parent/dir/containing/ABC/v1/2025-07-24/`.
- When downloading via `MMGillyDataManager.download_files(...)`, set `local_path` to the base directory under which you want files created; the manager will write to `<local_path>/<symbol>/<tag>/<date>/...`.
- For legacy local layout without a tag folder (i.e., `<symbol>/<date>/...`), initialize the manager with `use_local_tag_folder=False`.

The alpha uploader/downloader examples (`AlphaUploader`, `AlphaDownloader`) already incorporate the tag segment in their example destination paths and are not affected by `use_local_tag_folder`.

### Example 1: Basic Upload (`01_basic_upload.py`)

This script demonstrates how to use the `AlphaUploader` to upload a single alpha flavor (e.g., `RAW_ROOT_PARENT`) for a given symbol, tag, and date, along with its corresponding JSON configuration file.

#### Purpose

To upload a single alpha flavor from its CSV data source and its symbol-level configuration JSON file to an S3 bucket.

#### Prerequisites

*   All general prerequisites listed above.
*   Sample data specifically for this example (see script docstring for paths relative to `sample_data_for_examples/example_01/`).
*   Configuration file `sample_data_for_examples/example_01/example_config.yaml` updated with your S3 details. Ensure the `01_basic_upload.py` script's `config_file_path` variable points to this file.

#### How to Run

1.  Verify all prerequisites, especially the paths to sample data and the `config_file_path` variable in `01_basic_upload.py`.
2.  Navigate to the project root directory and run:

```bash
python3 examples/01_basic_upload.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `AlphaUploader` with these settings.

2.  **Parameters for Upload**:
    *   `symbol`: The trading symbol (e.g., "ABC").
    *   `tag`: A version tag for the data (e.g., "v1.0").
    *   `date`: The date associated with the data (e.g., "2023-01-01").
    *   `base_alpha_data_path`: Path to the directory for the symbol, which *contains* the alpha flavor subfolders (e.g., `sample_data_for_examples/example_01/results/2023-01-01/ABC/output/`).
    *   `config_file_path`: Path to the JSON configuration file associated with the symbol (e.g., `sample_data_for_examples/example_01/models/ABC.json`).
    *   `alpha_flavors`: A list of `AlphaFlavor` enums specifying which alpha versions to upload (e.g., `[AlphaFlavor.RAW_ROOT_PARENT]`).
    *   `overwrite_existing`: A boolean (`True` or `False`).
        *   If `True`, existing data in S3 for the given symbol, tag, date, and flavor will be overwritten.
        *   If `False` (or not specified, as it defaults to `False` in the `AlphaUploader.upload` method), the uploader will check if data already exists. If it does, the upload for that specific flavor/config file will be skipped, and a warning will be logged. The script will continue to process other flavors.

3.  **Upload Execution**:
    *   Calls `uploader.upload(...)` with the defined parameters.
    *   The script includes a `try-except` block to catch potential `InputValidationError`, `StorageError`, or general exceptions during the upload process.

#### Expected Output

*   The script will log its progress.
*   If `overwrite_existing` is `True`, or if the data does not already exist in S3:
    *   Successful uploads will be indicated, typically with messages like "Alpha data for flavor '...' uploaded successfully..." and "Configuration file '...' uploaded successfully...".
*   If `overwrite_existing` is `False` (or not specified) and data *already exists* for a given alpha flavor or the configuration file:
    *   Warning messages will be logged, such as "Alpha data for flavor '...' already exists... Skipping upload..." or "Configuration file '...' already exists... Skipping upload...".
    *   The script will complete, noting which files were skipped.
*   If a genuine error occurs (e.g., input validation failure, network issue, permissions problem), an error message will be printed, and the script might terminate.
*   Uploaded data will reside in your configured S3 bucket under a path structure like:
    `s3://<your-bucket-name>/[<s3_path_prefix>/]<symbol>/<tag>/<date>/`
    containing files such as `<symbol_name>.json`, `raw_root_parent_alphas.feather`, etc.

#### Customization

*   Modify the `symbol`, `tag`, `date`, paths, and `alpha_flavors` in the script to upload your own data.
*   Ensure the `base_alpha_data_path` points to a directory structured correctly with subfolders named according to `AlphaFlavor.folder_name_suffix` (e.g., `raw_root_parent_alpha_values/`, `base_alpha_values/`) containing your CSV files.
*   Adjust `overwrite_existing` as needed.

### Example 2: Basic Download (`02_basic_download.py`)

This script demonstrates how to use the `AlphaDownloader` to download a single alpha flavor (e.g., `RAW_ROOT_PARENT`) and its associated JSON configuration file for a given symbol, tag, and date from S3. It assumes this data was previously uploaded, potentially by `01_basic_upload.py`.

#### Purpose

To download a single alpha flavor from its CSV data source and its symbol-level configuration JSON file from an S3 bucket.

#### Prerequisites

*   All general prerequisites listed above.
*   Data for symbol "ABC", tag "v1.0", date "2023-01-01" (as configured in `01_basic_upload.py`) should have been uploaded to your S3 bucket using `01_basic_upload.py` (or a similar process).
*   Configuration file `sample_data_for_examples/example_02/example_config.yaml` updated with your S3 details. Ensure the `02_basic_download.py` script's `config_file_path` variable points to this file.

#### How to Run

1.  Ensure data from `01_basic_upload.py` (or equivalent) is on S3.
2.  Verify all prerequisites, especially the S3 data and the `config_file_path` variable in `02_basic_download.py`.
3.  Navigate to the project root directory and run:

```bash
python3 examples/02_basic_download.py
```
4.  Verify the downloaded files (e.g., `RAW_ROOT_PARENT.feather` and `ABC.json`) in the `downloaded_alphas_example/example_02/results/2023-01-01/ABC/output/v1.0/` directory (relative to the project root).

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `AlphaDownloader` with these settings.

2.  **Parameters for Download**:
    *   `symbol`: The trading symbol to download (e.g., "ABC").
    *   `tag`: The version tag of the data to download (e.g., "v1.0").
    *   `date_str`: The date associated with the data (e.g., "2023-01-01").
    *   `destination_folder`: The local directory where downloaded files will be saved. The script constructs this path dynamically (e.g., `downloaded_alphas_example/results/2023-01-01/ABC/output/v1.0`).
    *   `alpha_flavors_to_download`: A list containing the `AlphaFlavor` enum(s) to download (e.g., `[AlphaFlavor.RAW_ROOT_PARENT]`).
    *   `skip_existing`: A boolean (`True` or `False`).
        *   If `True`, the downloader will skip downloading files that already exist in the `destination_folder`.
        *   If `False` (default), existing files in the `destination_folder` will be overwritten. The script currently has the directory cleanup logic commented out, so setting this to `False` will effectively overwrite.

3.  **Download Execution**:
    *   Calls `downloader.download(...)` with the defined parameters.
    *   The script includes a `try-except` block to catch potential `InputValidationError`, `DataNotFound`, `StorageError`, or general exceptions during the download process.
    *   Logs information about the downloaded files or any skipped files.

#### Expected Output

*   The script will log its progress.
*   If files are downloaded (i.e., not skipped and found on S3):
    *   Successful downloads will be indicated, typically with messages like "Alpha flavor RAW_ROOT_PARENT data saved to: ..." and "Config data saved to: ...".
    *   The script will list the paths of the downloaded files.
*   If `skip_existing` is `True` and the files already exist locally:
    *   Log messages will indicate that the files are being skipped, e.g., "Skipping existing alpha flavor file..."
*   If a genuine error occurs (e.g., data not found on S3, network issue, permissions problem for local write), an error message will be printed, and the script might terminate.
*   Downloaded files will be saved to the specified `destination_folder`.

#### Customization

*   Modify the `symbol`, `tag`, `date_str`, and `alpha_flavors_to_download` in the script to download different data sets.
*   Adjust `skip_existing` to `True` or `False` to test different behaviors.
*   The script currently comments out the automatic cleanup of the `destination_folder`. You can uncomment those lines if you want the folder to be cleared before each run, which is useful when `skip_existing` is `False` to ensure a fresh download.
*   If you wish to test the default download path behavior of `AlphaDownloader`, you can omit the `destination_folder_path` argument in the `downloader.download(...)` call. The files will then be saved to the path specified by `downloader_settings.default_download_path` in your `config.yaml` (or `./downloaded_alphas` if not set).

### Example 3: Multi-Flavor Upload (`03_multi_flavor_upload.py`)

This script demonstrates how to use the `AlphaUploader` to upload multiple alpha flavors (e.g., `RAW_ROOT_PARENT` and `ROOT_PARENT`) for a given symbol, tag, and date, along with a single shared configuration file.

#### Purpose

To upload several specified alpha flavors from their respective CSV data sources and one common symbol-level configuration JSON file to an S3 bucket.

#### Prerequisites

*   All general prerequisites listed at the beginning of this README (Python Environment, Package Installation).
*   Sample data for this specific example, which the script expects at:
    *   **Alpha Flavor Data**: The script is configured to look for CSVs within flavor-specific subdirectories (e.g., `raw_root_parent_alpha_values/`, `root_parent_alpha_values/`) located under `sample_data_for_examples/example_03/results/{DATE_STR}/{SYMBOL}/output/`. For example, with default script parameters:
        *   `sample_data_for_examples/example_03/results/2023-11-02/SAMPLE_SYM_MULTI/output/raw_root_parent_alpha_values/`
        *   `sample_data_for_examples/example_03/results/2023-11-02/SAMPLE_SYM_MULTI/output/root_parent_alpha_values/`
    *   **Symbol Configuration File**: A JSON configuration file for the symbol, expected at `sample_data_for_examples/example_03/models/{SYMBOL}.json` (e.g., `sample_data_for_examples/example_03/models/SAMPLE_SYM_MULTI.json`).
    *   **Example Config**: `sample_data_for_examples/example_03/example_config.yaml`.
*   Ensure these paths and files exist. The script variables `symbol`, `tag`, and `date_str` determine the exact paths used.

#### How to Run

1.  The script `03_multi_flavor_upload.py` is configured to use `sample_data_for_examples/example_03/example_config.yaml` by default. Update this file with your S3 details.
2.  Ensure sample data (CSVs and symbol JSON) exists as per the "Prerequisites" for this example.
3.  Navigate to the project root directory and run:

```bash
python3 examples/03_multi_flavor_upload.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings from `sample_data_for_examples/example_03/example_config.yaml` using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `AlphaUploader` with these settings.

2.  **Parameters for Upload** (defined within the `example_03_multi_flavor_upload` function):
    *   `symbol`: The trading symbol (e.g., "SAMPLE_SYM_MULTI").
    *   `tag`: A version tag for the data (e.g., "v1.0.1").
    *   `date_str`: The date associated with the data (e.g., "2023-11-02").
    *   `base_dir_for_example_config`: Path to the base directory for this example's configuration files (`sample_data_for_examples/example_03/`). This is used to locate `example_config.yaml` and the `models/{SYMBOL}.json` file.
    *   `alpha_data_root_for_upload`: Path to the directory that directly contains the flavor-specific subfolders (e.g., `raw_root_parent_alpha_values/`). This is constructed as `base_dir_for_example_config / "results" / date_str / symbol / "output"`.
    *   `symbol_config_json_path`: Path to the JSON configuration file for the symbol, constructed relative to `base_dir_for_example_config` (e.g., `sample_data_for_examples/example_03/models/SAMPLE_SYM_MULTI.json`).
    *   `alpha_flavors_to_upload`: A list of `AlphaFlavor` enums specifying which alpha versions to upload (e.g., `[AlphaFlavor.RAW_ROOT_PARENT, AlphaFlavor.ROOT_PARENT]`).
    *   `overwrite_existing`: A boolean (currently `False` in the script).

3.  **Upload Execution**:
    *   Calls `uploader.upload(...)` with `base_alpha_data_path` set to `alpha_data_root_for_upload` and `config_file_path` set to `symbol_config_json_path`.
    *   The script ensures the local destination directory exists before attempting the upload.
    *   Includes a `try-except` block for error handling.

#### Expected Output

*   The script will log its progress, including the paths being checked and used.
*   If `overwrite_existing` is `True`, or if the data does not already exist in S3 for a specific flavor or config:
    *   Successful uploads will result in messages indicating that each flavor's data (as a Feather file) and the symbol's JSON configuration file have been uploaded to S3.
*   If `overwrite_existing` is `False` (as currently set in the script) and data *already exists* for a given alpha flavor or the configuration file:
    *   Warning messages will be logged, such as "Alpha data for flavor 'RAW_ROOT_PARENT' already exists in S3 for version key... Skipping upload." or "Configuration file 'SAMPLE_SYM_MULTI.json' already exists in S3 for version key... Skipping upload.".
    *   The script will complete, noting which files were skipped for each flavor.
*   Uploaded data (for new or overwritten items) will reside in your configured S3 bucket under a path structure like:
    `s3://<your-bucket-name>/[<s3_path_prefix>/]<symbol>/<tag>/<date>/`
    containing files such as `<symbol_name>.json`, `raw_root_parent_alphas.feather`, `root_parent_alphas.feather`, etc.

#### Customization

*   Modify the `symbol`, `tag`, `date_str`, and `alpha_flavors_to_upload` in the script to upload your own data.
*   Ensure your CSV data is structured within flavor-specific subfolders (e.g., `raw_root_parent_alpha_values/`) under the path that `alpha_data_root_for_upload` resolves to.
*   Adjust `overwrite_existing` as needed within the script.

### Example 4: Specific Multiple Flavor Download (`04_specific_flavor_download.py`)

This script demonstrates how to use the `AlphaDownloader` to download specific alpha flavors (e.g., `RAW_ROOT_PARENT`, `ROOT_PARENT`) and the associated symbol configuration file for a given symbol, tag, and date from an S3 bucket.

#### Purpose

To download a targeted set of alpha flavors and the symbol-level configuration JSON file from an S3 bucket to a local directory.

#### Prerequisites

*   All general prerequisites listed at the beginning of this README (Python Environment, Package Installation).
*   **Data on S3**: Ensure that the alpha data for the target symbol, tag, and date (specifically `SAMPLE_SYM_MULTI`, `v1.0.1`, `2023-11-02` for the default script settings), including the desired flavors (`RAW_ROOT_PARENT`, `ROOT_PARENT`) and the symbol's JSON configuration, has been previously uploaded to S3. This data would typically be uploaded by a script like `03_multi_flavor_upload.py`.
*   **Example Config**: The script uses `sample_data_for_examples/example_04/example_config.yaml`. You need to update this file with your AWS S3 bucket details if you haven't already configured it for previous examples that might share bucket settings.

#### How to Run

1.  Ensure the data you intend to download (e.g., for `SAMPLE_SYM_MULTI`, tag `v1.0.1`, date `2023-11-02` with `RAW_ROOT_PARENT` and `ROOT_PARENT` flavors) exists in your S3 bucket at the expected path (e.g., `s3://<your-bucket-name>/[<s3_path_prefix>]/SAMPLE_SYM_MULTI/v1.0.1/2023-11-02/`).
2.  Locate and update `sample_data_for_examples/example_04/example_config.yaml` with your S3 bucket details. The script is pre-configured to use this file.
3.  Navigate to the project root directory and run:

```bash
python3 examples/04_specific_flavor_download.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings from `sample_data_for_examples/example_04/example_config.yaml` using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `AlphaDownloader` with these settings.

2.  **Parameters for Download** (defined within the `example_04_specific_flavor_download` function):
    *   `symbol`: The trading symbol to download (e.g., "SAMPLE_SYM_MULTI").
    *   `tag`: The version tag of the data to download (e.g., "v1.0.1").
    *   `date_str`: The date associated with the data (e.g., "2023-11-02").
    *   `flavors_to_download`: A list of `AlphaFlavor` enums specifying which alpha versions to download (e.g., `[AlphaFlavor.RAW_ROOT_PARENT, AlphaFlavor.ROOT_PARENT]`).
    *   `destination_folder_override`: Defines the local directory where files will be saved. This is constructed dynamically in the script (e.g., `downloaded_alphas_example/example_04/results/{date_str}/{symbol}/output/{tag}`).
    *   `skip_existing`: A boolean indicating whether to skip download if files already exist locally (default is `False` in the script, meaning it will overwrite).

3.  **Download Execution**:
    *   Calls `downloader.download(...)` with the specified parameters.
    *   The script ensures the local destination directory exists before attempting the download.
    *   Includes a `try-except` block for error handling during the download process.

#### Expected Output

*   The script will print output for both YAML and JSON config workflows, including upload, download, and comparison results.
*   You will see confirmation that both formats are handled identically, and that the unified API and static methods work for both.
*   Example output will show manifest cleaning, S3 upload/download, and config comparison for each format.

#### Customization

*   Modify the `symbol`, `tag`, `date_str`, and `flavors_to_download` variables in the `example_04_specific_flavor_download` function to target different data.
*   Adjust the `destination_folder_override` logic if you want to save files to a different local structure.
*   Change the `skip_existing` boolean if you prefer to avoid re-downloading files that are already present locally.

### Example 5: Search and List Operations (`05_search_list_operations.py`)

This script demonstrates how to use the search functionalities provided by `alpha_storage_manager.search` to list available tags (versions) for a given symbol and date, and to list available dates for a given symbol and tag.

#### Purpose

To showcase how to:
1.  Find all available version tags for a specific symbol on a particular date using `search.find_versions()`.
2.  Find all available dates for a specific symbol associated with a particular version tag using `search.find_dates()`.

#### Prerequisites

*   All general prerequisites listed above.
*   **S3 Data**: For the script to yield meaningful results, you must have previously uploaded data to your S3 bucket. Specifically, for the default parameters used in the script (`symbol="TESTSMBL"`, `date="2023-10-01"`, `tag="release_1.0"`):
    *   Upload data for `TESTSMBL` on `2023-10-01` with several different tags (e.g., `release_1.0`, `beta_1.1`, `final_2.0`).
    *   Upload data for `TESTSMBL` with tag `release_1.0` on several different dates (e.g., `2023-10-01`, `2023-10-05`, `2023-10-10`).
    *   You can use `01_basic_upload.py` or `03_multi_flavor_upload.py` for this setup.
*   **Example Config**: The script uses `sample_data_for_examples/example_05/example_config.yaml`. Ensure this file is updated with your AWS S3 bucket details.

#### How to Run

1.  **Prepare S3 Data**: Ensure that you have uploaded data to your S3 bucket as described in the "S3 Data" prerequisite above. Without this, the search functions will return empty lists.
2.  The script `05_search_list_operations.py` is configured to use `sample_data_for_examples/example_05/example_config.yaml` by default. Update this file with your S3 access details.
3.  Navigate to the project root directory and run:

```bash
python3 examples/05_search_list_operations.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings from `sample_data_for_examples/example_05/example_config.yaml` using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` with these settings.

2.  **Parameters for Search Operations** (defined within the `search_list_operations` function):
    *   `symbol_to_find_versions`: The symbol for which to find versions (default: "TESTSMBL").
    *   `date_to_find_versions`: The date for which to find versions (default: "2023-10-01").
    *   `symbol_to_find_dates`: The symbol for which to find dates (default: "TESTSMBL").
    *   `tag_to_find_dates`: The tag for which to find dates (default: "release_1.0").

3.  **Search Execution**:
    *   Calls `search.find_versions(symbol=symbol_to_find_versions, date=date_to_find_versions, storage_adapter=adapter)` to list tags.
    *   Calls `search.find_dates(symbol=symbol_to_find_dates, tag=tag_to_find_dates, storage_adapter=adapter)` to list dates.
    *   Prints the results of both search operations.
    *   Includes a `try-except` block for error handling.

#### Expected Output

*   The script will log its progress, including the configuration file being used.
*   The output will display:
    *   A list of available tags for `TESTSMBL` on `2023-10-01` (e.g., `['release_1.0', 'beta_1.1', 'final_2.0']`, depending on your S3 data).
    *   A list of available dates for `TESTSMBL` with tag `release_1.0` (e.g., `['2023-10-01', '2023-10-05', '2023-10-10']`, depending on your S3 data).

#### Customization

*   Modify the `symbol_to_find_versions`, `date_to_find_versions`, `symbol_to_find_dates`, and `tag_to_find_dates` variables in the `search_list_operations` function to search for different data.
*   Ensure your S3 bucket contains corresponding data for any custom parameters you use to get non-empty results.

### Example 6: Custom Config Path (`06_custom_config_path.py`)

**Purpose:**

This example script (`examples/06_custom_config_path.py`) demonstrates how to load application settings from a configuration file located at a custom, non-default path. It showcases the flexibility of the configuration system, allowing users to manage multiple configuration files for different environments or purposes.

**Key Features Demonstrated:**

*   **Custom Configuration File:** Uses `sample_data_for_examples/example_06/custom_config.yaml` which contains settings distinct from other examples.
*   **Loading from Custom Path:** Explicitly passes the path to `custom_config.yaml` to the `load_app_config` function from `alpha_storage_manager.core.config`.
*   **Verification:** Prints selected loaded settings (e.g., S3 bucket name, logging level) to the console, confirming that the values from the custom configuration file were correctly parsed and applied.
*   **Logging:** Utilizes the centralized logging setup, which is configured based on the settings in the loaded custom configuration file.

**Prerequisites:**

*   Ensure the AlphaStorageManager package is installed (e.g., in editable mode: `python3 -m pip install -e .`).
*   The custom configuration file `sample_data_for_examples/example_06/custom_config.yaml` must exist (this script creates it if following the development steps).

**How to Run:**

Navigate to the root directory of the `AlphaStorageManager` project and execute the script using Python 3:

```bash
python3 examples/06_custom_config_path.py
```

**Expected Output:**

The script will print log messages to the console, including:
*   Confirmation that it's attempting to load from the custom path.
*   Confirmation of successful loading.
*   A section displaying key-value pairs of the settings loaded from `custom_config.yaml`, such as:
    ```
    --- Loaded Configuration Settings ---
    S3 Bucket Name: example-06-custom-bucket
    S3 Region Name: us-west-1
    S3 Path Prefix: custom/path/for/example06/
    S3 AWS Profile Name: custom_profile_example_06
    Downloader Default Path: ./downloaded_alphas_example_06
    Uploader Max Retries: 2
    Logging Level: DEBUG
    Logging Format: %(asctime)s - EXAMPLE06 - %(levelname)s - %(module)s - %(message)s
    -----------------------------------
    ```
*   A final message indicating successful completion of the example.

**Note:** This example focuses on demonstrating the loading of a custom configuration file. It does not perform actual S3 operations to avoid dependencies on specific AWS credentials or environment setups. The S3 adapter initialization part that would require credentials has been commented out for this reason.

## MMGillyDataManager Examples

This section contains examples for the MMGillyDataManager module. Future examples will be added here as needed.

### Upload Example

#### Script: `mmgilly_data_manager/example_upload/upload_example.py`

This script demonstrates how to use the MMGillyDataManager for generic file uploads to S3, supporting any file type (default `.feather`).

#### Purpose

To upload all files of a specified type (default `.feather`) from a local directory to S3 using a standardized S3 key structure. Supports compression.

#### Prerequisites

*   All general prerequisites listed above.
*   Sample data for this example is located in `sample_data_for_examples/mmgilly_data_manager/example_upload/`.
*   Configuration file `sample_data_for_examples/mmgilly_data_manager/example_upload/example_config.yaml` must be updated with your S3 details.

#### How to Run

1.  Update your config file with S3 credentials and paths (see the script's docstring for expected config location).
2.  Place the files to upload in the expected local directory structure, then run:

```bash
python3 examples/mmgilly_data_manager/example_upload/upload_example.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `MMGillyDataManager` with these settings.

2.  **Parameters for Upload**:
    *   `symbol`: The trading symbol (e.g., "ABC").
    *   `tag`: A version tag for the data (e.g., "v1.0").
    *   `date`: The date associated with the data (e.g., "2023-01-01").
    *   `base_dir_for_upload`: Path to the directory containing files to upload.
    *   `file_extension`: The file extension of the files to upload (default `.feather`).
    *   `compression`: A boolean indicating whether to compress files before uploading (default `True`).

3.  **Upload Execution**:
    *   Calls `manager.upload(...)` with the defined parameters.
    *   The script includes a `try-except` block to catch potential `InputValidationError`, `StorageError`, or general exceptions during the upload process.

#### Expected Output

*   The script will log its progress.
*   Successful uploads will be indicated, typically with messages like "File '...' uploaded successfully...".
*   If a genuine error occurs (e.g., input validation failure, network issue, permissions problem), an error message will be printed, and the script might terminate.
*   Uploaded files will reside in your configured S3 bucket under a path structure like:
    `s3://<your-bucket-name>/[<s3_path_prefix>/]<symbol>/<tag>/<date>/`
    containing files such as `<filename>.<ext>[.zst]`.

#### Customization

*   Modify the `symbol`, `tag`, `date`, `base_dir_for_upload`, `file_extension`, and `compression` in the script to upload your own data.
*   Ensure your files are structured within the path that `base_dir_for_upload` resolves to.

### Download Example

#### Script: `mmgilly_data_manager/example_download/download_example.py`

This script demonstrates how to use the MMGillyDataManager for generic file downloads from S3, supporting any file type (default `.feather`).

#### Purpose

To download all files of a specified type from S3 to a local directory, recreating the directory structure. Supports decompression.

#### Prerequisites

*   All general prerequisites listed above.
*   Sample data for this example is located in `sample_data_for_examples/mmgilly_data_manager/example_download/`.
*   Configuration file `sample_data_for_examples/mmgilly_data_manager/example_download/example_config.yaml` must be updated with your S3 details.

#### How to Run

1.  Update your config file with S3 credentials and paths (see the script's docstring for expected config location).
2.  Ensure the S3 bucket contains files in the expected structure, then run:

```bash
python3 examples/mmgilly_data_manager/example_download/download_example.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `MMGillyDataManager` with these settings.

2.  **Parameters for Download**:
    *   `symbol`: The trading symbol (e.g., "ABC").
    *   `tag`: A version tag for the data (e.g., "v1.0").
    *   `date`: The date associated with the data (e.g., "2023-01-01").
    *   `destination_folder`: The local directory where files will be saved.
    *   `file_extension`: The file extension of the files to download (default `.feather`).
    *   `decompress`: A boolean indicating whether to decompress files after downloading (default `True`).

3.  **Download Execution**:
    *   Calls `manager.download(...)` with the defined parameters.
    *   The script includes a `try-except` block to catch potential `InputValidationError`, `DataNotFound`, `StorageError`, or general exceptions during the download process.

#### Expected Output

*   The script will log its progress.
*   Successful downloads will be indicated, typically with messages like "File '...' downloaded successfully...".
*   If a genuine error occurs (e.g., data not found on S3, network issue, permissions problem for local write), an error message will be printed, and the script might terminate.
*   Downloaded files will be saved to the specified `destination_folder`.

#### Customization

*   Modify the `symbol`, `tag`, `date`, `destination_folder`, `file_extension`, and `decompress` in the script to download your own data.
*   Adjust the `destination_folder` logic if you want to save files to a different local structure.

## S3ConfigManager Examples

This section is dedicated to S3ConfigManager-related examples. Future examples will be added here as the module evolves.

### End-to-End Example: YAML and JSON Config Workflow

This example demonstrates the full workflow of the S3ConfigManager, including initialization, manifest cleaning, data availability check, config upload, download, comparison, and deletion. **Both YAML and JSON config file formats are fully supported and demonstrated.**

#### Purpose

To showcase the full workflow of S3ConfigManager, including handling both YAML and JSON config files.

#### Prerequisites

*   All general prerequisites listed above.
*   Sample data for this example is located in `sample_data_for_examples/s3_config_manager/`.
*   Configuration file `sample_s3_settings.yaml` must be updated with your S3 details.

#### How to Run

1.  Ensure you have the required sample data and have updated your configuration file.
2.  Navigate to the project root directory.
3.  Run the following command:

```bash
python3 examples/s3_config_manager/s3_config_manager_end_to_end_example.py
```

#### Script Breakdown

1.  **Initialization**:
    *   Loads application settings using `load_app_config()`.
    *   Initializes an `S3StorageAdapter` and an `S3ConfigManager` with these settings.

2.  **Parameters for Config Operations**:
    *   `config_file_path`: Path to the configuration file to upload/download (e.g., `sample_data_for_examples/s3_config_manager/config.yaml`).
    *   `s3_key_prefix`: The S3 key prefix for the configuration file (e.g., `s3_config_manager/config/`).
    *   `config_type`: The type of configuration file (either `yaml` or `json`).

3.  **Config Execution**:
    *   Calls `manager.upload_config(...)` to upload the configuration file to S3.
    *   Calls `manager.download_config(...)` to download the configuration file from S3.
    *   Calls `manager.compare_configs(...)` to compare the local and S3 configuration files.
    *   Calls `manager.delete_config(...)` to delete the configuration file from S3.
    *   Includes a `try-except` block for error handling during the config operations.

#### Expected Output

*   The script will print output for both YAML and JSON config workflows, including upload, download, and comparison results.
*   You will see confirmation that both formats are handled identically, and that the unified API and static methods work for both.
*   Example output will show manifest cleaning, S3 upload/download, and config comparison for each format.

#### Customization

*   Modify the `config_file_path`, `s3_key_prefix`, and `config_type` variables in the script to handle different configuration files.
*   Adjust the `s3_key_prefix` logic if you want to use a different S3 key structure.

## Running All Examples

Below are grouped instructions to run all examples, organized by module. Each subsection briefly describes what the examples demonstrate, so you can quickly identify which scripts to run for your needs.

### Core AlphaStorageManager Examples

These scripts cover the basic and advanced usage of the core AlphaStorageManager upload, download, and search logic:

- **01_basic_upload.py** – Upload a single alpha flavor and its config for a symbol, tag, and date to S3.
- **02_basic_download.py** – Download a single alpha flavor and its config from S3 for a symbol, tag, and date.
- **03_multi_flavor_upload.py** – Upload multiple alpha flavors and a shared config for a symbol, tag, and date.
- **04_specific_flavor_download.py** – Download selected alpha flavors and config for a symbol, tag, and date from S3.
- **05_search_list_operations.py** – Search available tags and dates for a symbol in S3.
- **06_error_handling_example.py** (if present) – Demonstrates error handling scenarios for uploads/downloads.

Run from the project root:

```bash
python3 examples/01_basic_upload.py
python3 examples/02_basic_download.py
python3 examples/03_multi_flavor_upload.py
python3 examples/04_specific_flavor_download.py
python3 examples/05_search_list_operations.py
# python3 examples/06_error_handling_example.py
```

### MMGillyDataManager Examples

These scripts demonstrate generic file upload and download using MMGillyDataManager:

- **example_upload/upload_example.py** – Upload all files of a specified type (default `.feather`) from a local directory to S3, supporting compression.
- **example_download/download_example.py** – Download all files of a specified type from S3 to a local directory, supporting decompression.

Run from the project root:

```bash
python3 examples/mmgilly_data_manager/example_upload/upload_example.py
python3 examples/mmgilly_data_manager/example_download/download_example.py
```

### S3ConfigManager Examples

This script demonstrates the full workflow for S3ConfigManager, including YAML/JSON config support:

- **s3_config_manager_end_to_end_example.py** – End-to-end example: initialize, clean manifest, check data, upload, download, compare, and delete config files (YAML & JSON supported).

Run from the project root:

```bash
python3 examples/s3_config_manager/s3_config_manager_end_to_end_example.py
```

Refer to each example's section above for prerequisites, configuration, and expected output.
