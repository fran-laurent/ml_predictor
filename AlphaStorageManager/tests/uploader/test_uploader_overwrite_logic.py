"""Test suite for `AlphaUploader` overwrite logic.

This module verifies the behavior of the `AlphaUploader.upload` method
when the `overwrite_existing` parameter is set to `False`. It focuses on ensuring that:
-   When an alpha flavor already exists in storage, a warning is logged, and only that
    specific flavor's upload is skipped. Other non-existing flavors and the config
    file (if it doesn't exist) should still be processed and uploaded.
-   When the configuration file already exists in storage, a warning is logged, and the
    config file upload is skipped. Alpha flavors (if they don't exist) should still
    be processed and uploaded.
-   No `StorageError` is raised in these "skip" scenarios; the upload process attempts
    to continue with other items.
"""
import pytest
import re
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call

from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.exceptions import StorageError, InputValidationError

# Fixtures are assumed available via conftest

@patch('alpha_storage_manager.uploader.logger.warning')
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_skips_overwrite_false_alpha_exists(
    mock_process_csv, 
    mock_logger_warning, 
    uploader_instance_fixture, 
    mock_storage_adapter_fixture, 
    tmp_path
):
    """Test `upload` logs warning and skips an alpha flavor if it exists and `overwrite_existing=False`.

    Verifies that:
    - If a specific alpha flavor's Feather file is reported as existing by `version_exists`,
      a warning is logged for that flavor.
    - The `process_csv_folder_to_feather` and `upload_data` calls are skipped for that existing flavor.
    - Other alpha flavors that do not exist are processed and uploaded.
    - The configuration file (if it doesn't exist) is also uploaded.
    - No `StorageError` is raised.
    """
    test_symbol = "SYM_ALPHA_EXISTS"
    test_tag = "tag_ae"
    test_date = "2023-11-05"

    flavors_to_test = [AlphaFlavor.BASE, AlphaFlavor.RAW_ROOT_PARENT]
    existing_flavor = AlphaFlavor.BASE # This is the flavor that will be reported as existing
    non_existing_flavor = AlphaFlavor.RAW_ROOT_PARENT

    mock_process_csv.return_value = b'mocked_feather_data_non_existing_flavor'
    config_file_content = b'{"key": "value"}'

    def version_exists_side_effect(symbol, tag, date, object_name):
        if object_name == existing_flavor.feather_filename:
            return True
        return False # For non_existing_flavor and config_file
    mock_storage_adapter_fixture.version_exists = MagicMock(side_effect=version_exists_side_effect)
    mock_storage_adapter_fixture.upload_data = MagicMock()

    # Setup base_alpha_data_path and dummy config file
    base_alpha_data_path = tmp_path / "base_data_alpha_exists"
    base_alpha_data_path.mkdir()

    # Create subdirectories for flavors (process_csv_folder_to_feather is mocked, so actual CSVs not needed here)
    (base_alpha_data_path / existing_flavor.value[0]).mkdir(exist_ok=True)
    (base_alpha_data_path / non_existing_flavor.value[0]).mkdir(exist_ok=True)
    
    dummy_config_filename = f"{test_symbol}.json"
    config_file_path = base_alpha_data_path / dummy_config_filename
    config_file_path.write_bytes(config_file_content)

    # Call the upload method - it should not raise StorageError
    uploader_instance_fixture.upload(
        symbol=test_symbol, 
        tag=test_tag, 
        date=test_date,
        base_alpha_data_path=base_alpha_data_path,
        config_file_path=config_file_path,
        alpha_flavors=flavors_to_test,
        overwrite_existing=False
    )
    
    # Assert logger.warning was called for the existing flavor
    expected_warning_msg = (
        f"Alpha data for flavor '{existing_flavor.name}' ({existing_flavor.feather_filename}) already exists for "
        f"{test_symbol}/{test_tag}/{test_date} and overwrite_existing is False. Skipping upload for this flavor."
    )
    mock_logger_warning.assert_called_once_with(expected_warning_msg)

    # Assert process_csv was called only for the non-existing flavor
    mock_process_csv.assert_called_once_with(
        main_input_folder_path=str(base_alpha_data_path),
        alpha_flavor=non_existing_flavor,
        output_folder_path=None,
        compression=uploader_instance_fixture.default_compression,
        config_file_path=str(base_alpha_data_path / f"{test_symbol}.json"),
        symbol=test_symbol
    )
    
    # Assert version_exists calls
    expected_ve_calls = [
        call(test_symbol, test_tag, test_date, existing_flavor.feather_filename), # Returns True
        call(test_symbol, test_tag, test_date, non_existing_flavor.feather_filename), # Returns False
        call(test_symbol, test_tag, test_date, dummy_config_filename) # Returns False for config
    ]
    mock_storage_adapter_fixture.version_exists.assert_has_calls(expected_ve_calls, any_order=False)
    assert mock_storage_adapter_fixture.version_exists.call_count == len(expected_ve_calls)

    # Assert upload_data was called for non-existing flavor and config
    expected_upload_calls = [
        call(test_symbol, test_tag, test_date, non_existing_flavor.feather_filename, mock_process_csv.return_value),
        call(test_symbol, test_tag, test_date, dummy_config_filename, config_file_content)
    ]
    mock_storage_adapter_fixture.upload_data.assert_has_calls(expected_upload_calls, any_order=False)
    assert mock_storage_adapter_fixture.upload_data.call_count == len(expected_upload_calls)


@patch('alpha_storage_manager.uploader.logger.warning')
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_skips_overwrite_false_config_exists(
    mock_process_csv, 
    mock_logger_warning, 
    uploader_instance_fixture, 
    mock_storage_adapter_fixture, 
    tmp_path
):
    """Test `upload` logs warning and skips config file if it exists and `overwrite_existing=False`.

    Verifies that:
    - If the configuration file is reported as existing by `version_exists`,
      a warning is logged for the config file.
    - The upload of the configuration file is skipped.
    - All alpha flavors (that do not already exist) are processed and uploaded.
    - No `StorageError` is raised.
    """
    test_symbol = "SYM_CONF_EXISTS"
    test_tag = "tag_ce"
    test_date = "2023-11-06"

    flavors_to_test = [AlphaFlavor.RAW_ROOT_PARENT, AlphaFlavor.ROOT_PARENT]
    dummy_config_filename = f"{test_symbol}.json"
    mock_process_csv.return_value = b'mocked_feather_data'
    config_file_content_local = b'{"key": "local_config_data"}' # Content of local file

    def version_exists_side_effect(symbol, tag, date, object_name):
        if object_name == dummy_config_filename:
            return True # Config file exists in storage
        return False # Flavor feather files don't exist
    mock_storage_adapter_fixture.version_exists = MagicMock(side_effect=version_exists_side_effect)
    mock_storage_adapter_fixture.upload_data = MagicMock()

    # Setup base_alpha_data_path and dummy config file
    base_alpha_data_path = tmp_path / "base_data_config_exists"
    base_alpha_data_path.mkdir()

    for flavor in flavors_to_test:
        # For RAW_ROOT_PARENT, process_csv_folder_to_feather looks directly in base_alpha_data_path.
        # For other flavors, it looks in a subdirectory named after flavor.value[0].
        # The mock doesn't care about actual files, but setup dirs for conceptual consistency.
        if flavor != AlphaFlavor.RAW_ROOT_PARENT:
            (base_alpha_data_path / flavor.value[0]).mkdir(exist_ok=True)
    
    config_file_path = base_alpha_data_path / dummy_config_filename
    config_file_path.write_bytes(config_file_content_local)

    # Call the upload method - it should not raise StorageError
    uploader_instance_fixture.upload(
        symbol=test_symbol, 
        tag=test_tag, 
        date=test_date,
        base_alpha_data_path=base_alpha_data_path,
        config_file_path=config_file_path,
        alpha_flavors=flavors_to_test,
        overwrite_existing=False
    )

    # Assert logger.warning was called for the existing config file
    expected_warning_msg = (
        f"Configuration file '{dummy_config_filename}' already exists for "
        f"{test_symbol}/{test_tag}/{test_date} and overwrite_existing is False. Skipping upload of config file."
    )
    mock_logger_warning.assert_called_once_with(expected_warning_msg)

    # Assert process_csv was called for all flavors
    expected_process_calls = []
    for flavor in flavors_to_test:
        expected_process_calls.append(call(
            main_input_folder_path=str(base_alpha_data_path),
            alpha_flavor=flavor,
            output_folder_path=None,
            compression=uploader_instance_fixture.default_compression,
            config_file_path=str(base_alpha_data_path / f"{test_symbol}.json"),
            symbol=test_symbol
        ))
    mock_process_csv.assert_has_calls(expected_process_calls, any_order=True) # Order might not matter if parallelizable
    assert mock_process_csv.call_count == len(flavors_to_test)

    # Assert version_exists calls
    expected_ve_calls = []
    for flavor in flavors_to_test:
        expected_ve_calls.append(call(test_symbol, test_tag, test_date, flavor.feather_filename))
    expected_ve_calls.append(call(test_symbol, test_tag, test_date, dummy_config_filename)) # Config check after flavors
    
    mock_storage_adapter_fixture.version_exists.assert_has_calls(expected_ve_calls, any_order=False)
    assert mock_storage_adapter_fixture.version_exists.call_count == len(expected_ve_calls)
    
    # Assert upload_data was called for all flavors, but NOT for config
    expected_upload_calls = []
    for i, flavor in enumerate(flavors_to_test):
        # If mock_process_csv.side_effect is a list of return values, use mock_process_csv.return_value[i]
        # For a single return value, it's fine.
        expected_upload_calls.append(call(test_symbol, test_tag, test_date, flavor.feather_filename, mock_process_csv.return_value))
    
    mock_storage_adapter_fixture.upload_data.assert_has_calls(expected_upload_calls, any_order=True) # Order might not matter
    assert mock_storage_adapter_fixture.upload_data.call_count == len(flavors_to_test)
