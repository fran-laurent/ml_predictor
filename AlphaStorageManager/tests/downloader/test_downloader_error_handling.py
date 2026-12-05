"""Error handling tests for AlphaDownloader.download."""
import os
import pytest
import re
import logging
import builtins as python_builtins # Alias for original builtins
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from alpha_storage_manager.downloader import AlphaDownloader 
from alpha_storage_manager.core.config import AppSettings
from alpha_storage_manager.core.enums import AlphaFlavor     
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import DataNotFound, StorageError

# Store the real open function before any patching
_REAL_BUILTINS_OPEN = python_builtins.open

# --- Fixtures ---

@pytest.fixture
def mock_adapter():
    """Provides a MagicMock for BaseStorageInterface."""
    return MagicMock(spec=BaseStorageInterface)

@pytest.fixture
def downloader(mock_adapter, app_settings_fixture):
    """Provides an AlphaDownloader instance initialized with a mock adapter."""
    return AlphaDownloader(storage_adapter=mock_adapter, app_settings=app_settings_fixture)

# --- Error Handling Tests ---

def test_download_adapter_data_not_found_error(downloader, mock_adapter, tmp_path, caplog):
    """Test DataNotFound from adapter for both flavor and config (config causes overall error)."""
    # Ensure the logger for AlphaDownloader is set to capture INFO and WARNING for this test
    caplog.set_level(logging.INFO, logger="alpha_storage_manager.downloader.AlphaDownloader")

    symbol = "NOTFOUNDSYM"
    tag = "v_nf"
    date = "2023-04-01"
    mock_adapter.download_data.side_effect = [
        DataNotFound("Alpha flavor not found from adapter"), # For the alpha flavor
        DataNotFound("Config not found from adapter")      # For the config file
    ]
    destination_folder = tmp_path / "data_not_found_dir"

    config_object_name = f"{symbol}.json"
    # The error for the config file is the one that should propagate

    # Remove match from pytest.raises, we will check message content below
    with pytest.raises(DataNotFound) as excinfo_data_not_found:
        downloader.download(symbol, tag, date, str(destination_folder))

    # Assert the content of the re-raised exception's message
    expected_full_message = f"Critical: Config file (object: {config_object_name}) not found for {symbol}/{tag}/{date}. This is a required file. Error: Config not found from adapter"
    assert str(excinfo_data_not_found.value) == expected_full_message

    # Assert that the cause of the exception is the original DataNotFound from the adapter
    assert isinstance(excinfo_data_not_found.value.__cause__, DataNotFound)
    assert str(excinfo_data_not_found.value.__cause__) == "Config not found from adapter"

    # Check calls - one for flavor, one for config
    assert mock_adapter.download_data.call_count == 2
    mock_adapter.download_data.assert_any_call(symbol, tag, date, AlphaFlavor.RAW_ROOT_PARENT.feather_filename)
    mock_adapter.download_data.assert_any_call(symbol, tag, date, config_object_name)

    # Check logs for the first DataNotFound (flavor warning)
    expected_flavor_warning_message = f"Alpha flavor {AlphaFlavor.RAW_ROOT_PARENT.name} (object: {AlphaFlavor.RAW_ROOT_PARENT.feather_filename}) for {symbol}/{tag}/{date} not found. Skipping this flavor. Error: Alpha flavor not found from adapter"
    found_flavor_warning = any(
        expected_flavor_warning_message in rec.message and rec.levelname == 'WARNING'
        for rec in caplog.records
    )
    if not found_flavor_warning:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        if expected_flavor_warning_message in stderr_output:
            found_flavor_warning = True
    assert found_flavor_warning, f"Expected flavor warning log message not found.\nCaptured logs: {[rec.message for rec in caplog.records]}"
    # Check that the destination folder was created
    assert destination_folder.exists() and destination_folder.is_dir()

def test_download_adapter_storage_error(downloader, mock_adapter, tmp_path):
    """Test handling of StorageError from the storage adapter."""
    symbol, tag, date = "STORAGEERRSYM", "v_storage", "2023-03-01"
    destination = tmp_path / "storage_err_test"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
    error_msg = "Simulated S3 connection error"

    mock_adapter.download_data.side_effect = StorageError(error_msg)

    with pytest.raises(StorageError, match=re.escape(error_msg)):
        downloader.download(symbol, tag, date, str(destination))

    mock_adapter.download_data.assert_called_once_with(symbol, tag, date, default_flavor_filename)
    # Ensure destination folder exists (created before download attempt) but is empty
    assert destination.exists()
    assert not list(destination.iterdir())

@patch('os.remove')
@patch('builtins.open')
def test_download_io_error_writing_alpha(mock_open, mock_remove, downloader, mock_adapter, tmp_path):
    """Test handling of IOError when writing the alpha file (e.g., disk full, permissions)."""
    symbol = "IOSYMA"
    tag = "v_ioa"
    date = "2023-05-01"
    destination_folder = tmp_path / "io_test_dir_alpha"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename

    mock_alpha_bytes = b"alpha_data_fail"
    mock_config_bytes = b"config_data_not_written"
    mock_adapter.download_data.side_effect = [mock_alpha_bytes, mock_config_bytes]

    alpha_file_path = str(destination_folder / default_flavor_filename)
    expected_local_config_filename = f"{symbol}.json"
    config_file_path = str(destination_folder / expected_local_config_filename)

    # Simulate IOError only when opening the target alpha file for writing
    io_error = IOError("Disk full simulation for alpha")
    def open_side_effect(file, mode='r', *args, **kwargs):
        if str(file) == alpha_file_path and mode == 'wb':
            mock_file = MagicMock()
            mock_file.write.side_effect = io_error # Raise on write
            mock_file.__enter__.return_value = mock_file
            mock_file.__exit__.return_value = None # No exception suppression
            return mock_file
        # Use real open for anything else (e.g., os.makedirs dependency)
        return _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)

    mock_open.side_effect = open_side_effect

    expected_error_msg = (
        f"Failed to write alpha flavor file {re.escape(alpha_file_path)}"
    )
    with pytest.raises(StorageError, match=expected_error_msg) as excinfo:
        downloader.download(symbol, tag, date, str(destination_folder))

    # Check that the original IOError is the cause
    assert isinstance(excinfo.value.__cause__, IOError)
    assert str(excinfo.value.__cause__) == str(io_error) # Compare string representation of the error

    # Config download should not have been attempted
    mock_adapter.download_data.assert_called_once_with(symbol, tag, date, default_flavor_filename)
    # Config file should not exist
    assert not Path(config_file_path).exists()
    # Alpha file might have been created but write failed, or open failed before creation
    # os.remove shouldn't be called as nothing was successfully written

@patch('os.remove')
@patch('builtins.open')
def test_download_io_error_writing_config(mock_open, mock_remove, downloader, mock_adapter, tmp_path):
    """Test handling of IOError when writing the config file.

    Also tests that the successfully written alpha file is cleaned up.
    """
    symbol = "IOSYMC"
    tag = "v_ioc"
    date = "2023-06-01"
    destination_folder = tmp_path / "io_test_dir_config"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename

    mock_alpha_bytes = b"alpha_data_ok"
    mock_config_bytes = b"config_data_fail"
    mock_adapter.download_data.side_effect = [mock_alpha_bytes, mock_config_bytes]

    alpha_file_path = str(destination_folder / default_flavor_filename)
    expected_local_config_filename = f"{symbol}.json"
    config_file_path = str(destination_folder / expected_local_config_filename)

    # Simulate IOError only when opening the target config file for writing
    io_error = IOError("Permission denied simulation for config")
    def open_side_effect(file, mode='r', *args, **kwargs):
        normalized_file = os.path.normpath(str(file))
        if normalized_file == os.path.normpath(config_file_path) and mode == 'wb':
            mock_file = MagicMock()
            mock_file.write.side_effect = io_error # Raise on write
            mock_file.__enter__.return_value = mock_file
            mock_file.__exit__.return_value = None
            return mock_file
        elif normalized_file == os.path.normpath(alpha_file_path) and mode == 'wb':
            # Use real open for the successful alpha write, but mock it
            real_file = _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)
            mock_file = MagicMock(spec=real_file)
            mock_file.__enter__.return_value = mock_file # Return self for context mgmt
            mock_file.__exit__.side_effect = lambda *exc: real_file.close() # Close real file on exit
            mock_file.write.side_effect = real_file.write
            return mock_file
        # Use real open for anything else (e.g., os.makedirs dependency)
        return _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)

    mock_open.side_effect = open_side_effect

    expected_error_msg = f"Failed to write config file {re.escape(config_file_path)}"
    with pytest.raises(StorageError, match=expected_error_msg) as excinfo:
        downloader.download(symbol, tag, date, str(destination_folder))

    # Check that the original IOError is the cause
    assert isinstance(excinfo.value.__cause__, IOError)
    assert str(excinfo.value.__cause__) == "Permission denied simulation for config"

    # Check adapter calls
    mock_adapter.download_data.assert_has_calls([
        call(symbol, tag, date, default_flavor_filename),
        call(symbol, tag, date, expected_local_config_filename) # Corrected from 'config'
    ], any_order=False)

    # Check cleanup: Alpha file should have been removed
    mock_remove.assert_called_once_with(Path(alpha_file_path))
    # Config file might exist if open succeeded but write failed, or not exist if open failed
    # The key is that the alpha file was removed

@patch('builtins.open', new_callable=MagicMock)
@patch('os.remove')
def test_download_io_error_writing_alpha_logs_and_raises_storage_error(mock_remove, mock_open_new, downloader, mock_adapter, tmp_path, caplog):
    """Test logging and StorageError wrapping for IOError when writing alpha file."""
    symbol = "IOSYMA_LOG"
    tag = "v_ioa_log"
    date = "2023-05-05"
    destination_folder = tmp_path / "io_test_dir_alpha_log"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename

    mock_alpha_bytes = b"alpha_data_fail_log"
    mock_adapter.download_data.return_value = mock_alpha_bytes # Only alpha download attempted

    alpha_file_path = str(destination_folder / default_flavor_filename)
    expected_local_config_filename = f"{symbol}.json"
    config_file_path = str(destination_folder / expected_local_config_filename)

    # Simulate IOError only when opening the target alpha file for writing
    io_error = IOError("Disk full simulation for alpha log")
    def open_side_effect(file, mode='r', *args, **kwargs):
        if str(file) == alpha_file_path and mode == 'wb':
            mock_file = MagicMock()
            mock_file.write.side_effect = io_error # Raise on write
            mock_file.__enter__.return_value = mock_file
            mock_file.__exit__.return_value = None
            return mock_file
        # Use real open for anything else (e.g., os.makedirs)
        return _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)

    mock_open_new.side_effect = open_side_effect
    caplog.set_level(logging.ERROR)

    expected_error_msg = (
        f"Failed to write alpha flavor file {re.escape(alpha_file_path)}"
    )
    with pytest.raises(StorageError, match=expected_error_msg) as excinfo:
        downloader.download(symbol, tag, date, str(destination_folder))

    # Check that the original IOError is the cause
    assert isinstance(excinfo.value.__cause__, IOError)
    assert str(excinfo.value.__cause__) == str(io_error) # Compare string representation of the error

    # Assert error was logged
    found_error = any(
        f"Failed to write alpha flavor file {Path(alpha_file_path)} for flavor {AlphaFlavor.RAW_ROOT_PARENT.name}" in rec.message and 
        str(io_error) in rec.message and 
        rec.levelname == 'ERROR'
        for rec in caplog.records
    )
    if not found_error:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        if f"Failed to write alpha flavor file {Path(alpha_file_path)} for flavor {AlphaFlavor.RAW_ROOT_PARENT.name}" in stderr_output and str(io_error) in stderr_output:
            found_error = True
    assert found_error, f"Expected error log message not found.\nCaptured logs: {[rec.message for rec in caplog.records]}"

    # No cleanup remove should be called as nothing was fully written
    mock_remove.assert_not_called()

@patch('os.remove')
@patch('builtins.open', new_callable=MagicMock) 
def test_download_io_error_writing_config_logs_and_raises_storage_error(mock_open_new, mock_remove, downloader, mock_adapter, tmp_path, caplog):
    """Test logging and StorageError wrapping for IOError when writing config file."""
    symbol = "IOSYM_C_LOG"
    tag = "v_io_c_log"
    date = "2023-06-01"
    destination_folder = tmp_path / "io_test_dir_config_log"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename

    mock_alpha_bytes = b"alpha_data_ok_log"
    mock_config_bytes = b"config_data_fail_log"
    mock_adapter.download_data.side_effect = [mock_alpha_bytes, mock_config_bytes]

    alpha_file_path = str(destination_folder / default_flavor_filename)
    expected_local_config_filename = f"{symbol}.json"
    config_file_path = str(destination_folder / expected_local_config_filename)

    # Simulate IOError only when opening the target config file for writing
    io_error = IOError("Permission denied simulation for config")
    def open_side_effect(file, mode='r', *args, **kwargs):
        # Use os.path.normpath for reliable comparison
        normalized_file = os.path.normpath(str(file))
        if normalized_file == os.path.normpath(config_file_path) and mode == 'wb':
            mock_file = MagicMock()
            mock_file.write.side_effect = io_error # Raise on write
            # Add basic context manager methods
            mock_file.__enter__.return_value = mock_file
            mock_file.__exit__.return_value = None
            return mock_file
        elif normalized_file == os.path.normpath(alpha_file_path) and mode == 'wb':
             # Use real open for the successful alpha write
             # Return a mock that delegates to the real open for write
             real_file = _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)
             mock_file = MagicMock(spec=real_file)
             mock_file.__enter__.return_value = mock_file # Return self for context mgmt
             mock_file.__exit__.return_value = None
             mock_file.write.side_effect = real_file.write
             mock_file.close.side_effect = real_file.close # Ensure close is called
             # Keep track of the real file to close it properly
             mock_file._real_file = real_file
             return mock_file

        # Use real open for anything else (e.g., os.makedirs dependency)
        return _REAL_BUILTINS_OPEN(file, mode, *args, **kwargs)

    # Ensure the real file opened within the mock is closed
    def close_real_file(*args, **kwargs):
        mock_file_instance = mock_open_new.return_value
        # Check if the instance returned by the mock factory has our custom attribute
        if hasattr(mock_file_instance, '_real_file') and mock_file_instance._real_file:
            if not mock_file_instance._real_file.closed:
                mock_file_instance._real_file.close()
        return None # Indicate no exception suppression

    # Assign the cleanup function to the mock's __exit__
    # Need to access the return_value's __exit__ if using new_callable=MagicMock
    mock_open_new.return_value.__exit__.side_effect = close_real_file

    mock_open_new.side_effect = open_side_effect
    caplog.set_level(logging.INFO) # Capture INFO logs for cleanup message

    expected_error_msg = f"Failed to write config file {re.escape(config_file_path)}"
    with pytest.raises(StorageError, match=expected_error_msg) as excinfo:
        downloader.download(symbol, tag, date, str(destination_folder))

    # Check that the original IOError is the cause
    assert isinstance(excinfo.value.__cause__, IOError)
    assert str(excinfo.value.__cause__) == "Permission denied simulation for config"

    # Assert error was logged for config write failure
    found_error = any(
        f"Failed to write config file {config_file_path}: {io_error}" in rec.message and rec.levelname == 'ERROR'
        for rec in caplog.records
    )
    if not found_error:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        if f"Failed to write config file {config_file_path}: {io_error}" in stderr_output:
            found_error = True
    assert found_error, f"Expected error log message not found.\nCaptured logs: {[rec.message for rec in caplog.records]}"

    # Assert warning log for alpha cleanup attempt (now checking for INFO log)
    cleanup_warning = "Cleaning up 1 partially written file(s) due to download error"
    found_cleanup = any(
        cleanup_warning in rec.message and rec.levelname == 'WARNING'
        for rec in caplog.records
    )
    if not found_cleanup:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        if cleanup_warning in stderr_output:
            found_cleanup = True
    assert found_cleanup, f"Expected cleanup warning log message not found.\nCaptured logs: {[rec.message for rec in caplog.records]}"
    # Assert os.remove was called on alpha file
    mock_remove.assert_called_once_with(Path(alpha_file_path))

# Re-include the checks for adapter errors to ensure they still work after potential skip logic changes
# (These were at the end of the original file)

def test_download_adapter_data_not_found_error_after_skip_check(downloader, mock_adapter, tmp_path):
    """Test handling of DataNotFound from the storage adapter (after skip check)."""
    symbol = "NOSYM_SKIP"
    tag = "v0.0_SKIP"
    date = "2023-03-01"
    destination_folder = tmp_path / "notfound_dir"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
    # Ensure dest doesn't exist or is empty, so skip logic doesn't trigger early

    mock_adapter.download_data.side_effect = DataNotFound("Test: Data not found")

    with pytest.raises(DataNotFound, match="Test: Data not found"):
        # Using default skip_existing=False here
        downloader.download(symbol, tag, date, str(destination_folder))

    # Ensure no partial files are created - This assertion should still hold
    assert not os.path.exists(str(destination_folder / default_flavor_filename))
    assert not os.path.exists(str(destination_folder / f"{symbol}.json"))

def test_download_adapter_storage_error_after_skip_check(downloader, mock_adapter, tmp_path):
    """Test handling of StorageError from the storage adapter (after skip check)."""
    symbol = "ERRSYM_SKIP"
    tag = "v_err_SKIP"
    date = "2023-04-01"
    destination_folder = tmp_path / "storageerr_dir"
    default_flavor_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
    # Ensure dest doesn't exist or is empty

    mock_adapter.download_data.side_effect = StorageError("Test: Storage issue")

    with pytest.raises(StorageError, match="Test: Storage issue"):
        downloader.download(symbol, tag, date, str(destination_folder))

    # Ensure no partial files are created - This assertion should still hold
    assert not os.path.exists(str(destination_folder / default_flavor_filename))
    assert not os.path.exists(str(destination_folder / f"{symbol}.json"))