"""Tests for the BaseStorageInterface and core exceptions."""

import pytest
from abc import ABC
from typing import List

from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import StorageError, DataNotFound, ConfigurationError, InputValidationError

def test_base_storage_interface_is_abc():
    """Verify BaseStorageInterface is an Abstract Base Class."""
    assert issubclass(BaseStorageInterface, ABC)

def test_cannot_instantiate_base_storage_interface():
    """Verify BaseStorageInterface cannot be instantiated directly."""
    with pytest.raises(TypeError,
                       match="Can't instantiate abstract class BaseStorageInterface with abstract methods"):
        BaseStorageInterface() # type: ignore

def test_incomplete_implementation_raises_type_error():
    """Verify that a subclass missing methods raises TypeError on instantiation."""
    class IncompleteAdapter(BaseStorageInterface):
        def upload_data(self, symbol: str, tag: str, date: str, data_type: str, data_bytes: bytes) -> None:
            pass
        # Missing other methods

    with pytest.raises(TypeError,
                       match="Can't instantiate abstract class IncompleteAdapter with abstract methods"):
        IncompleteAdapter() # type: ignore


def test_complete_implementation_instantiable():
    """Verify a complete implementation can be instantiated."""
    class CompleteAdapter(BaseStorageInterface):
        def upload_data(self, symbol: str, tag: str, date: str, data_type: str, data_bytes: bytes) -> None:
            pass
        def download_data(self, symbol: str, tag: str, date: str, data_type: str) -> bytes:
            return b''
        def list_versions(self, symbol: str, date: str) -> List[str]:
            return []
        def list_dates(self, symbol: str, tag: str) -> List[str]:
            return []
        def delete_data(self, symbol: str, tag: str, date: str, data_type: str) -> None:
            pass
        def delete_version(self, symbol: str, tag: str, date: str) -> None:
            pass
        def version_exists(self, symbol: str, tag: str, date: str, data_type: str) -> bool:
            return False

    try:
        adapter = CompleteAdapter()
        assert isinstance(adapter, BaseStorageInterface)
    except TypeError:
        pytest.fail("Complete implementation should be instantiable")

# --- Test Exceptions ---

def test_exception_hierarchy():
    """Verify the custom exception hierarchy."""
    assert issubclass(DataNotFound, StorageError)
    assert issubclass(ConfigurationError, StorageError)
    assert issubclass(StorageError, Exception)
    assert issubclass(InputValidationError, ValueError)
    assert not issubclass(InputValidationError, StorageError)

def test_raising_exceptions():
    """Simple test to ensure exceptions can be raised."""
    with pytest.raises(StorageError):
        raise StorageError("A generic storage error")
    with pytest.raises(DataNotFound):
        raise DataNotFound("Specific data not found")
    with pytest.raises(ConfigurationError):
        raise ConfigurationError("A config error")
    with pytest.raises(InputValidationError):
        raise InputValidationError("An input error")
