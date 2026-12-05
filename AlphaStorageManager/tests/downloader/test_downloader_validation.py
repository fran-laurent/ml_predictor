"""Validation tests for AlphaDownloader internal methods."""
import os
import stat
import shutil
import tempfile
import pytest
from unittest.mock import MagicMock
import re

from alpha_storage_manager.downloader import AlphaDownloader
from alpha_storage_manager.core.config import AppSettings
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import InputValidationError

# Fixtures needed for these tests
@pytest.fixture
def mock_adapter():
    """Provides a MagicMock for BaseStorageInterface."""
    return MagicMock(spec=BaseStorageInterface)

@pytest.fixture
def temp_dir_fixture():
    """Creates and cleans up a temporary directory for tests."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    # Ensure read-only dirs/files are removable (especially on Windows)
    def onerror(func, path, exc_info):
        # Check if the error is due to read-only access
        # EACCESS means Permission denied, ENOENT means No such file or directory
        # On Windows, errors related to deletion of read-only files might not be EACCESS
        # Checking access might be more reliable
        if not os.access(path, os.W_OK):
            # Try to add write permission
            os.chmod(path, stat.S_IWUSR)
            # Retry the function
            func(path)
        else:
            # If it wasn't a permission error, or chmod didn't help, re-raise
            # Note: exc_info is (type, value, traceback)
            # To re-raise the original exception: raise exc_info[1].with_traceback(exc_info[2])
            # For simplicity, we can just let the error propagate if not handled
            pass # Or raise exc_info[1]
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir, onerror=onerror)

@pytest.fixture
def downloader(mock_adapter, app_settings_fixture):
    """Provides an AlphaDownloader instance initialized with a mock adapter."""
    return AlphaDownloader(storage_adapter=mock_adapter, app_settings=app_settings_fixture)

# --- Tests for _validate_input_types_and_formats ---
def test_validate_input_types_and_formats_success(downloader):
    """Test _validate_input_types_and_formats with valid inputs."""
    try:
        downloader._validate_input_types_and_formats("AAPL", "v1.0", "2023-01-01")
    except InputValidationError:
        pytest.fail("_validate_input_types_and_formats raised InputValidationError unexpectedly.")

@pytest.mark.parametrize(
    "symbol, tag, date, expected_error_msg",
    [
        (123, "v1", "2023-01-01", "Symbol, tag, and date must all be strings."),
        ("AAPL", 123, "2023-01-01", "Symbol, tag, and date must all be strings."),
        ("AAPL", "v1", 123, "Symbol, tag, and date must all be strings."),
        (None, "v1", "2023-01-01", "Symbol, tag, and date must all be strings."),
    ]
)
def test_validate_input_types_and_formats_invalid_type(downloader, symbol, tag, date, expected_error_msg):
    """Test _validate_input_types_and_formats with invalid data types."""
    with pytest.raises(InputValidationError, match=expected_error_msg):
        downloader._validate_input_types_and_formats(symbol, tag, date) # type: ignore

@pytest.mark.parametrize(
    "symbol, tag, date, expected_error_msg",
    [
        ("", "v1", "2023-01-01", "Symbol, tag, and date must not be empty."),
        ("AAPL", "", "2023-01-01", "Symbol, tag, and date must not be empty."),
        ("AAPL", "v1", "", "Symbol, tag, and date must not be empty."),
    ]
)
def test_validate_input_types_and_formats_empty_string(downloader, symbol, tag, date, expected_error_msg):
    """Test _validate_input_types_and_formats with empty strings."""
    with pytest.raises(InputValidationError, match=expected_error_msg):
        downloader._validate_input_types_and_formats(symbol, tag, date)

# --- Tests for _validate_destination_path ---
def test_validate_destination_path_success_existing_writable_dir(downloader, temp_dir_fixture):
    """Test _validate_destination_path with an existing, writable directory."""
    try:
        downloader._validate_destination_path(temp_dir_fixture)
    except InputValidationError:
        pytest.fail("_validate_destination_path raised InputValidationError unexpectedly.")

def test_validate_destination_path_success_non_existing_path_writable_parent(downloader, temp_dir_fixture):
    """Test _validate_destination_path with a non-existing path but writable parent."""
    non_existing_path = os.path.join(temp_dir_fixture, "new_subdir")
    try:
        downloader._validate_destination_path(non_existing_path)
    except InputValidationError:
        pytest.fail("_validate_destination_path raised InputValidationError unexpectedly.")

def test_validate_destination_path_invalid_type(downloader):
    """Test _validate_destination_path with a non-string path."""
    with pytest.raises(InputValidationError, match="Destination folder path must be a string."):
        downloader._validate_destination_path(12345) # type: ignore

def test_validate_destination_path_empty_path(downloader):
    """Test _validate_destination_path with an empty string path."""
    with pytest.raises(InputValidationError, match="Destination folder path must not be empty."):
        downloader._validate_destination_path("")

def test_validate_destination_path_existing_file(downloader, temp_dir_fixture):
    """Test _validate_destination_path if the path exists but is a file."""
    file_path = os.path.join(temp_dir_fixture, "a_file.txt")
    with open(file_path, "w") as f:
        f.write("test")
    abs_file_path = os.path.abspath(file_path)
    with pytest.raises(InputValidationError, match=f"Destination path '{re.escape(abs_file_path)}' exists but is not a directory."):
        downloader._validate_destination_path(file_path)

@pytest.mark.skipif(os.name == 'nt', reason="os.chmod for directory write permissions behaves differently on Windows")
def test_validate_destination_path_existing_non_writable_dir(downloader, temp_dir_fixture):
    """Test _validate_destination_path with an existing, non-writable directory."""
    non_writable_dir = os.path.join(temp_dir_fixture, "non_writable_dir")
    os.makedirs(non_writable_dir)
    original_mode = os.stat(non_writable_dir).st_mode
    os.chmod(non_writable_dir, stat.S_IRUSR | stat.S_IXUSR)  # Read and execute only for owner
    abs_non_writable_dir = os.path.abspath(non_writable_dir)
    try:
        with pytest.raises(InputValidationError, match=f"Destination directory '{re.escape(abs_non_writable_dir)}' is not writable."):
            downloader._validate_destination_path(non_writable_dir)
    finally:
        # Restore permissions to allow cleanup
        os.chmod(non_writable_dir, original_mode)

def test_validate_destination_path_non_existing_parent(downloader, temp_dir_fixture):
    """Test _validate_destination_path if parent of non-existing path does not exist."""
    invalid_path = os.path.join(temp_dir_fixture, "non_existent_parent", "subdir")
    abs_invalid_path = os.path.abspath(invalid_path)
    parent_of_invalid_path = os.path.dirname(abs_invalid_path)
    with pytest.raises(InputValidationError, match=f"Parent directory '{re.escape(parent_of_invalid_path)}' for destination '{re.escape(abs_invalid_path)}' does not exist."):
        downloader._validate_destination_path(invalid_path)

def test_validate_destination_path_parent_is_file(downloader, temp_dir_fixture):
    """Test _validate_destination_path if parent of non-existing path is a file."""
    parent_file = os.path.join(temp_dir_fixture, "parent_is_a_file.txt")
    with open(parent_file, "w") as f:
        f.write("test")
    invalid_path = os.path.join(parent_file, "subdir")
    abs_invalid_path = os.path.abspath(invalid_path)
    abs_parent_file = os.path.abspath(parent_file)
    with pytest.raises(InputValidationError, match=f"Parent path '{re.escape(abs_parent_file)}' for destination '{re.escape(abs_invalid_path)}' is not a directory."):
        downloader._validate_destination_path(invalid_path)

@pytest.mark.skipif(os.name == 'nt', reason="os.chmod for directory write permissions behaves differently on Windows")
def test_validate_destination_path_parent_not_writable(downloader, temp_dir_fixture):
    """Test _validate_destination_path if parent of non-existing path is not writable."""
    parent_dir = os.path.join(temp_dir_fixture, "read_only_parent")
    os.makedirs(parent_dir)
    original_mode = os.stat(parent_dir).st_mode
    os.chmod(parent_dir, stat.S_IRUSR | stat.S_IXUSR) # Read and execute only

    invalid_path = os.path.join(parent_dir, "subdir")
    abs_invalid_path = os.path.abspath(invalid_path)
    abs_parent_dir = os.path.abspath(parent_dir)

    try:
        with pytest.raises(InputValidationError, match=f"Parent directory '{re.escape(abs_parent_dir)}' for destination '{re.escape(abs_invalid_path)}' is not writable."):
            downloader._validate_destination_path(invalid_path)
    finally:
        os.chmod(parent_dir, original_mode) # Restore permissions for cleanup
