"""Provides high-level search functions for alpha storage."""

import logging
from typing import List

from .core.base_storage_interface import BaseStorageInterface
from .core.exceptions import InputValidationError, StorageError, DataNotFound

logger = logging.getLogger(__name__)

def find_versions(symbol: str, date: str, storage_adapter: BaseStorageInterface) -> List[str]:
    """Finds available version tags for a given symbol and date.

    Uses the provided storage adapter's list_versions method.

    Args:
        symbol: The trading symbol or identifier.
        date: The specific date in 'YYYY-MM-DD' format.
        storage_adapter: An initialized instance conforming to BaseStorageInterface.

    Returns:
        A list of available version tags (strings).

    Raises:
        InputValidationError: If symbol or date are invalid.
        DataNotFound: If the adapter indicates no data exists for the symbol/date combination.
        StorageError: If the adapter encounters an issue listing versions.
        TypeError: If storage_adapter does not conform to the expected interface.
    """
    if not isinstance(symbol, str) or not symbol:
        raise InputValidationError("Symbol must be a non-empty string.")
    if not isinstance(date, str) or not date: # Basic check, format validation is in adapter
        raise InputValidationError("Date must be a non-empty string.")
    if not isinstance(storage_adapter, BaseStorageInterface):
        raise TypeError("storage_adapter must be an instance of BaseStorageInterface")

    logger.info("Finding versions for symbol='%s', date='%s' using adapter %s",
                symbol, date, type(storage_adapter).__name__)
    try:
        versions = storage_adapter.list_versions(symbol=symbol, date=date)
        logger.debug("Found versions for %s/%s: %s", symbol, date, versions)
        return versions
    except (DataNotFound, StorageError, InputValidationError) as e:
        logger.error("Adapter error finding versions for symbol='%s', date='%s': %s",
                     symbol, date, e, exc_info=True)
        raise # Re-raise adapter exceptions directly
    except Exception as e:
        logger.error("Unexpected error finding versions for symbol='%s', date='%s': %s",
                     symbol, date, e, exc_info=True)
        # Wrap unexpected errors in StorageError
        raise StorageError(f"Unexpected error finding versions: {e}") from e

def find_dates(symbol: str, tag: str, storage_adapter: BaseStorageInterface) -> List[str]:
    """Finds available dates for a given symbol and version tag.

    Uses the provided storage adapter's list_dates method.

    Args:
        symbol: The trading symbol or identifier.
        tag: The version tag.
        storage_adapter: An initialized instance conforming to BaseStorageInterface.

    Returns:
        A list of available dates (strings in 'YYYY-MM-DD' format).

    Raises:
        InputValidationError: If symbol or tag are invalid.
        DataNotFound: If the adapter indicates no data exists for the symbol/tag combination.
        StorageError: If the adapter encounters an issue listing dates.
        TypeError: If storage_adapter does not conform to the expected interface.
    """
    if not isinstance(symbol, str) or not symbol:
        raise InputValidationError("Symbol must be a non-empty string.")
    if not isinstance(tag, str) or not tag:
        raise InputValidationError("Tag must be a non-empty string.")
    if not isinstance(storage_adapter, BaseStorageInterface):
        raise TypeError("storage_adapter must be an instance of BaseStorageInterface")

    logger.info("Finding dates for symbol='%s', tag='%s' using adapter %s",
                symbol, tag, type(storage_adapter).__name__)
    try:
        dates = storage_adapter.list_dates(symbol=symbol, tag=tag)
        logger.debug("Found dates for %s/%s: %s", symbol, tag, dates)
        return dates
    except (DataNotFound, StorageError, InputValidationError) as e:
        logger.error("Adapter error finding dates for symbol='%s', tag='%s': %s",
                     symbol, tag, e, exc_info=True)
        raise # Re-raise adapter exceptions directly
    except Exception as e:
        logger.error("Unexpected error finding dates for symbol='%s', tag='%s': %s",
                     symbol, tag, e, exc_info=True)
        # Wrap unexpected errors in StorageError
        raise StorageError(f"Unexpected error finding dates: {e}") from e
