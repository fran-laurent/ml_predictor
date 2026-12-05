"""Test suite for the initialization of the AlphaUploader class.

This module verifies that the `AlphaUploader` correctly initializes its attributes
based on the provided `AppSettings`, including default and custom uploader settings.
It also tests error handling for invalid or missing configuration scenarios during
instantiation.
"""
import pytest

from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.config import AppSettings, UploaderSettings
from alpha_storage_manager.core.exceptions import InputValidationError

# Helper function to create AppSettings for uploader tests
def create_mock_uploader_app_settings(
    default_compression: str = 'zstd',
    max_retries: int = 3,
    retry_delay_seconds: int = 5,
    default_alpha_flavors_to_process: list = None,
    cleanup_local_files: bool = False
) -> AppSettings:
    """Creates a mock `AppSettings` object tailored for `AlphaUploader` tests.

    This helper function simplifies the creation of `AppSettings` instances
    with specific `UploaderSettings` for testing various initialization scenarios
    of the `AlphaUploader`.

    Args:
        default_compression: The default compression algorithm to set.
        max_retries: The maximum number of retries for adapter operations.
        retry_delay_seconds: The delay in seconds between retries.
        default_alpha_flavors_to_process: A list of default alpha flavor names (strings).
        cleanup_local_files: Boolean indicating if local files should be cleaned up.

    Returns:
        An `AppSettings` instance configured with the specified uploader settings.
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
    # S3AdapterSettings is required by AppSettings, so provide a minimal valid one.
    # DownloaderSettings and LoggingSettings will use their defaults if we provide empty dicts.
    return AppSettings(
        s3_adapter={'bucket_name': 'mock-bucket'},
        uploader=uploader_settings,
        downloader={},
        logging={}
    )

def test_initialization_valid(mock_storage_adapter_fixture):
    """Test successful initialization of AlphaUploader with default UploaderSettings.

    Verifies that the AlphaUploader instance is created correctly and that
    its attributes (e.g., default_compression, max_retries) are set to the
    expected default values as defined in `create_mock_uploader_app_settings`.
    """
    mock_config = create_mock_uploader_app_settings()
    uploader = AlphaUploader(storage_adapter=mock_storage_adapter_fixture, config=mock_config)
    assert isinstance(uploader.storage_adapter, BaseStorageInterface)
    assert uploader.default_compression == "zstd"
    assert uploader.max_retries == 3
    assert uploader.retry_delay_seconds == 5
    assert uploader._default_alpha_flavors_to_process == ["RAW_ROOT_PARENT"]

def test_initialization_missing_uploader_config(mock_storage_adapter_fixture):
    """Test `AlphaUploader` initialization raises `InputValidationError` if `UploaderSettings` are missing.

    Ensures that if the `AppSettings` object provided to `AlphaUploader` has its `uploader`
    attribute set to `None` (or an invalid/empty config), an `InputValidationError` is raised.
    """
    # Create AppSettings where uploader is None
    bad_config = AppSettings(
        s3_adapter={'bucket_name': 'mock-bucket'}, 
        uploader=None,
        downloader={},
        logging={}
    ) 
    with pytest.raises(InputValidationError, match="UploaderSettings not provided in AppSettings."):
        AlphaUploader(storage_adapter=mock_storage_adapter_fixture, config=bad_config)

def test_initialization_custom_uploader_settings(mock_storage_adapter_fixture):
    """Test `AlphaUploader` initialization with custom `UploaderSettings` via `AppSettings`.

    Verifies that when `AlphaUploader` is initialized with `AppSettings` containing
    custom values for `UploaderSettings` (e.g., different compression, retries),
    these custom values are correctly applied to the uploader instance's attributes.
    """
    custom_config = create_mock_uploader_app_settings(
        default_compression="lz4",
        max_retries=5,
        retry_delay_seconds=10,
        default_alpha_flavors_to_process=["FLAVOR_A"]
    )
    uploader = AlphaUploader(storage_adapter=mock_storage_adapter_fixture, config=custom_config)
    assert uploader.default_compression == "lz4"
    assert uploader.max_retries == 5
    assert uploader.retry_delay_seconds == 10
    assert uploader._default_alpha_flavors_to_process == ["FLAVOR_A"]
