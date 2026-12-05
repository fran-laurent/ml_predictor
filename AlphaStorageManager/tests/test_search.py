"""Tests for the search utility functions."""

import pytest
from unittest.mock import MagicMock, call

from alpha_storage_manager.search import find_versions, find_dates
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, InputValidationError

# === Fixtures ===

@pytest.fixture
def mock_adapter():
    """Provides a MagicMock instance simulating BaseStorageInterface."""
    # Use spec=BaseStorageInterface to ensure the mock follows the interface's structure
    adapter = MagicMock(spec=BaseStorageInterface)
    # Configure return values for methods if needed, or do it per-test
    return adapter

# === Tests for find_versions ===

def test_find_versions_success(mock_adapter):
    """Test find_versions successfully returns list from adapter."""
    symbol = "AAPL"
    date = "2023-10-26"
    expected_versions = ["v1.0", "v1.1-beta"]
    mock_adapter.list_versions.return_value = expected_versions

    versions = find_versions(symbol, date, mock_adapter)

    assert versions == expected_versions
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

def test_find_versions_empty_result(mock_adapter):
    """Test find_versions returns an empty list if adapter finds none."""
    symbol = "MSFT"
    date = "2024-01-01"
    mock_adapter.list_versions.return_value = []

    versions = find_versions(symbol, date, mock_adapter)

    assert versions == []
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

def test_find_versions_adapter_data_not_found(mock_adapter):
    """Test find_versions re-raises DataNotFound from adapter."""
    symbol = "GOOG"
    date = "2023-01-01"
    mock_adapter.list_versions.side_effect = DataNotFound("No data for GOOG on 2023-01-01")

    with pytest.raises(DataNotFound, match="No data for GOOG on 2023-01-01"):
        find_versions(symbol, date, mock_adapter)
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

def test_find_versions_adapter_storage_error(mock_adapter):
    """Test find_versions re-raises StorageError from adapter."""
    symbol = "AMZN"
    date = "2023-05-05"
    mock_adapter.list_versions.side_effect = StorageError("S3 connection failed")

    with pytest.raises(StorageError, match="S3 connection failed"):
        find_versions(symbol, date, mock_adapter)
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

def test_find_versions_adapter_input_error(mock_adapter):
    """Test find_versions re-raises InputValidationError from adapter."""
    symbol = "TSLA"
    date = "invalid-date"
    mock_adapter.list_versions.side_effect = InputValidationError("Invalid date format")

    with pytest.raises(InputValidationError, match="Invalid date format"):
        find_versions(symbol, date, mock_adapter)
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

def test_find_versions_adapter_unexpected_error(mock_adapter):
    """Test find_versions wraps unexpected adapter errors in StorageError."""
    symbol = "NFLX"
    date = "2024-02-14"
    mock_adapter.list_versions.side_effect = ValueError("Something unexpected broke")

    with pytest.raises(StorageError, match="Unexpected error finding versions: Something unexpected broke"):
        find_versions(symbol, date, mock_adapter)
    mock_adapter.list_versions.assert_called_once_with(symbol=symbol, date=date)

@pytest.mark.parametrize("symbol, date, adapter, expected_error, match_pattern", [
    ("", "2023-10-26", MagicMock(spec=BaseStorageInterface), InputValidationError, "Symbol must be a non-empty string."),
    (None, "2023-10-26", MagicMock(spec=BaseStorageInterface), InputValidationError, "Symbol must be a non-empty string."),
    ("AAPL", "", MagicMock(spec=BaseStorageInterface), InputValidationError, "Date must be a non-empty string."),
    ("AAPL", None, MagicMock(spec=BaseStorageInterface), InputValidationError, "Date must be a non-empty string."),
    ("AAPL", "2023-10-26", None, TypeError, "storage_adapter must be an instance of BaseStorageInterface"),
    ("AAPL", "2023-10-26", object(), TypeError, "storage_adapter must be an instance of BaseStorageInterface"),
])
def test_find_versions_invalid_inputs(symbol, date, adapter, expected_error, match_pattern):
    """Test find_versions raises errors for invalid direct inputs."""
    with pytest.raises(expected_error, match=match_pattern):
        find_versions(symbol, date, adapter)

# === Tests for find_dates ===

def test_find_dates_success(mock_adapter):
    """Test find_dates successfully returns list from adapter."""
    symbol = "IBM"
    tag = "stable"
    expected_dates = ["2023-10-26", "2023-10-27"]
    mock_adapter.list_dates.return_value = expected_dates

    dates = find_dates(symbol, tag, mock_adapter)

    assert dates == expected_dates
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

def test_find_dates_empty_result(mock_adapter):
    """Test find_dates returns an empty list if adapter finds none."""
    symbol = "CSCO"
    tag = "beta"
    mock_adapter.list_dates.return_value = []

    dates = find_dates(symbol, tag, mock_adapter)

    assert dates == []
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

def test_find_dates_adapter_data_not_found(mock_adapter):
    """Test find_dates re-raises DataNotFound from adapter."""
    symbol = "ORCL"
    tag = "latest"
    mock_adapter.list_dates.side_effect = DataNotFound("No data for ORCL/latest")

    with pytest.raises(DataNotFound, match="No data for ORCL/latest"):
        find_dates(symbol, tag, mock_adapter)
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

def test_find_dates_adapter_storage_error(mock_adapter):
    """Test find_dates re-raises StorageError from adapter."""
    symbol = "SAP"
    tag = "prod"
    mock_adapter.list_dates.side_effect = StorageError("Network timeout")

    with pytest.raises(StorageError, match="Network timeout"):
        find_dates(symbol, tag, mock_adapter)
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

def test_find_dates_adapter_input_error(mock_adapter):
    """Test find_dates re-raises InputValidationError from adapter."""
    symbol = "INTC"
    tag = "   "
    mock_adapter.list_dates.side_effect = InputValidationError("Invalid tag format")

    with pytest.raises(InputValidationError, match="Invalid tag format"):
        find_dates(symbol, tag, mock_adapter)
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

def test_find_dates_adapter_unexpected_error(mock_adapter):
    """Test find_dates wraps unexpected adapter errors in StorageError."""
    symbol = "NVDA"
    tag = "exp"
    mock_adapter.list_dates.side_effect = TypeError("Adapter misconfiguration")

    with pytest.raises(StorageError, match="Unexpected error finding dates: Adapter misconfiguration"):
        find_dates(symbol, tag, mock_adapter)
    mock_adapter.list_dates.assert_called_once_with(symbol=symbol, tag=tag)

@pytest.mark.parametrize("symbol, tag, adapter, expected_error, match_pattern", [
    ("", "stable", MagicMock(spec=BaseStorageInterface), InputValidationError, "Symbol must be a non-empty string."),
    (None, "stable", MagicMock(spec=BaseStorageInterface), InputValidationError, "Symbol must be a non-empty string."),
    ("IBM", "", MagicMock(spec=BaseStorageInterface), InputValidationError, "Tag must be a non-empty string."),
    ("IBM", None, MagicMock(spec=BaseStorageInterface), InputValidationError, "Tag must be a non-empty string."),
    ("IBM", "stable", None, TypeError, "storage_adapter must be an instance of BaseStorageInterface"),
    ("IBM", "stable", "not_an_adapter", TypeError, "storage_adapter must be an instance of BaseStorageInterface"),
])
def test_find_dates_invalid_inputs(symbol, tag, adapter, expected_error, match_pattern):
    """Test find_dates raises errors for invalid direct inputs."""
    with pytest.raises(expected_error, match=match_pattern):
        find_dates(symbol, tag, adapter)
