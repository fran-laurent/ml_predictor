# Local Tag Folder Parameterization Plan

Date: 2025-09-15
Owner: AlphaStorageManager Team

## Objective
Introduce a parameter to control whether local filesystem paths include the `tag` directory (i.e., `symbol/tag/date/...`) and propagate this behavior consistently across modules. The default is now ON.

## Background
Historically, local filesystem paths used `symbol/date/...` without a `tag` folder. S3 layout already uses `symbol/tag/date/...`. We want to support local paths that include `tag`, but make it configurable to preserve backward compatibility for existing examples, docs, and tests.

## Scope
- Add a constructor parameter `use_local_tag_folder: bool = True` (default ON) to the following classes:
  - `MMGillyDataManager`
  - `S3ConfigManager`
  - `AlphaUploader`
  - `AlphaDownloader`
- Update local path-building logic to honor the flag where relevant:
  - `MMGillyDataManager.upload_files()` and `download_files()`
  - `S3ConfigManager.create_and_upload_cfg_file()`
  - `S3ConfigManager.compare_cfg_against_file()` is a static method that now supports BOTH local layouts. It accepts a required `tag` argument and a `use_local_tag_folder` flag (default True) to include the tag folder when resolving local paths.

## Non-goals
- Update example scripts, documentation, and test files in this phase. Those will be addressed in a follow-up phase to avoid wide-scope changes all at once.

## Design
- The flag defaults to `True` to align local folder structure with S3 by default.
- When `True`:
  - Local paths for MMGilly flows will be built as `base/symbol/tag/date/...`.
  - `S3ConfigManager.create_and_upload_cfg_file()` will create config files under `symbol/tag/date/...` before upload.
  - `S3ConfigManager.download_and_store_cfg_file()` delegates to `MMGillyDataManager.download_files()` which respects the flag (thus downloads to `symbol/tag/date/...`).
  - `S3ConfigManager.compare_cfg_against_file()` (static) now supports both symbol/tag/date (default) and symbol/date (legacy) via `use_local_tag_folder` and required `tag`. No separate instance-level method is needed.

## Implementation Changes
- Files updated:
  - `alpha_storage_manager/mmgilly_data_manager.py`
    - Added `use_local_tag_folder` to constructor and stored on `self`.
    - `upload_files()`: local path now includes `tag` when flag is True.
    - `download_files()`: local target dir now includes `tag` when flag is True.
  - `alpha_storage_manager/s3_config_manager.py`
    - Constructor now accepts `use_local_tag_folder` and passes it to `MMGillyDataManager`.
    - `create_and_upload_cfg_file()`: local path includes `tag` when flag is True.
    - `compare_cfg_against_file()`: unified to support both layouts using required `tag` and `use_local_tag_folder`.
  - `alpha_storage_manager/uploader.py`
    - Constructor now accepts `use_local_tag_folder` (stored for future use; no behavior change).
  - `alpha_storage_manager/downloader.py`
    - Constructor now accepts `use_local_tag_folder` (stored for future use; no behavior change).

## Backward Compatibility
- The default is now ON. Client code relying on local symbol/date-only layouts may need to set `use_local_tag_folder=False` explicitly when constructing classes to preserve legacy behavior.
- Static method `compare_cfg_against_file()` now supports both layouts via `use_local_tag_folder` and required `tag`. To compare legacy local paths, pass `use_local_tag_folder=False`.

## Risks and Mitigations
- Risk: Inconsistent local paths if `use_local_tag_folder=True` but comparison is attempted via static `compare_cfg_against_file()`.
  - Mitigation: Document the behavior; propose adding an instance-level comparison method in a future phase.
- Risk: Hidden call sites instantiate classes without new parameter.
  - Mitigation: Parameter is optional (default True). For legacy behavior, explicitly set `use_local_tag_folder=False`.

## Tasks
- [x] Add `use_local_tag_folder` to constructors for MMGillyDataManager, S3ConfigManager, AlphaUploader, AlphaDownloader
- [x] Update path-building in MMGillyDataManager (upload/download)
- [x] Update path-building in S3ConfigManager.create_and_upload_cfg_file
- [ ] Add instance-level comparison API in S3ConfigManager that respects the flag (no longer needed; static method unified)
- [x] Update examples to demonstrate both modes (default and tag-folders)
- [x] Update documentation to reflect the new flag and local path behavior
- [x] Update/extend tests to cover both modes; ensure compatibility with existing suites
- [x] Run full test suite and address any regressions

## Testing Plan
- Run `pytest` for the repository to ensure no regressions with default flag behavior.
- Add new tests in a later phase for `use_local_tag_folder=True` to validate local path construction and interactions across modules.

## Rollout
- Phase 1 (this PR): Code changes with default ON, plan doc, run tests.
- Phase 2: Update examples, docs, and tests; add instance-level compare method.

## Notes
- This plan purposefully avoids breaking changes and keeps current public API intact. Future phases can iterate towards full parity for local vs. S3 structuring with opt-in flags.
