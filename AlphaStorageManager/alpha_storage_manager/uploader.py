import os
from pathlib import Path
from typing import Union, Optional, List
import pandas as pd
import pyarrow as pa
import pyarrow.feather as feather
import io
import logging
import time
from .core.base_storage_interface import BaseStorageInterface
from .core.config import AppSettings
from .core.exceptions import StorageError, InputValidationError
from .core.enums import AlphaFlavor
from .utils.file_converter import process_csv_folder_to_feather, SUPPORTED_COMPRESSIONS
from alpha_storage_manager.core.logging_utils import setup_package_logging

SUPPORTED_COMPRESSIONS = ['zstd', 'lz4', 'uncompressed']

# Setup logger for this module
logger = logging.getLogger(__name__)

class AlphaUploader:
    """Orchestrates the process of uploading alpha and config files.

    This class handles the validation of inputs, processing of alpha data (converting
    CSVs to Feather format), interaction with a storage backend via a provided adapter,
    and manages versioning and overwrite logic.
    """

    def __init__(self, storage_adapter: BaseStorageInterface, config: AppSettings, use_local_tag_folder: bool = True):
        """
        Initializes the AlphaUploader with a storage adapter and application configuration.

        Args:
            storage_adapter: An instance of a class that implements the BaseStorageInterface,
                             used for all underlying storage operations.
            config: The application settings object, which must contain UploaderSettings.
                             These settings configure aspects like default compression,
                             retry attempts, and retry delays.

        Raises:
            InputValidationError: If `UploaderSettings` are not found within the `config`.
        """
        if not config or not config.uploader:
            # This should ideally be caught by AppSettings validation if UploaderSettings is non-optional
            # For now, let's assume UploaderSettings will always be present in a valid AppSettings.
            # If it could be optional, we'd need default values here or a different error.
            raise InputValidationError("UploaderSettings not provided in AppSettings.")
        
        if hasattr(config, 'logging'):
            setup_package_logging(config.logging)
            
        self.storage_adapter = storage_adapter
        self._config = config
        # Whether to include 'tag' segment in local filesystem paths when relevant (reserved for future use)
        self.use_local_tag_folder = use_local_tag_folder

        uploader_settings = config.uploader
        self.default_compression = uploader_settings.default_compression
        self.max_retries = uploader_settings.max_retries
        self.retry_delay_seconds = uploader_settings.retry_delay_seconds
        self._default_alpha_flavors_to_process = uploader_settings.default_alpha_flavors_to_process
        self.cleanup_local_files = uploader_settings.cleanup_local_files # Added

        self._validate_init_params()

        # Consider if logger should also be configured via AppSettings if not already
        self.logger = logging.getLogger(__name__) 

    def _execute_adapter_method(self, method_name: str, *args, **kwargs):
        """Executes a storage adapter method with retry logic.

        This method attempts to call the specified method on the `storage_adapter`.
        If a `StorageError` is encountered, it will retry the call up to `self.max_retries`
        times, with a delay of `self.retry_delay_seconds` between attempts.
        Non-`StorageError` exceptions are re-raised immediately without retries.

        Args:
            method_name: The name of the method to call on the storage adapter.
            *args: Positional arguments to pass to the adapter method.
            **kwargs: Keyword arguments to pass to the adapter method.

        Returns:
            The result of the successful adapter method call.

        Raises:
            StorageError: If the adapter method fails due to a storage-related issue
                          after all retry attempts are exhausted.
            Exception: Any non-`StorageError` exception raised by the adapter method
                       is propagated immediately.
        """
        last_exception = None
        for attempt in range(self.max_retries + 1):
            try:
                method = getattr(self.storage_adapter, method_name)
                return method(*args, **kwargs)
            except StorageError as e: # Assuming StorageError is the base for retryable errors
                last_exception = e
                if attempt < self.max_retries:
                    logger.warning(f"Adapter method {method_name} failed (attempt {attempt + 1}/{self.max_retries + 1}). Retrying in {self.retry_delay_seconds}s... Error: {e}")
                    time.sleep(self.retry_delay_seconds)
                else:
                    logger.error(f"Adapter method {method_name} failed after {self.max_retries + 1} attempts. Error: {e}", exc_info=True)
                    raise # Re-raise the last exception after all retries are exhausted
            except Exception as e: # Catch other non-StorageError exceptions immediately
                logger.error(f"Adapter method {method_name} failed with non-retryable error: {e}", exc_info=True)
                raise # Re-raise immediately
        # This part should ideally not be reached if exceptions are handled correctly above
        if last_exception:
            raise last_exception
        return None # Should not happen

    def _validate_file_path(self, file_path: Union[str, Path], file_description: str) -> Path:
        """
        Validates if the given file path exists and is a file.

        Args:
            file_path: The path to the file (string or Path object).
            file_description: A description of the file (e.g., 'alpha data folder', 'config file')
                              used in error messages for clarity.

        Returns:
            A resolved, absolute `Path` object if validation is successful.
        """
        p_file_path = Path(file_path).resolve() # Resolve to absolute path
        if not p_file_path.exists():
            logger.warning(f"Validation failed: {file_description.capitalize()} path does not exist: {p_file_path}")
            raise InputValidationError(f"{file_description.capitalize()} path does not exist: {p_file_path}")
        if not p_file_path.is_file():
            logger.warning(f"Validation failed: {file_description.capitalize()} path is not a file: {p_file_path}")
            raise InputValidationError(f"{file_description.capitalize()} path is not a file: {p_file_path}")
        logger.debug(f"File path validated: {p_file_path}")
        return p_file_path

    def _validate_folder_path(self, folder_path: Path, param_name: str) -> Path:
        """
        Validates if the given folder path exists and is a directory.

        Args:
            folder_path: The path to the folder (string or Path object).
            param_name: The name of the parameter being validated (e.g., 'base_alpha_data_path')
                        for use in error messages.

        Returns:
            A resolved, absolute `Path` object if validation is successful.
        """
        p_folder_path = Path(folder_path).resolve()
        if not p_folder_path.exists():
            logger.warning(f"Validation failed: {param_name.capitalize()} path does not exist: {p_folder_path}")
            raise InputValidationError(f"{param_name.capitalize()} path does not exist: {p_folder_path}")
        if not p_folder_path.is_dir():
            logger.warning(f"Validation failed: {param_name.capitalize()} path is not a directory: {p_folder_path}")
            raise InputValidationError(f"{param_name.capitalize()} path is not a directory: {p_folder_path}")
        logger.debug(f"Folder path validated: {p_folder_path}")
        return p_folder_path

    def _validate_input_types_and_formats(self, symbol: str, tag: str, date: str) -> None:
        """Validate types for symbol, tag, date and format for date.

        Ensures that symbol and tag are non-empty strings, and that the date
        is a string in 'YYYY-MM-DD' format.

        Args:
            symbol: The symbol string to validate.
            tag: The tag string to validate.
            date: The date string to validate.

        Raises:
            InputValidationError: If any of the inputs are of an invalid type or format.
        """
        logger.debug(f"Validating input types and formats for symbol='{symbol}', tag='{tag}', date='{date}'")
        if not all(isinstance(arg, str) for arg in [symbol, tag, date]):
            logger.warning("Validation failed: Symbol, tag, and date must be strings.")
            raise TypeError("Symbol, tag, and date must be strings. Date must be YYYY-MM-DD.")
        self._validate_date_format(date) # Ensures date is YYYY-MM-DD
        self._validate_symbol_tag(symbol, "symbol")
        self._validate_symbol_tag(tag, "tag")
        logger.debug("Input types and formats validated successfully.")

    def _validate_date_format(self, date_str: str) -> None:
        """Validate date format (YYYY-MM-DD).

        Args:
            date_str: The date string to validate.

        Raises:
            InputValidationError: If the `date_str` is not a string or not in 'YYYY-MM-DD' format.
        """
        try:
            pd.to_datetime(date_str, format='%Y-%m-%d')
        except ValueError:
            logger.warning(f"Validation failed: Invalid date format: '{date_str}'. Expected YYYY-MM-DD.")
            raise InputValidationError(f"Invalid date format: '{date_str}'. Expected YYYY-MM-DD.")

    def _validate_symbol_tag(self, symbol_tag: str, symbol_tag_name: str):
        """Validate symbol or tag is a non-empty string.

        Args:
            symbol_tag: The string value of the symbol or tag.
            symbol_tag_name: The name of the item being validated (e.g., 'Symbol', 'Tag')
                             for error messages.

        Raises:
            InputValidationError: If `symbol_tag` is not a string or is empty.
        """
        if not symbol_tag or not symbol_tag.strip(): # Check for empty or whitespace-only strings
            logger.warning(f"Validation failed: {symbol_tag_name.capitalize()} cannot be empty or whitespace.")
            raise InputValidationError(f"{symbol_tag_name.capitalize()} cannot be empty or whitespace.")

    def upload(
        self, 
        symbol: str, 
        tag: str, 
        date: str, 
        base_alpha_data_path: Union[str, Path],
        config_file_path: Optional[Union[str, Path]], # Added as required parameter
        alpha_flavors: Union[AlphaFlavor, List[AlphaFlavor]] = AlphaFlavor.RAW_ROOT_PARENT, 
        overwrite_existing: bool = False
    ) -> None:
        """
        Uploads alpha data (for specified flavors) and a configuration file to the storage.

        The method performs the following steps:
        1.  Validates all input parameters (symbol, tag, date, paths, overwrite flag).
        2.  Checks for existing versions in storage (if overwrite_existing is False).
        3.  Processes CSVs for each specified alpha flavor into a merged Feather file.
        4.  Uploads Feather files and configuration JSON to storage.
        5.  Logs and returns a summary of the upload process.
        Optionally cleans up local files after successful upload (TODO).
        
        Args:
            symbol: The symbol identifier (e.g., 'AAPL').
            tag: The version tag for the data (e.g., 'v1.0.0', 'stable').
            date: The date for which the data is relevant, in 'YYYY-MM-DD' format.
            base_alpha_data_path: The base directory path containing subfolders for different alpha
                                  CSV files. For `AlphaFlavor.RAW_ROOT_PARENT`, CSVs are read directly
                                  from this path. For other flavors, they are read from subdirectories
                                  named after `flavor.value[0]` within this base path.
            config_file_path: The file path to the configuration JSON file associated with the alpha data.
            alpha_flavors: A single `AlphaFlavor` enum member or a list of `AlphaFlavor` enum members
                           indicating which alpha variations to process and upload.
                           Defaults to `AlphaFlavor.RAW_ROOT_PARENT`.
            overwrite_existing: If `True`, existing data in storage for the same symbol, tag, date,
                                and flavor/config will be overwritten. If `False` (default), the method
                                will log a warning and skip uploading an item if it already exists.

        Raises:
            InputValidationError: If any input parameters are invalid (e.g., path not found,
                                  incorrect date format, invalid alpha flavor type).
            StorageError: If there's an issue during data processing (e.g., CSV conversion failure),
                          reading the config file, or if the storage adapter encounters an error
                          during upload that persists after retries.
            FileNotFoundError: If `process_csv_folder_to_feather` cannot find necessary CSV files for a flavor.
        """
        version_key = f"{symbol}/{tag}/{date}"
        logger.info(f"Starting upload process for {version_key}")

        # Validate inputs
        try:
            logger.debug("Validating inputs...")
            self._validate_input_types_and_formats(symbol, tag, date)
            
            validated_base_alpha_data_path = self._validate_folder_path(base_alpha_data_path, "base alpha data")
            if config_file_path is not None: # None for uploading raw_price
                validated_config_file_path = self._validate_file_path(config_file_path, "configuration file") # Validate the config file path
                logger.info("Inputs validated successfully.")
        except (InputValidationError, TypeError) as e:
            logger.error(f"Input validation failed for {version_key}: {e}", exc_info=True)
            raise

        # Process and upload alpha data for each flavor
        processed_flavors_info = [] # To store info for potential cleanup or logging

        # Ensure alpha_flavors is a list for iteration
        flavors_to_process = alpha_flavors
        if isinstance(alpha_flavors, AlphaFlavor):
            flavors_to_process = [alpha_flavors]

        for flavor_instance in flavors_to_process:
            current_flavor_display_name = flavor_instance.name # For logs and user-facing messages
            feather_filename_str = flavor_instance.feather_filename

            if not overwrite_existing:
                logger.debug(f"overwrite_existing is False. Checking for existing version of {feather_filename_str} for {version_key}")
                if self._execute_adapter_method('version_exists', symbol, tag, date, feather_filename_str):
                    message = (
                        f"Alpha data for flavor '{current_flavor_display_name}' ({feather_filename_str}) already exists for "
                        f"{version_key} and overwrite_existing is False. Skipping upload for this flavor."
                    )
                    logger.warning(message)
                    continue  # Skip to the next flavor
                else:
                    logger.debug(f"No existing alpha data version found for {version_key}/{feather_filename_str}. Proceeding with upload.")

            logger.info(f"Processing alpha flavor: {current_flavor_display_name} for {version_key}")

            alpha_data_bytes: Optional[bytes] = None

            if config_file_path is not None: # upload alpha
                try:
                    logger.info(f"Processing alpha CSVs for flavor {current_flavor_display_name} from base path: {validated_base_alpha_data_path} for {version_key}")
                    # Pass config_file_path and symbol for Root_Parent/Raw_Root_parent flavors if config_file_path is provided
                    extra_kwargs = {}
                    if config_file_path is not None and flavor_instance.name in ["ROOT_PARENT", "RAW_ROOT_PARENT"]:
                        extra_kwargs = {
                            "config_file_path": str(validated_config_file_path),
                            "symbol": symbol
                        }
                    alpha_data_bytes = process_csv_folder_to_feather(
                        main_input_folder_path=str(validated_base_alpha_data_path),
                        alpha_flavor=flavor_instance, # Pass the AlphaFlavor enum instance
                        output_folder_path=None, # Return bytes
                        compression=self.default_compression,
                        **extra_kwargs
                    )
                    if alpha_data_bytes is None:
                        error_msg = f"Failed to get feather bytes for flavor {current_flavor_display_name} from {validated_base_alpha_data_path} for {version_key}, received None."
                        logger.error(error_msg)
                        raise StorageError(error_msg)
                    logger.info(f"Alpha CSVs for flavor {current_flavor_display_name} processed successfully to feather format for {version_key}. Byte size: {len(alpha_data_bytes)}")
                    processed_flavors_info.append({'flavor_name': current_flavor_display_name, 'byte_size': len(alpha_data_bytes)})
                except ValueError as e:
                    error_message = f"Error processing alpha CSV folder for flavor {current_flavor_display_name} ({version_key}): Invalid data or format. Detail: {e}"
                    logger.error(error_message, exc_info=True)
                    raise StorageError(error_message) from e
                except FileNotFoundError as e:
                    error_message = f"Error processing alpha CSV folder for flavor {current_flavor_display_name} ({version_key}): Path not found. Detail: {e}"
                    logger.error(error_message, exc_info=True)
                    raise StorageError(error_message) from e
                except Exception as e: 
                    error_message = f"Unexpected error during alpha file processing for flavor {current_flavor_display_name} ({version_key}): {e}"
                    logger.error(error_message, exc_info=True)
                    raise StorageError(error_message) from e
            else: # upload raw_price
                logger.info(f"Processing flavor {current_flavor_display_name} from base path: {validated_base_alpha_data_path} for {version_key}")
                raw_price_df = pd.read_feather(validated_base_alpha_data_path / 'raw_price.feather')
                raw_price_df = raw_price_df.set_index('time')
                # Return as bytes
                buffer = io.BytesIO()
                feather.write_feather(raw_price_df, buffer, compression=self.default_compression)
                alpha_data_bytes = buffer.getvalue()
                processed_flavors_info.append({'flavor_name': current_flavor_display_name, 'byte_size': len(alpha_data_bytes)})
            
            # Upload the processed alpha data
            try:
                object_name_for_upload = feather_filename_str
                logger.info(f"Uploading alpha data for {version_key}/{object_name_for_upload} (flavor: {current_flavor_display_name})...")
                self._execute_adapter_method('upload_data', symbol, tag, date, object_name_for_upload, alpha_data_bytes)
                logger.info(f"Alpha data uploaded successfully for {version_key}/{object_name_for_upload}.")
            except StorageError as e: 
                logger.error(f"StorageError during alpha data upload for {version_key}/{object_name_for_upload} (flavor: {current_flavor_display_name}): {e}", exc_info=True)
                raise # Re-raise the original StorageError

        # After processing all flavors, prepare to upload the configuration file
        if config_file_path is not None:
            config_object_name = validated_config_file_path.name
            self._last_config_upload_status = "not_attempted" # Default status

            upload_this_config_file = True
            if not overwrite_existing:
                logger.debug(f"overwrite_existing is False. Checking for existing version of config file {config_object_name} for {version_key}")
                if self._execute_adapter_method('version_exists', symbol, tag, date, config_object_name):
                    message = (
                        f"Configuration file '{config_object_name}' already exists for "
                        f"{version_key} and overwrite_existing is False. Skipping upload of config file."
                    )
                    logger.warning(message)
                    upload_this_config_file = False
                    self._last_config_upload_status = "skipped"
                else:
                    logger.debug(f"No existing config file version found for {version_key}/{config_object_name}. Proceeding with upload.")
        else:
            upload_this_config_file = False
            self._last_config_upload_status = "none"

        if upload_this_config_file:
            logger.info(f"Uploading configuration file: {config_object_name} for {version_key}")
            try:
                self._upload_symbol_config(
                    symbol,
                    tag,
                    date,
                    validated_config_file_path,
                )
                logger.info(f"Successfully uploaded configuration file {config_object_name} for {version_key}")
                self._last_config_upload_status = "uploaded"
            except Exception as e:
                logger.error(f"Failed to upload configuration file for {version_key}: {e}", exc_info=True)
                self._last_config_upload_status = "failed"
                raise StorageError(f"Failed to upload configuration file for {version_key}. Original error: {e}")
        elif self._last_config_upload_status != "none" and \
            self._last_config_upload_status != "skipped": # If not skipped already, mark as not attempted if upload_this_config_file is False for other reasons
            self._last_config_upload_status = "not_attempted_due_to_flag"

        # Final summary logging
        uploaded_flavor_names = [info['flavor_name'] for info in processed_flavors_info]
        summary_parts = []

        if uploaded_flavor_names:
            summary_parts.append(f"Uploaded flavors: {', '.join(uploaded_flavor_names)}.")
        else:
            summary_parts.append("No new alpha flavors were uploaded.")

        config_status_message = "Config file status: "
        if hasattr(self, '_last_config_upload_status'):
            if self._last_config_upload_status == "uploaded":
                config_status_message += f"'{config_object_name}' was uploaded."
            elif self._last_config_upload_status == "skipped":
                config_status_message += f"'{config_object_name}' upload was skipped (already exists)."
            elif self._last_config_upload_status == "failed":
                config_status_message += f"'{config_object_name}' upload failed."
            elif self._last_config_upload_status == "not_attempted_due_to_flag" and not upload_this_config_file:
                config_status_message += f"'{config_object_name}' upload was not attempted (already exists or other reason)."
            elif self._last_config_upload_status == "none":
                config_status_message += f"config_file is not provided for raw_price"
            else: # not_attempted or other unforeseen status
                config_status_message += f"'{config_object_name}' not processed or status unclear."
            del self._last_config_upload_status # Clean up temporary attribute
        else:
            config_status_message += f"'{config_object_name}' status tracking error."
        summary_parts.append(config_status_message)

        logger.info(f"Upload process for {version_key} completed. {' '.join(summary_parts)}")

        logger.debug(f"Cleanup logic for local files to be implemented. Processed flavors: {processed_flavors_info}")
        return

    def _validate_init_params(self):
        """Validates parameters provided during AlphaUploader initialization.

        Currently, this method is a placeholder. Future validations could include:
        - Checking if `self.default_compression` is a supported compression type.
        - Validating `self.max_retries` and `self.retry_delay_seconds` are non-negative.
        """
        pass # Add any initialization validation logic here if needed

    def _upload_symbol_config(self, symbol: str, tag: str, date: str, source_config_path: Path) -> None:
        """Helper method to upload the symbol's configuration file.

        This method is currently NOT USED by the main `upload` flow, which handles
        config upload directly. It's preserved for potential future use or refactoring.

        Args:
            symbol: The symbol identifier.
            tag: The version tag.
            date: The date in 'YYYY-MM-DD' format.
            source_config_path: The `Path` object pointing to the local configuration file.

        Raises:
            InputValidationError: If the `source_config_path` is not found.
            StorageError: If the upload to the storage adapter fails.
        """
        config_object_name = source_config_path.name
        logger.info(f"Uploading configuration file {source_config_path} as {config_object_name} for {symbol}/{tag}/{date}...")
        try:
            # Read the content of the config file
            with open(source_config_path, 'rb') as f:
                config_bytes = f.read()
            
            self._execute_adapter_method('upload_data', 
                                         symbol,
                                         tag,
                                         date,
                                         config_object_name,
                                         config_bytes)
            logger.info(f"Configuration file {config_object_name} uploaded successfully for {symbol}/{tag}/{date}.")
        except FileNotFoundError:
            logger.error(f"Configuration file not found at {source_config_path} for {symbol}/{tag}/{date}.", exc_info=True)
            raise InputValidationError(f"Configuration file not found at {source_config_path}")
        except Exception as e:
            logger.error(f"Failed to upload configuration file {config_object_name} for {symbol}/{tag}/{date}: {e}", exc_info=True)
            raise StorageError(f"Failed to upload configuration file {config_object_name}: {e}")
