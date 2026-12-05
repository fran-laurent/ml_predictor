# Phase 4: Configuration and Integration Plan

**Overall Objective:** Implement a robust configuration system for AlphaStorageManager and provide integration examples.

---

## Task 4.2: Add Configuration Management

**Objective:** Implement a flexible configuration system using a YAML file and Pydantic for validation, allowing users to customize aspects of AlphaStorageManager's behavior, especially `S3StorageAdapter`, `AlphaUploader`, and `AlphaDownloader`.

**Status:** [x] COMPLETED

**Sub-Tasks:**

1.  **[x] Define Configuration File Structure (`config.yaml`) and Parameters:**
    *   **File Format:** YAML.
    *   **Default Location:** The application will look for `config.yaml` in a predefined location (e.g., current working directory, or a path specified via an environment variable like `ALPHA_STORAGE_CONFIG_PATH`). For now, we'll assume it can be passed to a loading function.
    *   **Proposed Structure:**
        ```yaml
        # Main application settings (can be expanded later)
        # default_symbols: ["AAPL", "MSFT"] # Example

        s3_adapter:
          bucket_name: "your-s3-bucket-name"       # Required. Name of the S3 bucket.
          region_name: "us-east-1"               # Optional. AWS region. boto3 often infers this.
          s3_path_prefix: "alpha_data/"          # Optional. Default prefix for S3 objects. Defaults to "" if not specified.
          endpoint_url: null                     # Optional. For S3-compatible services like MinIO/LocalStack.
          aws_profile_name: null              # Optional. AWS profile name from ~/.aws/credentials. Defaults to 'default' or boto3's standard chain.
          # --- Fallback credentials (DISCOURAGED: Prefer ~/.aws/credentials, IAM roles, or environment variables) ---
          aws_access_key_id: null
          aws_secret_access_key: null

        downloader:
          default_download_path: "./downloaded_alphas" # Default local path for downloaded alphas.
          # Default flavors if not specified in AlphaDownloader.download()
          default_alpha_flavors:
            - "RAW_ROOT_PARENT"
            # - "OTHER_FLAVOR_EXAMPLE"

        uploader:
          # Default flavors to process and upload if not specified in AlphaUploader.upload()
          default_alpha_flavors_to_process:
            - "RAW_ROOT_PARENT"
            # - "ANOTHER_FLAVOR_EXAMPLE"

        logging:
          level: "INFO"                            # Valid levels: CRITICAL, ERROR, WARNING, INFO, DEBUG
          format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s" # Optional. Logging format string.
        ```

2.  **[x] Choose Configuration Library & Update Dependencies:**
    *   **Library:** Pydantic.
    *   **Reasoning:**
        *   **Type Safety:** Enforces correct data types for configuration values.
        *   **Data Validation:** Allows defining and enforcing rules for configuration parameters (e.g., required fields, choices for `logging.level`).
        *   **Structured Settings:** Configuration is defined as Python classes, improving organization and readability.
        *   **Ease of Use:** Simplifies parsing, validation, and access to configuration settings.
    *   **Action:** Add `pydantic` and `PyYAML` (for YAML parsing) to `requirements.txt`.

3.  **[x] Create Core Configuration Module (`alpha_storage_manager/core/config.py`):**
    *   Define Pydantic models for each configuration section:
        *   `S3AdapterSettings(BaseModel)`
        *   `DownloaderSettings(BaseModel)`
        *   `UploaderSettings(BaseModel)`
        *   `LoggingSettings(BaseModel)`
        *   `AppSettings(BaseModel)`: A top-level model containing instances of the above settings models.
    *   Implement default values within Pydantic models where appropriate (e.g., for `logging.level`, `s3_adapter.s3_path_prefix`).
    *   Implement validation logic (e.g., `logging.level` must be one of the standard Python logging levels).
    *   Implement a loader function `load_app_config(config_file_path: str = "config.yaml") -> AppSettings`:
        *   Reads the specified YAML file.
        *   Parses YAML to a Python dictionary.
        *   Uses the dictionary to instantiate and validate `AppSettings` using Pydantic.
        *   Handles file not found errors gracefully (e.g., raises a custom `ConfigurationError` or returns `None` if a default config should be used).

4.  **[x] Integrate Configuration into Core Classes:**
    *   **Strategy:** Pass the loaded `AppSettings` object (the "configuration object") to the constructors of classes that need configuration (e.g., `AlphaStorageBase`, `S3StorageAdapter`, `AlphaUploader`, `AlphaDownloader`).
    *   Modify `AlphaStorageBase.__init__` to accept an optional `config: AppSettings = None`. If `None`, it could attempt to load a default configuration or raise an error if configuration is essential.
    *   Update `S3StorageAdapter` to use `config.s3_adapter` settings (e.g., `bucket_name`, `region_name`, `aws_profile_name` when initializing the `boto3.Session` or client).
    *   Update `AlphaUploader` and `AlphaDownloader` to use `config.uploader` and `config.downloader` settings respectively (e.g., for default paths, default flavors).
    *   Implement centralized logging setup using `config.logging` settings:
        *   Create a new utility function (e.g., `setup_global_logging(settings: LoggingSettings)` in `alpha_storage_manager.core.logging_utils` or similar).
        *   This function should configure the root logger with the level and format from `settings`.
        *   Determine and document where this function should be called (e.g., after `AppSettings` is loaded).

5.  **[x] Initial Documentation:**
    *   Add a section to `README.md` (or create `docs/CONFIGURATION.md`) explaining:
        *   The purpose of `config.yaml`.
        *   How to create and structure `config.yaml` (provide an example).
        *   Explanation of each configuration parameter.
        *   Guidance on AWS credential management (preferring `~/.aws/credentials` or IAM roles over hardcoding in `config.yaml`).

---

## Test 4.2: Configuration Management Tests

**Objective:** Ensure the configuration loading, validation, and integration work as expected.

**Status:** [x] COMPLETED

**Test Plan (`tests/core/test_config.py` and updates to existing tests):**

1.  **[x] Test Pydantic Model Definitions (`tests/core/test_config.py`):**
    *   Test successful instantiation with valid data for each settings model (`S3AdapterSettings`, `DownloaderSettings`, etc.) and the main `AppSettings`.
    *   Test validation errors (e.g., `ValidationError` from Pydantic) for:
        *   Missing required fields (e.g., `s3_adapter.bucket_name`).
        *   Incorrect data types (e.g., `logging.level` as an integer).
        *   Values not in allowed choices (e.g., `logging.level` = "TRACE").
    *   Test application of default values if defined in Pydantic models.

2.  **[x] Test Configuration Loading (`tests/core/test_config.py`):**
    *   `test_load_app_config_success()`: Provide a valid sample `config.yaml`, load it, and assert that the returned `AppSettings` object contains the correct values.
    *   `test_load_app_config_file_not_found()`: Test behavior when the specified config file doesn't exist (e.g., raises `FileNotFoundError` or a custom `ConfigurationError`).
    *   `test_load_app_config_invalid_yaml()`: Test behavior with a malformed YAML file (e.g., raises a YAML parsing error or custom `ConfigurationError`).
    *   `test_load_app_config_validation_error()`: Test that `load_app_config` correctly propagates or handles Pydantic's `ValidationError` if the YAML content is valid YAML but violates Pydantic model rules.

3.  **[x] Test Integration in Core Classes (Update existing test files):**
    *   **`S3StorageAdapter` Tests (`tests/adapters/s3_adapter_tests/`):**
        *   Modify tests to initialize `S3StorageAdapter` with mock `AppSettings`.
        *   Verify that `boto3.Session` or `boto3.client` is called with the correct `profile_name`, `region_name` from the mock config.
        *   Verify `endpoint_url` is used if provided.
        *   Verify `s3_path_prefix` is correctly used in key generation.
    *   **`AlphaUploader` Tests (`tests/uploader/`):**
        *   Modify tests to initialize `AlphaUploader` with mock `AppSettings`.
        *   Verify it uses `config.uploader.default_alpha_flavors_to_process` if no flavors are passed to `upload()`.
    *   **`AlphaDownloader` Tests (`tests/downloader/`):**
        *   Modify tests to initialize `AlphaDownloader` with mock `AppSettings`.
        *   Verify it uses `config.downloader.default_download_path` and `config.downloader.default_alpha_flavors`.
    *   **Logging Tests (if applicable):**
        *   Verify logging is configured according to `config.logging.level` and `config.logging.format`.

---

## Task 4.3: Create Integration Examples

**Objective:** Provide example scripts demonstrating how to use AlphaStorageManager in common workflows.

**Status:** [x] COMPLETED

**Sub-Tasks:**

1.  **[x] Define example scenarios (e.g., simple upload, download, search).**
    *   [x] Scenario 1: Basic Upload (Single flavor alpha, e.g., `RAW_ROOT_PARENT`, with config, using `config.yaml` for S3 settings and uploader defaults).
    *   [x] Scenario 2: Basic Download (Single flavor alpha, e.g., `RAW_ROOT_PARENT`, with config).
    *   [x] Scenario 3: Upload Multiple Alpha Flavors (e.g., `RAW_ROOT_PARENT` and `ROOT_PARENT`, with shared config).
    *   [x] Scenario 4: Download Specific Alpha Flavors (e.g., download only `BASE` when multiple exist).
    *   [x] Scenario 5: Search/List Operations (List available tags for a symbol/date; list available dates for a symbol/tag).
    *   [x] Scenario 6: Using a Custom `config.yaml` Path (Load configuration from a non-default path).

2.  **[x] Refine `AlphaUploader` in preparation for examples.**
    *   Ensured robust handling of `config_file_path` and updated associated tests (e.g., for `upload_file_bytes` mocking, error messages). This supports Scenario 1 and general uploader stability. Details in `docs/phase_4_summary.md`.

3.  **[x] Create example Python scripts.**
    *   [x] Create a new directory, e.g., `examples/` (implicitly created with the first script).
    *   For each scenario, create a corresponding script:
        *   [x] `examples/01_basic_upload.py` (Covers Scenario 1: Basic Upload)
        *   [x] `examples/02_basic_download.py` (Covers Scenario 2: Basic Download)
        *   [x] `examples/03_multi_flavor_upload.py` (Covers Scenario 3: Upload Multiple Alpha Flavors)
        *   [x] `examples/04_specific_flavor_download.py` (Covers Scenario 4: Download Specific Alpha Flavors)
        *   [x] `examples/05_search_list_operations.py` (Covers Scenario 5: Search/List Operations)
        *   [x] `examples/06_custom_config_path.py` (Covers Scenario 6: Using a Custom `config.yaml` Path)

4.  **[x] Document the examples.**
    *   [x] `01_basic_upload.py`: Documented in `examples/README.md`.
    *   [x] `02_basic_download.py`: Documented in `examples/README.md`.
    *   [x] `03_multi_flavor_upload.py`: Documented in `examples/README.md`.
    *   [x] `04_specific_flavor_download.py`: Documented in `examples/README.md`.
    *   [x] `05_search_list_operations.py`: Documented in `examples/README.md`.
    *   [x] `06_custom_config_path.py`: Documented in `examples/README.md`.

---

## Test 4.3: Integration Tests

**Objective:** Verify the correct behavior of AlphaStorageManager components in integrated scenarios, potentially using a live (test) S3 bucket or LocalStack.

**Status:** [ ] Not Started

**Test Plan:** (To be detailed later)
1.  **[ ] Set up test environment (e.g., LocalStack).**
2.  **[ ] Write tests for end-to-end upload and download workflows using the configuration system.**

---
