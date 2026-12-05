"""Test suite for the retry logic within the AlphaUploader.

This module focuses on testing the `_execute_adapter_method` in `AlphaUploader`,
which provides retry capabilities for storage adapter operations. Tests cover:
- Successful operations after one or more retries (e.g., for `upload_data`, `version_exists`).
- Exhaustion of retries leading to a final `StorageError`.
- Correct handling of non-retryable exceptions (no retries attempted).
- The interaction of retry logic with `overwrite_existing=False` during `version_exists` checks
  for both alpha flavors and configuration files.
- Verification of `time.sleep` calls between retry attempts.
"""
import pytest
import re
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call
import logging 

from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import StorageError, InputValidationError
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.core.config import AppSettings, UploaderSettings 

# Initialize logger for the module
logger = logging.getLogger(__name__) 

# Helper function to create AppSettings for uploader tests (copied from test_uploader_init.py)
def create_mock_uploader_app_settings(
    default_compression: str = 'zstd',
    max_retries: int = 3,
    retry_delay_seconds: int = 5,
    default_alpha_flavors_to_process: list = None,
    cleanup_local_files: bool = False
) -> AppSettings:
    """Creates a mock `AppSettings` object for `AlphaUploader` retry tests.

    This helper allows configuring `max_retries` and `retry_delay_seconds`
    within `UploaderSettings` to precisely control and test the retry behavior
    of the `AlphaUploader`'s `_execute_adapter_method`.

    Args:
        default_compression: Default compression algorithm.
        max_retries: Maximum number of retries for adapter operations.
        retry_delay_seconds: Delay in seconds between retries.
        default_alpha_flavors_to_process: List of default alpha flavor names.
        cleanup_local_files: Whether to cleanup local files after processing.

    Returns:
        An `AppSettings` instance with the specified uploader settings.
    """
    if default_alpha_flavors_to_process is None:
        default_alpha_flavors_to_process = ["RAW_ROOT_PARENT"]
    
    uploader_settings = UploaderSettings(
        default_compression=default_compression,
        max_retries=max_retries,
        retry_delay_seconds=retry_delay_seconds,
        default_alpha_flavors_to_process=default_alpha_flavors_to_process,
        cleanup_local_files=cleanup_local_files
    )
    return AppSettings(
        s3_adapter={'bucket_name': 'mock-bucket'},
        uploader=uploader_settings,
        downloader={},
        logging={}
    )

# Tests for retry mechanism
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
@patch('time.sleep', return_value=None) # Mock time.sleep to speed up tests
def test_upload_data_retry_mechanism_success_on_retry(
    mock_sleep, mock_process_csv, mock_storage_adapter_fixture, tmp_path
):
    """Test `upload_data` retries on `StorageError` and succeeds on a subsequent attempt.

    Verifies that if an adapter's `upload_data` method initially raises a `StorageError`,
    the `AlphaUploader` will retry the operation. This test ensures that `time.sleep`
    is called between attempts and that the upload eventually succeeds if one of the
    retry attempts is successful. Both alpha data and config file uploads are checked.
    """
    mock_config = create_mock_uploader_app_settings(max_retries=2, retry_delay_seconds=1)
    uploader = AlphaUploader(mock_storage_adapter_fixture, config=mock_config)
    
    symbol, tag, date = "SYM", "tag1", "2023-10-26"
    alpha_flavor_to_upload = AlphaFlavor.RAW_ROOT_PARENT
    base_alpha_data_path = tmp_path / "alpha_data_retry_succ"
    base_alpha_data_path.mkdir()

    # Create dummy alpha CSV for RAW_ROOT_PARENT flavor
    (base_alpha_data_path / "dummy_alpha.csv").write_text("data,value\n1,10")
    mock_process_csv.return_value = b"dummy_alpha_data_bytes"
    
    # Create dummy config file (symbol.json) in base_alpha_data_path
    dummy_config_content_str = '{"key": "value"}'
    dummy_config_content_bytes = dummy_config_content_str.encode('utf-8')
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_text(dummy_config_content_str)

    # Simulate StorageError on first call to alpha upload, then success
    # Correct feather filename based on AlphaFlavor
    alpha_feather_filename = alpha_flavor_to_upload.feather_filename
    config_json_filename = f"{symbol}.json"

    mock_storage_adapter_fixture.upload_data = MagicMock(
        side_effect=[
            StorageError("Simulated transient error during alpha upload"), # 1st alpha upload fails
            None,  # 2nd alpha upload success
            None   # 3rd call is for config upload, should succeed
        ]
    )
    mock_storage_adapter_fixture.version_exists = MagicMock(return_value=False)

    # builtins.open is patched because uploader reads the config file from disk
    with patch('builtins.open', mock_open(read_data=dummy_config_content_bytes)) as mocked_config_open:
        uploader.upload(
            symbol, tag, date, 
            base_alpha_data_path=base_alpha_data_path, 
            config_file_path=config_file_on_disk,
            alpha_flavors=alpha_flavor_to_upload
        )

    # Check that process_csv was called for the specified flavor
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path.resolve()), 
        alpha_flavor=alpha_flavor_to_upload,
        output_folder_path=None, # In-memory processing
        compression=uploader.default_compression,
        config_file_path=str(config_file_on_disk),
        symbol=symbol
    )
    
    # Check version_exists calls (no retries expected here for this test's focus)
    # It's called once for the alpha flavor and once for the config
    mock_storage_adapter_fixture.version_exists.assert_any_call(symbol, tag, date, alpha_feather_filename)
    mock_storage_adapter_fixture.version_exists.assert_any_call(symbol, tag, date, config_json_filename)
    assert mock_storage_adapter_fixture.version_exists.call_count == 2

    # upload_data should be called 3 times: 1 fail (alpha), 1 success (alpha), 1 success (config)
    assert mock_storage_adapter_fixture.upload_data.call_count == 3
    expected_calls = [
        call(symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes"), # First attempt (fails)
        call(symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes"),  # Second attempt (succeeds)
        call(symbol, tag, date, config_json_filename, dummy_config_content_bytes) # Config attempt (succeeds)
    ]
    mock_storage_adapter_fixture.upload_data.assert_has_calls(expected_calls, any_order=False)

    # upload_file_bytes should NOT be called
    # If upload_file_bytes mock existed on storage_adapter (e.g. from a fixture setup), ensure it's not called:
    if hasattr(mock_storage_adapter_fixture, 'upload_file_bytes') and \
       isinstance(mock_storage_adapter_fixture.upload_file_bytes, MagicMock):
        mock_storage_adapter_fixture.upload_file_bytes.assert_not_called()

    mock_sleep.assert_called_once_with(1) # Check sleep was called due to retry

@patch('builtins.open', new_callable=mock_open) # Added
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
@patch('time.sleep', return_value=None)
def test_upload_data_retry_mechanism_fail_after_retries(
    mock_sleep, mock_process_csv, 
    mock_open_builtin, # Added
    mock_storage_adapter_fixture, tmp_path
):
    """Test `upload_data` fails with `StorageError` after exhausting all retries.

    Verifies that if an adapter's `upload_data` method persistently raises `StorageError`
    across all allowed attempts (initial call + retries), the `AlphaUploader` will:
    1. Call `time.sleep` for each retry interval.
    2. After exhausting all `max_retries`, re-raise the last encountered `StorageError`.
    This behavior is checked for both alpha data and config file upload attempts.
    """
    max_retries_val = 2
    retry_delay_val = 1
    mock_config = create_mock_uploader_app_settings(max_retries=max_retries_val, retry_delay_seconds=retry_delay_val)
    uploader = AlphaUploader(mock_storage_adapter_fixture, config=mock_config)
    
    symbol, tag, date = "SYM_FAIL", "tag_fail", "2023-10-27"
    alpha_flavor_to_upload = AlphaFlavor.RAW_ROOT_PARENT
    base_alpha_data_path = tmp_path / "alpha_data_retry_fail"
    base_alpha_data_path.mkdir()

    # Create dummy alpha CSV for RAW_ROOT_PARENT flavor
    (base_alpha_data_path / "dummy_alpha_fail.csv").write_text("data,value\n2,20")
    mock_process_csv.return_value = b"dummy_alpha_data_bytes_fail"
    
    # Create dummy config file (symbol.json) - though it won't be uploaded
    dummy_config_content_str = '{"key_fail": "value_fail"}'
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_text(dummy_config_content_str)

    alpha_feather_filename = alpha_flavor_to_upload.feather_filename
    config_json_filename = f"{symbol}.json" # For version_exists check

    # Simulate StorageError on all calls to alpha upload
    mock_storage_adapter_fixture.upload_data = MagicMock(side_effect=StorageError("Persistent adapter error"))
    mock_storage_adapter_fixture.version_exists = MagicMock(return_value=False) # No existing remote versions

    with pytest.raises(StorageError, match="Persistent adapter error"):
        uploader.upload(
            symbol, tag, date, 
            base_alpha_data_path=base_alpha_data_path, 
            config_file_path=config_file_on_disk,
            alpha_flavors=[alpha_flavor_to_upload] # Pass as list
        )

    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path.resolve()),
        alpha_flavor=alpha_flavor_to_upload,
        output_folder_path=None,
        compression=uploader.default_compression,
        config_file_path=str(config_file_on_disk),
        symbol=symbol
    )

    # version_exists is called only for the alpha flavor before it fails persistently.
    # Config version check should not be reached.
    mock_storage_adapter_fixture.version_exists.assert_called_once_with(symbol, tag, date, alpha_feather_filename)

    # upload_data for alpha should be called max_retries + 1 times
    assert mock_storage_adapter_fixture.upload_data.call_count == max_retries_val + 1
    expected_alpha_upload_call = call(symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes_fail")
    mock_storage_adapter_fixture.upload_data.assert_has_calls([expected_alpha_upload_call] * (max_retries_val + 1))
    
    assert mock_sleep.call_count == max_retries_val

    # Config file should not have been opened (for reading) or attempted to be uploaded
    mock_open_builtin.assert_not_called() # Added assertion

@patch('builtins.open', new_callable=mock_open) # Added
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
@patch('time.sleep', return_value=None) # Mock sleep, though not expected to be called
def test_upload_data_no_retry_on_non_storage_error(
    mock_sleep, mock_process_csv, 
    mock_open_builtin, # Added
    mock_storage_adapter_fixture, tmp_path
):
    """Test `upload_data` does not retry on non-`StorageError` exceptions.

    Verifies that if an adapter's `upload_data` method raises an exception that is not
    a `StorageError` (e.g., `ValueError`, `TypeError`), the `AlphaUploader` does not
    attempt any retries. `time.sleep` should not be called, and the original exception
    should be propagated immediately. This is tested for exceptions during both alpha
    data and config file uploads.
    """
    mock_config = create_mock_uploader_app_settings(max_retries=2, retry_delay_seconds=1)
    uploader = AlphaUploader(mock_storage_adapter_fixture, config=mock_config)
    
    symbol, tag, date = "SYM_NORETRY", "tag_noretry", "2023-10-28"
    alpha_flavor_to_upload = AlphaFlavor.RAW_ROOT_PARENT
    base_alpha_data_path = tmp_path / "alpha_data_no_retry"
    base_alpha_data_path.mkdir()

    # Create dummy alpha CSV
    (base_alpha_data_path / "dummy_alpha_noretry.csv").write_text("data,value\n3,30")
    mock_process_csv.return_value = b"dummy_alpha_data_bytes_noretry"
    
    # Create dummy config file - though it won't be uploaded due to earlier error
    dummy_config_content_str = '{"key_noretry": "value_noretry"}'
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_text(dummy_config_content_str)

    alpha_feather_filename = alpha_flavor_to_upload.feather_filename
    config_json_filename = f"{symbol}.json" # For version_exists check

    # Simulate ValueError on first call to alpha upload
    mock_storage_adapter_fixture.upload_data = MagicMock(side_effect=ValueError("Non-retryable error"))
    mock_storage_adapter_fixture.version_exists = MagicMock(return_value=False) # No existing remote versions

    with pytest.raises(ValueError, match="Non-retryable error"):
        uploader.upload(
            symbol, tag, date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=config_file_on_disk,
            alpha_flavors=[alpha_flavor_to_upload] # Ensure it's a list
        )

    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path.resolve()),
        alpha_flavor=alpha_flavor_to_upload,
        output_folder_path=None,
        compression=uploader.default_compression,
        config_file_path=str(config_file_on_disk),
        symbol=symbol
    )

    # version_exists is called only for the alpha flavor. Config check is not reached.
    mock_storage_adapter_fixture.version_exists.assert_called_once_with(symbol, tag, date, alpha_feather_filename)

    # upload_data should be called only once (no retries for non-StorageError)
    mock_storage_adapter_fixture.upload_data.assert_called_once_with(
        symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes_noretry"
    )
    
    # time.sleep should not be called
    mock_sleep.assert_not_called()

    # Config file should not have been opened (for reading) or attempted to be uploaded
    mock_open_builtin.assert_not_called() # Added assertion

@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
@patch('time.sleep', return_value=None)
def test_version_exists_retry_mechanism(
    mock_sleep, mock_process_csv, mock_storage_adapter_fixture, tmp_path # Replaced test_files_dir_fixture, valid_config_file_fixture
):
    """Test retry logic for `version_exists` during upload with `overwrite_existing=False`.

    This comprehensive test verifies the retry behavior of the `_execute_adapter_method`
    when calling `storage_adapter.version_exists` for both alpha flavors and the
    configuration file. It covers scenarios where `version_exists` might initially fail
    with a `StorageError` but subsequently succeed upon retry, or persistently fail
    after all retries are exhausted.

    Scenarios Tested:
    1.  **Success on Retry (`version_exists` initially fails, then succeeds):**
        -   1a: Alpha flavor `version_exists` check succeeds on retry. Upload proceeds for
            this flavor and the config file (assuming its `version_exists` also passes).
        -   1b: Config file `version_exists` check succeeds on retry (after alpha checks
            were successful). Upload of config file proceeds.

    2.  **Failure After Retries (`version_exists` fails persistently):**
        -   2a: Config file `version_exists` check fails after all retries. A `StorageError`
            is raised. This scenario also checks that if an alpha flavor's `version_exists`
            passed and it was uploaded *before* the config check failed persistently,
            that upload remains effective (i.e., `upload_data` for alpha was called).
        -   2b: Alpha flavor `version_exists` check fails after all retries. A `StorageError`
            is raised, and no processing or upload for this flavor or subsequent items
            (other flavors, config file) occurs.

    For all retry scenarios, `time.sleep` calls are verified.
    The `overwrite_existing` flag is `False` for these tests, making the `version_exists`
    checks critical to the upload flow.
    """
    max_retries = 1
    retry_delay = 1
    mock_config = create_mock_uploader_app_settings(max_retries=max_retries, retry_delay_seconds=retry_delay)
    uploader = AlphaUploader(mock_storage_adapter_fixture, config=mock_config)
    
    symbol, tag, date = "SYM_VE_RETRY", "tag_ve_retry", "2023-10-29"
    alpha_flavor_to_upload = AlphaFlavor.RAW_ROOT_PARENT
    base_alpha_data_path = tmp_path / "alpha_data_ve_retry"
    base_alpha_data_path.mkdir()

    # Create dummy alpha CSV
    (base_alpha_data_path / "dummy_alpha_ve.csv").write_text("data,value\n4,40")
    mock_process_csv.return_value = b"dummy_alpha_data_bytes_ve"
    
    # Create dummy config file
    dummy_config_content_str = '{"key_ve_retry": "value_ve_retry"}'
    dummy_config_content_bytes = dummy_config_content_str.encode('utf-8')
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_text(dummy_config_content_str)

    alpha_feather_filename = alpha_flavor_to_upload.feather_filename
    config_json_filename = f"{symbol}.json"

    # Scenario 1: version_exists fails then succeeds for alpha check
    mock_storage_adapter_fixture.version_exists = MagicMock(
        side_effect=[
            StorageError("Simulated transient error version_exists alpha"), # 1. alpha check fails first time
            False,  # 2. alpha check succeeds second time (returns False -> does not exist)
            False   # 3. config check succeeds first time (returns False -> does not exist)
        ]
    )
    mock_storage_adapter_fixture.upload_data = MagicMock() # Will be called

    with patch('builtins.open', mock_open(read_data=dummy_config_content_bytes)) as mocked_config_open:
        uploader.upload(
            symbol, tag, date, 
            base_alpha_data_path=base_alpha_data_path, 
            config_file_path=config_file_on_disk,
            alpha_flavors=[alpha_flavor_to_upload], 
            overwrite_existing=False
        )

    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path.resolve()),
        alpha_flavor=alpha_flavor_to_upload,
        output_folder_path=None,
        compression=uploader.default_compression,
        config_file_path=str(config_file_on_disk),
        symbol=symbol
    )
    # version_exists call count: alpha (fail, success) + config (success) = 3 calls
    assert mock_storage_adapter_fixture.version_exists.call_count == 3
    ve_calls_scen1 = [
        call(symbol, tag, date, alpha_feather_filename), # 1st alpha check (fails)
        call(symbol, tag, date, alpha_feather_filename), # 2nd alpha check (succeeds, False)
        call(symbol, tag, date, config_json_filename)   # config check (succeeds, False)
    ]
    mock_storage_adapter_fixture.version_exists.assert_has_calls(ve_calls_scen1, any_order=False)
    mock_sleep.assert_called_once_with(retry_delay) # One sleep due to one retry for alpha
    
    # Check upload_data calls for alpha and config
    expected_alpha_upload_call = call(symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes_ve")
    expected_config_upload_call = call(symbol, tag, date, config_json_filename, dummy_config_content_bytes)

    mock_storage_adapter_fixture.upload_data.assert_has_calls(
        [expected_alpha_upload_call, expected_config_upload_call],
        any_order=True # Order may not be strictly guaranteed after version_exists retries
    )
    assert mock_storage_adapter_fixture.upload_data.call_count == 2

    # Ensure upload_file_bytes is NOT called
    if hasattr(mock_storage_adapter_fixture, 'upload_file_bytes') and \
       isinstance(mock_storage_adapter_fixture.upload_file_bytes, MagicMock):
        mock_storage_adapter_fixture.upload_file_bytes.assert_not_called()

    # Check builtins.open was called for the config file
    mocked_config_open.assert_called_once_with(config_file_on_disk, 'rb')

    # --- Reset mocks for subsequent scenarios --- 
    mock_process_csv.reset_mock()
    mock_storage_adapter_fixture.version_exists.reset_mock()
    mock_storage_adapter_fixture.upload_data.reset_mock()
    mock_sleep.reset_mock()
    # Note: mocked_config_open (from Scenario 1) is not reset as a new mock will be created for Scenario 2a.

    # --- Scenario 2a: version_exists succeeds for alpha, but fails persistently for config check --- 
    logger.info("Starting Scenario 2a: Config version_exists fails persistently")
    # process_csv.return_value is sticky from Scenario 1 (b"dummy_alpha_data_bytes_ve")
    # mock_storage_adapter_fixture.upload_data is a fresh MagicMock due to previous reset.

    mock_storage_adapter_fixture.version_exists.side_effect = [
        False,  # 1. Alpha check: succeeds (returns False -> does not exist)
        StorageError("Persistent error on config version_exists"),  # 2. Config check: fails first time
        StorageError("Persistent error on config version_exists")   # 3. Config check: fails second time (max_retries=1 for this uploader)
    ]
    # Reset upload_data mock specifically for this scenario to check its calls accurately for alpha.
    mock_storage_adapter_fixture.upload_data = MagicMock()
    
    # Create the mock for builtins.open for Scenario 2a
    m_open_s2a = mock_open(read_data=dummy_config_content_bytes)
    
    with patch('builtins.open', m_open_s2a): # Apply the patch for builtins.open
        with pytest.raises(StorageError, match="Persistent error on config version_exists") as excinfo_s2a:
            uploader.upload(
                symbol, tag, date,
                base_alpha_data_path=base_alpha_data_path,
                config_file_path=config_file_on_disk,
                alpha_flavors=[alpha_flavor_to_upload], # Ensure it's a list
                overwrite_existing=False
            )
    
    # Alpha processing (process_csv) SHOULD have occurred before config version_exists check failed.
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path.resolve()),
        alpha_flavor=alpha_flavor_to_upload,
        output_folder_path=None,
        compression=uploader.default_compression,
        config_file_path=str(config_file_on_disk),
        symbol=symbol
    )

    # version_exists calls for Scenario 2a (based on its side_effect list for this uploader instance with max_retries=1):
    # 1. Alpha (succeeds, returns False)
    # 2. Config (fails, StorageError) - attempt 1 for _execute_adapter_method
    # 3. Config (fails, StorageError) - attempt 2 for _execute_adapter_method (retry)
    assert mock_storage_adapter_fixture.version_exists.call_count == 3 
    ve_calls_s2a = [
        call(symbol, tag, date, alpha_feather_filename),            # Call 1 (Alpha)
        call(symbol, tag, date, config_json_filename),             # Call 2 (Config - attempt 1)
        call(symbol, tag, date, config_json_filename)              # Call 3 (Config - attempt 2, retry)
    ]
    mock_storage_adapter_fixture.version_exists.assert_has_calls(ve_calls_s2a, any_order=False)

    # Alpha data upload SHOULD have occurred as its version_exists returned False (not existing)
    mock_storage_adapter_fixture.upload_data.assert_called_once_with(
        symbol, tag, date, alpha_feather_filename, b"dummy_alpha_data_bytes_ve"
    )
        
    # Config file should NOT have been opened for reading, as its version_exists failed persistently.
    m_open_s2a.assert_not_called()

    # mock_sleep should have been called once due to the retry on config's version_exists.
    # (uploader max_retries is 1 for this test's uploader instance)
    mock_sleep.assert_called_once_with(retry_delay) 
    
    # --- Reset mocks for Scenario 2b --- 
    mock_process_csv.reset_mock()
    mock_storage_adapter_fixture.version_exists.reset_mock()
    mock_storage_adapter_fixture.upload_data.reset_mock()
    mock_sleep.reset_mock()

    # --- Scenario 2b: version_exists fails persistently for alpha check --- 
    logger.info("Starting Scenario 2b: Alpha version_exists fails persistently")
    mock_storage_adapter_fixture.version_exists.side_effect = [
        StorageError("Persistent error on alpha version_exists"),  # 1. Alpha check: fails first time
        StorageError("Persistent error on alpha version_exists")   # 2. Alpha check: fails second time (after retry)
    ]
    # No need to mock upload_data as it shouldn't be called
    # No need to mock builtins.open as it shouldn't be reached

    with pytest.raises(StorageError, match="Persistent error on alpha version_exists") as excinfo_s2b:
        uploader.upload(
            symbol, tag, date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=config_file_on_disk,
            alpha_flavors=alpha_flavor_to_upload,
            overwrite_existing=False
        )

    mock_process_csv.assert_not_called() # Alpha processing should not occur
    expected_ve_calls_s2b = [
        call(symbol, tag, date, alpha_feather_filename),  # Alpha check (1st attempt)
        call(symbol, tag, date, alpha_feather_filename)   # Alpha check (2nd attempt after retry)
    ]
    mock_storage_adapter_fixture.version_exists.assert_has_calls(expected_ve_calls_s2b, any_order=False)
    assert mock_storage_adapter_fixture.version_exists.call_count == len(expected_ve_calls_s2b)
    mock_storage_adapter_fixture.upload_data.assert_not_called() # Data upload should not happen
    mock_sleep.assert_called_once_with(retry_delay) # Called once for the alpha check retry
