"""
Module for the AlphaDownloader class, responsible for downloading alphas.
"""

import logging
import os
from typing import TYPE_CHECKING, List, Union, Optional
from pathlib import Path

from alpha_storage_manager.core.config import AppSettings, DownloaderSettings
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.core.exceptions import InputValidationError, DataNotFound, StorageError
from alpha_storage_manager.core.logging_utils import setup_package_logging

if TYPE_CHECKING:
    from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface

logger = logging.getLogger(__name__)

class AlphaDownloader:
    """
    Orchestrates the download of alpha data (e.g., Feather files) and associated
    configuration files from a storage backend using a provided storage adapter.

    The downloader handles:
    - Validation of input parameters.
    - Interaction with the storage adapter to fetch data.
    - Saving downloaded files to a specified local destination.
    """

    CONFIG_FILENAME_TEMPLATE = "{symbol}.json"  # Remains constant
    TEMP_FILE_SUFFIX = ".tmp"                   # Remains constant

    def __init__(self, storage_adapter: 'BaseStorageInterface', app_settings: AppSettings, use_local_tag_folder: bool = True):
        """
        Initializes the AlphaDownloader with a storage adapter and application settings.

        Args:
            storage_adapter: An instance of a class that implements the
                             BaseStorageInterface, used to interact with the
                             underlying storage system.
            app_settings: An instance of AppSettings containing configuration, including downloader settings.
        """
        if not hasattr(storage_adapter, 'download_data'):
            raise TypeError(
                "storage_adapter must implement a 'download_data' method."
            )
        if not isinstance(app_settings, AppSettings):
            raise TypeError("app_settings must be an instance of AppSettings.")
        
        if hasattr(app_settings, 'logging'):
            setup_package_logging(app_settings.logging)
        
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}") # Class-specific logger
        self.storage_adapter = storage_adapter
        self.downloader_settings: DownloaderSettings = app_settings.downloader
        # Whether to include 'tag' segment in local filesystem paths (reserved for potential future behavior)
        self.use_local_tag_folder = use_local_tag_folder
        self.logger.info(
            "Initialized with adapter: %s and DownloaderSettings (default_path: %s, default_flavors: %s)",
            type(storage_adapter).__name__,
            self.downloader_settings.default_download_path,
            self.downloader_settings.default_alpha_flavors
        )

    def _validate_input_types_and_formats(self, symbol: str, tag: str, date: str) -> None:
        """
        Validates the types and formats of the core identifying inputs.

        Args:
            symbol: The symbol of the alpha.
            tag: The version tag of the alpha.
            date: The date of the alpha (YYYY-MM-DD format).

        Raises:
            InputValidationError: If any input is not a non-empty string or if the date
                                  is not in 'YYYY-MM-DD' format.
        """
        # Basic type checks
        if not all(isinstance(arg, str) for arg in [symbol, tag, date]):
            raise InputValidationError("Symbol, tag, and date must all be strings.")
        if not all(arg and arg.strip() for arg in [symbol, tag, date]): # Check for empty or whitespace-only strings
            raise InputValidationError("Symbol, tag, and date must not be empty or whitespace.")

        # Date format validation
        try:
            # Attempt to parse the date string to ensure it's in YYYY-MM-DD format
            # This doesn't import datetime explicitly to avoid module-level import if not strictly needed elsewhere.
            # A more robust solution might use a shared utility if date validation is common.
            if len(date) != 10 or date[4] != '-' or date[7] != '-':
                raise ValueError("Date string structure incorrect.")
            year, month, day = int(date[0:4]), int(date[5:7]), int(date[8:10])
            # Basic sanity checks for year, month, day ranges (not a full calendar validation)
            if not (1 <= month <= 12 and 1 <= day <= 31 and year > 1900):
                 raise ValueError("Date components out of basic range.")
        except ValueError:
            raise InputValidationError(f"Date '{date}' is not in a valid YYYY-MM-DD format or has invalid components.")

    def _validate_destination_path(self, destination_folder_path: str) -> Path:
        """
        Validates the destination folder path and creates it if it doesn't exist.

        Args:
            destination_folder_path: The path to the folder where files will be saved.

        Returns:
            A resolved Path object for the destination directory.

        Raises:
            InputValidationError: If the path is invalid or cannot be created/accessed.
        """
        if not isinstance(destination_folder_path, str):
            raise InputValidationError("Destination folder path must be a string.")
        if not destination_folder_path:
            raise InputValidationError("Destination folder path must not be empty.")

        dest_p = Path(destination_folder_path).resolve()

        if dest_p.exists():
            if not dest_p.is_dir():
                raise InputValidationError(
                    f"Destination path '{dest_p}' exists but is not a directory."
                )
            if not os.access(str(dest_p), os.W_OK):
                raise InputValidationError(
                    f"Destination directory '{dest_p}' is not writable."
                )
        else:
            # If path doesn't exist, check if parent is writable and then create
            parent_dir = dest_p.parent
            # For robustness, check if parent_dir itself needs creation or exists
            if not parent_dir.exists():
                raise InputValidationError(
                    f"Parent directory '{parent_dir}' for destination '{dest_p}' does not exist."
                )

            if parent_dir.exists() and not parent_dir.is_dir():
                 raise InputValidationError(
                    f"Parent path '{parent_dir}' for destination '{dest_p}' is not a directory."
                )
            if parent_dir.exists() and not os.access(str(parent_dir), os.W_OK):
                 raise InputValidationError(
                    f"Parent directory '{parent_dir}' for destination '{dest_p}' is not writable."
                )
            
            try:
                dest_p.mkdir(parents=True, exist_ok=True)
                self.logger.debug("Created destination directory: %s", dest_p)
            except OSError as e:
                self.logger.error("Failed to create destination directory %s: %s", dest_p, e)
                raise InputValidationError(f"Failed to create destination directory {dest_p}") from e

        self.logger.debug("Destination path '%s' validated and exists.", dest_p)
        return dest_p

    def download(
        self,
        symbol: str,
        tag: str,
        date: str,
        destination_folder_path: Optional[str] = None,
        alpha_flavors: Optional[Union[AlphaFlavor, List[AlphaFlavor]]] = None,
        skip_existing: bool = False
    ) -> List[Path]:
        """
        Downloads alpha data and its configuration file from storage.

        It can download multiple specified alpha flavors. If no flavors are specified,
        it uses `default_alpha_flavors` from `DownloaderSettings`.
        The configuration file ({symbol}.json) is always attempted to be downloaded.
        Files are saved to `destination_folder_path`. If not specified, uses
        `default_download_path` from `DownloaderSettings`.

        Args:
            symbol: The symbol of the alpha data (e.g., 'AAPL').
            tag: The version tag of the alpha data (e.g., 'v1.0').
            date: The date for which the alpha data is to be downloaded (YYYY-MM-DD format).
            destination_folder_path: Optional. The local folder path to save downloaded files.
                                     If None, uses default from DownloaderSettings.
            alpha_flavors: Optional. A single AlphaFlavor enum or a list of AlphaFlavor enums
                           to download. If None, uses defaults from DownloaderSettings.
            skip_existing: If True, skips downloading files that already exist locally.
                           If False (default), overwrites existing files.

        Returns:
            A list of Path objects for all successfully downloaded or skipped (if existing)
            files, including the configuration file.

        Raises:
            InputValidationError: If input parameters are invalid.
            DataNotFound: If critical data (like the config file) or a requested flavor cannot be found.
            StorageError: For other storage-related issues during download.
            IOError: If there are issues writing files to the local disk.
            Exception: For any other unexpected errors during the process.
        """
        self.logger.info(
            "Starting download for %s/%s/%s. Destination: %s, Flavors: %s, Skip: %s",
            symbol, tag, date, 
            destination_folder_path if destination_folder_path else f"Default ({self.downloader_settings.default_download_path})", 
            alpha_flavors if alpha_flavors is not None else f"Default ({self.downloader_settings.default_alpha_flavors})",
            skip_existing
        )

        self._validate_input_types_and_formats(symbol, tag, date)

        # Determine and validate destination path
        if destination_folder_path is None:
            actual_destination_folder_path_str = self.downloader_settings.default_download_path
            self.logger.info(f"Using default download path from settings: {actual_destination_folder_path_str}")
        else:
            actual_destination_folder_path_str = destination_folder_path
        
        dest_p = self._validate_destination_path(actual_destination_folder_path_str)

        # Determine alpha flavors to download
        actual_flavors_to_download: List[AlphaFlavor]
        if alpha_flavors is None:
            try:
                actual_flavors_to_download = [
                    AlphaFlavor[flavor_str.upper()] 
                    for flavor_str in self.downloader_settings.default_alpha_flavors
                ]
                if not actual_flavors_to_download: # Ensure default_alpha_flavors is not empty if used
                    self.logger.error("No default_alpha_flavors configured in settings, and none provided.")
                    raise InputValidationError("No alpha flavors specified for download and no defaults configured.")
                self.logger.info(
                    f"No alpha_flavors specified, using default from settings: {[f.name for f in actual_flavors_to_download]}"
                )
            except KeyError as e:
                invalid_flavor_str = str(e).strip("'")
                self.logger.error(
                    f"Invalid flavor string '{invalid_flavor_str}' found in downloader_settings.default_alpha_flavors."
                )
                available_flavors = ", ".join([m.name for m in AlphaFlavor])
                raise InputValidationError(
                    f"Invalid default flavor '{invalid_flavor_str}' configured. Available flavors: {available_flavors}."
                ) from e
        elif isinstance(alpha_flavors, AlphaFlavor):
            actual_flavors_to_download = [alpha_flavors]
        else: # It's a List[AlphaFlavor]
            if not alpha_flavors: # handle empty list case if provided explicitly
                self.logger.warning("An empty list was provided for alpha_flavors. No alpha flavors will be downloaded.")
                actual_flavors_to_download = [] # Proceed, but only config file will be targeted
            else:
                actual_flavors_to_download = alpha_flavors

        # Prepare for download
        successfully_downloaded_files: List[Path] = []
        # Keep track of files written in this specific call for potential cleanup
        written_files_this_call: List[Path] = []
        error_occurred_during_download: bool = False

        try:
            # 2. Download Alpha Flavor Files
            for flavor in actual_flavors_to_download:
                if not isinstance(flavor, AlphaFlavor):
                    self.logger.warning(f"Invalid item in alpha_flavors list: {flavor}. Skipping.")
                    continue

                flavor_object_name = flavor.feather_filename
                local_flavor_file_path = dest_p / flavor_object_name

                self.logger.debug(
                    "Processing flavor %s: object_name=%s, local_path=%s",
                    flavor.name, flavor_object_name, local_flavor_file_path
                )

                if skip_existing and local_flavor_file_path.exists():
                    self.logger.info(
                        "Skipping existing alpha flavor file (skip_existing=True): %s",
                        local_flavor_file_path
                    )
                    # Even if skipped, if it exists, consider it 'successfully available'
                    # for the purpose of the return list if it's a file.
                    if local_flavor_file_path.is_file():
                         successfully_downloaded_files.append(local_flavor_file_path)
                    continue

                try:
                    self.logger.debug(
                        "Downloading alpha flavor %s data for %s/%s/%s from object %s",
                        flavor.name, symbol, tag, date, flavor_object_name
                    )
                    alpha_bytes = self.storage_adapter.download_data(symbol, tag, date, flavor_object_name)
                    self.logger.info(
                        "Successfully downloaded %s bytes for alpha flavor %s (%s)",
                        len(alpha_bytes), flavor.name, flavor_object_name
                    )
                except DataNotFound as e_flavor:
                    self.logger.warning(
                        f"Alpha flavor {flavor.name} (object: {flavor_object_name}) for {symbol}/{tag}/{date} not found. Skipping this flavor. Error: {e_flavor}"
                    )
                    continue # Continue to the next flavor in the loop
                except StorageError as e_storage: # Catch other StorageErrors
                    self.logger.error(
                        f"Storage error downloading alpha flavor {flavor.name} (object: {flavor_object_name}) for {symbol}/{tag}/{date}. Error: {e_storage}"
                    )
                    error_occurred_during_download = True
                    raise # Re-raise the original e_storage to propagate critical storage errors

                if alpha_bytes is not None: # Will be None if DataNotFound occurred and we continued
                    try:
                        with open(local_flavor_file_path, 'wb') as f_alpha:
                            f_alpha.write(alpha_bytes)
                        written_files_this_call.append(local_flavor_file_path)
                        successfully_downloaded_files.append(local_flavor_file_path)
                        self.logger.info("Alpha flavor %s data saved to: %s", flavor.name, local_flavor_file_path)
                    except IOError as e:
                        self.logger.error(
                            "Failed to write alpha flavor file %s for flavor %s: %s",
                            local_flavor_file_path, flavor.name, e
                        )
                        error_occurred_during_download = True # Set flag
                        raise StorageError(f"Failed to write alpha flavor file {local_flavor_file_path}") from e

            # 3. Download Config File
            config_object_name = self.CONFIG_FILENAME_TEMPLATE.format(symbol=symbol) # Stays as is
            local_config_file_path = dest_p / config_object_name
            config_download_attempted = False # Track if we attempt to download config (not skipped)

            self.logger.debug(
                "Processing config file: object_name=%s, local_path=%s",
                config_object_name, local_config_file_path
            )

            if skip_existing and local_config_file_path.exists():
                self.logger.info(
                    "Skipping existing config file (skip_existing=True): %s",
                    local_config_file_path
                )
                if local_config_file_path.is_file():
                    successfully_downloaded_files.append(local_config_file_path)
            else:
                config_download_attempted = True
                try:
                    self.logger.debug(
                        "Downloading config data for %s/%s/%s from object %s",
                        symbol, tag, date, config_object_name
                    )
                    config_bytes = self.storage_adapter.download_data(symbol, tag, date, config_object_name)
                    self.logger.info(
                        "Successfully downloaded %s bytes for config file (%s)",
                        len(config_bytes), config_object_name
                    )
                except DataNotFound as e_conf: # Original DataNotFound for config
                    # Log the specific internal issue immediately. The enriched exception will be raised by the outer handler.
                    self.logger.error(
                        f"Internal: Config file (object: {config_object_name}) download failed for {symbol}/{tag}/{date}. Error: {e_conf}"
                    )
                    error_occurred_during_download = True
                    raise e_conf # Re-raise the original e_conf to be caught by the outer handler

                if config_bytes is not None: # config_bytes would be None if DataNotFound occurred for config
                    try:
                        with open(local_config_file_path, 'wb') as f_config:
                            f_config.write(config_bytes)
                        written_files_this_call.append(local_config_file_path)
                        successfully_downloaded_files.append(local_config_file_path)
                        self.logger.info("Config data saved to: %s", local_config_file_path)
                    except IOError as e:
                        self.logger.error(
                            "Failed to write config file %s: %s",
                            local_config_file_path, e
                        )
                        error_occurred_during_download = True # Set flag
                        raise StorageError(f"Failed to write config file {local_config_file_path}") from e
            
            if not successfully_downloaded_files and actual_flavors_to_download:
                # This implies no flavors were found/downloaded AND config was either skipped or not found/failed write.
                # If config_download_attempted is True and it failed with DataNotFound, that error would have been raised already.
                # If config_download_attempted is True and it failed with IOError, that error would have been raised.
                # So, this path is more likely if all flavors were skipped/not found AND config was also skipped.
                 self.logger.warning(
                    "No files were ultimately downloaded or confirmed for %s/%s/%s. "
                    "This may be due to all requested files (flavors and/or config) being skipped or not found in storage.",
                    symbol, tag, date
                )
            elif not successfully_downloaded_files and not actual_flavors_to_download:
                 self.logger.warning(
                    "No alpha flavors were specified for download, and the configuration file was either skipped or not downloaded for %s/%s/%s.",
                    symbol, tag, date
                 )

        except (DataNotFound, StorageError) as e: # Outer except (catches StorageErrors from writes, or e_conf from config DataNotFound)
            error_occurred_during_download = True # Ensure flag is set

            # Check if 'e' is the DataNotFound specifically from the config file download attempt
            # We identify this if config_object_name is defined (i.e., config download was attempted)
            # and if 'e' is a DataNotFound that doesn't already contain the "Critical:" prefix.
            # The string check for "Critical:" is to prevent re-wrapping if somehow an enriched exception gets here.
            # config_object_name is in scope here from the main try block (defined around L279)
            if isinstance(e, DataNotFound) and not str(e).startswith("Critical:") and 'config_object_name' in locals() and config_object_name:
                # This is likely the original e_conf for the config file. Enrich it.
                critical_msg = (
                    f"Critical: Config file (object: {config_object_name}) "
                    f"not found for {symbol}/{tag}/{date}. This is a required file. Error: {e}"
                )
                self.logger.error(
                    "Download operation failed for %s/%s/%s: %s. Cleaning up partially written files.",
                    symbol, tag, date, critical_msg # Log the critical_msg
                )
                raise DataNotFound(critical_msg) from e # Raise the new, enriched exception
            else:
                # For other DataNotFound (e.g., from flavor) or StorageError, log and re-raise as is.
                self.logger.error(
                    "Download operation failed for %s/%s/%s: %s. Cleaning up partially written files.",
                    symbol, tag, date, e
                )
                raise # Re-raise the original exception e

        except Exception as e: # Catch any other unexpected errors
            error_occurred_during_download = True # Ensure flag is set for any exception
            self.logger.error(
                "Unexpected error during download for %s/%s/%s: %s. Cleaning up partially written files.",
                symbol, tag, date, e
            )
            raise
        finally:
            # Cleanup: if an error occurred and files were written in this call
            if error_occurred_during_download and written_files_this_call:
                self.logger.warning(
                    "Cleaning up %d partially written file(s) due to download error...",
                    len(written_files_this_call)
                )
                for file_path_to_remove in written_files_this_call:
                    if file_path_to_remove.exists():
                        try:
                            os.remove(file_path_to_remove)
                            self.logger.info("Removed partially written file: %s", file_path_to_remove)
                        except OSError as rm_err:
                            self.logger.warning(
                                "Failed to remove partially written file %s: %s",
                                file_path_to_remove, rm_err
                            )
        return sorted(list(set(successfully_downloaded_files))) # Return unique, sorted list of paths

    def _cleanup_written_files(self, file_paths: List[Path]):
        """Helper method to remove files written during a failed operation.

        Args:
            file_paths (List[Path]): A list of Path objects to files that were written
                                     and might need to be removed.
        """
        if not file_paths:
            return
        self.logger.warning("Cleaning up %d partially written file(s) due to download error...", len(file_paths))
        for file_path in file_paths:
            try:
                if file_path.exists() and file_path.is_file():
                    os.remove(file_path)
                    self.logger.info("Successfully removed partial file: %s", file_path)
                elif file_path.exists(): # It exists but is not a file (e.g. a directory somehow named the same)
                    self.logger.warning("Attempted to clean up path %s, but it is not a file. Skipping removal.", file_path)

            except OSError as rm_err:
                self.logger.error("Failed to remove partial file %s during cleanup: %s", file_path, rm_err)
