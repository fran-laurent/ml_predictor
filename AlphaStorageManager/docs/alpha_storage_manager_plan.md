# AlphaStorageManager

## Overview

This project will implement a storage manager for alphas. The storage manager will be responsible for uploading and downloading alphas from a data storage source. Initially, this data storage will be an S3 bucket. In later phases of the project, we would use different data storage sources, such as databases etc.

## Implementation Plan

The implementation will be divided into phases, with each phase focusing on specific functionality.

### Phase 1: Project Setup and Core Structure

#### Tasks:

- [x] **Task 1.1: Project Structure Setup**
  - Create the basic directory structure for the project
  - Set up virtual environment
  - Create requirements.txt with necessary dependencies (boto3, pandas, pyarrow)
  - Create setup.py for package installation
  - [x] Verify virtual environment, dependencies, and project setup by running `pytest`.

- [x] **Task 1.2: Create Base Storage Interface**
  - Implement `BaseStorageInterface` abstract class.
  - Define abstract methods accepting semantic identifiers (e.g., `symbol`, `tag`, `date`) and data type:
    - `upload_data(symbol, tag, date, data_type, data_bytes)`
    - `download_data(symbol, tag, date, data_type)` -> bytes
    - `version_exists(symbol, tag, date, data_type)` -> bool
    - `list_versions(symbol, date)` -> list[str]  # List tags for a symbol/date
    - `list_dates(symbol, tag)` -> list[str]      # List dates for a symbol/tag
    - `delete_data(symbol, tag, date, data_type)`
    - `delete_version(symbol, tag, date)`         # Delete entire version (alpha+config)
  - `data_type` could be 'alpha', 'config', etc.
  - Implement proper abstract error handling/exceptions (e.g., `DataNotFound`, `StorageError`).

- [x] **Task 1.3: Implement S3 Storage Adapter**
  - Create `S3StorageAdapter` class implementing the `BaseStorageInterface`.
  - Implement connection and authentication to AWS S3.
  - Implement methods to translate semantic identifiers (symbol, tag, date, data_type) into appropriate S3 keys based on the defined structure. **Example target structure:**
    ```
    s3://<bucket-name>/                             
    ├── [<s3_path_prefix>/]                          # Optional S3 prefix (e.g., "data/", Task 3.5.4)
    │   ├── <symbol>/                                # e.g., AAPL, MSFT
    │   │   ├── <tag_version>/                       # e.g., v1.0.0, latest
    │   │   │   ├── <YYYY-MM-DD>/                    # e.g., 2023-10-26
    │   │   │   │   ├── <symbol_name>.json           # Configuration file (e.g., AAPL.json)
    │   │   │   │   ├── <flavor_name_1>.feather    # e.g., RAW_ROOT_PARENT.feather (as per AlphaFlavor)
    │   │   │   │   ├── <flavor_name_2>.feather    # e.g., ADJUSTED_MID_PRICE.feather (as per AlphaFlavor)
    │   │   │   │   └── ... (additional flavor files as per AlphaFlavor enum)
    ```
  - Use `boto3` client for actual S3 operations (put_object, get_object, list_objects_v2, delete_object, head_object).
  - Implement `version_exists` method.
  - Add configuration for region, credentials, bucket name, and other S3-specific settings.

#### Unit Tests for Phase 1:

- [x] **Test 1.1: Project Structure Tests**
  - Verify all required directories and files exist
  - Test package installation

- [x] **Test 1.2: Base Storage Interface Tests**
  - Test abstract method definitions.
  - Test error handling for unimplemented methods.
  - Ensure test/mock implementations (e.g., `CompleteAdapter`) correctly adhere to the interface contract.

- [x] **Test 1.3: S3 Storage Adapter Tests**
  - Test S3 connection with mock credentials
  - Test basic S3 operations with mocked S3 service
  - Test error handling for connection failures
  - Test `version_exists` method

### Phase 2: Alpha Uploader Implementation

#### Tasks:

- [x] **Task 2.1: Implement CSVs from Folder to Feather Conversion (zstd default)**
  - Create utility (`convert_csv_folder_to_feather`) for converting multiple CSVs from a folder to a single Feather file, handling nanosecond epoch timestamps.
  - Implement compression options (zstd as default, lz4, and none).
  - Add validation for input folder, CSV file formats (Timestamp, value columns), and data integrity.

- [x] **Task 2.2: Implement AlphaUploader Class**
  - Create class responsible for orchestrating the upload process.
  - Accept a `BaseStorageInterface` compliant adapter instance during initialization (dependency injection).
  - Add required input parameters for the `upload` method:
    - `symbol`, `tag`, `date`
    - Filepath to the input alpha folder (containing CSVs)
    - Filepath to the config file used to generate the alpha
  - Implement input validation methods (e.g., check file existence).

- [x] **Task 2.3: Implement Upload Workflow**
  - Implement the `upload` method in `AlphaUploader`.
  - Read and validate input alpha CSVs from the folder and the config file.
  - Process alpha data (convert CSVs to Feather) by calling the conversion utility.
  - Read config file data.
  - Implement `version_exists` check (if `overwrite_existing` is `False`).
  - Call `storage_adapter.upload_data` for both alpha and config data.
  - Add proper exception handling with meaningful error messages for upload-specific errors (e.g., file conversion failure, config read failure, adapter errors), including `version_key` in messages.
  - Implement retry mechanism (if needed) around adapter calls.

- [x] **Task 2.4: Add logging and Error Handling**
  - Implement comprehensive logging for the upload process.
  - Add proper exception handling with meaningful error messages.

#### Unit Tests for Phase 2:

- [x] **Test 2.1: Conversion Utility Tests (`process_csv_folder_to_feather`)**
  - Test `process_csv_folder_to_feather` with sample data, covering multiple CSVs, merging, forward fill, and nanosecond timestamp handling.
  - Test with various compression options ('zstd', 'lz4', none).
  - Test correct error message regex for `ValueError` during `process_csv_folder_to_feather`.
  - Test handling of malformed inputs (e.g., invalid folder/file paths, incorrect CSV structure, bad timestamp data, unsupported compression).

- [x] **Test 2.2: AlphaUploader Class Tests**
  - Test `__init__`:
    - Injecting mock adapter.
    - Valid and invalid `default_compression` values.
  - Test input validation helper methods (`_validate_folder_path`, `_validate_file_path`, `_validate_input_types_and_formats`, etc.).
  - Test `upload` method orchestration logic:
    - Successful uploads (with `overwrite_existing` True/False).
    - Correct `version_exists` behavior (when `overwrite_existing` is `False`).
    - Correct calls to `process_csv_folder_to_feather`.
    - Correct calls to `storage_adapter.upload_data` (alpha and config).
    - Test handling of `InputValidationError` for bad inputs to `upload`.
    - Test handling of `StorageError` from `process_csv_folder_to_feather` (with `version_key`).
    - Test handling of `IOError` from config file reading (with `version_key`).
    - Test handling of `StorageError` from adapter methods (`version_exists`, `upload_data`).
    - Verify cleanup logic (when implemented).

- [x] **Test 2.3: Specific Uploader Error Scenario Tests (Complementing Test 2.2)**
  - Test `InputValidationError` for invalid date formats, symbol/tag issues directly in `upload` method calls.
  - Verify specific error messages or chained exceptions for different failure points if not covered in Test 2.2.
  - Test retry mechanism for transient adapter failures (mocking adapter behavior) (when implemented in Task 2.4).

### Phase 3: Alpha Downloader Implementation

#### Tasks:

- [x] **Task 3.1: Implement AlphaDownloader Class**
  - Create class responsible for orchestrating the download process.
  - Accept a `BaseStorageInterface` compliant adapter instance during initialization (dependency injection).
  - Add required input parameters for the `download` method:
    - `symbol`, `tag`, `date`
    - `destination_folder_path`
  - Implement input validation methods (e.g., check destination writability).

- [x] **Task 3.2: Implement Download Workflow**
  - Implement the `download` method in `AlphaDownloader`.
  - Call the storage adapter's methods to download data:
    - `alpha_bytes = storage_adapter.download_data(symbol, tag, date, 'alpha')`
    - `config_bytes = storage_adapter.download_data(symbol, tag, date, 'config')`
  - Handle potential adapter exceptions (e.g., `DataNotFound`, `StorageError`).
  - Save the received `alpha_bytes` (as `alpha_data.feather`) and `config_bytes` (as `config.json`) to the specified `destination_folder_path`.
  - Ensure local directory structure within the destination path is created if needed.
  - Handle local file collisions (overwrite, skip, rename) based on configuration/options.

- [x] **Task 3.3: Add Logging and Error Handling**
  - Implement comprehensive logging for the download process.
  - Add proper exception handling with meaningful error messages.
  - Implement retry mechanism (if needed) around adapter calls.

- [x] **Task 3.4: Implement Search Functionality**
  - Create a class or functions (e.g., in `alpha_storage_manager.search`) to provide search capabilities.
  - Accept a `BaseStorageInterface` compliant adapter instance.
  - Implement methods like:
    - `find_versions(symbol, date)` -> uses adapter `list_versions`
    - `find_dates(symbol, tag)` -> uses adapter `list_dates`
    - Potentially combine to find available `(tag, date)` pairs for a `symbol`.
  - Handle adapter exceptions gracefully.

#### Unit Tests for Phase 3:

- [x] **Test 3.1: AlphaDownloader Class Tests**
  - Test initialization (injecting mock adapter).
  - Test input validation methods.
  - Test `download` method orchestration logic:
    - Verify the correct `storage_adapter` methods (`download_data`) are called with correct parameters (using mock adapter assertions).
    - Verify logic for saving files locally (potentially mocking file system interactions).
    - Test handling of adapter exceptions.

- [x] **Test 3.2: Download Workflow Tests**
  - Test end-to-end download process (using mocked adapter).
  - Verify correct local files (`alpha_data.feather`, `config.json`) are created in the destination path.
  - Test handling of existing local files (overwrite vs. skip).

- [x] **Test 3.3: Search Functionality Tests**
  - Test initialization/setup with mock adapter.
  - Verify search methods correctly call corresponding adapter methods (`list_versions`, `list_dates`) with expected parameters.
  - Test handling of empty results from adapter.
  - Test handling of adapter exceptions.

### Phase 3.5: Test Code Refactoring

#### Tasks:

- [x] **Task 3.5.1: Refactor Downloader Tests**
  - Reorganized downloader tests from `tests/test_downloader.py` into functional sub-modules (`tests/downloader/`) for better clarity (e.g., success, errors, skip logic, validation).

- [x] **Task 3.5.2: Refactor Uploader Tests**
  - Reorganized uploader tests from `tests/test_uploader.py` and `tests/uploader/test_uploader_upload_logic.py` into functional sub-modules (`tests/uploader/`) for better clarity (e.g., success, errors, overwrite logic, retry logic, validation).

- [x] **Task 3.5.3: Standardize Configuration Filename Convention to `<symbol_name>.json`**
  - Updated `S3StorageAdapter._get_s3_key` to generate S3 keys as `<symbol_name>.json` for config data type.
  - Updated `AlphaDownloader` to save downloaded config files locally as `<symbol_name>.json`.
  - Removed the obsolete `CONFIG_FILENAME` constant from `s3_adapter.py` and `downloader.py`.
  - Updated all relevant unit tests to use and expect `<symbol_name>.json` for config files and removed `CONFIG_FILENAME` references.
  - Added specific tests for the new config S3 key format in `test_s3_adapter.py`.
  - Ensured all project tests pass after changes.

- [x] **Task 3.5.4: Introduce Configurable S3 Path Prefix in S3StorageAdapter**
  - Modify `S3StorageAdapter.__init__` to accept an optional `s3_path_prefix: Optional[str] = None`.
  - If `s3_path_prefix` is provided, S3 keys will use this prefix. The new structure will be:
    ```
    s3://<bucket-name>/                             
    ├── <s3_path_prefix>/              # New optional base path prefix
    │   ├── <symbol>/                  
    │   │   ├── <tag_version>/         
    │   │   │   ├── <YYYY-MM-DD>/      
    │   │   │   │   ├── <symbol_name>.json  # Standardized config name (Task 3.5.3)
    │   │   │   │   └── alpha_data.feather
    ```
  - If `s3_path_prefix` is not provided, the structure (reflecting Task 3.5.3) will be:
    ```
    s3://<bucket-name>/                             
    ├── <symbol>/                  
    │   ├── <tag_version>/         
    │   │   ├── <YYYY-MM-DD>/      
    │   │   │   ├── <symbol_name>.json  # Standardized config name (Task 3.5.3)
    │   │   │   └── alpha_data.feather
    ```
  - Update all S3 key and prefix generation logic within `S3StorageAdapter` (e.g., in `_get_s3_key` and methods like `list_versions`, `list_dates`, `delete_version`).

- [x] **Task 3.5.5: Introduce Multiple Alpha Flavors and Refactored Data Handling**
  - **Description:** Modify the system to support distinct "flavors" of alpha data (e.g., `base_alphas`, `raw_root_parent_alphas`, `root_parent_alphas`), each sourced from specific subfolders and resulting in uniquely named Feather files. This involves refactoring how data objects are identified and handled throughout the storage process. The default `AlphaFlavor` for operations will be `RAW_ROOT_PARENT` if not otherwise specified.
  - **Key Changes:**
    - An `AlphaFlavor` enum will define available alpha types, their source subfolder naming convention (e.g., `base_alpha_values`), and target Feather filenames (e.g., `base_alphas.feather`).
    - The `process_csv_folder_to_feather` utility will be updated to process a specific `AlphaFlavor`.
    - `BaseStorageInterface` methods (`upload_data`, `download_data`, `version_exists`, `delete_data`) will be refactored to accept an `object_name: str` (e.g., "raw_root_parent_alphas.feather", "<symbol_name>.json") instead of a generic `data_type`. `S3StorageAdapter._get_s3_key` will use this `object_name` directly.
    - `AlphaUploader` and `AlphaDownloader` will be updated to handle lists of `AlphaFlavor`s, processing/uploading/downloading the corresponding Feather files and the single shared configuration file.
  - **Sub-tasks:**
    - [x] **3.5.5.1: Define `AlphaFlavor` Enum**
      - Create `alpha_storage_manager.core.enums.AlphaFlavor` with members like `BASE`, `RAW_ROOT_PARENT` (default), `ROOT_PARENT`.
      - Implement properties in the enum to derive source subfolder names (e.g., "raw_root_parent_alpha_values") and output Feather filenames (e.g., "raw_root_parent_alphas.feather").
    - [x] **3.5.5.2: Update `process_csv_folder_to_feather` Utility**
      - Modify utility to accept `alpha_flavor: AlphaFlavor`.
      - Process CSVs from the subfolder `main_input_path/alpha_flavor.folder_name`.
      - Output Feather file named `alpha_flavor.feather_filename`.
    - [x] **3.5.5.3: Refactor `BaseStorageInterface` and `S3StorageAdapter`**
      - In `BaseStorageInterface`, change `data_type: str` to `object_name: str` in method signatures for `upload_data`, `download_data`, `version_exists`, `delete_data`.
      - In `S3StorageAdapter`, update implementations accordingly. `_get_s3_key` will now take `object_name` and use it as the filename component of the S3 key.
    - [x] **3.5.5.4: Update `AlphaUploader`**
      - Modify `upload` method to accept `alpha_flavors: Union[AlphaFlavor, List[AlphaFlavor]]` (defaulting to `RAW_ROOT_PARENT`).
      - Iterate through specified flavors, calling `process_csv_folder_to_feather` and then `storage_adapter.upload_data` with the correct `object_name` (e.g., `flavor.feather_filename`).
      - Upload the single configuration file (`<symbol_name>.json`) by passing its name as `object_name`.
      - Adjust `version_exists` logic if `overwrite_existing` is false to check all relevant `object_name`s.
    - [x] **3.5.5.5: Update `AlphaDownloader`**
      - Modify `download` method to accept `alpha_flavors: Union[AlphaFlavor, List[AlphaFlavor]]` (defaulting to `RAW_ROOT_PARENT`).
      - Iterate, calling `storage_adapter.download_data` with `object_name=flavor.feather_filename`.
      - Download the configuration file by passing its name as `object_name`.
    - [x] **3.5.5.6: Update S3 Path Diagram in Documentation**
      - Reflect the possibility of multiple Feather files per version in relevant S3 structure diagrams within `alpha_storage_manager_plan.md`. Example:
        ```
        s3://<bucket-name>/                             
        ├── [<s3_path_prefix>/]                          # Optional S3 prefix (e.g., "data/", Task 3.5.4)
        │   ├── <symbol>/                                # e.g., AAPL, MSFT
        │   │   ├── <tag_version>/                       # e.g., v1.0.0, latest
        │   │   │   ├── <YYYY-MM-DD>/                    # e.g., 2023-10-26
        │   │   │   │   ├── <symbol_name>.json           # Configuration file (e.g., AAPL.json)
        │   │   │   │   ├── <flavor_name_1>.feather    # e.g., RAW_ROOT_PARENT.feather (as per AlphaFlavor)
        │   │   │   │   ├── <flavor_name_2>.feather    # e.g., ADJUSTED_MID_PRICE.feather (as per AlphaFlavor)
        │   │   │   │   └── ... (additional flavor files as per AlphaFlavor enum)
        ```

#### Unit Tests for Phase 3.5:
- [x] **Test 3.5.1: Post-Refactor Downloader Test Suite Verification**
  - Verified all downloader tests passed after refactoring (Task 3.5.1).

- [x] **Test 3.5.2: Post-Refactor Uploader Test Suite Verification**
  - Verified all uploader tests passed after refactoring (Task 3.5.2).

- [x] **Test 3.5.3: Config Naming Convention Tests**
  - Verified that configuration files are named correctly as `<symbol_name>.json` by `S3StorageAdapter` and `AlphaDownloader`.
  - Confirmed successful handling by relevant components through extensive unit tests covering `_get_s3_key` updates, local save name changes, and removal of `CONFIG_FILENAME`.
  - All related unit tests (72 specific, 170 total project) passed, confirming successful integration and no regressions.

- [x] **Test 3.5.4: S3 Path Prefix Functionality in S3StorageAdapter**
  - Test `S3StorageAdapter` with `s3_path_prefix` provided:
    - Verify correct S3 key construction in `_get_s3_key`.
    - Verify correct prefix generation for `list_versions`, `list_dates`, `delete_version`.
    - Verify all adapter operations (upload, download, list, delete, exists) function correctly with the prefixed paths.
  - Test `S3StorageAdapter` without `s3_path_prefix` (or with `None`):
    - Verify it defaults to the original path structure (but with `<symbol_name>.json` for config).
    - Verify all adapter operations function correctly.

- [x] **Test 3.5.5: Multiple Alpha Flavors and Refactored Data Handling**
  - [x] **3.5.5.1: `AlphaFlavor` Enum Tests**
    - Verify enum members and correctness of `folder_name` and `feather_filename` properties.
  - [x] **3.5.5.2: `process_csv_folder_to_feather` Utility Tests**
    - Test processing for each `AlphaFlavor`, ensuring correct subfolder targeting and output naming.
  - [x] **3.5.5.3: `BaseStorageInterface` and `S3StorageAdapter` Tests (with `object_name`)**
    - Verify `S3StorageAdapter._get_s3_key` constructs correct paths with various `object_name`s (config, different feather files).
    - Test adapter methods (`upload_data`, `download_data`, `version_exists`, `delete_data`) with specific `object_name`s.
  - [x] **3.5.5.4: `AlphaUploader` with Multiple Flavors**
    - Test uploading single default (`RAW_ROOT_PARENT`), specific single, and multiple `AlphaFlavor`s.
    - Verify correct calls to `process_csv_folder_to_feather` and `storage_adapter.upload_data` (with correct `object_name`s).
    - Test `version_exists` behavior with `overwrite_existing=False` across multiple object names.
  - [x] **3.5.5.5: `AlphaDownloader` with Multiple Flavors**
    - Test downloading single default (`RAW_ROOT_PARENT`), specific single, and multiple `AlphaFlavor`s.
    - Verify correct calls to `storage_adapter.download_data` (with correct `object_name`s) and local file naming.

### Phase 3.6: S3 Adapter Test Refactoring
  - **Objective**: Refactor the monolithic S3 adapter test file (`tests/adapters/test_s3_adapter.py`) into a structured directory (`tests/adapters/s3_adapter_tests/`) with multiple focused test files for improved maintainability and clarity.
  - **Status**: [x] Completed
  - **Details**: See [Phase 3.6 S3 Adapter Test Refactor Plan](./phase_3_6_s3_adapter_test_refactor_plan.md) and [Phase 3.6 Summary](./phase_3_6_summary.md).

### Phase 4: Configuration and Integration

**Overall Objective:** Implement a robust configuration system for AlphaStorageManager and provide integration examples.

#### Tasks:

- [x] **Task 4.2: Add Configuration Management**
  - **Objective:** Implement a flexible configuration system using a YAML file and Pydantic for validation, allowing users to customize aspects of AlphaStorageManager's behavior, especially `S3StorageAdapter`, `AlphaUploader`, and `AlphaDownloader`.
  - **Sub-Tasks (from `docs/phase_4_plan.md`):**
    - Define Configuration File Structure (`config.yaml`) and Parameters
    - Choose Configuration Library & Update Dependencies (Pydantic, PyYAML)
    - Create Core Configuration Module (`alpha_storage_manager/core/config.py`)
    - Integrate Configuration into Core Classes (S3StorageAdapter, AlphaUploader, AlphaDownloader, logging)
    - Initial Documentation (`docs/CONFIGURATION.md`)

- [x] **Task 4.3: Create Integration Examples**
  - **Objective:** Provide example scripts demonstrating how to use AlphaStorageManager in common workflows, and refine core components based on findings during example development.
  - **Sub-Tasks:**
    - [x] Define example scenarios (e.g., simple upload, download, search) - *Scenarios defined, see phase_4_plan.md for details.*
    - [x] *Refined `AlphaUploader` for robust `config_file_path` handling and testing in preparation for example scripts (details in Phase 4 Summary).*
    - [x] Create example Python scripts (01 through 06).
    - [x] Document the examples:
      - [x] `01_basic_upload.py` (documented in `examples/README.md`)
      - [x] `02_basic_download.py` (documented in `examples/README.md`)
      - [x] `03_multi_flavor_upload.py` (documented in `examples/README.md`)
      - [x] `04_specific_flavor_download.py` (documented in `examples/README.md`)
      - [x] `05_search_list_operations.py` (documented in `examples/README.md`)
      - [x] `06_custom_config_path.py` (documented in `examples/README.md`)

#### Unit Tests for Phase 4:

- [x] **Test 4.2: Configuration Management Tests**
  - **Objective:** Ensure the configuration loading, validation, and integration work as expected.
  - **Test Plan (from `docs/phase_4_plan.md`):**
    - Test Pydantic Model Definitions (`tests/core/test_config.py`)
    - Test Configuration Loading (`tests/core/test_config.py`)
    - Test Integration in Core Classes (Update existing S3Adapter, Uploader, Downloader tests; test logging setup)

- [x] **Test 4.3: Integration Example Tests**
  - **Objective:** Verify the example scripts work as expected and cover various usage scenarios.
  - **Test Plan:**
    - Test each example script (01 through 06) with real S3 setup.
    - Verify correct execution, output, and error handling for each example.

### Phase 5: Documentation and Deployment

#### Tasks:

- [x] **Task 5.1: Create Comprehensive Documentation**
  - [x] Write detailed API documentation
  - [x] Create usage examples
  - [x] Document configuration options

- [ ] **Task 5.2: Prepare for Deployment**
  - [x] Review and update `setup.py` with accurate package information (version, author, description, dependencies).
  - [x] Ensure `README.md` is up-to-date and reflects package contents and usage.
  - [x] Update `CHANGELOG.md` (this aligns with the existing "Prepare release notes" which was marked complete).
  - [ ] Document/Create commands or scripts for building distributable packages (sdist, wheel).
  - [ ] Test local package build and installation from generated artifacts.
  - [ ] Set up initial CI/CD pipeline (e.g., GitHub Actions for automated tests and build).
  - [ ] Perform pre-deployment checks (ensure all unit tests pass, conduct manual smoke tests of core functionalities).

#### Unit Tests for Phase 5:

- [x] **Test 5.1: Documentation Tests**
  - [x] Verify documentation accuracy
  - [x] Test code examples in documentation
    - [x] `examples/01_basic_upload.py` ran successfully and validated documentation.
    - [x] `examples/02_basic_download.py` ran successfully and validated documentation.
    - [x] `examples/03_multi_flavor_upload.py` ran successfully and validated documentation.
    - [x] `examples/04_specific_flavor_download.py` ran successfully and validated documentation.
    - [x] `examples/05_search_list_operations.py` ran successfully and validated documentation.
    - [x] `examples/06_custom_config_path.py` ran successfully and validated documentation.

- [ ] **Test 5.2: Deployment Tests**
  - Test deployment scripts
  - Verify package installation in clean environment

### Pending User Manual Tasks

- [x] **1. Manual Test: AlphaUploader Workflow**
    - Prepare sample alpha CSVs in a folder and a corresponding `config.json`.
    - Test `AlphaUploader.upload()`:
        - With `overwrite_existing=False` (when no data exists for the given symbol/tag/date).
        - Verify `alpha_data.feather` and `config.json` are created in the storage backend.
        - Verify CSV to Feather conversion integrity.
        - Test again with `overwrite_existing=False` (when data *does* exist) – expect failure/skip.
        - Test with `overwrite_existing=True` (when data *does* exist) – expect successful overwrite.
    - Confirm data appears as expected in the storage backend (e.g., S3).

- [x] **2. Manual Test: Search Functionality**
    - Using data successfully uploaded in the step above:
    - Test `alpha_storage_manager.search.find_versions(symbol, date, storage_adapter)`:
        - Verify it returns the correct version tag(s).
    - Test `alpha_storage_manager.search.find_dates(symbol, tag, storage_adapter)`:
        - Verify it returns the correct date(s).
    - Test with non-existent symbols/tags/dates to ensure empty lists or appropriate feedback.

- [x] **3. Manual Test: AlphaDownloader Workflow**
    - Using data successfully uploaded and verified by search:
    - Test `AlphaDownloader.download(symbol, tag, date, destination_folder_path)`:
        - With `skip_existing=False` (or default):
            - Ensure `alpha_data.feather` and `config.json` are downloaded to the `destination_folder_path`.
            - Verify content of downloaded files.
            - Test overwriting existing local files.
        - With `skip_existing=True`:
            - Scenario 1 (No local files): Ensure files are downloaded.
            - Scenario 2 (Both local files exist): Ensure files are skipped and no download occurs.
            - Scenario 3 (Partial local files, e.g., only `alpha_data.feather` exists): Verify behavior (e.g., both are re-downloaded if consistency is prioritized).
    - Confirm correct file creation/skipping in the local destination path.

### Future Work / Enhancements

- [ ] **Test 4.3: Integration Tests**
  - **Objective:** Verify the correct behavior of AlphaStorageManager components in integrated scenarios, potentially using a live (test) S3 bucket or LocalStack.
  - **Test Plan:**
    - Set up test environment (e.g., LocalStack).
    - Write tests for end-to-end upload and download workflows using the configuration system.

- [ ] **Feature: On-Demand Alpha Data Format Conversion**
  - Implement functionality within `AlphaDownloader` or a related utility to convert the downloaded `alpha_data.feather` (from `alpha_bytes`) into other specified output formats (e.g., Pandas DataFrame, CSV) upon request.
  - This could be an optional parameter to the `download` method or a separate utility method.
  - [ ] **Test: On-Demand Alpha Data Format Conversion**
    - Add unit tests to verify the correctness of the data format conversion logic for various scenarios and output formats.

- [ ] **Task: Revisit `FutureWarning` in `file_converter.py`**
  - The `ffill()` operation in `alpha_storage_manager.utils.file_converter.process_csv_folder_to_feather` currently triggers a `FutureWarning` regarding downcasting object dtype arrays. While `infer_objects(copy=False)` has been added as per pandas' guidance, the warning persists from `ffill` itself. This task is to investigate if further refinements to the DataFrame handling before or during `ffill`, or changes in future pandas versions, can eliminate this warning at its source. For now, the warning is suppressed in `test_process_mixed_empty_and_data_csvs`.

- [ ] **Task: Implement Command Line Interface (Phase 5)**
  - Create CLI commands for upload, download, and search operations.
  - Add command-line argument parsing (e.g., using `argparse` or `click`).
  - Implement configuration file support for CLI options (e.g., credentials, bucket).

- [ ] **Unit Tests: CLI Tests (Phase 5)**
  - Test command-line argument parsing.
  - Test CLI commands with various parameter combinations (mocking core library calls).
  - Test error handling and help messages.

- Design Note: As the system evolves to handle more data types or more complex upload/download workflows, periodically review the `AlphaUploader`/`AlphaDownloader` and future similar classes for opportunities to refactor common logic (e.g., using composition, helper classes, or targeted base classes if appropriate).
- Support for additional storage backends (databases, other cloud storage)
- Performance optimizations for large files
- Batch processing capabilities
- Web interface for alpha management
- Advanced Features: Explore possibilities like semantic search, metadata analytics, etc.

- [ ] **Feature: Configuration via Environment Variables**
  - Add support for overriding configuration settings using environment variables.
  - [ ] **Test: Environment Variable Overrides**
    - Test that environment variables correctly override values from the configuration file.
