# Changelog

## [2.0.0] - 2025-10-14

### Added
- **S3 Optimization Phases:** This release implements all core S3 optimization phases:
  - **Phase 1:** Pre-list once to avoid N x HEADs during upload (faster, fewer S3 requests).
  - **Phase 2:** Bundling many small files into a single archive (`tar.zst`) by default, with YAML/configurable thresholds (`archive_small_files`, `archive_threshold_count`, `archive_threshold_total_mb`).
  - **Phase 3:** All completed parts:
    - Multipart transfers (boto3 TransferConfig) with configurable thresholds and concurrency.
    - Increased HTTP connection pool, retries, and timeouts.
    - zstd compression tuning (level, threads) via config or per-call.
    - Streaming compression/decompression for upload and download (Stage 3.5): upload pipelining and streaming-from-body download, with method/config precedence.
- YAML configuration support for all of the above, including bundling knobs in uploader section.
- Documentation:
  - Updated `docs/CONFIGURATION.md` and `docs/mmgilly_data_manager/mmgilly_data_manager_usage.md` with YAML examples, config precedence notes, and streaming usage.
  - Clarified AND semantics and fallback for bundling thresholds.
  - Improved cross-references and clarity for config and performance knobs.

### Changed
- `UploaderSettings` in `core/config.py` now exposes bundling knobs as active fields (with comments for readability).
- All relevant docs and usage examples updated to match new config and method behaviors.

### Fixed
- All tests pass (`pytest`): 364/364.
- Doc and code consistency for method argument/config precedence, streaming, and YAML support.

### Notes
- This release introduces breaking changes for users relying on the old behavior where bundling knobs in YAML were ignored. Please update your configs and review the new documentation for details.

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- (List new features here)

### Changed
- (List changes in existing functionality here)

### Deprecated
- (List features soon to be removed here)

### Removed
- (List features removed in this version here)

### Fixed
- (List bug fixes here)

### Security
- (List security vulnerabilities fixed here)

## [1.0.7] - 2025-09-15

### Added
- Examples README section summarizing local directory layouts and the `use_local_tag_folder` default for `MMGillyDataManager` (see `examples/README.md`).

### Changed
- Unified `S3ConfigManager.compare_cfg_against_file(...)` API:
  - Now requires the `tag` parameter.
  - Supports both local layouts via `use_local_tag_folder` (default `True`):
    - Default local path resolution: `base/symbol/tag/date/...`
    - Legacy local path resolution: `base/symbol/date/...` (when `use_local_tag_folder=False`).
  - Documentation updated with both default and legacy examples (see `docs/s3_config_manager_usage.md`).
- `MMGillyDataManager` default local path behavior now includes the tag folder (i.e., `symbol/tag/date/...`) via `use_local_tag_folder=True` by default.
- Updated example scripts to reflect the above behaviors and corrected local path guidance:
  - `examples/s3_config_manager/s3_config_manager_end_to_end_example.py`
  - `examples/mmgilly_data_manager/example_upload/upload_example.py`
  - `examples/mmgilly_data_manager/example_download/download_example.py`
  - `examples/01_basic_upload.py`, `examples/02_basic_download.py`, `examples/03_multi_flavor_upload.py`, `examples/04_specific_flavor_download.py`
- Documentation refreshed for accuracy and clarity:
  - `docs/local_tag_folder_plan.md` aligned with unified compare method and default-ON behavior
  - `docs/mmgilly_data_manager/mmgilly_data_manager_usage.md` and `docs/mmgilly_data_manager/mmgilly_data_manager_plan.md` corrected for path structure and parameter names
  - `README.md` updated to mention the unified compare API and MMGilly local layout default

### Fixed
- Removed invalid per-call `use_local_tag_folder` arguments from MMGilly example method calls; the flag is controlled via the manager constructor.
- Adjusted tests and examples to use `symbol/tag/date` local structure where applicable.
- All tests passing post-update: full suite reports 340 passed.

## [1.0.6] - 2025-08-21

### Changed
- Logging configuration is now fully user-controlled: AlphaStorageManager no longer sets up logging handlers or levels automatically. Users must configure logging explicitly in their main application or script.
- All documentation (CONFIGURATION.md, logging usage guide, example-driven refinement plan) updated to clarify that logging is not set up automatically and to provide explicit instructions for correct logger configuration.

### Fixed
- Removed outdated references to `setup_global_logging` from all documentation and plans.
- Improved formatting and clarity for logging-related documentation sections.

## [1.0.5] - 2025-08-13

### Added
- **S3ConfigManager**: Full support for both `.yaml` and `.json` configuration files for upload, download, and comparison. All relevant methods now auto-detect and handle both formats.
- End-to-end example script for S3ConfigManager updated to demonstrate YAML and JSON workflows.

### Changed
- Updated all S3ConfigManager-related documentation, usage guides, and examples to reflect new YAML/JSON flexibility and API changes.
- Modularized and clarified `examples/README.md` documentation: all example scripts are grouped and described by module (core, MMGillyDataManager, S3ConfigManager), with improved heading hierarchy and instructions.
- All internal example documentation sections (Purpose, Prerequisites, How to Run, etc.) are now consistently nested under their parent example headings for clarity.

### Fixed
- All S3ConfigManager tests updated to cover both YAML and JSON config files, including upload, download, and comparison scenarios.
- Minor test and documentation corrections to match latest API and directory structure.

## [1.0.4] - 2025-08-12

### Changed
- Updated `S3ConfigManager` API: `manifest` is no longer a constructor argument; all methods now require `manifest` as an explicit parameter where needed.
- All relevant methods now require a `tag` argument for S3 path conventions.
- Static utility methods (`remove_unnecessary_keys_from_yaml`, `compare_cfg`, `compare_cfg_against_yaml`) are now documented and recommended for direct use.
- **Return types updated:** `download_and_store_cfg_file` and `compare_cfg_against_yaml` now return a tuple `(bool, dict or None)` instead of just a boolean. All usage examples, tests, and documentation updated to reflect this.
- **Documentation:** `docs/s3_config_manager_usage.md` and all example scripts updated to match new API and return types. Usage of static methods and tuple returns is now shown explicitly.
- **Tests:** All unit tests for `S3ConfigManager` updated to validate tuple return values and correct config dict content.
- **Example script:** End-to-end example updated for new API and return types, including tuple unpacking and output, and debug print for import path troubleshooting.
- Usage documentation (`docs/s3_config_manager_usage.md`) fully updated to match latest API and clarify static vs. instance method usage.
- End-to-end example script and all tests updated for new API and static method usage patterns.

### Added
- Dedicated documentation section for static utility methods in `S3ConfigManager` with usage examples.
- Additional unit tests for static methods and manifest cleaning.

### Fixed
- Resolved inconsistencies between code, tests, and documentation for `S3ConfigManager` API and usage.

## [1.0.3] - 2025-08-10

### Added
- Introduced `S3ConfigManager` class for high-level S3 config validation, YAML upload/download, and manifest comparison.
- Added comprehensive method-level docstrings and standalone usage documentation for `S3ConfigManager`.
- Created `examples/s3_config_manager/s3_config_manager_end_to_end_example.py` demonstrating the full S3ConfigManager workflow (init, check, upload, download, compare, delete) with realistic/nested manifest fields.
- Added minimal sample S3 config YAML at `sample_data_for_examples/s3_config_manager/sample_s3_settings.yaml` for example/testing.

### Changed
- Updated `README.md` to reference S3ConfigManager and its usage guide.
- Improved project documentation for config management and S3 workflows.

### Fixed
- Ensured import portability for example scripts by adding project root to `sys.path`.

### Deprecated
- (List features soon to be removed here)

### Removed
- (List features removed in this version here)

### Security
- (List security vulnerabilities fixed here)

## [1.0.2] - 2025-08-06

### Added
- `upload_files` and `download_files` now support the `file_names` parameter for robust, selective upload and download by base name (excluding extension and compression), enabling safe and flexible batch operations.
- `delete_s3_files_in_folder` now supports the `file_names` parameter for robust, selective deletion by base name (excluding extension and compression), matching the filtering logic of upload/download.
- Comprehensive edge-case handling for `file_names` filtering, including special characters, spaces, dashes, underscores, leading dots, and double dots, across upload, download, and delete.
- Extensive tests for selective upload, download, and deletion filtering, ensuring robust behavior for all supported file name patterns.
- Updated documentation and usage examples for all selective file operations and `file_names` filtering in README and usage docs.

### Changed
- Unified and clarified logic for stripping file extensions and compression suffixes when filtering by base name across upload, download, and delete operations.
- Improved docstrings and usage documentation for all selective file operations in `MMGillyDataManager`.

### Fixed
- Test and documentation corrections for edge cases involving double-dot and similar file names in selective upload, download, and deletion scenarios.

## [1.0.1] - 2025-08-05

### Added
- New methods in `MMGillyDataManager` to list and delete files in a specific S3 folder (non-recursive), with filtering by file extension and compression flag.
- `list_s3_files_in_folder` now supports a `return_file_names` parameter to optionally return only file names instead of full S3 keys.

### Changed
- Unified and refactored S3 path and prefix construction across all modules using a single canonical helper (`build_s3_path`).
- Updated upload and download logic to skip empty segments in S3 key construction, ensuring no empty folders or double slashes in S3 keys.
- Improved input validation and error handling for S3 operations.
- `download_files` is now non-recursive: only files directly in the specified S3 folder are downloaded; files in subfolders are ignored.

### Fixed
- Fixed local path construction in downloads to prevent writing to root directories and to sanitize extracted filenames.
- Fixed decompression errors by normalizing S3 object name extraction.
- Fixed test failures related to S3 key structure and local path logic.

## [1.0.0] - 2025-07-25

### Added
- New `MMGillyDataManager` class for generic file upload and download to S3 (default `.feather`, supports any extension).
- Example scripts for uploading and downloading feather files using `MMGillyDataManager`:
  - `examples/mmgilly_data_manager/example_upload/upload_example.py`
  - `examples/mmgilly_data_manager/example_download/download_example.py`
- Sample feather files and config for example usage in `sample_data_for_examples/mmgilly_data_manager/example_upload/` and `example_download/`.
- Documentation and usage guide for MMGillyDataManager, including new plan and usage markdown files.
- Unit tests for MMGillyDataManager covering upload and download logic, including config edge cases and file type support.

### Changed
- Example and config files refactored for clarity: all operational parameters (symbol, tag, date, local paths) are now hardcoded in example scripts, not in config.yaml.
- Config files simplified to only include S3 adapter and minimal required downloader/logging keys.
- Example scripts now use robust project-root detection and relative paths for portability.
- Improved documentation and onboarding comments in all new example scripts.

### Deprecated
- Nothing deprecated in this release.

### Removed
- Nothing removed in this release.

### Fixed
- Addressed edge cases in MMGillyDataManager upload/download for file overwrite, S3 key structure, and decompression.
- All new and existing tests passing after integration of MMGillyDataManager workflow.

### Security
- No security issues addressed in this release.

## [0.2.0] - 2025-06-26

### Added
- Support for the PRICE and RAW_PRICE alpha flavors, including all related code, configuration, and tests (contributed by a colleague).
- Config-driven column order for ROOT_PARENT and RAW_ROOT_PARENT flavors: uploader and file converter now read the expected column order from the config JSON file for a symbol, ensuring correct column ordering in the Feather output.
- Silent fallback logic: If the config file or expected column list is missing/incomplete, the system defaults to standard column order without raising errors or warnings.
- New example scripts and updates to existing ones to demonstrate config-driven column order and PRICE/RAW_PRICE flavor usage.
- Temporary utility script (`examples/view_feather_as_dataframe.py`) for inspecting Feather files as pandas DataFrames.

### Changed
- Updated documentation and docstrings throughout the codebase to clarify config-driven column order, fallback behavior, and new uploader usage.
- Improved test docstrings and added/updated tests to cover config-driven column order, fallback logic, and new alpha flavors.
- Enhanced README and configuration documentation to highlight new features and usage patterns.

### Fixed
- All tests updated and passing, including new tests for PRICE/RAW_PRICE flavors and config-driven column order.

### Security
- No security issues addressed in this release.

## [0.1.1] - 2025-05-28

### Fixed
- Resolved a `PerformanceWarning` related to DataFrame fragmentation in `process_csv_folder_to_feather` by adding `.copy()` before `reset_index()`. This improves performance when merging many CSV files.
- Ensured that when processing CSVs, if multiple entries for the same timestamp exist, only the last one is kept, preventing data duplication issues.

### Changed
- Improved robustness in `process_csv_folder_to_feather` by explicitly casting 'Timestamp' to `int` (nanoseconds) and 'Value' to `np.float64` after reading each CSV, enhancing error handling for invalid data types.

## [0.1.0] - 2025-05-19

### Added
- Initial release of AlphaStorageManager.
- Core functionality for uploading and downloading alpha data (Feather format) to/from S3.
- Merging and conversion of multiple CSV files from a folder into a single compressed Feather file (defaulting to 'zstd' compression).
- YAML-based configuration for application settings, S3 adapter, uploader, and downloader.
- Structured logging across the application.
- Support for managing different 'alpha flavors'.
- Implemented `AlphaUploader` and `AlphaDownloader` services.
- Search functionality (via `alpha_storage_manager.search`) for discovering available alpha data based on symbol, tag, date, and flavor criteria.
- Comprehensive example scripts demonstrating core functionalities: basic upload (`01_basic_upload.py`), basic download (`02_basic_download.py`), multi-flavor operations (`03_multi_flavor_operations.py`), error handling scenarios (`04_error_handling.py`), and search/listing operations (`05_search_list_operations.py`).
- Defined directory structure for organizing alpha files by symbol, tag, and date.
- S3 storage adapter (`S3StorageAdapter`) for interacting with AWS S3.
- Utility for processing CSV folders into single Feather files (`file_converter.py`).
- Enumeration for `AlphaFlavor`.
- Basic Pydantic models for configuration validation.
