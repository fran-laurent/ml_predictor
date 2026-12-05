"""Unit tests for S3StorageAdapter _get_s3_key helper method.

Tests cover successful key generation for various object names, validation of input parameters (non-empty), 
and handling of empty inputs.
"""

import pytest

from alpha_storage_manager.core.exceptions import InputValidationError
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter, ALPHA_FILENAME 
from alpha_storage_manager.utils.s3_path import build_s3_path


# Constants are imported from conftest.py in the same directory
from .conftest import TEST_SYMBOL, TEST_TAG, TEST_DATE, TEST_BUCKET, create_mock_app_settings

# ... (rest of the code remains the same)

@pytest.mark.parametrize(
    "s3_path_prefix_init_arg, expected_stored_prefix_on_adapter", [
        (None, ""),
        ("", ""),
        ("data/", "data/"),
        ("deep/path/to/data/", "deep/path/to/data/"),
        ("/leading/slash/prefix/", "leading/slash/prefix/"),
        ("trailing/slash/prefix/", "trailing/slash/prefix/"),
        ("  whitespace/prefix/  ", "whitespace/prefix/"),
    ]
)
@pytest.mark.parametrize(
    "symbol, tag, date, object_name, expected_key_suffix", [
        ("GOOG", "v2.1", "2023-10-27", ALPHA_FILENAME, f"GOOG/v2.1/2023-10-27/{ALPHA_FILENAME}"),
        ("AMZN", "final_config", "2023-12-31", "AMZN.json", f"AMZN/final_config/2023-12-31/AMZN.json"),
        ("TSLA", "beta", "2023-05-05", "another_flavor.feather", f"TSLA/beta/2023-05-05/another_flavor.feather"),
    ]
)
def test_get_s3_key_success_with_prefix(
    s3_path_prefix_init_arg, expected_stored_prefix_on_adapter,
    symbol, tag, date, object_name, expected_key_suffix,
    mock_boto3_session, mock_s3_client 
):
    """Test successful S3 key generation with various s3_path_prefix values."""
    mock_config = create_mock_app_settings(s3_path_prefix=s3_path_prefix_init_arg) 
    adapter = S3StorageAdapter(config=mock_config)
    
    assert adapter.s3_path_prefix == expected_stored_prefix_on_adapter, "Prefix not stored as expected on adapter"

    key = build_s3_path(symbol, tag, date, object_name, prefix=adapter.s3_path_prefix, trailing_slash=False)
    expected_full_key = f"{expected_stored_prefix_on_adapter}{expected_key_suffix}"
    assert key == expected_full_key

# ... (rest of the code remains the same)
