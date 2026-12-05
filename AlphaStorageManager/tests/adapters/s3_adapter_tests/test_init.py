"""Unit tests for S3StorageAdapter initialization.

Tests cover successful initialization, various credential errors, bucket validation,
and other client or unexpected errors during the S3 client setup and initial bucket check.
"""

import pytest
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError
from unittest.mock import MagicMock, patch

from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.exceptions import ConfigurationError, StorageError
from alpha_storage_manager.core.config import S3AdapterSettings
import logging
import pydantic # For ValidationError

# Constants are imported from conftest.py in the same directory
from .conftest import TEST_BUCKET, TEST_REGION, TEST_PROFILE, TEST_ENDPOINT, create_mock_app_settings

def test_s3_adapter_init_success(mock_boto3_session, mock_s3_client):
    """Test successful initialization of S3StorageAdapter."""
    mock_session_class, mock_session_instance = mock_boto3_session
    # mock_s3_client is already configured by its fixture for successful list_objects_v2

    mock_config = create_mock_app_settings()
    adapter = S3StorageAdapter(config=mock_config)

    assert adapter.bucket_name == mock_config.s3_adapter.bucket_name
    assert adapter.region_name == mock_config.s3_adapter.region_name
    assert adapter.profile_name == mock_config.s3_adapter.aws_profile_name # Check against the correct S3AdapterSettings field
    assert adapter.endpoint_url == mock_config.s3_adapter.endpoint_url
    assert adapter.s3_client == mock_s3_client

    # Verify session and client were called with correct params from config
    mock_session_class.assert_called_once_with(profile_name=mock_config.s3_adapter.aws_profile_name, region_name=mock_config.s3_adapter.region_name)
    mock_session_instance.client.assert_called_once_with('s3', endpoint_url=mock_config.s3_adapter.endpoint_url, region_name=mock_config.s3_adapter.region_name)
    # Verify bucket check was performed
    mock_s3_client.list_objects_v2.assert_called_once_with(Bucket=mock_config.s3_adapter.bucket_name, MaxKeys=0)


@pytest.mark.parametrize(
    "input_prefix, expected_stored_prefix, expected_log_prefix_display",
    [
        ("", "", "None"),
        ("   ", "", "None"), # Whitespace only
        ("myprefix", "myprefix/", "myprefix/"),
        ("/myprefix", "myprefix/", "myprefix/"), # Leading slash
        ("myprefix/", "myprefix/", "myprefix/"), # Trailing slash
        ("/myprefix/", "myprefix/", "myprefix/"), # Both slashes
        ("my/multi/level/prefix", "my/multi/level/prefix/", "my/multi/level/prefix/"),
        ("//myprefix//", "myprefix/", "myprefix/"), # Multiple slashes
        ("  leading_space/prefix  ", "leading_space/prefix/", "leading_space/prefix/"), # Leading/trailing spaces around segments
    ]
)
def test_s3_adapter_init_with_prefix(
    input_prefix, expected_stored_prefix, expected_log_prefix_display, mock_boto3_session, mock_s3_client, caplog
):
    """Test S3StorageAdapter initialization with various s3_path_prefix values."""
    mock_session_class, _ = mock_boto3_session
    
    # Create mock config with the specified s3_path_prefix
    mock_config = create_mock_app_settings(
        s3_path_prefix=input_prefix,
        # Pass other args to ensure they are still processed, though defaults in helper are fine
        bucket_name=TEST_BUCKET, 
        region_name=TEST_REGION,
        aws_profile_name=TEST_PROFILE, # Corrected key
        endpoint_url=TEST_ENDPOINT 
    )

    import logging
    with caplog.at_level(logging.INFO, logger="alpha_storage_manager.adapters.s3_adapter"):
        adapter = S3StorageAdapter(config=mock_config)

    assert adapter.s3_path_prefix == expected_stored_prefix
    assert adapter.bucket_name == mock_config.s3_adapter.bucket_name # Check other params still set

    # Verify logger message includes the correct prefix representation
    found_log_message = False
    for record in caplog.records:
        if "Initializing S3 session" in record.getMessage() and f"Prefix: {expected_log_prefix_display}" in record.getMessage():
            found_log_message = True
            break
    if not found_log_message:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        print("Captured logs:")
        for record in caplog.records:
            print(record.getMessage())
        print("Captured stderr:")
        print(stderr_output)
        # Fallback: check stderr output for the expected log message
        if f"Initializing S3 session" in stderr_output and f"Prefix: {expected_log_prefix_display}" in stderr_output:
            found_log_message = True
    assert found_log_message, f"Log message with prefix '{expected_log_prefix_display}' not found.\nCaptured logs: {[r.getMessage() for r in caplog.records]}"

    # Verify session and client were called (params checked in test_s3_adapter_init_success, focus on prefix here)
    mock_session_class.assert_called_once_with(profile_name=mock_config.s3_adapter.aws_profile_name, region_name=mock_config.s3_adapter.region_name)
    if expected_stored_prefix:
        adapter.s3_client.list_objects_v2.assert_called_once_with(Bucket=mock_config.s3_adapter.bucket_name, Prefix=expected_stored_prefix, MaxKeys=0)
    else:
        adapter.s3_client.list_objects_v2.assert_called_once_with(Bucket=mock_config.s3_adapter.bucket_name, MaxKeys=0)


def test_s3_adapter_init_fails_if_config_missing():
    """Test initialization fails if no AppSettings config is provided."""
    with pytest.raises(ConfigurationError, match="S3AdapterSettings not provided in AppSettings."):
        S3StorageAdapter(config=None) # type: ignore

def test_s3_adapter_init_s3_settings_validation_error():
    """Test initialization fails if S3AdapterSettings raises Pydantic ValidationError (e.g. missing bucket_name)."""
    with pytest.raises(pydantic.ValidationError):
        # Attempt to create S3AdapterSettings with missing bucket_name
        S3AdapterSettings(
            region_name=TEST_REGION, # type: ignore
            # bucket_name is deliberately omitted to trigger ValidationError
        )

def test_s3_adapter_init_no_credentials(mock_boto3_session):
    """Test initialization fails on NoCredentialsError."""
    _mock_session_class, mock_session_instance = mock_boto3_session
    mock_session_instance.client.side_effect = NoCredentialsError()
    mock_config = create_mock_app_settings()

    with pytest.raises(ConfigurationError, match="AWS credentials error: "):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_partial_credentials(mock_boto3_session):
    """Test initialization fails on PartialCredentialsError."""
    _mock_session_class, mock_session_instance = mock_boto3_session
    mock_session_instance.client.side_effect = PartialCredentialsError(provider='test', cred_var='test')
    mock_config = create_mock_app_settings()

    with pytest.raises(ConfigurationError, match="AWS credentials error: "):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_bucket_not_found(mock_boto3_session, mock_s3_client):
    """Test initialization fails if bucket check fails with NoSuchBucket."""
    _mock_session_class, _mock_session_instance = mock_boto3_session
    mock_s3_client.list_objects_v2.side_effect = ClientError({'Error': {'Code': 'NoSuchBucket', 'Message': 'Not Found'}}, 'ListObjectsV2')
    mock_config = create_mock_app_settings()

    with pytest.raises(ConfigurationError, match=f"S3 bucket '{TEST_BUCKET}' not found or access denied."):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_invalid_credentials(mock_boto3_session, mock_s3_client):
    """Test initialization fails on invalid credentials during bucket check."""
    _mock_session_class, mock_session_instance = mock_boto3_session
    client_error = ClientError({'Error': {'Code': 'InvalidToken', 'Message': 'The security token included in the request is invalid'}}, 'ListObjectsV2')
    mock_session_instance.client.return_value.list_objects_v2.side_effect = client_error
    mock_config = create_mock_app_settings()

    with pytest.raises(ConfigurationError, match=r"Invalid AWS credentials or token for S3 bucket 'test-alpha-bucket'"):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_invalid_credentials_with_prefix(mock_boto3_session, mock_s3_client):
    """Test initialization fails on invalid credentials during bucket check with prefix."""
    _mock_session_class, mock_session_instance = mock_boto3_session
    client_error = ClientError({'Error': {'Code': 'AuthFailure', 'Message': 'AWS authentication failed'}}, 'ListObjectsV2')
    mock_s3_client_instance = MagicMock()
    mock_s3_client_instance.list_objects_v2.side_effect = client_error
    mock_session_instance.client.return_value = mock_s3_client_instance
    mock_config = create_mock_app_settings(s3_path_prefix="test-prefix/")
        
    with pytest.raises(ConfigurationError, match=r"Invalid AWS credentials or token for S3 bucket 'test-alpha-bucket' with prefix 'test-prefix/'"):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_other_client_error(mock_boto3_session, mock_s3_client):
    """Test initialization fails on other ClientErrors during bucket check."""
    _mock_session_class, _mock_session_instance = mock_boto3_session
    mock_s3_client.list_objects_v2.side_effect = ClientError({'Error': {'Code': 'SomeOtherError', 'Message': 'Oops'}}, 'ListObjectsV2')
    mock_config = create_mock_app_settings()

    with pytest.raises(StorageError, match=f"S3 connection error for bucket '{TEST_BUCKET}':"):
        S3StorageAdapter(config=mock_config)

def test_s3_adapter_init_unexpected_error(mock_boto3_session):
    """Test initialization fails on unexpected errors."""
    _mock_session_class, mock_session_instance = mock_boto3_session
    mock_session_instance.client.side_effect = Exception("Something totally unexpected")
    mock_config = create_mock_app_settings()

    with pytest.raises(StorageError, match=r"^Unexpected S3 initialization error for bucket"):
        S3StorageAdapter(config=mock_config)
