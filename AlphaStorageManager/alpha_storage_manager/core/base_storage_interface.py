"""Defines the abstract base class for storage interactions."""

import abc
from typing import List, Optional

from .exceptions import DataNotFound, StorageError
from .config import AppSettings

class BaseStorageInterface(abc.ABC):
    """Abstract Base Class defining the interface for alpha storage operations.

    This interface defines the standard methods that any storage adapter
    (e.g., S3, local disk, database) must implement to interact with the
    AlphaStorageManager.
    """

    def __init__(self, config: Optional[AppSettings] = None):
        """Initializes the base storage interface.

        Args:
            config: Optional application settings object.
        """
        self._config = config
        # Subclasses should call super().__init__(config) if they override this.

    @abc.abstractmethod
    def upload_data(self, symbol: str, tag: str, date: str, object_name: str, data_bytes: bytes) -> None:
        """Uploads data bytes to the storage backend.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag for the alpha/config.
            date: The date associated with the data (YYYY-MM-DD format).
            object_name: The name of the object to upload (e.g., 'alpha_data.feather', 'config.json').
            data_bytes: The raw data content as bytes.

        Raises:
            StorageError: If an error occurs during the upload process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def download_data(self, symbol: str, tag: str, date: str, object_name: str) -> bytes:
        """Downloads data bytes from the storage backend.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag for the alpha/config.
            date: The date associated with the data (YYYY-MM-DD format).
            object_name: The name of the object to download (e.g., 'alpha_data.feather', 'config.json').

        Returns:
            The raw data content as bytes.

        Raises:
            DataNotFound: If the requested data does not exist.
            StorageError: If an error occurs during the download process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def list_versions(self, symbol: str, date: str) -> List[str]:
        """Lists available version tags for a given symbol and date.

        Args:
            symbol: The ticker symbol or identifier.
            date: The date for which to list versions (YYYY-MM-DD format).

        Returns:
            A list of available version tags (strings).

        Raises:
            StorageError: If an error occurs during the listing process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def list_dates(self, symbol: str, tag: str) -> List[str]:
        """Lists available dates for a given symbol and version tag.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag for which to list dates.

        Returns:
            A list of available dates (strings in YYYY-MM-DD format).

        Raises:
            StorageError: If an error occurs during the listing process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def delete_data(self, symbol: str, tag: str, date: str, object_name: str) -> None:
        """Deletes a specific data object for a given symbol, tag, and date.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag.
            date: The date (YYYY-MM-DD format).
            object_name: The name of the object to delete (e.g., 'alpha_data.feather', 'config.json').

        Raises:
            DataNotFound: If the data to be deleted does not exist.
            StorageError: If an error occurs during the deletion process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def delete_version(self, symbol: str, tag: str, date: str) -> None:
        """Deletes an entire version (all data types) for a symbol, tag, and date.

        This typically involves deleting both 'alpha' and 'config' data associated
        with the specified version.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag to delete.
            date: The date of the version to delete (YYYY-MM-DD format).

        Raises:
            DataNotFound: If the version to be deleted does not exist.
            StorageError: If an error occurs during the deletion process.
            InputValidationError: If input parameters are invalid.
        """
        pass

    @abc.abstractmethod
    def version_exists(self, symbol: str, tag: str, date: str, object_name: str) -> bool:
        """Checks if a specific data object exists for a given symbol, tag, and date.

        Args:
            symbol: The ticker symbol or identifier.
            tag: The version tag.
            date: The date associated with the data (YYYY-MM-DD format).
            object_name: The name of the object to check (e.g., 'alpha_data.feather', 'config.json').

        Returns:
            True if the data object exists, False otherwise.

        Raises:
            StorageError: If an error occurs during the check (that isn't related to data not existing).
            InputValidationError: If input parameters are invalid.
        """
        pass
