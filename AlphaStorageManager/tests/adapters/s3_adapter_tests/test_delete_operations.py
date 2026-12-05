"""Unit tests for S3StorageAdapter delete_data and delete_version methods.

Covers:
- Successful deletion of individual data objects and entire versions (prefixes).
- Handling of DataNotFound errors when attempting to delete non-existent items.
- Robust error handling for S3 client errors during various stages (head_object, delete_object, list_objects, delete_objects).
- Validation of inputs for delete_version.
"""

import pytest
from botocore.exceptions import ClientError
import re

from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, InputValidationError

# Import S3StorageAdapter for direct instantiation in prefix tests
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Constants and fixtures are imported from conftest.py in the same directory
from .conftest import TEST_BUCKET, TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME, create_mock_app_settings


# --- Test delete_data ---

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json",
        "custom_data.parquet"
    ]
)
def test_delete_data_success(adapter_instance, mock_s3_client, object_name_to_test):
    """Test successful delete_data call for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"

    adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)

    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)
    mock_s3_client.delete_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json",
        "non_existent_flavor.feather"
    ]
)
def test_delete_data_not_found(adapter_instance, mock_s3_client, object_name_to_test):
    """Test delete_data raises DataNotFound if object doesn't exist (on head_object check) for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.head_object.side_effect = ClientError({'Error': {'Code': '404', 'Message': 'Not Found'}}, 'HeadObject')

    with pytest.raises(DataNotFound, match=f"Cannot delete non-existent object '{object_name_to_test}' at {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}"):
        adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)

    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)
    mock_s3_client.delete_object.assert_not_called()

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json"
    ]
)
def test_delete_data_head_client_error(adapter_instance, mock_s3_client, object_name_to_test):
    """Test delete_data raises StorageError on ClientError during head_object check for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.head_object.side_effect = ClientError({'Error': {'Code': 'AccessDenied', 'Message': 'Forbidden'}}, 'HeadObject')

    with pytest.raises(StorageError, match=f"S3 delete_data failed for object '{re.escape(object_name_to_test)}' with key '{re.escape(expected_key)}': An error occurred \\(AccessDenied\\) when calling the HeadObject operation: Forbidden"):
        adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.delete_object.assert_not_called()

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json"
    ]
)
def test_delete_data_delete_client_error(adapter_instance, mock_s3_client, object_name_to_test):
    """Test delete_data raises StorageError on ClientError during delete_object for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.delete_object.side_effect = ClientError({'Error': {'Code': 'InternalError', 'Message': 'Oops'}}, 'DeleteObject')

    with pytest.raises(StorageError, match=f"S3 delete_data failed for object '{re.escape(object_name_to_test)}' with key '{re.escape(expected_key)}': An error occurred \\(InternalError\\) when calling the DeleteObject operation: Oops"):
        adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)

    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)
    mock_s3_client.delete_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json"
    ]
)
def test_delete_data_unexpected_error(adapter_instance, mock_s3_client, object_name_to_test):
    """Test delete_data raises StorageError on unexpected exceptions for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}" # s3_key is logged but not in this specific error message variant
    mock_s3_client.head_object.side_effect = Exception("Something broke")

    with pytest.raises(StorageError, match=f"Unexpected S3 delete_data error for object '{re.escape(object_name_to_test)}': Something broke"):
        adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)

def test_delete_data_input_validation_error(adapter_instance):
    """Test delete_data raises InputValidationError only if object_name is empty (symbol, tag, date can be empty)."""
    err_msg = "object_name cannot be empty."
    # Only object_name empty should raise
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, "")
    # These should NOT raise
    adapter_instance.delete_data("", TEST_TAG, TEST_DATE, ALPHA_FILENAME)
    adapter_instance.delete_data(TEST_SYMBOL, "", TEST_DATE, f"{TEST_SYMBOL}.json")
    adapter_instance.delete_data(TEST_SYMBOL, TEST_TAG, "", ALPHA_FILENAME)

# --- Test delete_version ---

def test_delete_version_success(adapter_instance, mock_s3_client):
    """Test successful delete_version call."""
    expected_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    paginator = mock_s3_client.get_paginator.return_value
    # Simulate finding two objects to delete
    obj1_key = f"{expected_prefix}{ALPHA_FILENAME}"
    obj2_key = f"{expected_prefix}{TEST_SYMBOL}.json"
    paginator.paginate.return_value = [
        {'Contents': [{'Key': obj1_key}, {'Key': obj2_key}]}
    ]
    # Simulate successful delete_objects call
    mock_s3_client.delete_objects.return_value = {
        'Deleted': [{'Key': obj1_key}, {'Key': obj2_key}],
        'Errors': []
    }

    adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_prefix)
    expected_delete_payload = {
        'Objects': [{'Key': obj1_key}, {'Key': obj2_key}],
        'Quiet': False
    }
    mock_s3_client.delete_objects.assert_called_once_with(Bucket=TEST_BUCKET, Delete=expected_delete_payload)

def test_delete_version_not_found(adapter_instance, mock_s3_client):
    """Test delete_version raises DataNotFound if no objects are found under prefix."""
    expected_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [] # No objects found

    with pytest.raises(DataNotFound, match=f"Version not found for deletion at {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_prefix)
    mock_s3_client.delete_objects.assert_not_called()

def test_delete_version_list_client_error(adapter_instance, mock_s3_client):
    """Test delete_version raises StorageError on ClientError during list (paginate)."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = ClientError({'Error': {'Code': 'AccessDenied', 'Message': 'Forbidden'}}, 'ListObjectsV2')

    with pytest.raises(StorageError, match=f"S3 delete_version failed for {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}: .*"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)
    mock_s3_client.delete_objects.assert_not_called()

def test_delete_version_delete_client_error(adapter_instance, mock_s3_client):
    """Test delete_version raises StorageError on ClientError during delete_objects."""
    expected_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    paginator = mock_s3_client.get_paginator.return_value
    obj1_key = f"{expected_prefix}{ALPHA_FILENAME}"
    paginator.paginate.return_value = [
        {'Contents': [{'Key': obj1_key}]}
    ]
    mock_s3_client.delete_objects.side_effect = ClientError({'Error': {'Code': 'InternalError', 'Message': 'Oops'}}, 'DeleteObjects')

    with pytest.raises(StorageError, match=f"S3 delete_version failed for {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}: .*"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    expected_delete_payload = {'Objects': [{'Key': obj1_key}], 'Quiet': False}
    mock_s3_client.delete_objects.assert_called_once_with(Bucket=TEST_BUCKET, Delete=expected_delete_payload)

def test_delete_version_delete_partial_error(adapter_instance, mock_s3_client):
    """Test delete_version raises StorageError if delete_objects reports errors."""
    expected_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    paginator = mock_s3_client.get_paginator.return_value
    obj1_key = f"{expected_prefix}{ALPHA_FILENAME}"
    obj2_key = f"{expected_prefix}{TEST_SYMBOL}.json"
    paginator.paginate.return_value = [
        {'Contents': [{'Key': obj1_key}, {'Key': obj2_key}]}
    ]
    mock_s3_client.delete_objects.return_value = {
        'Deleted': [{'Key': obj1_key}],
        'Errors': [{'Key': obj2_key, 'Code': 'AccessDenied', 'Message': 'Cannot delete this one'}]
    }

    with pytest.raises(StorageError, match=f"Failed to delete some objects for version {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    expected_delete_payload = {'Objects': [{'Key': obj1_key}, {'Key': obj2_key}], 'Quiet': False}
    mock_s3_client.delete_objects.assert_called_once_with(Bucket=TEST_BUCKET, Delete=expected_delete_payload)

def test_delete_version_unexpected_error(adapter_instance, mock_s3_client):
    """Test delete_version raises StorageError on unexpected exceptions."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = Exception("Something broke during list")

    with pytest.raises(StorageError, match="Unexpected S3 delete_version error: .*"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

def test_delete_version_empty_input(adapter_instance):
    """Test delete_version raises InputValidationError on empty input."""
    with pytest.raises(InputValidationError, match="Symbol, tag, and date cannot be empty"):
        adapter_instance.delete_version("", TEST_TAG, TEST_DATE)
    with pytest.raises(InputValidationError, match="Symbol, tag, and date cannot be empty"):
        adapter_instance.delete_version(TEST_SYMBOL, "", TEST_DATE)
    with pytest.raises(InputValidationError, match="Symbol, tag, and date cannot be empty"):
        adapter_instance.delete_version(TEST_SYMBOL, TEST_TAG, "")

# --- Test delete_version with s3_path_prefix ---

def test_delete_version_success_with_prefix(mock_boto3_session, mock_s3_client):
    """Test successful delete_version call when s3_path_prefix is set."""
    test_s3_prefix = "custom_data_area/to_delete/"
    # mock_boto3_session fixture ensures S3 calls are mocked during init
    mock_config = create_mock_app_settings(s3_path_prefix=test_s3_prefix)
    adapter = S3StorageAdapter(config=mock_config)

    base_version_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    full_s3_version_prefix = f"{adapter.s3_path_prefix}{base_version_prefix}" # Use the adapter's already normalized prefix
    
    paginator = mock_s3_client.get_paginator.return_value
    obj1_key = f"{full_s3_version_prefix}{ALPHA_FILENAME}"
    obj2_key = f"{full_s3_version_prefix}{TEST_SYMBOL}.json"
    paginator.paginate.return_value = [
        {'Contents': [{'Key': obj1_key}, {'Key': obj2_key}]}
    ]
    mock_s3_client.delete_objects.return_value = {'Deleted': [{'Key': obj1_key}, {'Key': obj2_key}], 'Errors': []}

    adapter.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=full_s3_version_prefix)
    expected_delete_payload = {'Objects': [{'Key': obj1_key}, {'Key': obj2_key}], 'Quiet': False}
    mock_s3_client.delete_objects.assert_called_once_with(Bucket=TEST_BUCKET, Delete=expected_delete_payload)


def test_delete_version_not_found_with_prefix(mock_boto3_session, mock_s3_client):
    """Test delete_version raises DataNotFound if no objects are found under the prefixed path."""
    test_s3_prefix = "another/prefix/"
    # mock_boto3_session fixture ensures S3 calls are mocked during init
    mock_config = create_mock_app_settings(s3_path_prefix=test_s3_prefix)
    adapter = S3StorageAdapter(config=mock_config)

    base_version_prefix = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/"
    full_s3_version_prefix = f"{adapter.s3_path_prefix}{base_version_prefix}" # Use the adapter's already normalized prefix

    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [] # No objects found

    with pytest.raises(DataNotFound, match=f"Version not found for deletion at {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE} with prefix '{test_s3_prefix}'"):
        adapter.delete_version(TEST_SYMBOL, TEST_TAG, TEST_DATE)

    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=full_s3_version_prefix)
    mock_s3_client.delete_objects.assert_not_called()
