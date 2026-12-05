"""Test suite for successful upload scenarios of the AlphaUploader.

This module verifies the end-to-end success paths of the `AlphaUploader.upload` method.
It ensures that:
- When `overwrite_existing` is `False` and no data exists in storage, multiple alpha
  flavors and the configuration file are correctly processed and uploaded.
  This includes checking that `storage_adapter.version_exists` is called for all items
  and returns `False` before proceeding with the uploads.
- When `overwrite_existing` is `True`, multiple alpha flavors and the configuration
  file are processed and uploaded, regardless of whether data already exists.
  In this case, `storage_adapter.version_exists` should not be called.
- Mocked calls to `process_csv_folder_to_feather` and `storage_adapter.upload_data`
  are made with the expected parameters for all items.
"""
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call

from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.exceptions import StorageError, InputValidationError

# Fixtures like mock_storage_adapter_fixture, uploader_instance_fixture
# are assumed available via conftest.py or similar.

@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_successful_overwrite_false_no_existing(
    mock_process_csv, 
    uploader_instance_fixture, 
    mock_storage_adapter_fixture, 
    tmp_path # Using pytest's tmp_path fixture
):
    """Test successful upload of multiple alpha flavors and config file when `overwrite_existing=False` and no pre-existing data is found.

    Verifies that:
    - `storage_adapter.version_exists` is called for each specified alpha flavor and the
      config file, and all return `False` (indicating no existing data).
    - `process_csv_folder_to_feather` is called for each alpha flavor.
    - `storage_adapter.upload_data` is called to upload the processed data for each
      alpha flavor and the content of the config file.
    - The entire operation completes without errors.
    """
    test_symbol = "SYM"
    test_tag = "tag1"
    test_date = "2023-10-26" # Ensure YYYY-MM-DD format
    
    flavors_to_test = [AlphaFlavor.BASE, AlphaFlavor.RAW_ROOT_PARENT]
    dummy_flavor_data = {
        AlphaFlavor.BASE: b"dummy_base_alpha_data",
        AlphaFlavor.RAW_ROOT_PARENT: b"dummy_raw_root_parent_alpha_data"
    }
    mock_process_csv.side_effect = lambda main_input_folder_path, alpha_flavor, output_folder_path, compression, **kwargs: \
        dummy_flavor_data[alpha_flavor]

    mock_storage_adapter_fixture.version_exists = MagicMock(return_value=False) # Explicitly make it a MagicMock
    mock_storage_adapter_fixture.upload_data = MagicMock()
    mock_storage_adapter_fixture.upload_file_bytes = MagicMock() # Mock the new method

    # Setup base_alpha_data_path and dummy config file
    base_alpha_data_path = tmp_path / "base_data"
    base_alpha_data_path.mkdir()

    # Create dummy flavor subdirectories (not strictly necessary since process_csv_folder_to_feather is mocked,
    # but good for illustrating the expected structure if it were a real call)
    for flavor in flavors_to_test:
        flavor_dir = base_alpha_data_path / flavor.folder_name_suffix
        flavor_dir.mkdir(exist_ok=True) 
        # (In a real scenario, dummy CSVs would go here)

    dummy_config_filename = f"{test_symbol}.json"
    dummy_config_content = b'{"key": "config_value"}'
    config_file = base_alpha_data_path / dummy_config_filename
    config_file.write_bytes(dummy_config_content)

    uploader_instance_fixture.upload(
        symbol=test_symbol, 
        tag=test_tag, 
        date=test_date,
        base_alpha_data_path=base_alpha_data_path,
        config_file_path=config_file,
        alpha_flavors=flavors_to_test,
        overwrite_existing=False
    )

    # Assertions for process_csv_folder_to_feather
    expected_process_calls = []
    for flavor in flavors_to_test:
        kwargs = {}
        # Only add these for RAW_ROOT_PARENT or ROOT_PARENT
        if flavor.name in ["RAW_ROOT_PARENT", "ROOT_PARENT"]:
            kwargs["config_file_path"] = str(config_file)
            kwargs["symbol"] = test_symbol
        expected_process_calls.append(
            call(
                main_input_folder_path=str(base_alpha_data_path),
                alpha_flavor=flavor,
                output_folder_path=None,
                compression=uploader_instance_fixture.default_compression,
                **kwargs
            )
        )
    mock_process_csv.assert_has_calls(expected_process_calls, any_order=True)
    assert mock_process_csv.call_count == len(flavors_to_test)

    # Assertions for version_exists
    expected_version_exists_calls = []
    for flavor in flavors_to_test:
        expected_version_exists_calls.append(call(test_symbol, test_tag, test_date, flavor.feather_filename))
    expected_version_exists_calls.append(call(test_symbol, test_tag, test_date, dummy_config_filename))
    mock_storage_adapter_fixture.version_exists.assert_has_calls(expected_version_exists_calls, any_order=True)
    assert mock_storage_adapter_fixture.version_exists.call_count == len(flavors_to_test) + 1

    # Assertions for upload_data (all data: alpha flavors and config)
    all_expected_upload_calls = []
    for flavor in flavors_to_test:
        all_expected_upload_calls.append(
            call(test_symbol, test_tag, test_date, flavor.feather_filename, dummy_flavor_data[flavor])
        )
    all_expected_upload_calls.append(
        call(test_symbol, test_tag, test_date, dummy_config_filename, dummy_config_content)
    )
    mock_storage_adapter_fixture.upload_data.assert_has_calls(all_expected_upload_calls, any_order=True)
    assert mock_storage_adapter_fixture.upload_data.call_count == len(flavors_to_test) + 1

    # Ensure upload_file_bytes is NOT called anymore
    mock_storage_adapter_fixture.upload_file_bytes.assert_not_called()


@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_successful_overwrite_true(
    mock_process_csv, 
    uploader_instance_fixture, 
    mock_storage_adapter_fixture, 
    tmp_path # Using pytest's tmp_path fixture
):
    """Test successful upload of multiple alpha flavors and config file when `overwrite_existing=True`.

    Verifies that:
    - `storage_adapter.version_exists` is *not* called, as `overwrite_existing` is true.
    - `process_csv_folder_to_feather` is called for each alpha flavor.
    - `storage_adapter.upload_data` is called to upload the processed data for each
      alpha flavor and the content of the config file, effectively overwriting any
      pre-existing data in storage.
    - The entire operation completes without errors.
    """
    test_symbol = "SYM_OVERWRITE"
    test_tag = "tag_overwrite"
    test_date = "2023-11-01"
    
    flavors_to_test = [AlphaFlavor.ROOT_PARENT, AlphaFlavor.BASE] # Different set for variety
    dummy_flavor_data = {
        AlphaFlavor.ROOT_PARENT: b"dummy_root_parent_data_overwrite",
        AlphaFlavor.BASE: b"dummy_base_data_overwrite"
    }
    mock_process_csv.side_effect = lambda main_input_folder_path, alpha_flavor, output_folder_path, compression, **kwargs: \
        dummy_flavor_data[alpha_flavor]

    # version_exists should not be called when overwrite_existing is True
    mock_storage_adapter_fixture.version_exists = MagicMock()
    mock_storage_adapter_fixture.upload_data = MagicMock()
    mock_storage_adapter_fixture.upload_file_bytes = MagicMock() # Mock the new method

    base_alpha_data_path = tmp_path / "base_data_overwrite"
    base_alpha_data_path.mkdir()

    for flavor in flavors_to_test:
        flavor_dir = base_alpha_data_path / flavor.folder_name_suffix
        flavor_dir.mkdir(exist_ok=True)

    dummy_config_filename = f"{test_symbol}.json"
    dummy_config_content = b'{"key": "config_overwrite"}'
    config_file = base_alpha_data_path / dummy_config_filename
    config_file.write_bytes(dummy_config_content)

    uploader_instance_fixture.upload(
        symbol=test_symbol, 
        tag=test_tag, 
        date=test_date,
        base_alpha_data_path=base_alpha_data_path,
        config_file_path=config_file,
        alpha_flavors=flavors_to_test,
        overwrite_existing=True
    )

    # Assertions for process_csv_folder_to_feather
    expected_process_calls = []
    for flavor in flavors_to_test:
        kwargs = {}
        if flavor.name in ["RAW_ROOT_PARENT", "ROOT_PARENT"]:
            kwargs["config_file_path"] = str(config_file)
            kwargs["symbol"] = test_symbol
        expected_process_calls.append(
            call(
                main_input_folder_path=str(base_alpha_data_path),
                alpha_flavor=flavor,
                output_folder_path=None,
                compression=uploader_instance_fixture.default_compression,
                **kwargs
            )
        )
    mock_process_csv.assert_has_calls(expected_process_calls, any_order=True)
    assert mock_process_csv.call_count == len(flavors_to_test)

    # Assertions for version_exists (should not be called)
    mock_storage_adapter_fixture.version_exists.assert_not_called()

    # Assertions for upload_data (all data: alpha flavors and config)
    all_expected_upload_calls = []
    for flavor in flavors_to_test:
        all_expected_upload_calls.append(
            call(test_symbol, test_tag, test_date, flavor.feather_filename, dummy_flavor_data[flavor])
        )
    all_expected_upload_calls.append(
        call(test_symbol, test_tag, test_date, dummy_config_filename, dummy_config_content)
    )
    mock_storage_adapter_fixture.upload_data.assert_has_calls(all_expected_upload_calls, any_order=True)
    assert mock_storage_adapter_fixture.upload_data.call_count == len(flavors_to_test) + 1

    # Ensure upload_file_bytes is NOT called anymore
    mock_storage_adapter_fixture.upload_file_bytes.assert_not_called()
