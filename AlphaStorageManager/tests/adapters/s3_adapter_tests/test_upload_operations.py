"""Unit tests for S3StorageAdapter upload_data method.

Tests cover successful data upload, handling of S3 client errors (e.g., AccessDenied),
and unexpected exceptions during the upload process.
"""

import pytest
from botocore.exceptions import ClientError
import re

from alpha_storage_manager.core.exceptions import StorageError, InputValidationError
from alpha_storage_manager.utils.s3_path import build_s3_path

# Constants and fixtures are imported from conftest.py in the same directory
from .conftest import TEST_BUCKET, TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME


@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,  # e.g., data.feather
        f"{TEST_SYMBOL}.json", # e.g., TEST_SYMBOL.json
        "custom_flavor.feather"
    ]
)
def test_upload_data_success(adapter_instance, mock_s3_client, object_name_to_test):
    """Test successful upload_data call with various object names."""
    test_bytes = b"binary test data"
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"

    adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test, test_bytes)

    mock_s3_client.put_object.assert_called_once_with(
        Bucket=TEST_BUCKET,
        Key=expected_key,
        Body=test_bytes
    )


@pytest.mark.parametrize(
    "object_name_to_test, error_code, error_message_detail", [
        (ALPHA_FILENAME, "AccessDenied", "Forbidden"),
        (f"{TEST_SYMBOL}.json", "NoSuchBucket", "The specified bucket does not exist"),
        ("other_data.log", "InvalidObjectState", "The operation is not valid for the object's storage class")
    ]
)
def test_upload_data_client_error(adapter_instance, mock_s3_client, object_name_to_test, error_code, error_message_detail):
    """Test upload_data raises StorageError on S3 ClientError for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    data_bytes = b"test data"
    mock_s3_client.put_object.side_effect = ClientError(
        {'Error': {'Code': error_code, 'Message': error_message_detail}},
        'PutObject'
    )

    # Adapter error: f"S3 upload failed for object '{object_name}' with key '{s3_key}': {e}"
    expected_match_str = f"S3 upload failed for object '{re.escape(object_name_to_test)}' with key '{re.escape(expected_key)}': An error occurred \\({re.escape(error_code)}\\) when calling the PutObject operation: {re.escape(error_message_detail)}"
    with pytest.raises(StorageError, match=expected_match_str):
        adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test, data_bytes)
    mock_s3_client.put_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key, Body=data_bytes)


@pytest.mark.parametrize(
    "object_name_to_test, original_exception_message", [
        (ALPHA_FILENAME, "A general server-side error occurred"),
        (f"{TEST_SYMBOL}.json", "Failed to allocate memory"),
        ("archive.zip", "File system is read-only")
    ]
)
def test_upload_data_unexpected_error(adapter_instance, mock_s3_client, object_name_to_test, original_exception_message):
    """Test upload_data raises StorageError on unexpected exceptions for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    data_bytes = b"test data"
    mock_s3_client.put_object.side_effect = Exception(original_exception_message)

    # Adapter error: f"Unexpected S3 upload error for object '{object_name}': {e}"
    expected_match_str = f"Unexpected S3 upload error for object '{re.escape(object_name_to_test)}': {re.escape(original_exception_message)}"
    with pytest.raises(StorageError, match=expected_match_str):
        adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test, data_bytes)
    mock_s3_client.put_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key, Body=data_bytes)


def test_upload_data_input_validation_error(adapter_instance):
    """Test upload_data raises InputValidationError only if object_name is empty (symbol, tag, date can be empty)."""
    data_bytes = b"some data"
    get_s3_key_err_msg = "object_name cannot be empty."
    # Only object_name empty should raise
    with pytest.raises(InputValidationError, match=re.escape(get_s3_key_err_msg)):
        adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, "", data_bytes)
    # These should NOT raise
    adapter_instance.upload_data("", TEST_TAG, TEST_DATE, ALPHA_FILENAME, data_bytes)
    adapter_instance.upload_data(TEST_SYMBOL, "", TEST_DATE, f"{TEST_SYMBOL}.json", data_bytes)
    adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, "", ALPHA_FILENAME, data_bytes)
    # Validation for empty data_bytes (specific to upload_data)
    upload_data_specific_err_msg = "Data bytes cannot be empty for upload."
    with pytest.raises(InputValidationError, match=re.escape(upload_data_specific_err_msg)):
        adapter_instance.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME, b"")
