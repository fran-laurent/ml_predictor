"""Tests for S3StorageAdapter s3_path_prefix handling."""

import pytest
from unittest.mock import patch, MagicMock

from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.utils.s3_path import build_s3_path
from alpha_storage_manager.core.exceptions import ConfigurationError
from .conftest import create_mock_app_settings

# Constants for testing
TEST_BUCKET_NAME = "test-bucket"
TEST_SYMBOL = "TESTSYM"
TEST_TAG = "v1.0"
TEST_DATE = "2023-01-01"
ALPHA_FILENAME = "alpha_data.feather"
CONFIG_FILENAME = f"{TEST_SYMBOL}.json"


@pytest.mark.parametrize(
    "input_prefix, expected_stored_prefix",
    [
        (None, ""),
        ("", ""),
        ("   ", ""),  # Whitespace only
        ("myprefix", "myprefix/"),
        ("/myprefix/", "myprefix/"), # Leading and trailing slashes
        ("myprefix/", "myprefix/"),  # Trailing slash
        ("/myprefix", "myprefix/"),   # Leading slash
        ("deep/path/prefix", "deep/path/prefix/"),
        ("/deep/path/prefix/", "deep/path/prefix/"),
    ],
)
@patch('boto3.Session') # Mock boto3.Session to control s3_client creation
def test_s3_adapter_init_s3_path_prefix_cleaning(mock_boto_session, input_prefix, expected_stored_prefix):
    """Test S3StorageAdapter __init__ correctly cleans and stores s3_path_prefix."""
    # Setup mock session and client
    mock_s3_client = MagicMock()
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(
        bucket_name=TEST_BUCKET_NAME, 
        s3_path_prefix=input_prefix
    )
    adapter = S3StorageAdapter(config=mock_config)
    assert adapter.s3_path_prefix == expected_stored_prefix

    # Check that the S3 validation call in __init__ uses the correct prefix
    expected_validation_prefix = expected_stored_prefix if expected_stored_prefix else None # list_objects_v2 takes None, not "" for no prefix
    if expected_validation_prefix:
         mock_s3_client.list_objects_v2.assert_called_once_with(Bucket=TEST_BUCKET_NAME, MaxKeys=0, Prefix=expected_validation_prefix)
    else:
         mock_s3_client.list_objects_v2.assert_called_once_with(Bucket=TEST_BUCKET_NAME, MaxKeys=0) # No Prefix argument if empty

@pytest.mark.parametrize(
    "s3_path_prefix_in_adapter, expected_key_prefix",
    [
        ("", ""),  # No prefix in adapter
        ("customprefix/", "customprefix/"), # Prefix in adapter
    ],
)
@pytest.mark.parametrize(
    "object_name_param, expected_filename_in_key",
    [
        (ALPHA_FILENAME, ALPHA_FILENAME),
        (CONFIG_FILENAME, CONFIG_FILENAME),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_get_s3_key_with_prefix(
    mock_boto_session, s3_path_prefix_in_adapter, expected_key_prefix, object_name_param, expected_filename_in_key
):
    """Test _get_s3_key correctly prepends the s3_path_prefix and uses object_name."""
    mock_s3_client = MagicMock()
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(
        bucket_name=TEST_BUCKET_NAME, 
        s3_path_prefix=s3_path_prefix_in_adapter # Initialize adapter with this prefix
    )
    adapter = S3StorageAdapter(config=mock_config)
    # Ensure the adapter stored it as expected (e.g. added trailing slash if needed)
    # This relies on the previous test's correctness for prefix cleaning.
    # For this test, we assume s3_path_prefix_in_adapter IS the cleaned one for simplicity if it's not empty.
    # A more robust way would be to re-calculate expected_stored_prefix here too.
    if s3_path_prefix_in_adapter and not s3_path_prefix_in_adapter.endswith('/'):
        internal_adapter_prefix = s3_path_prefix_in_adapter + '/'
    else:
        internal_adapter_prefix = s3_path_prefix_in_adapter
    
    assert adapter.s3_path_prefix == internal_adapter_prefix

    # Call _get_s3_key directly (it's a protected member, but we're testing its specific logic)
    generated_key = build_s3_path(
        TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_param, prefix=adapter.s3_path_prefix, trailing_slash=False
    )

    expected_base_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{expected_filename_in_key}"
    # The expected_key_prefix here is the prefix part that _get_s3_key should add.
    # If s3_path_prefix_in_adapter was "customprefix/", then expected_key_prefix should be "customprefix/"
    # If s3_path_prefix_in_adapter was "", then expected_key_prefix should be ""
    assert generated_key == f"{expected_key_prefix}{expected_base_key}"

# Test case for when bucket_name is empty during init
@patch('boto3.Session')
def test_s3_adapter_init_empty_bucket_name(mock_boto_session):
    """Test S3StorageAdapter __init__ raises ConfigurationError for empty bucket_name."""
    with pytest.raises(ConfigurationError, match="S3 bucket_name cannot be empty."):
        mock_config = create_mock_app_settings(bucket_name="", s3_path_prefix="any/prefix")
        S3StorageAdapter(config=mock_config) # This line should now raise the ConfigurationError
    mock_boto_session.assert_not_called() # boto3.Session should not be called if validation fails early


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_key_prefix",
    [
        (None, ""),  # No prefix configured
        ("data/", "data/"), # Prefix configured
    ],
)
@patch('boto3.Session')
def test_s3_adapter_upload_data_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_key_prefix):
    """Test upload_data uses the s3_path_prefix correctly in the S3 key."""
    mock_s3_client = MagicMock()
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    test_data_bytes = b"some data"

    adapter.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME, test_data_bytes)

    expected_base_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{ALPHA_FILENAME}"
    expected_final_key = f"{expected_s3_key_prefix}{expected_base_key}"
    mock_s3_client.put_object.assert_called_once_with(
        Bucket=TEST_BUCKET_NAME, Key=expected_final_key, Body=test_data_bytes
    )


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_key_prefix",
    [
        (None, ""),
        ("archive/", "archive/"),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_download_data_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_key_prefix):
    """Test download_data uses the s3_path_prefix correctly in the S3 key."""
    mock_s3_client = MagicMock()
    mock_s3_client.get_object.return_value = {'Body': MagicMock(read=lambda: b"data")}
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    adapter.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME)

    expected_base_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{ALPHA_FILENAME}"
    expected_final_key = f"{expected_s3_key_prefix}{expected_base_key}"
    mock_s3_client.get_object.assert_called_once_with(Bucket=TEST_BUCKET_NAME, Key=expected_final_key)


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_key_prefix",
    [
        (None, ""),
        ("check/", "check/"),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_version_exists_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_key_prefix):
    """Test version_exists uses the s3_path_prefix correctly in the S3 key."""
    mock_s3_client = MagicMock()
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    adapter.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME)

    expected_base_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{ALPHA_FILENAME}"
    expected_final_key = f"{expected_s3_key_prefix}{expected_base_key}"
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET_NAME, Key=expected_final_key)


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_key_prefix",
    [
        (None, ""),
        ("delete_me/", "delete_me/"),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_delete_data_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_key_prefix):
    """Test delete_data uses the s3_path_prefix correctly in the S3 key."""
    mock_s3_client = MagicMock()
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    # Mock head_object to simulate object existence before deletion
    mock_s3_client.head_object.return_value = True 

    adapter.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME)

    expected_base_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{ALPHA_FILENAME}"
    expected_final_key = f"{expected_s3_key_prefix}{expected_base_key}"
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET_NAME, Key=expected_final_key)
    mock_s3_client.delete_object.assert_called_once_with(Bucket=TEST_BUCKET_NAME, Key=expected_final_key)


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_prefix_for_list",
    [
        (None, f"{TEST_SYMBOL}/"), # No adapter prefix, so S3 prefix is just symbol/
        ("my_data/", f"my_data/{TEST_SYMBOL}/"), # Adapter prefix is prepended
    ],
)
@patch('boto3.Session')
def test_s3_adapter_list_versions_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_prefix_for_list):
    """Test list_versions uses the s3_path_prefix correctly in S3 paginator calls."""
    mock_s3_client = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = iter([]) # Simulate no versions found
    mock_s3_client.get_paginator.return_value = mock_paginator
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    adapter.list_versions(TEST_SYMBOL, TEST_DATE)

    mock_s3_client.get_paginator.assert_called_once_with('list_objects_v2')
    mock_paginator.paginate.assert_called_once_with(
        Bucket=TEST_BUCKET_NAME, Prefix=expected_s3_prefix_for_list, Delimiter='/'
    )


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_prefix_for_list",
    [
        (None, f"{TEST_SYMBOL}/{TEST_TAG}/"),
        ("custom/prefix/", f"custom/prefix/{TEST_SYMBOL}/{TEST_TAG}/"),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_list_dates_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_prefix_for_list):
    """Test list_dates uses the s3_path_prefix correctly in S3 paginator calls."""
    mock_s3_client = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = iter([]) # Simulate no dates found
    mock_s3_client.get_paginator.return_value = mock_paginator
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    adapter.list_dates(TEST_SYMBOL, TEST_TAG)

    mock_s3_client.get_paginator.assert_called_once_with('list_objects_v2')
    mock_paginator.paginate.assert_called_once_with(
        Bucket=TEST_BUCKET_NAME, Prefix=expected_s3_prefix_for_list, Delimiter='/'
    )


@pytest.mark.parametrize(
    "s3_path_prefix_config, expected_s3_prefix_for_delete_list",
    [
        (None, f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"),
        ("to_delete/", f"to_delete/{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"),
    ],
)
@patch('boto3.Session')
def test_s3_adapter_delete_version_with_prefix(mock_boto_session, s3_path_prefix_config, expected_s3_prefix_for_delete_list):
    """Test delete_version uses s3_path_prefix for listing objects and deleting them."""
    mock_s3_client = MagicMock()
    mock_paginator = MagicMock()
    # Simulate finding one object to delete
    object_key_to_delete = f"{expected_s3_prefix_for_delete_list}alpha_data.feather"
    mock_paginator.paginate.return_value = iter([{'Contents': [{'Key': object_key_to_delete}]}])
    mock_s3_client.get_paginator.return_value = mock_paginator
    # Simulate a successful delete_objects call (no 'Errors' key in response)
    mock_s3_client.delete_objects.return_value = {}
    mock_session_instance = MagicMock()
    mock_session_instance.client.return_value = mock_s3_client
    mock_boto_session.return_value = mock_session_instance

    mock_config = create_mock_app_settings(bucket_name=TEST_BUCKET_NAME, s3_path_prefix=s3_path_prefix_config)
    adapter = S3StorageAdapter(config=mock_config)
    adapter.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    # Check paginator call for listing objects to delete
    mock_s3_client.get_paginator.assert_called_once_with('list_objects_v2')
    mock_paginator.paginate.assert_called_once_with(
        Bucket=TEST_BUCKET_NAME, Prefix=expected_s3_prefix_for_delete_list
    )
    # Check delete_objects call
    mock_s3_client.delete_objects.assert_called_once_with(
        Bucket=TEST_BUCKET_NAME,
        Delete={'Objects': [{'Key': object_key_to_delete}], 'Quiet': False}
    )
