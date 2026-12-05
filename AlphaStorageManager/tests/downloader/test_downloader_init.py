"""Initialization tests for AlphaDownloader."""
import pytest
from unittest.mock import MagicMock, patch

from alpha_storage_manager.downloader import AlphaDownloader
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.config import AppSettings, DownloaderSettings, S3AdapterSettings, LoggingSettings

# Fixtures needed for these tests
@pytest.fixture
def mock_adapter():
    """Provides a MagicMock for BaseStorageInterface."""
    mock = MagicMock(spec=BaseStorageInterface)
    # Add a name attribute to the mock's type to avoid errors in downloader's __init__ logger
    type(mock).__name__ = "MockStorageAdapter"
    return mock

@pytest.fixture
def app_settings_fixture():
    """Provides a basic AppSettings instance for testing."""
    return AppSettings(
        s3_adapter=S3AdapterSettings(bucket_name="test-bucket"), # Minimal S3 settings
        downloader=DownloaderSettings(), # Default DownloaderSettings
        logging=LoggingSettings() # Default LoggingSettings
    )

@pytest.fixture
def downloader(mock_adapter, app_settings_fixture):
    """Provides an AlphaDownloader instance initialized with a mock adapter and app_settings,
    and also yields the mocked logger instance used by the downloader.
    """
    # Patch logging.getLogger specifically within the alpha_storage_manager.downloader module
    with patch('alpha_storage_manager.downloader.logging.getLogger') as mock_get_logger:
        # Configure the mock logger that getLogger will return
        mock_logger_instance = MagicMock()
        mock_get_logger.return_value = mock_logger_instance
        
        # Instantiate the downloader, which will now use the mock_logger_instance
        dl_instance = AlphaDownloader(storage_adapter=mock_adapter, app_settings=app_settings_fixture)
        yield dl_instance, mock_logger_instance # Yield both for the test


def test_downloader_initialization_success(downloader, mock_adapter, app_settings_fixture):
    """Test successful initialization of AlphaDownloader."""
    dl_instance, mock_logger = downloader # Unpack the yielded values

    assert dl_instance is not None
    assert dl_instance.storage_adapter == mock_adapter
    assert dl_instance.downloader_settings == app_settings_fixture.downloader
    # No caplog assertion here; log tested in downloader fixture

    # Check that logger.info was called with the expected initialization message
    expected_msg_part = 'Initialized with adapter:'
    info_calls = [call_args[0][0] for call_args in mock_logger.info.call_args_list]
    assert any(expected_msg_part in msg for msg in info_calls), f"Expected logger.info to be called with a message containing '{expected_msg_part}', but got: {info_calls}"
    call_args = mock_logger.info.call_args[0] # Get the positional arguments of the call
    log_message_template = call_args[0] # The format string
    log_args = call_args[1:] # The arguments to the format string

    # Check the template string itself if it's simple enough, or check rendered parts
    # For more complex formatting, you might check log_args directly
    assert "Initialized with adapter: %s and DownloaderSettings (default_path: %s, default_flavors: %s)" == log_message_template
    assert type(mock_adapter).__name__ == log_args[0]
    assert app_settings_fixture.downloader.default_download_path == log_args[1]
    assert app_settings_fixture.downloader.default_alpha_flavors == log_args[2]


def test_downloader_initialization_invalid_adapter_type(app_settings_fixture):
    """Test initialization with an adapter of invalid type (not BaseStorageInterface compliant)."""
    with pytest.raises(TypeError, match="storage_adapter must implement a 'download_data' method."):
        AlphaDownloader(storage_adapter=object(), app_settings=app_settings_fixture) # type: ignore

def test_downloader_initialization_invalid_app_settings_type(mock_adapter):
    """Test initialization with an app_settings of invalid type."""
    with pytest.raises(TypeError, match="app_settings must be an instance of AppSettings"):
        AlphaDownloader(storage_adapter=mock_adapter, app_settings=object()) # type: ignore
