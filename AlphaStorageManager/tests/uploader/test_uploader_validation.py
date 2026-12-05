"""Test suite for input validation within the AlphaUploader class.

This module thoroughly tests the validation logic of `AlphaUploader`, ensuring that
it correctly handles various input scenarios and raises `InputValidationError`
for invalid inputs. It covers:
- Validation of file and folder paths using helper methods `_validate_folder_path`
  and `_validate_file_path` (checking for existence, correct type).
- Validation of core metadata inputs to the `upload` method like `symbol`, `tag`,
  and `date` (type checks, format validation for date, non-empty checks).
- Validation of path arguments to the `upload` method, such as `base_alpha_data_path`
  and `config_file_path`, ensuring they exist and are of the correct type.
"""
import pytest
import re
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call

from alpha_storage_manager.core.exceptions import InputValidationError, StorageError
from alpha_storage_manager.core.enums import AlphaFlavor

# These tests use fixtures defined in conftest.py: 
# uploader_instance_fixture, test_files_dir_fixture, valid_config_file_fixture, 
# valid_alpha_file_fixture, test_dir_in_test_files_fixture

# Helper method validation tests
def test_validate_folder_path_valid(uploader_instance_fixture, test_files_dir_fixture):
    """Test `_validate_folder_path` with a valid directory path.

    Ensures the method returns the resolved absolute path for a directory that exists.
    """
    validated_path = uploader_instance_fixture._validate_folder_path(test_files_dir_fixture, "test_folder")
    assert validated_path == test_files_dir_fixture.resolve()

def test_validate_folder_path_not_found(uploader_instance_fixture, tmp_path):
    """Test `_validate_folder_path` with a non-existent directory path.

    Ensures `InputValidationError` is raised with a specific message when the
    provided path does not exist.
    """
    non_existent = tmp_path / "non_existent_folder"
    with pytest.raises(InputValidationError, match=f"Test_folder path does not exist: {re.escape(str(non_existent.resolve()))}"):
        uploader_instance_fixture._validate_folder_path(non_existent, "test_folder")

def test_validate_folder_path_is_file(uploader_instance_fixture, valid_config_file_fixture):
    """Test `_validate_folder_path` with a path that points to a file.

    Ensures `InputValidationError` is raised with a specific message when the
    provided path is a file, not a directory.
    """
    with pytest.raises(InputValidationError, match=f"Test_folder path is not a directory: {re.escape(str(valid_config_file_fixture.resolve()))}"):
        uploader_instance_fixture._validate_folder_path(valid_config_file_fixture, "test_folder")

def test_validate_file_path_valid(uploader_instance_fixture, valid_config_file_fixture):
    """Test `_validate_file_path` with a valid file path.

    Ensures the method returns the resolved absolute path for a file that exists.
    """
    validated_path = uploader_instance_fixture._validate_file_path(valid_config_file_fixture, "config_file")
    assert validated_path == valid_config_file_fixture.resolve()

def test_validate_file_path_not_found(uploader_instance_fixture, tmp_path):
    """Test `_validate_file_path` with a non-existent file path.

    Ensures `InputValidationError` is raised with a specific message when the
    provided file path does not exist.
    """
    non_existent_file = tmp_path / "non_existent_file.cfg"
    with pytest.raises(InputValidationError, match=f"Test_file path does not exist: {re.escape(str(non_existent_file.resolve()))}"):
        uploader_instance_fixture._validate_file_path(non_existent_file, "test_file")

def test_validate_file_path_is_directory(uploader_instance_fixture, test_files_dir_fixture):
    """Test `_validate_file_path` with a path that points to a directory.

    Ensures `InputValidationError` is raised with a specific message when the
    provided path is a directory, not a file.
    """
    with pytest.raises(InputValidationError, match=f"Test_file path is not a file: {re.escape(str(test_files_dir_fixture.resolve()))}"):
        uploader_instance_fixture._validate_file_path(test_files_dir_fixture, "test_file")

# Upload method input validation tests
@patch('alpha_storage_manager.uploader.process_csv_folder_to_feather')
def test_upload_input_validation_success_path_checks(mock_process_csv_folder, uploader_instance_fixture, test_files_dir_fixture):
    """Test successful high-level input validation within the `upload` method.

    This test verifies the overall flow when initial input type/format and path validations
    (mocked to succeed) pass. It ensures that the uploader then proceeds to attempt
    data processing (`process_csv_folder_to_feather`) and interacts with the storage
    adapter (`version_exists`, `upload_data`), indicating that the primary validation
    gates were passed.
    """
    # _validate_file_path is no longer explicitly called by upload for a config_file_path argument.
    # It is called internally when the uploader derives a config path on disk and validates it.
    with patch.object(uploader_instance_fixture, '_validate_folder_path') as mock_validate_folder, \
         patch.object(uploader_instance_fixture, '_validate_input_types_and_formats') as mock_validate_types:

        def validate_folder_side_effect(path_to_validate, description):
            # Simulate successful validation by returning the resolved path
            return Path(path_to_validate).resolve()

        mock_validate_folder.side_effect = validate_folder_side_effect

        uploader_instance_fixture.storage_adapter.version_exists = MagicMock(return_value=False)
        uploader_instance_fixture.storage_adapter.upload_data = MagicMock()
        uploader_instance_fixture.storage_adapter.upload_file_bytes = MagicMock()
        mock_process_csv_folder.return_value = b"dummy_feather_data"

        symbol, tag, date = "TEST", "v1", "2023-01-01"

        # Create a dummy config file that the uploader expects to find
        dummy_config_content = '{"key": "value"}'
        config_file_path = test_files_dir_fixture / f"{symbol}.json"
        config_file_path.write_text(dummy_config_content)

        # Mock builtins.open to handle the reading of the dummy config file
        m_open = mock_open(read_data=dummy_config_content.encode('utf-8'))
        with patch('builtins.open', m_open):
            uploader_instance_fixture.upload(
                symbol, tag, date,
                base_alpha_data_path=test_files_dir_fixture,
                config_file_path=config_file_path,
                alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
            )

        # Assert that _validate_folder_path was called for base_alpha_data_path
        mock_validate_folder.assert_any_call(test_files_dir_fixture, "base alpha data")
        # Assert that _validate_input_types_and_formats was called
        mock_validate_types.assert_called_once_with(symbol, tag, date)

        # Assert that process_csv_folder_to_feather was called correctly
        mock_process_csv_folder.assert_called_once_with(
            main_input_folder_path=str(test_files_dir_fixture.resolve()),
            alpha_flavor=AlphaFlavor.RAW_ROOT_PARENT,
            output_folder_path=None,
            compression=uploader_instance_fixture.default_compression,
            config_file_path=str(config_file_path),
            symbol=symbol
        )

        # Assert version_exists was called for both alpha and config
        expected_alpha_object_name = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
        expected_config_object_name = f"{symbol}.json"
        expected_version_exists_calls = [
            call(symbol, tag, date, expected_alpha_object_name),
            call(symbol, tag, date, expected_config_object_name)
        ]
        uploader_instance_fixture.storage_adapter.version_exists.assert_has_calls(expected_version_exists_calls, any_order=False)

        # Assert upload_data was called for both alpha and config data
        expected_alpha_upload_call = call(symbol, tag, date, expected_alpha_object_name, b"dummy_feather_data")
        expected_config_upload_call = call(symbol, tag, date, expected_config_object_name, dummy_config_content.encode('utf-8'))
        
        uploader_instance_fixture.storage_adapter.upload_data.assert_has_calls(
            [expected_alpha_upload_call, expected_config_upload_call],
            any_order=True 
        )
        assert uploader_instance_fixture.storage_adapter.upload_data.call_count == 2

        # Ensure upload_file_bytes is NOT called anymore
        uploader_instance_fixture.storage_adapter.upload_file_bytes.assert_not_called()
        
        # Assert builtins.open was called to read the config file
        m_open.assert_called_once_with(config_file_path.resolve(), 'rb')

def test_upload_invalid_symbol_type(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for a non-string `symbol`.

    Verifies that providing a non-string type (e.g., an integer) for the `symbol`
    parameter results in an `InputValidationError` with a message indicating
    the type mismatch for 'Symbol'.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(TypeError, match="Symbol, tag, and date must be strings. Date must be YYYY-MM-DD."):
        uploader_instance_fixture.upload(
            123, "v1", "2023-01-01", 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_invalid_tag_type(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for a non-string `tag`.

    Verifies that providing a non-string type (e.g., an integer) for the `tag`
    parameter results in an `InputValidationError` with a message indicating
    the type mismatch for 'Tag'.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(TypeError, match="Symbol, tag, and date must be strings. Date must be YYYY-MM-DD."):
        uploader_instance_fixture.upload(
            "TEST", 123, "2023-01-01", 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_invalid_date_type(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for a non-string `date`.

    Verifies that providing a non-string type (e.g., an integer) for the `date`
    parameter results in an `InputValidationError` with a message indicating
    the type mismatch for 'Date'.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(TypeError, match="Symbol, tag, and date must be strings. Date must be YYYY-MM-DD."):
        uploader_instance_fixture.upload(
            "TEST", "v1", 20230101, 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_invalid_date_format(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for an invalid `date` string format.

    Verifies that providing a `date` string that does not conform to the 'YYYY-MM-DD'
    format results in an `InputValidationError` with a message indicating the
    expected format.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(InputValidationError, match="Invalid date format: '23-01-01'. Expected YYYY-MM-DD."):
        uploader_instance_fixture.upload(
            "TEST", "v1", "23-01-01", 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_empty_symbol(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for an empty `symbol` string.

    Verifies that providing an empty string for the `symbol` parameter results
    in an `InputValidationError` with a message stating that the symbol cannot be empty.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(InputValidationError, match="Symbol cannot be empty."):
        uploader_instance_fixture.upload(
            "", "v1", "2023-01-01", 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_empty_tag(uploader_instance_fixture, test_files_dir_fixture):
    """Test `upload` method raises `InputValidationError` for an empty `tag` string.

    Verifies that providing an empty string for the `tag` parameter results
    in an `InputValidationError` with a message stating that the tag cannot be empty.
    """
    dummy_cfg_path = test_files_dir_fixture / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')
    with pytest.raises(InputValidationError, match="Tag cannot be empty."):
        uploader_instance_fixture.upload(
            "TEST", "", "2023-01-01", 
            base_alpha_data_path=test_files_dir_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_alpha_folder_not_found(uploader_instance_fixture, tmp_path):
    """Test `upload` method raises `InputValidationError` if `base_alpha_data_path` does not exist.

    Verifies that if the `base_alpha_data_path` (which is critical for locating alpha
    flavor subdirectories or files for `RAW_ROOT_PARENT`) points to a non-existent
    location, an `InputValidationError` is raised with a message indicating the path
    does not exist.
    """
    symbol, tag, date = "TEST", "v1", "2023-01-01"
    non_existent_path = tmp_path / "non_existent_alpha_dir"
    dummy_cfg_path = tmp_path / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')

    # This validation happens before the main try-except block that wraps errors in StorageError
    expected_msg_pattern = re.escape(
        f"Base alpha data path does not exist: {str(non_existent_path.resolve())}"
    )
    with pytest.raises(InputValidationError, match=expected_msg_pattern):
        uploader_instance_fixture.upload(
            symbol, tag, date,
            base_alpha_data_path=non_existent_path,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

def test_upload_alpha_folder_is_file(uploader_instance_fixture, valid_alpha_file_fixture):
    """Test `upload` method raises `InputValidationError` if `base_alpha_data_path` is a file.

    Verifies that if the `base_alpha_data_path` points to a file instead of a directory
    (which is required to locate flavor subdirectories or process `RAW_ROOT_PARENT`),
    an `InputValidationError` is raised with a message indicating the path is not a directory.
    """
    symbol, tag, date = "TEST", "v1", "2023-01-01"
    dummy_cfg_path = valid_alpha_file_fixture.parent / "dummy_config.json"
    dummy_cfg_path.write_text('{"dummy": "config"}')

    # This validation happens before the main try-except block that wraps errors in StorageError
    expected_msg_pattern = re.escape(
        f"Base alpha data path is not a directory: {str(valid_alpha_file_fixture.resolve())}"
    )
    with pytest.raises(InputValidationError, match=expected_msg_pattern):
        uploader_instance_fixture.upload(
            symbol, tag, date,
            base_alpha_data_path=valid_alpha_file_fixture,
            config_file_path=dummy_cfg_path,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )

# Tests for new config_file_path argument validation
def test_upload_raises_error_for_non_existent_config_file_path(uploader_instance_fixture, tmp_path, test_files_dir_fixture):
    """Test `upload` raises `InputValidationError` if `config_file_path` does not exist.

    Verifies that if the explicitly provided `config_file_path` points to a non-existent
    file, the `upload` method raises an `InputValidationError` early in its execution,
    with a message indicating the config file path does not exist.
    """
    symbol, tag, date = "TEST_BAD_CFG", "v1", "2023-01-05"
    base_alpha_data_path = test_files_dir_fixture # Needs to be a valid dir for early checks
    non_existent_config_file = tmp_path / "this_config_does_not_exist.json"

    # Ensure base_alpha_data_path / AlphaFlavor.RAW_ROOT_PARENT.folder_name_suffix exists for this test
    # to pass the _validate_and_prepare_alpha_flavor_paths check if it runs before config validation.
    # Based on current uploader.py, config_file_path validation is very early.
    (base_alpha_data_path / AlphaFlavor.RAW_ROOT_PARENT.folder_name_suffix).mkdir(exist_ok=True, parents=True)

    expected_msg = f"Configuration file path does not exist: {re.escape(str(non_existent_config_file.resolve()))}"

    with pytest.raises(InputValidationError, match=expected_msg):
        uploader_instance_fixture.upload(
            symbol=symbol, 
            tag=tag, 
            date=date,
            base_alpha_data_path=base_alpha_data_path,
            config_file_path=non_existent_config_file,
            alpha_flavors=AlphaFlavor.RAW_ROOT_PARENT
        )
