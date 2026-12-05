"""Unit tests for S3StorageAdapter download_data method.

Tests cover successful data download, handling of S3 'NoSuchKey' (DataNotFound),
other S3 client errors (e.g., AccessDenied), and unexpected exceptions during download.
"""

import pytest
from unittest.mock import MagicMock
from botocore.exceptions import ClientError
import re

from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, InputValidationError

# Constants and fixtures are imported from conftest.py in the same directory
from .conftest import TEST_BUCKET, TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME


@pytest.mark.parametrize(
    "object_name_to_test, content_to_download", [
        (ALPHA_FILENAME, b"downloaded alpha data"),
        (f"{TEST_SYMBOL}.json", b"downloaded config data"),
        ("custom_data.parquet", b"custom downloaded content")
    ]
)
def test_download_data_success(adapter_instance, mock_s3_client, object_name_to_test, content_to_download):
    """Test successful download_data call with various object names."""
    expected_bytes = content_to_download
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_body = MagicMock()
    mock_body.read.return_value = expected_bytes
    mock_s3_client.get_object.return_value = {'Body': mock_body, 'ResponseMetadata': {'HTTPStatusCode': 200}}

    result_bytes = adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)

    assert result_bytes == expected_bytes
    mock_s3_client.get_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)
    mock_body.read.assert_called_once()

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,
        f"{TEST_SYMBOL}.json",
        "non_existent_flavor.feather"
    ]
)
def test_download_data_not_found(adapter_instance, mock_s3_client, object_name_to_test):
    """Test download_data raises DataNotFound if S3 returns NoSuchKey for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.get_object.side_effect = ClientError(
        {'Error': {'Code': 'NoSuchKey', 'Message': 'The specified key does not exist.'}},
        'GetObject'
    )
    # Adapter error: f"Object '{object_name}' not found for {symbol}/{tag}/{date}"
    expected_err_msg = f"Object '{re.escape(object_name_to_test)}' not found for {TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}"
    with pytest.raises(DataNotFound, match=expected_err_msg):
        adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.get_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)


@pytest.mark.parametrize(
    "object_name_to_test, error_code, error_message_detail", [
        (ALPHA_FILENAME, "AccessDenied", "Forbidden"),
        (f"{TEST_SYMBOL}.json", "InternalError", "We encountered an internal error. Please try again."),
        ("another_file.txt", "ServiceUnavailable", "Reduce your request rate.")
    ]
)
def test_download_data_client_error(adapter_instance, mock_s3_client, object_name_to_test, error_code, error_message_detail):
    """Test download_data raises StorageError on non-NoSuchKey ClientErrors for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.get_object.side_effect = ClientError(
        {'Error': {'Code': error_code, 'Message': error_message_detail}},
        'GetObject'
    )
    # Adapter error: f"S3 download failed for object '{object_name}' with key '{s3_key}': {e}"
    # The {e} part includes 'An error occurred (...) when calling the GetObject operation: ...'
    expected_match_str = f"S3 download failed for object '{re.escape(object_name_to_test)}' with key '{re.escape(expected_key)}': An error occurred \\({re.escape(error_code)}\\) when calling the GetObject operation: {re.escape(error_message_detail)}"
    with pytest.raises(StorageError, match=expected_match_str):
        adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.get_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)


@pytest.mark.parametrize(
    "object_name_to_test, original_exception_message", [
        (ALPHA_FILENAME, "Disk is full"),
        (f"{TEST_SYMBOL}.json", "Network connection timed out"),
        ("some_other_data.bin", "Unexpected item in wormhole")
    ]
)
def test_download_data_unexpected_error(adapter_instance, mock_s3_client, object_name_to_test, original_exception_message):
    """Test download_data raises StorageError on unexpected exceptions with various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.get_object.side_effect = Exception(original_exception_message)

    # Adapter error: f"Unexpected S3 download error for object '{object_name}': {e}"
    expected_match_str = f"Unexpected S3 download error for object '{re.escape(object_name_to_test)}': {re.escape(original_exception_message)}"
    with pytest.raises(StorageError, match=expected_match_str):
        adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.get_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)


def test_download_data_input_validation_error(adapter_instance):
    """Test download_data raises InputValidationError only if object_name is empty (symbol, tag, date can be empty)."""
    err_msg = "object_name cannot be empty."
    # Only object_name empty should raise
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, "")
    # These should NOT raise
    adapter_instance.download_data("", TEST_TAG, TEST_DATE, ALPHA_FILENAME)
    adapter_instance.download_data(TEST_SYMBOL, "", TEST_DATE, f"{TEST_SYMBOL}.json")
    adapter_instance.download_data(TEST_SYMBOL, TEST_TAG, "", ALPHA_FILENAME)
