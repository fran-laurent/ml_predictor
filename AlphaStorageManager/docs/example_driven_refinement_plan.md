# Plan for Example Code Testing and Refinement

This plan tracks the tasks involved in testing and refining the AlphaStorageManager by working through its example scripts. Each phase will typically focus on one or more example scripts, ensuring the scripts run correctly and that the underlying components (`file_converter`, `uploader`, `validator`, etc.) are robust and well-tested.

## Phase 1: `01_basic_upload.py` - Initial Setup and Core Component Refinement

This phase focuses on the `01_basic_upload.py` example, ensuring it works correctly. This involves refining core components like `file_converter.py` and `uploader.py`.

### [x] Task 1.1: Refactor `file_converter.py` for Headerless and Empty CSVs
  - **Objective:** Ensure `file_converter.py` can robustly handle headerless CSV files (common input format) and gracefully manage empty CSV files.
  - [x] **Sub-task 1.1.1:** Modify `process_csv_folder_to_feather` to correctly handle CSVs without headers, assigning 'Timestamp' and 'Value' column names based on a two-column structure.
  - [x] **Sub-task 1.1.2:** Implement logic in `process_csv_folder_to_feather` to handle empty CSV files gracefully. These should be treated as contributing no data rows but maintaining the expected ['Timestamp', 'Value'] column structure for merging (e.g., by producing an empty DataFrame with these columns).
  - [x] **Sub-task 1.1.3:** Update unit tests in `tests/utils/test_file_converter.py` to generate headerless CSVs (`header=False`) for testing scenarios.
  - [x] **Sub-task 1.1.4:** Ensure all relevant tests in `tests/utils/test_file_converter.py` pass, including those for incorrect column counts, empty CSVs, and mixed empty/data CSVs.

### [x] Task 1.2: Enhance `AlphaUploader.upload` for Explicit Configuration File Handling
  - **Objective:** Modify the `AlphaUploader.upload` method to require an explicit path for the symbol's JSON configuration file, removing ambiguity and reliance on derived paths.
  - [x] **Sub-task 1.2.1:** Modify `AlphaUploader.upload` Method Signature and Logic
    - Change the `config_file_path` parameter to be a required `Union[str, Path]` (no default value) in the `upload` method signature in `alpha_storage_manager/uploader.py`.
    - Update the internal logic of `upload` to *always* use the provided `config_file_path` for locating the symbol's JSON configuration. Remove any previous logic that derived this path from `base_alpha_data_path`.

  - [x] **Sub-task 1.2.2:** Add/Update Unit Tests for `AlphaUploader.upload`
    - In `tests/test_uploader.py` (or an appropriate test file):
      - Verify that `upload` correctly uses the `config_file_path` to load the configuration.
      - Verify that an appropriate error (e.g., `InputValidationError` or `FileNotFoundError`) is raised if the `config_file_path` points to a non-existent file.
      - Ensure existing tests are updated if they were relying on the old config path derivation.

  - [x] **Sub-task 1.2.3:** Documentation
    - Update the docstring for `AlphaUploader.upload` to reflect that `config_file_path` is a required parameter and describe its usage.

### [x] Task 1.3: Integrate and Test `01_basic_upload.py`
  - **Objective:** Ensure the `01_basic_upload.py` example script correctly uses the modified `AlphaUploader.upload` method with the explicit `config_file_path`.
  - [x] Update `01_basic_upload.py` to pass the `config_file_path` argument to `uploader.upload()`.
  - [x] *(Manual Test)* Run `01_basic_upload.py` to ensure it executes successfully and uploads data as expected.
  - [x] *(Documentation)* `01_basic_upload.py` has been documented in `examples/README.md`.

## Phase 2: `02_basic_download.py` - Basic Download Functionality
  - **Objective:** Create and test an example script demonstrating basic alpha and configuration file download using `AlphaDownloader`.
  - [x] **Task 2.1: Create `examples/02_basic_download.py`**
    - [x] Create the script `examples/02_basic_download.py`.
    - [x] Implement logic to:
        - Initialize `AlphaDownloader` with a configuration (e.g., loaded from `sample_data_for_examples/example_02/example_config.yaml`).
        - Define parameters for download (symbol, tag, date, destination path).
        - Call `downloader.download()` to retrieve an alpha (e.g., the one uploaded by `01_basic_upload.py`) and its config.
        - Print confirmation messages.
  - [x] **Task 2.2: Test `02_basic_download.py`**
    - [x] *(Manual Test)* Run `02_basic_download.py` to ensure it executes successfully and downloads data as expected.
    - [x] Verify the correct files (e.g., `RAW_ROOT_PARENT.feather` and `<symbol>.json`) are present in the `downloaded_alphas_example/example_02/results/<date>/<symbol>/output/<tag>/` directory.
  - [x] **Task 2.3: Document `02_basic_download.py`**
    - [x] Add a section to `examples/README.md` explaining how to run `02_basic_download.py` and what it demonstrates.

## Phase 3: `03_multi_flavor_upload.py` - Multi-Flavor Upload Functionality
  - **Objective:** Create and test an example script demonstrating the upload of multiple alpha flavors and their shared configuration file using `AlphaUploader`.
  - [x] **Task 3.1: Create `examples/03_multi_flavor_upload.py`**
    - [x] Create the script `examples/03_multi_flavor_upload.py`.
    - [x] Implement logic to:
        - Initialize `AlphaUploader` with a configuration (e.g., loaded from `sample_data_for_examples/example_03/example_config.yaml`).
        - Define parameters for upload (symbol, tag, date, list of alpha flavors).
        - Correctly set `base_alpha_data_path` to the directory containing flavor subfolders (e.g., `sample_data_for_examples/example_03/results/{DATE}/{SYMBOL}/output/`).
        - Correctly set `config_file_path` to the symbol's JSON configuration (e.g., `sample_data_for_examples/example_03/models/{SYMBOL}.json`).
        - Call `uploader.upload()` to upload multiple alpha flavors (e.g., `RAW_ROOT_PARENT`, `ROOT_PARENT`) and the shared config.
        - Print confirmation messages.
        - Include necessary imports (e.g., `S3StorageAdapter`).
  - [x] **Task 3.2: Test `03_multi_flavor_upload.py`**
    - [x] *(Manual Test)* Run `03_multi_flavor_upload.py` to ensure it executes successfully and uploads data and config as expected.
    - [x] Verify the correct files (e.g., `raw_root_parent_alphas.feather`, `root_parent_alphas.feather`, and `<symbol>.json`) are present in S3 under the correct path.
  - [x] **Task 3.3: Document `03_multi_flavor_upload.py`**
    - [x] Add a section to `examples/README.md` explaining its purpose, prerequisites (including data paths), how to run it, and what it demonstrates.

## Phase 4: `04_specific_flavor_download.py` - Specific Flavor Download Functionality
  - **Objective:** Create and test an example script demonstrating the download of a specific list of alpha flavors (e.g., `RAW_ROOT_PARENT` and `ROOT_PARENT`) and their associated symbol configuration file using `AlphaDownloader`.
  - [x] **Task 4.1: Create `examples/04_specific_flavor_download.py`**
    - [x] Create the script `examples/04_specific_flavor_download.py`.
    - [x] Implement logic to:
        - Initialize `AlphaDownloader` with a configuration (e.g., loaded from `sample_data_for_examples/example_04/example_config.yaml`).
        - Define parameters for download (symbol, tag, date, specific alpha flavors, destination path).
        - Call `downloader.download(...)` to retrieve the specified alpha flavors and the symbol's config.
        - Print confirmation messages.
  - [x] **Task 4.2: Test `04_specific_flavor_download.py`**
    - [x] *(Manual Test)* Run `04_specific_flavor_download.py` to ensure it executes successfully and downloads data as expected.
    - [x] Verify the correct files (e.g., `raw_root_parent_alphas.feather`, `root_parent_alphas.feather` and `<symbol>.json`) are present in the `downloaded_alphas_example/example_04/results/<date>/<symbol>/output/<tag>/` directory.
  - [x] **Task 4.3: Document `04_specific_flavor_download.py`**
    - [x] Add a section to `examples/README.md` explaining how to run `04_specific_flavor_download.py`, its purpose, prerequisites, script breakdown, expected output, and customization notes.
    - [x] Ensure the method name for download is correctly stated as `downloader.download(...)`.

## Phase 5: `05_search_list_operations.py` - Search and List Functionality
  - **Objective:** Create and test an example script demonstrating search and list operations using the functions in `alpha_storage_manager.search`. Specifically, the script should show how to:
    1.  List available tags for a given symbol and date using `search.find_versions()`.
    2.  List available dates for a given symbol and tag using `search.find_dates()`.

  - **[x] Task 5.1: Create `examples/05_search_list_operations.py`**
    - [x] Create the script `examples/05_search_list_operations.py`.
    - [x] Implement logic to:
        - Initialize a `StorageAdapter` (e.g., `S3StorageAdapter`) using `AppSettings` (loaded from an `example_config.yaml`).
        - Define example parameters (symbol, date, tag) for demonstration.
        - Call `search.find_versions(symbol=symbol, date=date, storage_adapter=adapter)` and print the results.
        - Call `search.find_dates(symbol=symbol, tag=tag, storage_adapter=adapter)` and print the results.
        - Include clear print statements explaining what is being demonstrated and the output.
        - Ensure necessary imports:
            - `from alpha_storage_manager import search`
            - `from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter` (or other relevant adapter)
            - `from alpha_storage_manager.core.config import AppSettings, load_config_from_yaml`
            - `from pathlib import Path` (if using Path for config file)

  - **[x] Task 5.2: Prepare Sample Data and Upload for Testing**
    - [x] **Objective:** Ensure data exists in S3 that will yield meaningful results for the search operations. This likely involves uploading data with varied tags and dates for a given symbol.
    - [x] **Action:** Use existing example upload scripts (e.g., `01_basic_upload.py` or `03_multi_flavor_upload.py`) to upload data for:
        - A symbol (e.g., "TESTSMBL") on a specific date (e.g., "2023-10-01") with multiple tags (e.g., "release_1.0", "beta_1.1", "final_2.0").
        - The same symbol ("TESTSMBL") with a specific tag (e.g., "release_1.0") across multiple dates (e.g., "2023-10-01", "2023-10-05", "2023-10-10").
    - [x] Document the specific data uploaded for testing (symbol, dates, tags) either in comments within the example script or in the `examples/README.md`. *(This step is crucial for reproducibility)*

  - **[x] Task 5.3: Test `05_search_list_operations.py`**
    - [x] *(Manual Test)* Run `05_search_list_operations.py` against the S3 environment where the sample data from Task 5.2 was uploaded.
    - [x] Verify that the script executes without errors.
    - [x] Confirm that the printed output correctly lists the tags and dates corresponding to the uploaded sample data.

  - **[x] Task 5.4: Update Documentation**
    - [x] Add this "Phase 5" plan to `docs/example_driven_refinement_plan.md`. (This step will be completed by this current action)
    - [x] Once implemented and tested, update `docs/example_driven_refinement_plan.md` to mark sub-tasks as complete.
    - [x] Add a new section for `05_search_list_operations.py` in `examples/README.md`. This section should explain:
        - The purpose of the script.
        - Any prerequisites (e.g., `example_config.yaml`, environment variables for AWS).
        - Steps to prepare sample data for meaningful results (referencing Task 5.2).
        - How to run the script.
        - An example of the expected output.
    - [x] Update `docs/alpha_storage_manager_plan.md`:
        - Locate "Scenario 5: Search/List Operations" (likely under Phase 4 examples or a general examples task) and mark it as '[~]' or '[x]' as work progresses.
    - [x] Update `docs/phase_4_plan.md` to mark `examples/05_search_list_operations.py` (task `4.3.3.e` if following existing numbering) as in progress or complete.
    - [x] Create/Update `docs/phase_4_summary.md` (or create `docs/phase_5_summary.md` if preferred to treat this as a new phase summary) to summarize the work done for this example.

## Phase 6: `06_custom_config_path.py` - Custom Configuration Path Demonstration

- **Objective:** Create and test an example script demonstrating how to load application settings from a configuration file located at a custom, non-default path.

- **[x] Task 6.1: Create `sample_data_for_examples/example_06/custom_config.yaml`**
  - [x] Define `s3_adapter`, `downloader`, `uploader`, and `logging` settings with values distinct from other example configurations to clearly show it's being loaded.

- **[x] Task 6.2: Create `examples/06_custom_config_path.py`**
  - [x] Implement logic to:
      - Define the path to `sample_data_for_examples/example_06/custom_config.yaml`.
      - Use `alpha_storage_manager.core.config.load_app_config` to load settings from this path.
      - Print selected settings (e.g., `bucket_name`, `s3_path_prefix`, `logging.level`) from the loaded `AppSettings` to demonstrate the custom configuration was applied.
      - If you want to see logs from AlphaStorageManager, configure logging explicitly in your script as described in `docs/alpha_storage_manager_logging_usage.md`.
      - Comment out S3-dependent operations (like full `S3StorageAdapter` initialization that performs S3 calls) to ensure the script runs without needing live AWS credentials, focusing on the config loading aspect.

- **[x] Task 6.3: Test `06_custom_config_path.py`**
  - [x] *(Manual Test)* Run `06_custom_config_path.py`.
  - [x] Verify that the script executes without errors and prints the configuration values from `custom_config.yaml`.
  - [x] Run the script and verify that the output matches the expected settings from `custom_config.yaml`.

- **[x] Task 6.4: Update Documentation**
  - [x] Add this "Phase 6" plan to `docs/example_driven_refinement_plan.md`. (This was done when Phase 6 was created)
  - [x] Add a new section for `06_custom_config_path.py` in `examples/README.md`.
  - [x] Update `docs/alpha_storage_manager_plan.md`: Mark "Scenario 6: Using a Custom `config.yaml` Path" as complete.
  - [x] Update `docs/phase_4_plan.md`: Mark example script `06_custom_config_path.py` (Task `4.3.3.f` if following existing numbering) as complete.
  - [x] Update `docs/phase_4_summary.md` to summarize the work done for this example.

---
*This plan will be updated as new example scripts are tackled or further refinements are identified.*
