# Phase 2: Alpha Uploader Implementation - Summary

This document summarizes the progress and key decisions made during Phase 2 of the Alpha Storage Manager project.

## Task 2.1: Implement File Format Conversion

- **Status:** Completed
- **Key Accomplishments:**
    - Implemented logic to convert multiple CSV files from a folder path to a single Feather file.
    - Handled merging of multiple CSV files based on their 'Timestamp' column.
    - Implemented forward fill (`ffill`) for missing values after merging.
    - Ensured timestamps are parsed and handled as nanoseconds since the epoch.
    - Updated and expanded unit tests to cover new functionalities:
        - Multiple CSV file handling.
        - Merging and forward fill logic.
        - Nanosecond epoch timestamp handling.
        - Various error conditions (invalid CSV format, missing files, incorrect timestamp formats, etc.).
- **Details:**
    - Updated `alpha_storage_manager/utils/file_converter.py` to handle conversion of multiple CSV files from a specified folder into a single Feather file.
    - Implemented `convert_csv_folder_to_feather` function:
        - Takes a folder path containing CSV files, an output Feather file path, and an optional compression argument ('lz4', 'zstd', None). Default is 'zstd'.
        - Each CSV is expected to have a 'Timestamp' column (containing numeric nanoseconds since epoch) and one other value column.
        - Reads all CSV files in the specified folder.
        - Validates 'Timestamp' column:
            - Ensures the column exists.
            - Converts 'Timestamp' from numeric nanoseconds since epoch to datetime objects using `pd.to_datetime(df['Timestamp'], unit='ns', errors='coerce')`.
            - Raises an error if the 'Timestamp' column contains non-numeric data that cannot be processed by `pd.to_datetime` with `unit='ns'`.
            - After conversion, ensures the 'Timestamp' column has become a datetime dtype.
            - Ensures there are no `NaT` (Not a Time) values resulting from the `errors='coerce'` handling (i.e., all provided nanosecond timestamps were valid).
        - Renames the value column of each CSV to its original filename (without the .csv extension).
        - Merges all individual DataFrames into a single DataFrame using an outer join on the 'Timestamp' column.
        - Sorts the merged DataFrame by 'Timestamp' (which is the index at this point).
        - Applies a forward fill (`ffill`) to propagate the last valid observation downward for each column, filling NaN values.
        - Resets the index so 'Timestamp' becomes a regular column.
        - Saves the combined DataFrame as a Feather file with the specified compression.
    - Added input validation for folder existence, presence of CSV files, CSV format (two columns, 'Timestamp' present as valid nanoseconds since epoch, successfully converted to datetime with no NaT values), and supported compression types.
    - Updated `tests/utils/test_file_converter.py` with comprehensive unit tests for the new folder-based conversion utility, including:
        - Verification of correct data aggregation, merging, and forward fill logic from multiple CSVs with nanosecond epoch timestamps.
        - Correct handling of 'Timestamp' column and renaming of value columns based on filenames.
        - Testing with 'lz4', 'zstd' (as default), and no compression. All tests are passing.
        - Testing error conditions: folder not found, empty folder, CSVs with incorrect column counts or missing 'Timestamp' column, 'Timestamp' column with non-numeric data, 'Timestamp' column with values resulting in NaT, and invalid compression arguments.
    - Updated the docstring for `convert_csv_folder_to_feather` and the main project `README.md` to reflect the nanosecond timestamp handling and 'zstd' as the default compression.

## Task 2.2 & 2.3: Implement AlphaUploader Class and Upload Workflow

- **Status:** Completed
- **Key Accomplishments:**
    - Defined `AlphaUploader` class structure, including initialization with storage adapter dependency injection.
    - Implemented robust input validation for all parameters (`symbol`, `tag`, `date`, `alpha_folder_path`, `config_file_path`, `overwrite_existing`).
    - Integrated the `process_csv_folder_to_feather` utility for converting alpha CSVs to Feather format.
    - Implemented version control logic using `storage_adapter.version_exists` to prevent accidental overwrites.
    - Developed an extensive suite of `pytest` unit tests covering `AlphaUploader` functionality (detailed further in unit testing sections).
    - Implemented and tested the `version_exists` method in `S3StorageAdapter`.
- **Details:**
    - The `AlphaUploader` class, located in `alpha_storage_manager/uploader.py`, was implemented to centralize and orchestrate the entire data upload process.
    - **Input Validation**: Comprehensive validation is performed at the beginning of the `upload` method:
        - `symbol`, `tag`, and `date` are validated for correct type and format (non-empty strings, date in YYYY-MM-DD).
        - `alpha_folder_path` and `config_file_path` are validated for existence and correct type (directory and file, respectively).
        - `overwrite_existing` is validated to be a boolean.
        - `compression` (if provided during init) is validated against supported types.
        - The `alpha_folder_path` is validated to ensure it exists and is a directory.
        - The `config_file_path` is validated to ensure it exists and is a regular file.
        - These validation helpers (`_validate_folder_path`, `_validate_file_path`, `_validate_input_types_and_formats` which calls `_validate_date_format` and `_validate_symbol_tag`) resolve paths to absolute paths and raise `InputValidationError` with descriptive messages for any failures.
    - **Core `upload` Workflow**: The `upload` method executes the following sequence of operations:
        1.  Performs initial validation of all input parameters as described above.
        2.  Processes the alpha CSVs from the specified `alpha_folder_path` into Feather-formatted bytes by calling the `process_csv_folder_to_feather` utility. This utility handles merging multiple CSVs, timestamp conversion, and compression.
        3.  Handles version control based on the `overwrite_existing` boolean flag: If `False`, it queries the storage adapter using `storage_adapter.version_exists` to check if data for the given `symbol`, `tag`, and `date` already exists for both 'alpha' and 'config' data types. If either data type is found to pre-exist, a `StorageError` is raised to prevent accidental data loss.
        4.  Reads the content of the `config_file_path` into bytes.
        5.  Uploads the processed alpha data (Feather bytes) and the configuration file data (bytes) to the storage backend using two separate calls to `storage_adapter.upload_data`, specifying 'alpha' and 'config' as the respective `data_type`.
    - **Local File Cleanup**: A placeholder mechanism, controlled by the `self.cleanup_local_files` boolean attribute, is included to allow for future implementation of optional cleanup of local input files after a successful upload.
    - **Storage Adapter `version_exists` Method**:
        - Implemented the `version_exists(self, symbol: str, tag: str, date: str, data_type: str) -> bool` method in the `S3StorageAdapter` class (`alpha_storage_manager/adapters/s3_adapter.py`).
        - This method checks for the existence of a specific data type ('alpha' or 'config') for a given version by making a `head_object` call to S3.
        - It returns `True` if the object exists, `False` if a 'NoSuchKey' or '404' error is encountered, and raises a `StorageError` for other S3 client errors or unexpected issues.
        - Input validation ensures that `symbol`, `tag`, `date` are provided and that `data_type` is one of the recognized types ('alpha', 'config').
        - Added comprehensive unit tests for `S3StorageAdapter.version_exists` in `tests/adapters/test_s3_adapter.py`, covering successful checks, non-existent versions, various error conditions (ClientError, unexpected errors), and input validation.
        - The `BaseStorageInterface` was also updated to ensure the `version_exists` abstract method signature matched the implementation and a duplicate `list_versions` method definition was removed.
    - **Unit Testing**: Extensive unit tests for the `AlphaUploader` (in `tests/test_uploader.py`) and related components were updated and refined:
        - `AlphaUploader` initialization, including adapter type checking and default compression validation.
        - All individual private validation helper methods, ensuring they correctly identify valid and invalid inputs.
        - The full orchestration logic of the `upload` method. This includes verifying correct invocation and interaction with mocked dependencies (like `process_csv_folder_to_feather` and storage adapter methods) and ensuring expected outcomes for various scenarios:
            - Successful uploads with `overwrite_existing` set to `True` and `False` (for new data).
            - Correct handling of version conflicts when `overwrite_existing` is `False` and data already exists, utilizing the `version_exists` mock.
            - Robust handling and propagation of `InputValidationError` for invalid parameters passed directly to `upload`.
            - Correct wrapping and raising of `StorageError` for exceptions originating from file processing stages (CSV conversion, config reading), with updated regex patterns for error messages to include `version_key`.
            - Proper management of `StorageError` that might be raised by the storage adapter operations, with mock side_effects adjusted for retry logic where applicable.
        - Tests for `alpha_storage_manager/utils/file_converter.py` (`tests/utils/test_file_converter.py`) had regex patterns for `ValueError` updated to match changes in error message details.
        - The test `test_complete_implementation_instantiable` in `tests/core/test_base_storage_interface.py` was fixed by ensuring the mock `CompleteAdapter` implemented the `version_exists` method.
        - All 109 unit tests across the project are currently passing, confirming the reliability and correctness of the implemented features.

## Task 2.4: Add Logging and Error Handling to AlphaUploader

- **Status:** Partially Completed (Error Handling Refinements Done, Logging Pending)
- **Key Accomplishments (Error Handling):**
    - Refined error propagation for consistent `StorageError` types from file processing and configuration reading stages.
    - Ensured `version_key` (e.g., `symbol/tag/date`) is included in error messages from file processing for better context.
    - Confirmed correct propagation of `InputValidationError` and `StorageError` from the storage adapter without unnecessary re-wrapping.
- **Details:**
    - **Error Handling:**
        - The `AlphaUploader`'s error handling was refined as follows:
            - `InputValidationError` is raised for invalid input parameters (this was part of initial validation but is noted here as a core aspect of error management).
            - Errors encountered during the CSV to Feather conversion (e.g., `ValueError` for data issues, `FileNotFoundError` for path issues) are caught and re-raised as `StorageError` to provide a consistent error type from the uploader. Exception messages now correctly include the `version_key` (e.g., `symbol/tag/date`) for better context.
            - `IOError` during configuration file reading is similarly caught and re-raised as `StorageError`, also including the `version_key` in the message.
            - Any `StorageError` raised by the storage adapter during `version_exists` or `upload_data` calls are propagated upwards. Non-`StorageError` exceptions (e.g., `InputValidationError`) from the adapter are also propagated correctly without being re-wrapped.
    - **Logging:**
        - Comprehensive logging for the `AlphaUploader` upload process is pending implementation.

### Uploader Logic Refinements (Post Phase 2 Completion)

Subsequent to the initial completion of Phase 2, further refinements and bug fixes were implemented to enhance the robustness and user experience of the `AlphaUploader`:

-   **`overwrite_existing=False` Behavior Update:**
    -   The behavior when `overwrite_existing` is set to `False` and an alpha flavor or configuration file already exists in storage has been modified:
        -   Instead of immediately raising a `StorageError`, the uploader now logs a warning message detailing which specific item (alpha flavor or config file) already exists.
        -   The upload of that particular existing item is skipped.
        -   The upload process attempts to continue with any other non-existing alpha flavors or the configuration file if they don't already exist.
    -   This change prevents the entire upload operation from halting if only some components of a version already exist and `overwrite_existing` is `False`, providing more granular control and informative feedback.

-   **Retry Mechanism Refinement (`_execute_adapter_method`):**
    -   The internal `_execute_adapter_method` (used for calling storage adapter methods like `version_exists` and `upload_data`) has been refined.
    -   It now specifically retries only when a `StorageError` is caught from the adapter.
    -   Other exceptions (e.g., `ValueError`, `TypeError`, `InputValidationError` from the adapter) are not retried and are immediately propagated upwards.
    -   This ensures that retries are reserved for potentially transient storage-related issues, while programming errors or non-recoverable input issues fail fast.

-   **Test Suite Enhancements:**
    -   The uploader test suite (`tests/uploader/`) was updated to reflect these refined behaviors, particularly in `test_uploader_overwrite_logic.py` and `test_uploader_retry_logic.py`.
    -   Assertions for expected log messages, error types, and mock call counts were corrected to align with the new logic.
    -   All uploader tests (32) and all project tests (301) are passing after these refinements.
