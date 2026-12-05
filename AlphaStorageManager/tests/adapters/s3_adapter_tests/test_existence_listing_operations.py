"""Unit tests for S3StorageAdapter existence and listing operations.

Covers:
- version_exists (checks if specific data type exists for a version)
- list_versions (lists tags for a symbol and date)
- list_dates (lists dates for a symbol and tag)

Tests include success cases, handling of 'Not Found' scenarios, S3 client errors,
and input validation.
"""

import pytest
import re
from unittest.mock import MagicMock, patch
from botocore.exceptions import ClientError

from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, InputValidationError

# Import S3StorageAdapter for direct instantiation in prefix tests
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.utils.s3_path import build_s3_path

# Constants and fixtures are imported from conftest.py in the same directory
from .conftest import TEST_BUCKET, TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME, create_mock_app_settings

# --- Tests for S3StorageAdapter.version_exists (aliased as data_exists in concept) ---

@pytest.mark.parametrize(
    "object_name_to_test", [
        ALPHA_FILENAME,  # e.g., data.feather
        f"{TEST_SYMBOL}.json", # e.g., TEST_SYMBOL.json
        "custom_flavor.feather"
    ]
)
def test_version_exists_true(adapter_instance, mock_s3_client, object_name_to_test):
    """Test version_exists returns True when object_name data exists."""
    mock_s3_client.head_object.return_value = {'ResponseMetadata': {'HTTPStatusCode': 200}}
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    assert adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test) is True
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

@pytest.mark.parametrize(
    "object_name_to_test, s3_error_code", [
        (ALPHA_FILENAME, 'NoSuchKey'),
        (f"{TEST_SYMBOL}.json", '404'), # Test with '404' as well
        ("non_existent_object.dat", 'NoSuchKey')
    ]
)
def test_version_exists_false_nosuchkey(adapter_instance, mock_s3_client, object_name_to_test, s3_error_code):
    """Test version_exists returns False if S3 returns NoSuchKey or 404 for the object_name."""
    mock_s3_client.head_object.side_effect = ClientError({'Error': {'Code': s3_error_code, 'Message': 'Not Found'}}, 'HeadObject')
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    assert adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test) is False
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

@pytest.mark.parametrize(
    "object_name_to_test, error_code, error_message", [
        (ALPHA_FILENAME, 'AccessDenied', 'Forbidden'),
        (f"{TEST_SYMBOL}.json", 'InternalError', 'Server Error'),
        ("another_object.parquet", 'InvalidRequest', 'Bad Request')
    ]
)
def test_version_exists_client_error_other(adapter_instance, mock_s3_client, object_name_to_test, error_code, error_message):
    """Test version_exists raises StorageError on non-404 ClientErrors for various object names and errors."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.head_object.side_effect = ClientError(
        {'Error': {'Code': error_code, 'Message': error_message}},
        'HeadObject'
    )
    # Adapter error: f"S3 head_object failed for key '{s3_key}' (object '{object_name}') in bucket '{self.bucket_name}'. Error: {e}"
    # Note: TEST_BUCKET is available from conftest.py
    expected_match_str = f"S3 head_object failed for key '{re.escape(expected_key)}' \\(object '{re.escape(object_name_to_test)}'\\) in bucket '{re.escape(TEST_BUCKET)}'\\. Error: An error occurred \\({re.escape(error_code)}\\) when calling the HeadObject operation: {re.escape(error_message)}"
    with pytest.raises(StorageError, match=re.compile(expected_match_str)):
        adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

@pytest.mark.parametrize(
    "object_name_to_test, original_exception_message", [
        (ALPHA_FILENAME, "System overheating"),
        (f"{TEST_SYMBOL}.json", "Cosmic ray interference"),
        ("something_else.bin", "The cat walked on the keyboard")
    ]
)
def test_version_exists_unexpected_error(adapter_instance, mock_s3_client, object_name_to_test, original_exception_message):
    """Test version_exists raises StorageError on unexpected exceptions for various object names."""
    expected_key = f"{TEST_SYMBOL}/{TEST_TAG}/{TEST_DATE}/{object_name_to_test}"
    mock_s3_client.head_object.side_effect = Exception(original_exception_message)

    # Adapter error: f"Unexpected S3 version_exists error for object '{object_name}' key '{s3_key}': {e}"
    expected_match_str = f"Unexpected S3 version_exists error for object '{re.escape(object_name_to_test)}' key '{re.escape(expected_key)}': {re.escape(original_exception_message)}"
    with pytest.raises(StorageError, match=re.compile(expected_match_str)):
        adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, object_name_to_test)
    mock_s3_client.head_object.assert_called_once_with(Bucket=TEST_BUCKET, Key=expected_key)

def test_version_exists_input_validation_error(adapter_instance):
    """Test version_exists raises InputValidationError for invalid inputs."""
    err_msg = "Symbol, tag, date, and object_name cannot be empty for version_exists."
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.version_exists("", TEST_TAG, TEST_DATE, ALPHA_FILENAME)
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.version_exists(TEST_SYMBOL, "", TEST_DATE, f"{TEST_SYMBOL}.json")
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, "", ALPHA_FILENAME)
    with pytest.raises(InputValidationError, match=re.escape(err_msg)):
        adapter_instance.version_exists(TEST_SYMBOL, TEST_TAG, TEST_DATE, "")

# --- Tests for S3StorageAdapter.list_versions (serves as list_tags) ---

def test_list_versions_success(adapter_instance, mock_s3_client):
    """Test successful list_versions call."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': f'{TEST_SYMBOL}/v1.0/'}, {'Prefix': f'{TEST_SYMBOL}/v2.1/'}]},
        {'CommonPrefixes': [{'Prefix': f'{TEST_SYMBOL}/v0.9-beta/'}]}
    ]
    def list_objects_check(*args, **kwargs):
        prefix = kwargs.get('Prefix', '')
        if prefix == f'{TEST_SYMBOL}/v1.0/{TEST_DATE}/': return {'KeyCount': 1}
        if prefix == f'{TEST_SYMBOL}/v2.1/{TEST_DATE}/': return {'KeyCount': 0}
        if prefix == f'{TEST_SYMBOL}/v0.9-beta/{TEST_DATE}/': return {'KeyCount': 2}
        return {'KeyCount': 0}
    mock_s3_client.list_objects_v2.side_effect = list_objects_check
    mock_s3_client.list_objects_v2.reset_mock()

    versions = adapter_instance.list_versions(TEST_SYMBOL, TEST_DATE)

    assert sorted(versions) == ['v0.9-beta', 'v1.0']
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/', Delimiter='/')
    assert mock_s3_client.list_objects_v2.call_count == 3
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/v1.0/{TEST_DATE}/', MaxKeys=1)
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/v2.1/{TEST_DATE}/', MaxKeys=1)
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/v0.9-beta/{TEST_DATE}/', MaxKeys=1)

def test_list_versions_no_tags(adapter_instance, mock_s3_client):
    """Test list_versions when no tags exist for the symbol."""
    mock_s3_client.list_objects_v2.reset_mock()
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = []

    versions = adapter_instance.list_versions(TEST_SYMBOL, TEST_DATE)
    assert versions == []
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/', Delimiter='/')
    mock_s3_client.list_objects_v2.assert_not_called()

def test_list_versions_no_matching_date(adapter_instance, mock_s3_client):
    """Test list_versions when tags exist but not for the specified date."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': f'{TEST_SYMBOL}/v1.0/'}]}
    ]
    mock_s3_client.list_objects_v2.return_value = {'KeyCount': 0}
    mock_s3_client.list_objects_v2.reset_mock()

    versions = adapter_instance.list_versions(TEST_SYMBOL, TEST_DATE)
    assert versions == []
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/', Delimiter='/')
    mock_s3_client.list_objects_v2.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/v1.0/{TEST_DATE}/', MaxKeys=1)

def test_list_versions_client_error(adapter_instance, mock_s3_client):
    """Test list_versions raises StorageError on S3 ClientError."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = ClientError({'Error': {'Code': 'AccessDenied', 'Message': 'Forbidden'}}, 'ListObjectsV2')

    with pytest.raises(StorageError, match=f"S3 list_versions failed for symbol='{TEST_SYMBOL}' date='{TEST_DATE}':"):
        adapter_instance.list_versions(TEST_SYMBOL, TEST_DATE)

def test_list_versions_unexpected_error(adapter_instance, mock_s3_client):
    """Test list_versions raises StorageError on unexpected exceptions."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = Exception("Something broke")

    with pytest.raises(StorageError, match="Unexpected S3 list_versions error:"):
        adapter_instance.list_versions(TEST_SYMBOL, TEST_DATE)

# def test_list_versions_empty_input(adapter_instance):
#     """Test list_versions raises InputValidationError on empty input."""
#     with pytest.raises(InputValidationError, match="Symbol and date cannot be empty"):
#         adapter_instance.list_versions("", TEST_DATE)
#     with pytest.raises(InputValidationError, match="Symbol and date cannot be empty"):
#         adapter_instance.list_versions(TEST_SYMBOL, "")

# --- Tests for S3StorageAdapter.list_versions with s3_path_prefix ---

def test_list_versions_success_with_prefix(mock_boto3_session, mock_s3_client):
    """Test successful list_versions call when s3_path_prefix is set."""
    test_prefix = "custom/path/prefix/"
    mock_config = create_mock_app_settings(s3_path_prefix=test_prefix) # Using TEST_BUCKET by default
    adapter = S3StorageAdapter(config=mock_config)
    
    # Explicitly set adapter.s3_client to the mock_s3_client fixture for clarity,
    # though it's already the same instance used by __init__ via mock_boto3_session.
    adapter.s3_client = mock_s3_client

    # Reset the mock for list_objects_v2 after __init__ has made its call.
    # This allows us to assert calls made only by the list_versions method.
    mock_s3_client.list_objects_v2.reset_mock()
    
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [
            {'Prefix': f'{test_prefix}{TEST_SYMBOL}/v1.0/'},
            {'Prefix': f'{test_prefix}{TEST_SYMBOL}/v1.1/'}
        ]},
        {'CommonPrefixes': [{'Prefix': f'{test_prefix}{TEST_SYMBOL}/v2.0/'}]}
    ]
    
    # Ensure no side_effect from fixture setup is active that might interfere with specific test logic.
    # The mock_s3_client fixture sets a default return_value for list_objects_v2,
    # which is fine for __init__, but for list_versions, we want a specific side_effect.
    mock_s3_client.list_objects_v2.side_effect = None 
    mock_s3_client.list_objects_v2.return_value = None # Clear any default return_value too, rely on side_effect.

    call_log_lv = [] # Optional: for debugging the side_effect's behavior
    def side_effect_for_list_versions_calls(*args, **kwargs):
        prefix_for_call = kwargs.get('Prefix')
        max_keys_for_call = kwargs.get('MaxKeys')
        
        if max_keys_for_call == 1: # Expected from list_versions internal checks
            response = {'KeyCount': 1, 'Name': TEST_BUCKET, 'Prefix': prefix_for_call}
            call_log_lv.append({'kwargs': kwargs, 'returned': response}) # Optional: for debugging
            return response
        
        # Fallback for unexpected calls to this specific mock client instance's side_effect.
        # This shouldn't be hit if the test and code are correct.
        return {'KeyCount': 0} 

    mock_s3_client.list_objects_v2.side_effect = side_effect_for_list_versions_calls
        
    # After reset_mock(), call_count should be 0 before the operation
    assert mock_s3_client.list_objects_v2.call_count == 0, \
        f"Expected 0 calls to mock_s3_client.list_objects_v2 before list_versions (after reset), got {mock_s3_client.list_objects_v2.call_count}"
    
    versions = adapter.list_versions(TEST_SYMBOL, TEST_DATE)
        
    assert sorted(versions) == ['v1.0', 'v1.1', 'v2.0']
    expected_s3_prefix_for_tags = f'{test_prefix}{TEST_SYMBOL}/'
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_s3_prefix_for_tags, Delimiter='/')
        
    # list_versions should make 3 calls to mock_s3_client.list_objects_v2 (one for each version tag found).
    assert mock_s3_client.list_objects_v2.call_count == 3, \
        f"Expected 3 calls to mock_s3_client.list_objects_v2 by list_versions, got {mock_s3_client.list_objects_v2.call_count}"
        
    # Verify prefixes for these 3 calls
    expected_prefixes_for_checks = [
        f"{test_prefix}{TEST_SYMBOL}/v1.0/{TEST_DATE}/",
        f"{test_prefix}{TEST_SYMBOL}/v1.1/{TEST_DATE}/",
        f"{test_prefix}{TEST_SYMBOL}/v2.0/{TEST_DATE}/"
    ]
    # Extract actual called prefixes from the mock's call_args_list
    called_prefixes = []
    for call_args in mock_s3_client.list_objects_v2.call_args_list:
        # call_args is a tuple: (pos_args, kw_args) or just (kw_args) if using unittest.mock.call
        # We expect kwargs to be used for Bucket, Prefix, MaxKeys
        if isinstance(call_args, tuple) and len(call_args) > 0:
            args_dict = call_args[1] if len(call_args) == 2 else call_args[0]
            if 'Prefix' in args_dict:
                called_prefixes.append(args_dict['Prefix'])
        elif hasattr(call_args, 'kwargs') and 'Prefix' in call_args.kwargs: # For unittest.mock.call objects
            called_prefixes.append(call_args.kwargs['Prefix'])
            
    assert sorted(called_prefixes) == sorted(expected_prefixes_for_checks), \
        f"Prefixes called not as expected. Got: {sorted(called_prefixes)}, Expected: {sorted(expected_prefixes_for_checks)}"

def test_list_versions_no_tags_with_prefix(mock_boto3_session, mock_s3_client):
    """Test list_versions returns empty list when no tags exist and s3_path_prefix is set."""
    test_prefix = "myprefix/data/"
    mock_config = create_mock_app_settings(s3_path_prefix=test_prefix) # Using TEST_BUCKET by default
    adapter = S3StorageAdapter(config=mock_config)
    # __init__ will make one call to list_objects_v2 with Prefix=test_prefix and MaxKeys=0.
    adapter.s3_client = mock_s3_client
    
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [] # No common prefixes found
    
    # Record call count before the operation
    calls_before_operation = mock_s3_client.list_objects_v2.call_count # Should be 1 due to __init__

    versions = adapter.list_versions(TEST_SYMBOL, TEST_DATE)
    assert versions == []
    expected_s3_paginate_prefix = f'{test_prefix}{TEST_SYMBOL}/'
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_s3_paginate_prefix, Delimiter='/')
        
    # list_versions should not make any *additional* list_objects_v2 calls as no tags were found.
    # So, the total call count should remain what it was after __init__.
    assert mock_s3_client.list_objects_v2.call_count == calls_before_operation
        
    # Specifically, verify the call made by __init__
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=test_prefix, MaxKeys=0)

def test_list_versions_no_data_for_date_with_prefix(mock_boto3_session, mock_s3_client):
    """Test list_versions returns empty list when tags exist but no data for the date and s3_path_prefix is set."""
    test_prefix = "some/prefix/"
    mock_config = create_mock_app_settings(s3_path_prefix=test_prefix) # Using TEST_BUCKET by default
    adapter = S3StorageAdapter(config=mock_config)
    adapter.s3_client = mock_s3_client

    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': f'{test_prefix}{TEST_SYMBOL}/v1.0/'}]}
    ]
    mock_s3_client.list_objects_v2.return_value = {'KeyCount': 0}

    # Record call count before the operation
    calls_before_operation = mock_s3_client.list_objects_v2.call_count # Should be 1 due to __init__

    versions = adapter.list_versions(TEST_SYMBOL, TEST_DATE)
    assert versions == []
    expected_s3_prefix = f'{test_prefix}{TEST_SYMBOL}/'
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_s3_prefix, Delimiter='/')
    
    # list_versions should make one additional list_objects_v2 call to check for data.
    assert mock_s3_client.list_objects_v2.call_count == calls_before_operation + 1
        
    # Verify the call made by __init__ and the one within list_versions
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=test_prefix, MaxKeys=0)
    mock_s3_client.list_objects_v2.assert_any_call(Bucket=TEST_BUCKET, Prefix=f'{test_prefix}{TEST_SYMBOL}/v1.0/{TEST_DATE}/', MaxKeys=1)


# --- Tests for S3StorageAdapter.list_dates ---

def test_list_dates_success(adapter_instance, mock_s3_client):
    """Test successful list_dates call."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': f'{TEST_SYMBOL}/{TEST_TAG}/2023-10-26/'}, {'Prefix': f'{TEST_SYMBOL}/{TEST_TAG}/2023-10-27/'}]},
        {'CommonPrefixes': [{'Prefix': f'{TEST_SYMBOL}/{TEST_TAG}/2024-01-01/'}]}
    ]

    dates = adapter_instance.list_dates(TEST_SYMBOL, TEST_TAG)

    assert sorted(dates) == ['2023-10-26', '2023-10-27', '2024-01-01']
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/{TEST_TAG}/', Delimiter='/')

def test_list_dates_no_dates(adapter_instance, mock_s3_client):
    """Test list_dates when no dates exist for the symbol/tag."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = []

    dates = adapter_instance.list_dates(TEST_SYMBOL, TEST_TAG)
    assert dates == []
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=f'{TEST_SYMBOL}/{TEST_TAG}/', Delimiter='/')

def test_list_dates_client_error(adapter_instance, mock_s3_client):
    """Test list_dates raises StorageError on S3 ClientError."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = ClientError({'Error': {'Code': 'AccessDenied', 'Message': 'Forbidden'}}, 'ListObjectsV2')

    with pytest.raises(StorageError, match=f"S3 list_dates failed for symbol='{TEST_SYMBOL}' tag='{TEST_TAG}':"):
        adapter_instance.list_dates(TEST_SYMBOL, TEST_TAG)

def test_list_dates_unexpected_error(adapter_instance, mock_s3_client):
    """Test list_dates raises StorageError on unexpected exceptions."""
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.side_effect = Exception("Something broke")

    with pytest.raises(StorageError, match="Unexpected S3 list_dates error:"):
        adapter_instance.list_dates(TEST_SYMBOL, TEST_TAG)

# def test_list_dates_empty_input(adapter_instance):
#     """Test list_dates raises InputValidationError on empty input."""
#     with pytest.raises(InputValidationError, match="Symbol and tag cannot be empty"):
#         adapter_instance.list_dates("", TEST_TAG)
#     with pytest.raises(InputValidationError, match="Symbol and tag cannot be empty"):
#         adapter_instance.list_dates(TEST_SYMBOL, "")

# --- Tests for S3StorageAdapter.list_dates with s3_path_prefix ---

def test_list_dates_success_with_prefix(mock_boto3_session, mock_s3_client):
    """Test successful list_dates call when s3_path_prefix is set."""
    test_prefix = "archive/2023/"
    mock_config = create_mock_app_settings(s3_path_prefix=test_prefix) # Using TEST_BUCKET by default
    adapter = S3StorageAdapter(config=mock_config)
    adapter.s3_client = mock_s3_client

    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [
            {'Prefix': f'{test_prefix}{TEST_SYMBOL}/{TEST_TAG}/2023-10-26/'},
            {'Prefix': f'{test_prefix}{TEST_SYMBOL}/{TEST_TAG}/2023-10-27/'}
        ]},
        {'CommonPrefixes': [{'Prefix': f'{test_prefix}{TEST_SYMBOL}/{TEST_TAG}/2024-01-01/'}]}
    ]

    dates = adapter.list_dates(TEST_SYMBOL, TEST_TAG)

    assert sorted(dates) == ['2023-10-26', '2023-10-27', '2024-01-01']
    expected_s3_prefix = f'{test_prefix}{TEST_SYMBOL}/{TEST_TAG}/'
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_s3_prefix, Delimiter='/')

def test_list_dates_no_dates_with_prefix(mock_boto3_session, mock_s3_client):
    """Test list_dates returns empty list when no dates exist and s3_path_prefix is set."""
    test_prefix = "some/other/prefix/"
    mock_config = create_mock_app_settings(s3_path_prefix=test_prefix) # Using TEST_BUCKET by default
    adapter = S3StorageAdapter(config=mock_config)
    adapter.s3_client = mock_s3_client

    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [] # No common prefixes

    dates = adapter.list_dates(TEST_SYMBOL, TEST_TAG)
    assert dates == []
    expected_s3_prefix = f'{test_prefix}{TEST_SYMBOL}/{TEST_TAG}/'
    paginator.paginate.assert_called_once_with(Bucket=TEST_BUCKET, Prefix=expected_s3_prefix, Delimiter='/')

def test_list_versions_empty_segments(adapter_instance, mock_s3_client):
    """
    Test list_versions with empty symbol and/or date, ensuring correct S3 prefix and no empty folders.
    """
    paginator = mock_s3_client.get_paginator.return_value
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': 'v1.0/'}, {'Prefix': 'v2.1/'}]}
    ]
    # Simulate data exists for v1.0, not for v2.1
    def list_objects_v2_side_effect(Bucket, Prefix, MaxKeys):
        if Prefix == 'v1.0/2024-01-15/':
            return {'KeyCount': 1}
        return {'KeyCount': 0}
    mock_s3_client.list_objects_v2.side_effect = list_objects_v2_side_effect
    # Empty symbol, non-empty date
    versions = adapter_instance.list_versions('', '2024-01-15')
    assert versions == ['v1.0']
    paginator.paginate.assert_called_with(Bucket=TEST_BUCKET, Prefix='', Delimiter='/')
    # Empty symbol and date
    paginator.reset_mock()
    mock_s3_client.list_objects_v2.side_effect = lambda Bucket, Prefix, MaxKeys: {'KeyCount': 0}
    versions = adapter_instance.list_versions('', '')
    assert versions == []
    paginator.paginate.assert_called_with(Bucket=TEST_BUCKET, Prefix='', Delimiter='/')

def test_list_dates_empty_segments(adapter_instance, mock_s3_client):
    """
    Test list_dates with empty symbol and/or tag, ensuring correct S3 prefix and no empty folders.
    """
    paginator = mock_s3_client.get_paginator.return_value
    # Set up the mock to return expected prefixes when Prefix='v1.0/'
    paginator.paginate.return_value = [
        {'CommonPrefixes': [{'Prefix': 'v1.0/2024-01-15/'}, {'Prefix': 'v1.0/2024-01-16/'}]}
    ]
    # Empty symbol, non-empty tag
    dates = adapter_instance.list_dates('', 'v1.0')
    assert sorted(dates) == ['2024-01-15', '2024-01-16']
    paginator.paginate.assert_called_with(Bucket=TEST_BUCKET, Prefix='v1.0/', Delimiter='/')
    # Empty symbol and tag
    paginator.reset_mock()
    paginator.paginate.return_value = []
    dates = adapter_instance.list_dates('', '')
    assert dates == []
    paginator.paginate.assert_called_with(Bucket=TEST_BUCKET, Prefix='', Delimiter='/')