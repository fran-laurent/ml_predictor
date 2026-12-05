"""
S3 adapter implementing `BaseStorageInterface` using boto3.

Provides upload, download, list, and delete utilities backed by AWS S3,
respecting an optional `s3_path_prefix` and supporting optional `TransferConfig`
for multipart uploads and a `BotocoreConfig` for HTTP pooling, retries, and timeouts.

Notes:
- During initialization, performs a lightweight connectivity validation via
  `list_objects_v2(MaxKeys=0)` against the configured bucket (and prefix if set).
- Converts AWS/botocore exceptions into project-specific exceptions
  (`ConfigurationError`, `StorageError`, `DataNotFound`, `InputValidationError`).
"""

import logging
from typing import List, Optional
from alpha_storage_manager.utils.s3_path import build_s3_path

import boto3
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError
from botocore.config import Config as BotocoreConfig
from boto3.s3.transfer import TransferConfig as Boto3TransferConfig
import io

from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, ConfigurationError, InputValidationError
from alpha_storage_manager.core.config import AppSettings
from alpha_storage_manager.core.logging_utils import setup_package_logging

logger = logging.getLogger(__name__)

# Define standard filenames used within the S3 structure
ALPHA_FILENAME = "alpha_data.feather"

class S3StorageAdapter(BaseStorageInterface):
    """
    S3-backed implementation of `BaseStorageInterface`.

    Provides core storage operations (upload/download/list/delete) organized by
    `symbol/tag/date/object`, with optional adapter-level `s3_path_prefix`.

    Attributes:
        bucket_name (str): The name of the S3 bucket.
        region_name (str): The AWS region where the bucket resides.
        profile_name (str): The AWS profile name for authentication.
        endpoint_url (str): The endpoint URL for the S3 bucket.
        s3_path_prefix (str): The prefix for S3 keys (appended before symbol/tag/date/object).
        s3_client (boto3.client): The low-level S3 client object.

    Notes:
        - On initialization, a connectivity check is performed using `list_objects_v2` to provide
          early feedback on configuration and permissions.
        - Optional `BotocoreConfig` (connection pool, retries/timeouts) and `Boto3TransferConfig`
          (multipart/concurrency) are supported based on settings in `AppSettings.s3_adapter`.
    """

    def __init__(self, config: AppSettings):
        """Initializes the S3StorageAdapter using S3-specific settings from AppSettings.

        This method configures the S3 client using credentials and settings
        (bucket name, region, AWS profile, endpoint URL, S3 path prefix)
        derived from the `config.s3_adapter`. It also performs an initial
        validation check by attempting to list objects (MaxKeys=0) in the
        configured bucket (and prefix, if specified) to ensure connectivity
        and basic permissions.

        Args:
            config: The application settings object (`AppSettings`) containing
                    S3 adapter configuration (`S3AdapterSettings`).

        Raises:
            ConfigurationError: If `config.s3_adapter` is not provided, if the
                                `bucket_name` is empty, or if AWS credentials
                                are not found or are incomplete. It can also be
                                raised if the initial S3 connectivity check fails
                                due to configuration issues (e.g., bucket not found,
                                access denied due to misconfiguration).
            StorageError: If the initial S3 connectivity check encounters other
                          S3 client errors (e.g., network issues, unexpected S3 errors)
                          not directly tied to configuration or credentials.
        """
        super().__init__(config) # Call to base class constructor

        if not config or not config.s3_adapter:
            # This case should ideally be caught by type hinting or earlier validation
            raise ConfigurationError("S3AdapterSettings not provided in AppSettings.")

        if hasattr(config, 'logging'):
            setup_package_logging(config.logging)
        s3_settings = config.s3_adapter

        # bucket_name is required by S3AdapterSettings Pydantic model, but we also enforce non-empty here.
        if not s3_settings.bucket_name:
            raise ConfigurationError("S3 bucket_name cannot be empty.")
        self.bucket_name = s3_settings.bucket_name
        self.region_name = s3_settings.region_name
        self.profile_name = s3_settings.aws_profile_name
        self.endpoint_url = s3_settings.endpoint_url

        if s3_settings.s3_path_prefix and s3_settings.s3_path_prefix.strip():
            cleaned_prefix = s3_settings.s3_path_prefix.strip().strip('/')
            if cleaned_prefix:
                self.s3_path_prefix = cleaned_prefix + '/'  # Ensure trailing slash
            else:
                self.s3_path_prefix = ""  # Treat empty or whitespace-only prefix as no prefix
        else:
            self.s3_path_prefix = ""

        try:
            logger.info(f"Initializing S3 session. Bucket: {self.bucket_name}, Region: {self.region_name}, Profile: {self.profile_name}, Endpoint: {self.endpoint_url}, Prefix: {self.s3_path_prefix or 'None'}")
            session_params = {}
            if self.profile_name:
                session_params['profile_name'] = self.profile_name
            if self.region_name: # Pass region to session for profile loading context
                session_params['region_name'] = self.region_name
            
            session = boto3.Session(**session_params)

            s3_client_params = {}
            if self.endpoint_url:
                s3_client_params['endpoint_url'] = self.endpoint_url
            if self.region_name: # Explicitly pass region to client too
                s3_client_params['region_name'] = self.region_name

            # Optional botocore HTTP connection pool, retries/backoff, and timeouts
            botocore_config = None
            botocore_kwargs = {}
            if getattr(s3_settings, 'max_pool_connections', None):
                botocore_kwargs['max_pool_connections'] = int(s3_settings.max_pool_connections)
            # Retry config
            retries_cfg = {}
            if getattr(s3_settings, 'retry_mode', None):
                retries_cfg['mode'] = s3_settings.retry_mode
            if getattr(s3_settings, 'retries_max_attempts', None):
                retries_cfg['max_attempts'] = int(s3_settings.retries_max_attempts)
            if retries_cfg:
                botocore_kwargs['retries'] = retries_cfg
            # Timeouts
            if getattr(s3_settings, 'connect_timeout_seconds', None):
                botocore_kwargs['connect_timeout'] = int(s3_settings.connect_timeout_seconds)
            if getattr(s3_settings, 'read_timeout_seconds', None):
                botocore_kwargs['read_timeout'] = int(s3_settings.read_timeout_seconds)
            # Build Botocore config if any kwargs present
            if botocore_kwargs:
                try:
                    botocore_config = BotocoreConfig(**botocore_kwargs)
                except Exception:
                    botocore_config = None

            if botocore_config is not None:
                self.s3_client = session.client('s3', config=botocore_config, **s3_client_params)
            else:
                self.s3_client = session.client('s3', **s3_client_params)

            # Optional transfer config for multipart & concurrency
            tc_kwargs = {}
            if getattr(s3_settings, 'multipart_threshold_mb', None):
                tc_kwargs['multipart_threshold'] = int(s3_settings.multipart_threshold_mb) * 1024 * 1024
            if getattr(s3_settings, 'multipart_chunksize_mb', None):
                tc_kwargs['multipart_chunksize'] = int(s3_settings.multipart_chunksize_mb) * 1024 * 1024
            if getattr(s3_settings, 'transfer_max_concurrency', None):
                tc_kwargs['max_concurrency'] = int(s3_settings.transfer_max_concurrency)

            self.transfer_config = Boto3TransferConfig(**tc_kwargs) if tc_kwargs else None

            # Perform a single, consolidated validation call to S3 for early feedback.
            s3_check_params = {'Bucket': self.bucket_name, 'MaxKeys': 0}
            log_context_for_check = f"bucket '{self.bucket_name}'"
            if self.s3_path_prefix:
                s3_check_params['Prefix'] = self.s3_path_prefix
                log_context_for_check += f" with S3 path prefix '{self.s3_path_prefix}'"
                logger.info(f"S3StorageAdapter: Validating access to {log_context_for_check}.")
            else:
                logger.info(f"S3StorageAdapter: Validating access to {log_context_for_check}.")
            
            self.s3_client.list_objects_v2(**s3_check_params) # This is the validation call
            logger.info(f"S3StorageAdapter: Initial S3 validation successful for {log_context_for_check}.")

        except (NoCredentialsError, PartialCredentialsError) as e:
            logger.error(f"AWS credentials not found or incomplete for S3 access: {e}")
            raise ConfigurationError(f"AWS credentials error: {e}") from e
        except ClientError as e: # Handles errors from session.client() or the validation s3_client.list_objects_v2()
            error_code = e.response.get('Error', {}).get('Code')
            error_message = e.response.get('Error', {}).get('Message', str(e))
            # Determine context for error message (bucket only or bucket with prefix)
            log_message_context = f"bucket '{self.bucket_name}'" + (f" with prefix '{self.s3_path_prefix}'" if self.s3_path_prefix else "")

            if error_code == 'NoSuchBucket':
                logger.error(f"S3 {log_message_context} not found or access denied. Error: {error_code} - {error_message}")
                raise ConfigurationError(f"S3 {log_message_context} not found or access denied.") from e
            elif error_code in ['InvalidAccessKeyId', 'SignatureDoesNotMatch', 'AuthFailure', 'InvalidToken']:
                logger.error(f"Invalid AWS credentials or token for S3 {log_message_context}. Error: {error_code} - {error_message}")
                raise ConfigurationError(f"Invalid AWS credentials or token for S3 {log_message_context}: {error_message}") from e
            else: # Other S3 client errors (e.g., network issues, throttling, unexpected S3 errors)
                logger.error(f"S3 connection error for {log_message_context}. Error: {error_code} - {error_message}")
                raise StorageError(f"S3 connection error for {log_message_context}: {error_message}") from e
        except Exception as e: # Catch-all for truly unexpected errors during initialization (e.g., issues not from boto3)
            # This should not catch ConfigurationError or StorageError if they were raised directly by the ClientError handling above.
            if isinstance(e, (ConfigurationError, StorageError)):
                raise # Re-raise if it's already one of our custom types
            logger.error(f"An unexpected error occurred during S3 initialization for bucket '{self.bucket_name}': {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 initialization error for bucket '{self.bucket_name}': {e}") from e


    def upload_data(self, symbol: str, tag: str, date: str, object_name: str, data_bytes: bytes) -> None:
        """Uploads data bytes to a specified object in the S3 bucket.

        The S3 key for the object is constructed using the symbol, tag, date,
        and the provided object_name, along with any configured s3_path_prefix.

        Args:
            symbol (str): The ticker symbol.
            tag (str): The version tag.
            date (str): The date string (YYYY-MM-DD).
            object_name (str): The name of the object to be uploaded (e.g., "alpha_data.feather", "config.json").
            data_bytes (bytes): The raw byte content to upload.

        Raises:
            InputValidationError: If symbol, tag, date, or object_name are empty,
                                  or if data_bytes is not provided.
            StorageError: If the S3 upload operation fails due to issues such as
                          AWS credentials problems, bucket/key access issues,
                          or other S3 client errors.
        """        
        if not object_name:
            raise InputValidationError("object_name cannot be empty.")
        if not data_bytes:
            raise InputValidationError("Data bytes cannot be empty for upload.")
        s3_key = build_s3_path(symbol, tag, date, object_name, prefix=self.s3_path_prefix, trailing_slash=False)
        logger.info(f"Uploading object '{object_name}' to s3://{self.bucket_name}/{s3_key}")
        try:
            if getattr(self, 'transfer_config', None) is not None:
                # Use managed transfer for potential multipart + concurrency
                fileobj = io.BytesIO(data_bytes)
                self.s3_client.upload_fileobj(Fileobj=fileobj, Bucket=self.bucket_name, Key=s3_key, Config=self.transfer_config)
            else:
                self.s3_client.put_object(Bucket=self.bucket_name, Key=s3_key, Body=data_bytes)
            logger.debug(f"Successfully uploaded {len(data_bytes)} bytes to {s3_key} for object '{object_name}'")
        except ClientError as e:
            logger.error(f"Failed to upload object '{object_name}' to {s3_key}: {e}", exc_info=True)
            # Could check for specific error codes if needed
            raise StorageError(f"S3 upload failed for object '{object_name}' with key '{s3_key}': {e}") from e
        except Exception as e:
            logger.error(f"An unexpected error occurred during S3 upload of object '{object_name}' to {s3_key}: {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 upload error for object '{object_name}': {e}") from e


    def download_data(self, symbol: str, tag: str, date: str, object_name: str) -> bytes:
        """Downloads data bytes from a specified object in the S3 bucket.

        The S3 key for the object is constructed using the symbol, tag, date,
        and the provided object_name, along with any configured s3_path_prefix.
        This method uses an S3 `get_object` call to retrieve the object.

        Args:
            symbol (str): The ticker symbol.
            tag (str): The version tag.
            date (str): The date string (YYYY-MM-DD).
            object_name (str): The name of the object to be downloaded.

        Returns:
            bytes: The raw byte content of the downloaded object.

        Raises:
            InputValidationError: If symbol, tag, date, or object_name are empty.
            DataNotFound: If the specified object does not exist in the S3 bucket
                          at the constructed key.
            StorageError: If the S3 download operation fails due to issues such as
                          AWS credentials problems, bucket/key access issues,
                          or other S3 client errors.
        """
        if not object_name:
            raise InputValidationError("object_name cannot be empty.")
        s3_key = build_s3_path(symbol, tag, date, object_name, prefix=self.s3_path_prefix, trailing_slash=False)
        logger.info(f"Downloading object '{object_name}' from s3://{self.bucket_name}/{s3_key}")
        try:
            if getattr(self, 'transfer_config', None) is not None:
                # Use managed transfer for potential multipart + concurrency
                buf = io.BytesIO()
                self.s3_client.download_fileobj(Bucket=self.bucket_name, Key=s3_key, Fileobj=buf, Config=self.transfer_config)
                data = buf.getvalue()
            else:
                response = self.s3_client.get_object(Bucket=self.bucket_name, Key=s3_key)
                data = response['Body'].read()
            logger.debug(f"Successfully downloaded {len(data)} bytes from {s3_key} for object '{object_name}'")
            return data
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code')
            if error_code == 'NoSuchKey':
                logger.warning(f"Object '{object_name}' not found at {s3_key}")
                raise DataNotFound(f"Object '{object_name}' not found for {symbol}/{tag}/{date}") from e
            else:
                logger.error(f"Failed to download object '{object_name}' from {s3_key}: {e}", exc_info=True)
                raise StorageError(f"S3 download failed for object '{object_name}' with key '{s3_key}': {e}") from e
        except Exception as e:
            logger.error(f"An unexpected error occurred during S3 download of '{object_name}' from {s3_key}: {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 download error for object '{object_name}': {e}") from e


    def list_versions(self, symbol: str, date: str) -> List[str]:
        """
        Lists all available version tags for a given symbol and date.
        This method inspects the S3 path corresponding to the symbol and date,
        then identifies all unique "tag" directories present. The S3 path prefix (if configured) is considered.
        Allows symbol/date to be empty for flexible S3 structure.
        """
        s3_request_prefix_for_tags = build_s3_path(symbol, prefix=self.s3_path_prefix, trailing_slash=True)
        logger.info(f"S3 list_versions: Listing versions for symbol='{symbol}' date='{date}' in bucket '{self.bucket_name}' using S3 prefix '{s3_request_prefix_for_tags}'.")
        try:
            paginator = self.s3_client.get_paginator('list_objects_v2')
            page_iterator = paginator.paginate(Bucket=self.bucket_name, Prefix=s3_request_prefix_for_tags, Delimiter='/')
            found_versions = []
            for page in page_iterator:
                common_prefixes = page.get('CommonPrefixes', [])
                for common_prefix_data in common_prefixes:
                    # Extract tag part
                    if common_prefix_data['Prefix'].startswith(s3_request_prefix_for_tags):
                        potential_tag_part = common_prefix_data['Prefix'][len(s3_request_prefix_for_tags):]
                        tag_part = potential_tag_part.strip('/')
                        if tag_part:
                            # Check for at least one object under symbol/tag/date
                            data_check_prefix = build_s3_path(symbol, tag_part, date, prefix=self.s3_path_prefix, trailing_slash=True)
                            response = self.s3_client.list_objects_v2(
                                Bucket=self.bucket_name,
                                Prefix=data_check_prefix,
                                MaxKeys=1
                            )
                            if response.get('KeyCount', 0) > 0:
                                found_versions.append(tag_part)
            logger.info(f"S3 list_versions: Found versions {found_versions} for symbol='{symbol}' date='{date}' using S3 prefix '{s3_request_prefix_for_tags}'.")
            return found_versions
        except ClientError as e:
            logger.error(f"Failed to list versions for symbol='{symbol}' date='{date}': {e}", exc_info=True)
            raise StorageError(f"S3 list_versions failed for symbol='{symbol}' date='{date}': {e}") from e
        except Exception as e:
            logger.error(f"An unexpected error occurred during S3 list_versions for symbol='{symbol}' date='{date}': {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 list_versions error: {e}") from e

    def list_dates(self, symbol: str, tag: str) -> List[str]:
        """
        Lists all available dates for a given symbol and version tag.
        This method inspects the S3 path corresponding to the symbol and tag,
        then identifies all unique "date" directories present. The S3 path prefix (if configured) is considered.
        Allows symbol/tag to be empty for flexible S3 structure.
        """
        s3_request_prefix_for_dates = build_s3_path(symbol, tag, prefix=self.s3_path_prefix, trailing_slash=True)
        logger.info(f"S3 list_dates: Listing dates for symbol='{symbol}' tag='{tag}' in bucket '{self.bucket_name}' using S3 prefix '{s3_request_prefix_for_dates}'.")
        try:
            paginator = self.s3_client.get_paginator('list_objects_v2')
            page_iterator = paginator.paginate(Bucket=self.bucket_name, Prefix=s3_request_prefix_for_dates, Delimiter='/')
            found_dates = []
            for page in page_iterator:
                common_prefixes = page.get('CommonPrefixes', [])
                for common_prefix_data in common_prefixes:
                    # Extract date part
                    if common_prefix_data['Prefix'].startswith(s3_request_prefix_for_dates):
                        potential_date_part = common_prefix_data['Prefix'][len(s3_request_prefix_for_dates):]
                        date_part = potential_date_part.strip('/')
                        if date_part:
                            found_dates.append(date_part)
            logger.info(f"S3 list_dates: Found dates {found_dates} for symbol='{symbol}' tag='{tag}' using S3 prefix '{s3_request_prefix_for_dates}'.")
            return found_dates
        except ClientError as e:
            logger.error(f"Failed to list dates for symbol='{symbol}' tag='{tag}': {e}", exc_info=True)
            raise StorageError(f"S3 list_dates failed for symbol='{symbol}' tag='{tag}': {e}") from e
        except Exception as e:
            logger.error(f"An unexpected error occurred during S3 list_dates for symbol='{symbol}' tag='{tag}': {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 list_dates error: {e}") from e

    def delete_version(self, symbol: str, tag: str, date_str: str) -> None:
        """Deletes all objects associated with a specific symbol, tag, and date from S3.

        This method lists all objects under the S3 prefix formed by symbol, tag,
        and date (including any configured s3_path_prefix) and deletes them.
        If no objects are found under the specified version path, the operation
        is considered successful (idempotent deletion of a non-existent version).

        Args:
            symbol (str): The ticker symbol.
            tag (str): The version tag.
            date_str (str): The date string (YYYY-MM-DD).

        Raises:
            InputValidationError: If symbol, tag, or date_str are empty.
            StorageError: If any S3 client error occurs during listing objects
                          or deleting objects. This can include issues with
                          credentials, permissions, or other S3 API failures.
                          If some objects are deleted before an error occurs,
                          the deletion might be partial.
        """
        if not symbol or not tag or not date_str:
            raise InputValidationError("Symbol, tag, and date cannot be empty for delete_version.")

        # This prefix is for listing objects to be deleted, e.g., "my_main_prefix/MY_SYMBOL/MY_TAG/YYYY-MM-DD/"
        version_base_prefix = f"{symbol.strip('/')}/{tag.strip('/')}/{date_str.strip('/')}/"
        s3_request_prefix_for_delete = f"{self.s3_path_prefix}{version_base_prefix}"
        
        log_prefix_display = self.s3_path_prefix if self.s3_path_prefix else "None"
        logger.info(f"S3 delete_version: Deleting version for {symbol}/{tag}/{date_str} from bucket '{self.bucket_name}' using S3 prefix '{s3_request_prefix_for_delete}' (adapter prefix: '{log_prefix_display}').")

        try:
            paginator = self.s3_client.get_paginator('list_objects_v2')
            # List all objects under the specific version prefix
            page_iterator = paginator.paginate(Bucket=self.bucket_name, Prefix=s3_request_prefix_for_delete)

            objects_to_delete = []
            for page in page_iterator:
                if 'Contents' in page:
                    for obj in page['Contents']:
                        objects_to_delete.append({'Key': obj['Key']})
            
            if not objects_to_delete:
                # Custom message if prefix is involved
                message = f"Version not found for deletion at {symbol}/{tag}/{date_str}"
                if self.s3_path_prefix:
                    message += f" with prefix '{self.s3_path_prefix}'"
                raise DataNotFound(message)

            # Perform batch delete
            delete_response = self.s3_client.delete_objects(
                Bucket=self.bucket_name,
                Delete={'Objects': objects_to_delete, 'Quiet': False}
            )

            if delete_response.get('Errors'):
                error_details = delete_response['Errors']
                logger.error(f"S3 delete_version: Failed to delete some objects for version {symbol}/{tag}/{date_str} with S3 prefix '{s3_request_prefix_for_delete}'. Errors: {error_details}")
                raise StorageError(f"Failed to delete some objects for version {symbol}/{tag}/{date_str}. Details: {error_details}")

            logger.info(f"S3 delete_version: Successfully deleted {len(objects_to_delete)} objects for version {symbol}/{tag}/{date_str} using S3 prefix '{s3_request_prefix_for_delete}'.")

        except ClientError as e:
            logger.error(f"S3 delete_version failed for {symbol}/{tag}/{date_str} with S3 prefix '{s3_request_prefix_for_delete}'. Error: {e}")
            raise StorageError(f"S3 delete_version failed for {symbol}/{tag}/{date_str}: {e}") from e
        except DataNotFound: # Re-raise if it's our specific DataNotFound
            raise
        except Exception as e:
            logger.error(f"Unexpected S3 delete_version error for {symbol}/{tag}/{date_str} with S3 prefix '{s3_request_prefix_for_delete}'. Error: {e}")
            raise StorageError(f"Unexpected S3 delete_version error: {e}") from e

    def version_exists(self, symbol: str, tag: str, date: str, object_name: str) -> bool:
        """Checks if a specific data object exists in S3 for a given version.

        The S3 key for the object is constructed using the symbol, tag, date,
        and the provided object_name, along with any configured s3_path_prefix.
        This method uses an S3 `head_object` call to check for existence.

        Args:
            symbol (str): The ticker symbol.
            tag (str): The version tag.
            date (str): The date string (YYYY-MM-DD).
            object_name (str): The name of the object to check.

        Returns:
            bool: True if the object exists, False otherwise.

        Raises:
            InputValidationError: If symbol, tag, date, or object_name are empty.
            StorageError: If the S3 `head_object` operation fails for reasons
                          other than 'Not Found' (e.g., credentials, permissions,
                          network issues).
        """
        if not all([symbol, tag, date, object_name]):
            logger.warning(f"InputValidationError for version_exists: symbol='{symbol}', tag='{tag}', date='{date}', object_name='{object_name}'")
            raise InputValidationError("Symbol, tag, date, and object_name cannot be empty for version_exists.")

        version_part = f"{symbol}/{tag}/{date}"
        logger.info(f"Checking existence of object '{object_name}' for version: s3://{self.bucket_name}/{version_part}/ (resolved key will include object_name)")

        s3_key = ""
        try:
            s3_key = build_s3_path(symbol, tag, date, object_name, prefix=self.s3_path_prefix, trailing_slash=False)
            self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            logger.debug(f"Object '{object_name}' found for {version_part} at {s3_key}")
            return True
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code')
            if error_code in ['404', 'NoSuchKey']:
                logger.debug(f"Object '{object_name}' not found for {version_part} at key {s3_key}. Error code: {error_code}")
                return False
            else:
                logger.error(f"S3 head_object failed for key '{s3_key}' (object '{object_name}') in bucket '{self.bucket_name}'. Error: {e}", exc_info=True)
                raise StorageError(f"S3 head_object failed for key '{s3_key}' (object '{object_name}') in bucket '{self.bucket_name}'. Error: {e}") from e
        except InputValidationError: # Should be caught by initial checks, but good practice from _get_s3_key
            logger.error(f"Input validation error during key generation for object '{object_name}' at {version_part}. This should have been caught earlier.", exc_info=True)
            raise # Re-raise, as it indicates an unexpected state or faulty _get_s3_key validation
        except Exception as e:
            logger.error(f"Unexpected error checking for object '{object_name}' for {version_part} at key '{s3_key}': {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 version_exists error for object '{object_name}' key '{s3_key}': {e}") from e

    def delete_data(self, symbol: str, tag: str, date: str, object_name: str) -> None:
        """Deletes a specific data object from S3 for a given version.

        The S3 key for the object is constructed using the symbol, tag, date,
        and the provided object_name, along with any configured s3_path_prefix.
        This method first checks if the object exists using `head_object` and
        then proceeds to delete it.

        Args:
            symbol (str): The ticker symbol.
            tag (str): The version tag.
            date (str): The date string (YYYY-MM-DD).
            object_name (str): The name of the object to delete.

        Raises:
            InputValidationError: If symbol, tag, date, or object_name are empty.
            DataNotFound: If the object to be deleted does not exist at the specified S3 key.
            StorageError: If the S3 `head_object` or `delete_object` operations
                          fail due to issues such as AWS credentials problems,
                          bucket/key access issues, or other S3 client errors.
        """        
        if not object_name:
            raise InputValidationError("object_name cannot be empty.")
        s3_key = build_s3_path(symbol, tag, date, object_name, prefix=self.s3_path_prefix, trailing_slash=False)
        logger.info(f"Deleting object '{object_name}' at s3://{self.bucket_name}/{s3_key}")
        try:
            # Check if object exists before deleting to potentially raise DataNotFound
            # Note: This adds an extra API call (HEAD Object).
            # Alternatively, we could just call delete_object and ignore NoSuchKey,
            # but raising DataNotFound aligns better with the interface spec if delete
            # is called on non-existent data.
            try:
                self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            except ClientError as e:
                if e.response['Error']['Code'] == '404': # Not Found
                     logger.warning(f"Object '{object_name}' not found for deletion at {s3_key}, raising DataNotFound.")
                     raise DataNotFound(f"Cannot delete non-existent object '{object_name}' at {symbol}/{tag}/{date}") from e
                else:
                    raise # Re-raise other head_object errors

            self.s3_client.delete_object(Bucket=self.bucket_name, Key=s3_key)
            logger.debug(f"Successfully deleted object '{object_name}' from {s3_key}")

        except DataNotFound: # Catch and re-raise the specific exception from head_object check
            raise
        except ClientError as e:
            logger.error(f"Failed to delete object '{object_name}' from {s3_key}: {e}", exc_info=True)
            raise StorageError(f"S3 delete_data failed for object '{object_name}' with key '{s3_key}': {e}") from e
        except Exception as e:
            logger.error(f"An unexpected error occurred during S3 delete_data for object '{object_name}' from {s3_key}: {e}", exc_info=True)
            raise StorageError(f"Unexpected S3 delete_data error for object '{object_name}': {e}") from e
