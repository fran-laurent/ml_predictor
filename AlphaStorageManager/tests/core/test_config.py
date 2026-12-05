"""Tests for the Pydantic configuration models and loading logic in core.config."""
import pytest
from pathlib import Path
import yaml
from pydantic import ValidationError

from alpha_storage_manager.core.config import (
    S3AdapterSettings,
    DownloaderSettings,
    UploaderSettings,
    LoggingSettings,
    AppSettings,
    load_app_config,
    ConfigurationError
)

# Helper to create a dummy config file for testing load_app_config
@pytest.fixture
def create_dummy_config_file(tmp_path: Path):
    """Pytest fixture to create a temporary YAML config file with specified content."""
    def _creator(content: dict, filename: str = "config.yaml"):
        file_path = tmp_path / filename
        with open(file_path, 'w') as f:
            yaml.dump(content, f)
        return file_path
    return _creator

# --- Tests for S3AdapterSettings ---

def test_s3_adapter_settings_valid():
    """Test valid S3AdapterSettings instantiation with all fields."""
    data = {
        "bucket_name": "test-bucket",
        "region_name": "us-east-1",
        "s3_path_prefix": "data/",
        "endpoint_url": "http://localhost:9000",
        "aws_profile_name": "my-profile",
        "aws_access_key_id": "TESTKEY",
        "aws_secret_access_key": "TESTSECRET"
    }
    settings = S3AdapterSettings(**data)
    assert settings.bucket_name == "test-bucket"
    assert settings.region_name == "us-east-1"
    assert settings.s3_path_prefix == "data/"
    assert settings.endpoint_url == "http://localhost:9000"
    assert settings.aws_profile_name == "my-profile"
    assert settings.aws_access_key_id == "TESTKEY"
    assert settings.aws_secret_access_key == "TESTSECRET"

def test_s3_adapter_settings_missing_required():
    """Test S3AdapterSettings raises ValidationError if required fields (bucket_name) are missing."""
    with pytest.raises(ValidationError, match="bucket_name"):
        S3AdapterSettings() # bucket_name is required

def test_s3_adapter_settings_defaults():
    """Test S3AdapterSettings default values for optional fields."""
    settings = S3AdapterSettings(bucket_name="test-bucket")
    assert settings.s3_path_prefix == "" # Default value
    assert settings.region_name is None
    assert settings.endpoint_url is None

# --- Tests for DownloaderSettings ---

def test_downloader_settings_valid():
    """Test valid DownloaderSettings instantiation."""
    data = {
        "default_download_path": "/tmp/custom_path",
        "default_alpha_flavors": ["FLAVOR_X", "FLAVOR_Y"]
    }
    settings = DownloaderSettings(**data)
    assert settings.default_download_path == "/tmp/custom_path"
    assert settings.default_alpha_flavors == ["FLAVOR_X", "FLAVOR_Y"]

def test_downloader_settings_defaults():
    """Test DownloaderSettings default values."""
    settings = DownloaderSettings()
    assert settings.default_download_path == "./downloaded_alphas"
    assert settings.default_alpha_flavors == ["RAW_ROOT_PARENT"]

# --- Tests for UploaderSettings ---

def test_uploader_settings_valid():
    """Test valid UploaderSettings instantiation."""
    data = {
        "default_alpha_flavors_to_process": ["PROCESSED_A"],
        "default_compression": "lz4",
        "max_retries": 5,
        "retry_delay_seconds": 10
    }
    settings = UploaderSettings(**data)
    assert settings.default_alpha_flavors_to_process == ["PROCESSED_A"]
    assert settings.default_compression == "lz4"
    assert settings.max_retries == 5
    assert settings.retry_delay_seconds == 10

def test_uploader_settings_defaults():
    """Test UploaderSettings default values."""
    settings = UploaderSettings()
    assert settings.default_alpha_flavors_to_process == ["RAW_ROOT_PARENT"]
    assert settings.default_compression == "zstd"
    assert settings.max_retries == 3
    assert settings.retry_delay_seconds == 5

def test_uploader_settings_invalid_retries():
    """Test UploaderSettings raises ValidationError for invalid 'max_retries'."""
    with pytest.raises(ValidationError, match="max_retries"):
        UploaderSettings(max_retries=-1)

def test_uploader_settings_invalid_retry_delay():
    """Test UploaderSettings raises ValidationError for invalid 'retry_delay_seconds'."""
    with pytest.raises(ValidationError, match="retry_delay_seconds"):
        UploaderSettings(retry_delay_seconds=0)


def test_uploader_settings_zstd_valid_values():
    """compression_level within 1-19 and threads in {0, -1} or >0 should be valid."""
    settings = UploaderSettings(compression_level=5, compression_threads=-1)
    assert settings.compression_level == 5
    assert settings.compression_threads == -1
    settings = UploaderSettings(compression_level=1, compression_threads=0)
    assert settings.compression_level == 1
    assert settings.compression_threads == 0
    settings = UploaderSettings(compression_level=19, compression_threads=4)
    assert settings.compression_level == 19
    assert settings.compression_threads == 4


def test_uploader_settings_zstd_invalid_level():
    """compression_level out of range should raise ValidationError."""
    with pytest.raises(ValidationError):
        UploaderSettings(compression_level=0)
    with pytest.raises(ValidationError):
        UploaderSettings(compression_level=20)


def test_uploader_settings_zstd_invalid_threads():
    """compression_threads values other than 0, -1, or >0 should raise ValidationError."""
    with pytest.raises(ValidationError):
        UploaderSettings(compression_threads=-2)

# --- Tests for LoggingSettings ---

def test_logging_settings_valid():
    """Test valid LoggingSettings instantiation."""
    data = {"level": "DEBUG", "format": "%(message)s"}
    settings = LoggingSettings(**data)
    assert settings.level == "DEBUG"
    assert settings.format == "%(message)s"

def test_logging_settings_invalid_level():
    """Test LoggingSettings raises ValidationError for an invalid logging level."""
    # Pydantic v2 error messages are more structured.
    # We'll match a key part of the message for robustness.
    with pytest.raises(ValidationError, match=r"Input should be 'CRITICAL', 'ERROR', 'WARNING', 'INFO' or 'DEBUG'"):
        LoggingSettings(level="INVALID_LEVEL")

def test_logging_settings_defaults():
    """Test LoggingSettings default values."""
    settings = LoggingSettings()
    assert settings.level == "WARNING"
    assert settings.format == "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

# --- Tests for AppSettings ---

def test_app_settings_valid():
    """Test valid AppSettings instantiation with all sections."""
    data = {
        "s3_adapter": {"bucket_name": "app-bucket"},
        "downloader": {},
        "uploader": {},
        "logging": {"level": "WARNING"}
    }
    settings = AppSettings(**data)
    assert settings.s3_adapter.bucket_name == "app-bucket"
    assert settings.downloader.default_download_path == "./downloaded_alphas"
    assert settings.uploader.default_alpha_flavors_to_process == ["RAW_ROOT_PARENT"]
    assert settings.logging.level == "WARNING"

def test_app_settings_missing_section():
    """Test AppSettings raises ValidationError if a required section (e.g., s3_adapter) is missing."""
    with pytest.raises(ValidationError, match="s3_adapter"):
        AppSettings(downloader={}, uploader={}, logging={}) # s3_adapter is required

# --- Tests for load_app_config --- 

VALID_CONFIG_CONTENT = {
    "s3_adapter": {
        "bucket_name": "prod-bucket",
        "region_name": "eu-central-1",
        "s3_path_prefix": "prod_data/"
    },
    "downloader": {
        "default_download_path": "/data/prod_alphas",
        "default_alpha_flavors": ["PROD_FLAVOR"]
    },
    "uploader": {
        "default_alpha_flavors_to_process": ["PROD_FLAVOR_PROC"]
    },
    "logging": {
        "level": "ERROR",
        "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    }
}

def test_load_app_config_success(create_dummy_config_file):
    """Test successful loading and validation of a valid config file."""
    config_file = create_dummy_config_file(VALID_CONFIG_CONTENT)
    settings = load_app_config(config_file)
    assert settings.s3_adapter.bucket_name == "prod-bucket"
    assert settings.s3_adapter.region_name == "eu-central-1"
    assert settings.s3_adapter.s3_path_prefix == "prod_data/"
    assert settings.downloader.default_download_path == "/data/prod_alphas"
    assert settings.downloader.default_alpha_flavors == ["PROD_FLAVOR"]
    assert settings.uploader.default_alpha_flavors_to_process == ["PROD_FLAVOR_PROC"]
    assert settings.logging.level == "ERROR"
    assert settings.logging.format == "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

def test_load_app_config_file_not_found():
    """Test load_app_config raises ConfigurationError if config file not found."""
    with pytest.raises(ConfigurationError, match="Configuration file not found"):
        load_app_config(Path("non_existent_config.yaml"))

def test_load_app_config_empty_file(create_dummy_config_file):
    """Test load_app_config raises ConfigurationError for an empty config file."""
    config_file = create_dummy_config_file(None) # Creates an empty file effectively, or yaml.dump(None, f) makes it 'null'
    # Depending on yaml.safe_load, an empty file might be None or raise an error.
    # Let's make it explicitly empty content that parses to None.
    with open(config_file, 'w') as f:
        f.write("") # truly empty
    with pytest.raises(ConfigurationError, match="Configuration file is empty or invalid"):
        load_app_config(config_file)

def test_load_app_config_null_content(create_dummy_config_file):
    """Test load_app_config raises ConfigurationError if config file contains only 'null'."""
    # Create a file containing only the string "null"
    config_file = create_dummy_config_file({}, filename="config_null.yaml") # create an empty dict file first
    with open(config_file, 'w') as f:
        f.write("null")
    with pytest.raises(ConfigurationError, match="Configuration file is empty or invalid"):
        load_app_config(config_file)

def test_load_app_config_invalid_yaml_format(create_dummy_config_file):
    """Test load_app_config raises ConfigurationError for invalid YAML syntax."""
    # Create a file with invalid YAML content that PyYAML cannot parse
    config_file = create_dummy_config_file({}, filename="config_invalid.yaml") 
    with open(config_file, 'w') as f:
        f.write("s3_adapter: {bucket_name: 'b', region_name: \n  another_key: [unclosed_bracket") # Truly invalid YAML
    with pytest.raises(ConfigurationError, match="Error parsing YAML"):
        load_app_config(config_file)

def test_load_app_config_pydantic_validation_error(create_dummy_config_file):
    """Test load_app_config raises ConfigurationError on Pydantic validation failure."""
    invalid_content = {
        "s3_adapter": { # Missing bucket_name 
            "region_name": "us-east-1"
        },
        "downloader": {},
        "uploader": {},
        "logging": {"level": "WRONG_LEVEL"} # Invalid logging level
    }
    config_file = create_dummy_config_file(invalid_content)
    with pytest.raises(ConfigurationError, match="Configuration validation error") as exc_info:
        load_app_config(config_file)
    # Check if original Pydantic ValidationError details are somewhat preserved or mentioned
    assert "bucket_name" in str(exc_info.value).lower() # Check for field in error
    assert "logging.level" in str(exc_info.value).lower() or "wrong_level" in str(exc_info.value).lower()

from unittest.mock import patch

@patch('alpha_storage_manager.core.config.setup_package_logging')
def test_load_app_config_calls_setup_package_logging(mock_setup_logging, create_dummy_config_file):
    """Test that load_app_config calls setup_package_logging with the loaded logging settings."""
    # The app_settings_fixture already has logging settings defined.
    # We just need to load a config that contains these settings.

    config_file = create_dummy_config_file(VALID_CONFIG_CONTENT)
    loaded_settings = load_app_config(config_file)

    # Assert that setup_package_logging was called once
    mock_setup_logging.assert_called_once()

    # The first argument to setup_package_logging is the LoggingSettings object.
    call_args = mock_setup_logging.call_args[0] # Gets positional arguments
    assert len(call_args) == 1 or len(call_args) == 2  # Accepts package_name arg as optional
    logging_settings_arg = call_args[0]
    assert isinstance(logging_settings_arg, LoggingSettings)
    assert logging_settings_arg.level == loaded_settings.logging.level
    assert logging_settings_arg.format == loaded_settings.logging.format
