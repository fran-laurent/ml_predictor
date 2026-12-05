"""Configuration and fixtures for S3 adapter tests."""

import pytest
from unittest.mock import patch, MagicMock
import boto3
from typing import Optional
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.config import AppSettings, S3AdapterSettings, DownloaderSettings, UploaderSettings, LoggingSettings

# --- Constants for Testing ---
TEST_BUCKET = "test-alpha-bucket"
TEST_SYMBOL = "TESTSYM"
TEST_TAG = "v1.0"
TEST_DATE = "2024-01-15"
TEST_REGION = "us-east-1"
TEST_PROFILE = "test-profile"
TEST_ENDPOINT = "http://localhost:4566"  # Example for LocalStack
ALPHA_FILENAME = "alpha_data.feather"

# --- Fixtures ---

def create_mock_app_settings(
    bucket_name=TEST_BUCKET,
    region_name=TEST_REGION,
    aws_profile_name=TEST_PROFILE,
    endpoint_url=TEST_ENDPOINT,
    s3_path_prefix: Optional[str] = ""  
):
    """Helper function to create AppSettings with mock S3AdapterSettings for tests."""
    effective_s3_path_prefix = s3_path_prefix if s3_path_prefix is not None else ""

    s3_settings = S3AdapterSettings(
        bucket_name=bucket_name,
        region_name=region_name,
        aws_profile_name=aws_profile_name,
        endpoint_url=endpoint_url,
        s3_path_prefix=effective_s3_path_prefix  
    )
    downloader_settings = DownloaderSettings(default_download_path="./dummy_path", default_alpha_flavors=["RAW_ROOT_PARENT"])
    uploader_settings = UploaderSettings(default_alpha_flavors_to_process=["RAW_ROOT_PARENT"])
    logging_settings = LoggingSettings(level="INFO", format="%(asctime)s - %(levelname)s - %(message)s")
    return AppSettings(
        s3_adapter=s3_settings,
        downloader=downloader_settings,
        uploader=uploader_settings,
        logging=logging_settings
    )

@pytest.fixture
def mock_s3_client():
    """Fixture to create a mock S3 client."""
    client = MagicMock(spec=boto3.client('s3'))
    # Mock list_objects_v2 used in __init__ for bucket check
    client.list_objects_v2.return_value = {'ResponseMetadata': {'HTTPStatusCode': 200}}
    # Setup paginator mock
    paginator_mock = MagicMock()
    client.get_paginator.return_value = paginator_mock
    # Mock head_object used in delete_data check and version_exists
    client.head_object.return_value = {'ResponseMetadata': {'HTTPStatusCode': 200}}
    # Mock delete_objects used in delete_version
    client.delete_objects.return_value = {'Deleted': [], 'Errors': []}
    return client

@pytest.fixture
def mock_boto3_session(mock_s3_client):
    """Fixture to patch boto3.Session and its client method."""
    with patch('boto3.Session') as mock_session_class:
        mock_session_instance = MagicMock()
        mock_session_instance.client.return_value = mock_s3_client
        mock_session_class.return_value = mock_session_instance
        yield mock_session_class, mock_session_instance

@pytest.fixture
def adapter_instance(mock_boto3_session): # mock_boto3_session ensures S3 calls are mocked during init
    """Provides a successfully initialized adapter instance for other tests.
    Uses mock_boto3_session implicitly to prevent actual AWS calls during init.
    """
    # We pass all potential args to S3StorageAdapter constructor here
    # even if not all are used by every test, to make the fixture more general.
    # Individual tests or specific fixtures can override if needed.
    mock_config = create_mock_app_settings( # Use the helper to create config
        bucket_name=TEST_BUCKET,
        region_name=TEST_REGION,
        aws_profile_name=TEST_PROFILE, # Corrected key in helper
        endpoint_url=TEST_ENDPOINT
    )
    return S3StorageAdapter(config=mock_config) # Initialize with config object
