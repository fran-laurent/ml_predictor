"""Custom exceptions for the AlphaStorageManager."""

class StorageError(Exception):
    """Base exception class for storage-related errors."""
    pass

class DataNotFound(StorageError):
    """Exception raised when requested data is not found in storage."""
    pass

class ConfigurationError(StorageError):
    """Exception raised for configuration-related issues."""
    pass

class InputValidationError(ValueError):
    """Exception raised for invalid input parameters."""
    pass
