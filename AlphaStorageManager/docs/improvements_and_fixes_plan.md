# Improvements and Fixes Plan

## Phase 1: Uploader Test Fixes & Improvements

- [x] Update all mock assertions for process_csv_folder_to_feather to include new config_file_path and symbol parameters.
- [x] Ensure only correct alpha flavors (RAW_ROOT_PARENT/ROOT_PARENT) receive new parameters in tests.
- [x] Update all uploader-related test modules (validation, error handling, overwrite, retry, upload success).
- [x] Refactor expected mock call assertions to match uploader logic for each flavor.
- [x] Make all mock lambdas robust to **kwargs.
- [x] Run and pass all uploader tests individually and as a group.
- [x] Run and pass the full pytest suite (303 tests).
- [x] Create a summary document for Phase 1: [phase1_fixes_and_improvements_summary.md](phase1_fixes_and_improvements_summary.md)

**Phase 1 complete: All uploader tests and the full suite now pass. See the summary document for details.**


## Phase 1: Dataframe Column Sequence Improvement

### Background
Currently, when creating the final dataframe for uploading files, the column sequence is not maintained in a specific order. For Root_Parent or Raw_Root_parent folders, we want to ensure that the dataframe columns are created in the proper sequence as defined in the JSON configuration file that is being uploaded.

### Tasks

- [x] **Task 1.1**: Modify the `process_csv_folder_to_feather` function in `file_converter.py` to read the column sequence from the JSON configuration file when processing Root_Parent or Raw_Root_parent folders. ✅ (Completed)
  - Read the JSON configuration file to extract the expected column sequence
  - Ensure the dataframe columns are ordered according to this sequence before converting to feather format

- [x] **Task 1.2**: Update the `upload` method in `uploader.py` to pass the JSON configuration file path to the `process_csv_folder_to_feather` function when processing Root_Parent or Raw_Root_parent folders. ✅ (Completed)
  - Add logic to check if the current flavor is Root_Parent or Raw_Root_parent
  - If it is, read the JSON configuration file and extract column sequence information
  - Pass this information to the file converter function

- [x] **Task 1.3**: Add unit tests to verify that when a JSON config is provided, the column order in the output feather matches the config for ROOT_PARENT/RAW_ROOT_PARENT flavors.  ✅ (Completed)
  - Create test cases with sample JSON configuration files and CSV data
  - Verify that the resulting feather files have columns in the expected sequence

- [x] **Task 1.4**: Update documentation to reflect new uploader/config behavior (column sequence, config fallback, etc.)  ✅ (Completed)
    - Docstrings in `process_csv_folder_to_feather` and `AlphaUploader.upload` updated to clarify:
        - For ROOT_PARENT/RAW_ROOT_PARENT, if config_file_path and symbol are provided, column order follows the config file's 'alpha_parameters' list for the symbol.
        - If config or expected list is missing/incomplete, default column order is used silently (no error or warning).
        - This fallback is robust and intentional.
    - The main `README.md` now includes a new feature bullet and a prominent note in the Quick Start example, explaining this behavior.
    - See README and code docstrings for details.

### Acceptance Criteria
- The dataframe created for Root_Parent or Raw_Root_parent folders should have columns in the same sequence as defined in the JSON configuration file
- All existing functionality should continue to work as expected
- Unit tests should pass, confirming the correct column sequence is maintained
- Documentation should be updated to reflect the new behavior


## Phase 2: PRICE (RAW_PRICE) Flavor Test Coverage

- [ ] **Task 2.1**: Add or update tests for the PRICE (RAW_PRICE) flavor.
  - Ensure there is sufficient test coverage for the new RAW_PRICE flavor logic
  - Add tests to verify correct handling of feather file reading, index setting, and upload logic for RAW_PRICE
