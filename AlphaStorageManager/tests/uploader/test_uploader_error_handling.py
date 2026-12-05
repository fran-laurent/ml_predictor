"""Test suite for error handling in the AlphaUploader.

This module focuses on verifying that the `AlphaUploader.upload` method correctly
handles various error conditions, such as:
- Errors during the alpha data processing stage (e.g., CSV to Feather conversion).
- Errors during configuration file reading.
- Errors (like StorageError) raised by the storage adapter during upload operations
  for both alpha data and configuration files, including retry logic.

The tests ensure that appropriate exceptions (`StorageError`, `InputValidationError`) are
raised with informative messages and that error propagation is handled as expected.
"""
import pytest
import re
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call

from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.exceptions import StorageError, InputValidationError

# Fixtures are assumed available via conftest

@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather', side_effect=ValueError("CSV processing failed"))
def test_upload_handles_process_csv_folder_value_error(
    mock_process_csv, uploader_instance_fixture, tmp_path
):
    """Test that `upload` correctly handles `ValueError` from `process_csv_folder_to_feather`.

    Ensures that a `ValueError` during alpha data processing is caught and re-raised
    as a `StorageError` with a descriptive message, including the original error detail.
    """
    symbol, tag, date = "TEST_VE", "v1", "2023-01-01"
    base_alpha_data_path = tmp_path / "alpha_data_ve"
    base_alpha_data_path.mkdir()
    # Create a dummy config file so this part doesn't fail first
    (base_alpha_data_path / f"{symbol}.json").write_text("{}")

    uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False)

    original_error_message = "CSV processing failed"
    # Construct the expected path that would be passed to process_csv_folder_to_feather
    # For RAW_ROOT_PARENT, it's just the base_alpha_data_path itself.
    expected_input_folder_for_flavor = base_alpha_data_path
    expected_msg_pattern = re.escape(
        f"Error processing alpha CSV folder for flavor {AlphaFlavor.RAW_ROOT_PARENT.name} ({symbol}/{tag}/{date}): Invalid data or format. Detail: {original_error_message}"
    )

    with pytest.raises(StorageError, match=expected_msg_pattern):
        uploader_instance_fixture.upload(
            symbol, tag, date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=str(base_alpha_data_path / f"{symbol}.json"),
            alpha_flavors=[AlphaFlavor.RAW_ROOT_PARENT] # Explicitly pass as a list
        )
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path),
        alpha_flavor=AlphaFlavor.RAW_ROOT_PARENT,
        output_folder_path=None, 
        compression=uploader_instance_fixture.default_compression,
        config_file_path=str(base_alpha_data_path / f"{symbol}.json"),
        symbol=symbol
    )


@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather', side_effect=FileNotFoundError("Required alpha files missing"))
def test_upload_handles_process_csv_folder_file_not_found(
    mock_process_csv, uploader_instance_fixture, tmp_path
):
    """Test that `upload` correctly handles `FileNotFoundError` from `process_csv_folder_to_feather`.

    Ensures that a `FileNotFoundError` during alpha data processing is caught and re-raised
    as a `StorageError` with a descriptive message, including the original error detail.
    """
    symbol, tag, date = "TEST_FNF", "v1", "2023-01-02"
    base_alpha_data_path = tmp_path / "alpha_data_fnf"
    base_alpha_data_path.mkdir()
    (base_alpha_data_path / f"{symbol}.json").write_text("{}")
    uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False)

    original_error_message = "Required alpha files missing"
    expected_input_folder_for_flavor = base_alpha_data_path
    expected_msg_pattern = re.escape(
        f"Error processing alpha CSV folder for flavor {AlphaFlavor.RAW_ROOT_PARENT.name} ({symbol}/{tag}/{date}): Path not found. Detail: {original_error_message}"
    )

    with pytest.raises(StorageError, match=expected_msg_pattern):
        uploader_instance_fixture.upload(
            symbol, tag, date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=str(base_alpha_data_path / f"{symbol}.json"),
            alpha_flavors=[AlphaFlavor.RAW_ROOT_PARENT] # Explicitly pass as a list
        )
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path),
        alpha_flavor=AlphaFlavor.RAW_ROOT_PARENT,
        output_folder_path=None, 
        compression=uploader_instance_fixture.default_compression,
        config_file_path=str(base_alpha_data_path / f"{symbol}.json"),
        symbol=symbol
    )


@patch('builtins.open', side_effect=IOError("Cannot read config file"))
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather') # Added
def test_upload_handles_config_read_ioerror(
    mock_process_csv, mock_open_builtin, uploader_instance_fixture, tmp_path
):
    """Test that `upload` correctly handles `IOError` when reading the config file.

    Ensures that an `IOError` encountered while attempting to open and read the
    configuration file is caught and re-raised as a `StorageError` with a
    descriptive message.
    """
    symbol, tag, date = "TEST_IOE", "v1", "2023-01-03"
    base_alpha_data_path = tmp_path / "alpha_data_ioe"
    base_alpha_data_path.mkdir()

    # Alpha processing needs to succeed for config processing to be attempted
    mock_process_csv.return_value = b"dummy_alpha_bytes"
    uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False)

    # The config file must exist on disk for 'builtins.open' to be called on it
    # The mocked 'builtins.open' will then raise IOError upon read attempt.
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_text('{"key": "value"}') # Content doesn't matter as open will fail

    original_error_message = "Cannot read config file"
    expected_msg_pattern = re.escape(
        f"Failed to upload configuration file {config_file_on_disk.name}: {original_error_message}"
    )

    with pytest.raises(StorageError, match=expected_msg_pattern):
        uploader_instance_fixture.upload(
            symbol, tag, date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=config_file_on_disk,
            alpha_flavors=[AlphaFlavor.RAW_ROOT_PARENT]
        )
    
    # Ensure alpha processing was attempted
    mock_process_csv.assert_called_once()
    # Ensure builtins.open was called for the config file which then raised the error
    mock_open_builtin.assert_called_once_with(config_file_on_disk.resolve(), 'rb')


@patch('builtins.open', new_callable=mock_open)
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_handles_storage_adapter_error_on_alpha_upload(
    mock_process_csv, 
    mock_open_builtin, # For config, should not be called
    uploader_instance_fixture, 
    tmp_path
):
    """Test `upload` handles `StorageError` from adapter during alpha data upload for a flavor.

    This test verifies that if the storage adapter's `upload_data` method raises a
    `StorageError` during an attempt to upload a specific alpha flavor's data,
    the error is retried according to the uploader's configuration.
    If the error persists after all retries, the original `StorageError` from the
    adapter is propagated. The upload of subsequent flavors or the config file for
    the version might be affected or skipped as a result of this critical failure for one flavor.
    """
    symbol, tag, date = "SYM_ALPHA_UP_ERR", "tag_aue", "2023-11-13"
    
    # We'll use two flavors, one will fail, one will not be reached.
    failing_flavor = AlphaFlavor.BASE
    non_failing_flavor_not_reached = AlphaFlavor.RAW_ROOT_PARENT # Should not be processed
    flavors_to_attempt = [failing_flavor, non_failing_flavor_not_reached]

    dummy_alpha_content_failing = b"alpha_data_for_base_flavor_upload_error"

    base_alpha_data_path = tmp_path / "alpha_upload_err_path"
    base_alpha_data_path.mkdir()
    # Create directories for process_csv_folder_to_feather to be 'called' on
    (base_alpha_data_path / failing_flavor.value[0]).mkdir(exist_ok=True)
    (base_alpha_data_path / non_failing_flavor_not_reached.value[0]).mkdir(exist_ok=True)
    
    config_file_path = tmp_path / f"{symbol}.json" # Path for config
    config_file_path.write_bytes(b'{"config": "data"}') # Content doesn't matter as open is mocked

    # mock_process_csv should only be called for the failing_flavor
    mock_process_csv.return_value = dummy_alpha_content_failing 
    
    uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False) # Assume nothing exists
    
    alpha_error_message = "Adapter alpha_upload_failed_for_BASE"
    alpha_object_name_to_fail = failing_flavor.feather_filename

    def upload_data_side_effect(s, t, d, object_name, data_bytes):
        if object_name == alpha_object_name_to_fail:
            raise StorageError(alpha_error_message) # Fail for the specific alpha flavor
        return None # Simulate success for any other call (should not happen for other flavors/config)

    uploader_instance_fixture.storage_adapter.upload_data = MagicMock(side_effect=upload_data_side_effect)

    # The actual raised error will be the one from the mock: StorageError(alpha_error_message)
    # We will check the log separately if needed, but pytest.raises checks the raised exception.
    with pytest.raises(StorageError, match=re.escape(alpha_error_message)):
        uploader_instance_fixture.upload(
            symbol, tag, date, 
            base_alpha_data_path=base_alpha_data_path, 
            config_file_path=config_file_path,
            alpha_flavors=flavors_to_attempt
        )

    # process_csv should have been called only for the failing_flavor
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path),
        alpha_flavor=failing_flavor,
        output_folder_path=None,
        compression=uploader_instance_fixture.default_compression
    )
    
    # version_exists should have been called for the failing_flavor (returns False)
    uploader_instance_fixture.storage_adapter.version_exists.assert_called_once_with(
        symbol, tag, date, failing_flavor.feather_filename
    )

    # storage_adapter.upload_data should have been called max_retries + 1 times for the failing flavor
    expected_alpha_upload_calls = [
        call(symbol, tag, date, alpha_object_name_to_fail, dummy_alpha_content_failing)
    ] * (uploader_instance_fixture.max_retries + 1)
    
    assert uploader_instance_fixture.storage_adapter.upload_data.call_count == (uploader_instance_fixture.max_retries + 1)
    uploader_instance_fixture.storage_adapter.upload_data.assert_has_calls(expected_alpha_upload_calls, any_order=False)

    # Config file should not have been opened or attempted to be uploaded
    mock_open_builtin.assert_not_called()


@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_handles_storage_adapter_error_on_config_upload(
    mock_process_csv, uploader_instance_fixture, tmp_path
):
    """Test `upload` handles `StorageError` from adapter when uploading config data.

    This test verifies that if the storage adapter's `upload_data` method raises a
    `StorageError` during the configuration file upload, the error is retried.
    If the error persists after all retries, the `StorageError` (potentially wrapped
    or the original from the adapter) is propagated from the `upload` method.
    This assumes alpha flavor(s) were uploaded successfully before the config upload failed.
    """
    symbol, tag, date = "SYM_CFG_UP_ERR", "tag_cue", "2023-11-14"
    flavors_to_upload = [AlphaFlavor.BASE]
    dummy_alpha_content = b"alpha_data_for_config_upload_error"
    dummy_config_content_bytes = b'{"key": "value_for_cfg_upload_err"}'

    base_alpha_data_path = tmp_path / "config_upload_err_path"
    base_alpha_data_path.mkdir()
    (base_alpha_data_path / flavors_to_upload[0].folder_name_suffix).mkdir(exist_ok=True)
    
    config_file_on_disk = base_alpha_data_path / f"{symbol}.json"
    config_file_on_disk.write_bytes(dummy_config_content_bytes) # Uploader will read this via mocked open

    mock_process_csv.return_value = dummy_alpha_content
    uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False)
    
    config_error_message = "Adapter config upload failed deliberately"
    config_object_name = f"{symbol}.json"

    def upload_data_side_effect(s, t, d, object_name, data_bytes):
        if object_name == config_object_name:
            raise StorageError(config_error_message)
        # Otherwise, simulate successful alpha upload (no return needed for void method)
        return None

    uploader_instance_fixture.storage_adapter.upload_data = MagicMock(side_effect=upload_data_side_effect)

    # We mock builtins.open because the uploader reads the config file from disk before uploading
    expected_final_error_message = f"Failed to upload configuration file {config_object_name}: {config_error_message}"
    with patch('builtins.open', mock_open(read_data=dummy_config_content_bytes)) as mocked_file_open, \
         pytest.raises(StorageError, match=re.escape(expected_final_error_message)):
        uploader_instance_fixture.upload(
            symbol, tag, date, 
            base_alpha_data_path=base_alpha_data_path, 
            config_file_path=config_file_on_disk, # Added
            alpha_flavors=flavors_to_upload
        )

    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path),
        alpha_flavor=flavors_to_upload[0],
        output_folder_path=None,
        compression=uploader_instance_fixture.default_compression
    )

    expected_version_exists_calls = [
        call(symbol, tag, date, flavors_to_upload[0].feather_filename),
        call(symbol, tag, date, f"{symbol}.json")
    ]
    uploader_instance_fixture.storage_adapter.version_exists.assert_has_calls(expected_version_exists_calls, any_order=False)
    assert uploader_instance_fixture.storage_adapter.version_exists.call_count == 2
    
    mocked_file_open.assert_called_once_with(config_file_on_disk.resolve(), 'rb')

    # Check calls to upload_data
    # Alpha upload call (should succeed)
    expected_alpha_call = call(symbol, tag, date, flavors_to_upload[0].feather_filename, dummy_alpha_content)
    # Config upload calls (should fail and be retried)
    expected_config_calls = [
        call(symbol, tag, date, config_object_name, dummy_config_content_bytes)
    ] * (uploader_instance_fixture.max_retries + 1)

    all_expected_calls = [expected_alpha_call] + expected_config_calls
    uploader_instance_fixture.storage_adapter.upload_data.assert_has_calls(all_expected_calls, any_order=False) # Order matters here due to retry logic on the specific failing call
    assert uploader_instance_fixture.storage_adapter.upload_data.call_count == 1 + (uploader_instance_fixture.max_retries + 1)

    # upload_file_bytes should not be called
    # If upload_file_bytes mock existed on storage_adapter (e.g. from a fixture setup), ensure it's not called:
    if hasattr(uploader_instance_fixture.storage_adapter, 'upload_file_bytes') and \
       isinstance(uploader_instance_fixture.storage_adapter.upload_file_bytes, MagicMock):
        uploader_instance_fixture.storage_adapter.upload_file_bytes.assert_not_called()
