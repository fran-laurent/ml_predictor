"""Utility functions for configuring logging within the AlphaStorageManager."""
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alpha_storage_manager.core.config import LoggingSettings


def setup_package_logging(settings: 'LoggingSettings', package_name: str = "alpha_storage_manager") -> None:
    """
    Configures logging for only the specified package (not the root logger).

    Args:
        settings: An instance of LoggingSettings containing the desired
                  logging level and format.
        package_name: The name of the package to configure logging for.
    """
    logger = logging.getLogger(package_name)
    logger.setLevel(settings.level)
    # Remove all handlers to avoid duplicate logs
    logger.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(settings.format))
    logger.addHandler(handler)
    logger.propagate = False  # Prevent logs from bubbling up to the root logger
    logger.info(f"Logging configured for {package_name}: Level={settings.level}, Format='{settings.format}'")
