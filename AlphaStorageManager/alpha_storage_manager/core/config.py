from typing import List, Optional, Literal, Dict, Any, Union
from pathlib import Path
import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator
import os
import logging

from .logging_utils import setup_package_logging
from .exceptions import ConfigurationError

logger = logging.getLogger(__name__)

# Define allowed logging levels
LoggingLevel = Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"]

class S3AdapterSettings(BaseModel):
    bucket_name: str = Field(..., description="Name of the S3 bucket.")
    region_name: Optional[str] = Field(None, description="AWS region. boto3 often infers this.")
    s3_path_prefix: str = Field("", description="Default prefix for S3 objects. Defaults to empty string if not specified.")
    endpoint_url: Optional[str] = Field(None, description="Optional. For S3-compatible services like MinIO/LocalStack.")
    aws_profile_name: Optional[str] = Field(None, description="Optional. AWS profile name from ~/.aws/credentials. Defaults to 'default' or boto3's standard chain.")
    aws_access_key_id: Optional[str] = Field(None, description="Fallback AWS Access Key ID. DISCOURAGED.")
    aws_secret_access_key: Optional[str] = Field(None, description="Fallback AWS Secret Access Key. DISCOURAGED.")
    # Phase 3 performance knobs (optional; preserve existing behavior when omitted)
    # Max number of HTTP connections that the underlying botocore session keeps in its
    # connection pool for the S3 client. Increasing this allows more parallel sockets
    # and can improve throughput when performing many concurrent requests.
    max_pool_connections: Optional[int] = Field(
        None,
        ge=1,
        description="Botocore HTTP connection pool size (max_pool_connections)."
    )
    # Size threshold (in MB) at/above which the adapter switches to managed multipart
    # transfers via boto3's TransferConfig. Files below this size continue to use
    # single-request operations. Set together with `multipart_chunksize_mb`.
    multipart_threshold_mb: Optional[int] = Field(
        None,
        ge=1,
        description="Threshold at/above which multipart transfers are used (MB)."
    )
    # Per-part chunk size (in MB) used when multipart transfers are active. S3 requires
    # parts to be at least 5 MB (except the last part). Choose this value based on
    # network characteristics and desired parallelism.
    multipart_chunksize_mb: Optional[int] = Field(
        None,
        ge=1,
        description="Multipart chunk size (MB)."
    )
    # Maximum number of parallel threads/sockets used by the boto3 S3Transfer manager
    # when performing multipart uploads/downloads. Higher values can increase throughput
    # but also increase CPU and network utilization.
    transfer_max_concurrency: Optional[int] = Field(
        None,
        ge=1,
        description="Max concurrency for multipart transfers (TransferConfig)."
    )
    # Retry/backoff & timeouts (Phase 3.2)
    # Configure botocore retry mode: 'standard' (exponential backoff) or 'adaptive' (sends retries
    # based on server throttling/latency signals). If omitted, AWS/botocore defaults apply.
    retry_mode: Optional[Literal["standard", "adaptive", "legacy"]] = Field(
        None,
        description="Botocore retry mode: 'standard', 'adaptive', or 'legacy'."
    )
    # Maximum number of attempts (initial request + retries). If omitted, botocore defaults apply.
    retries_max_attempts: Optional[int] = Field(
        None,
        ge=1,
        description="Max attempts for botocore retries (initial request + retries)."
    )
    # Socket connection timeout in seconds when connecting to S3. If omitted, botocore defaults apply.
    connect_timeout_seconds: Optional[int] = Field(
        None,
        ge=1,
        description="Connection timeout in seconds for S3 client."
    )
    # Socket read timeout in seconds for S3 requests. If omitted, botocore defaults apply.
    read_timeout_seconds: Optional[int] = Field(
        None,
        ge=1,
        description="Read timeout in seconds for S3 client."
    )

class DownloaderSettings(BaseModel):
    default_download_path: str = Field("./downloaded_alphas", description="Default local path for downloaded alphas.")
    default_alpha_flavors: List[str] = Field(["RAW_ROOT_PARENT"], description="Default flavors if not specified in AlphaDownloader.download()")
    # Future: Stage B (download) streaming gate
    streaming_archive_enabled: Optional[bool] = Field(
        None,
        description="Enable streaming extraction directly from S3 body for archives (deferred)."
    )

class UploaderSettings(BaseModel):
    """Uploader-related settings."""
    default_alpha_flavors_to_process: List[str] = Field(
        default=["RAW_ROOT_PARENT"], 
        description="Default flavors to process and upload if not specified in AlphaUploader.upload()"
    )
    default_compression: str = Field(default='zstd', description="Default compression algorithm for uploads.")
    max_retries: int = Field(default=3, ge=0, description="Maximum number of retries for upload operations.")
    retry_delay_seconds: int = Field(default=5, ge=1, description="Delay in seconds between upload retries.")
    cleanup_local_files: bool = Field(default=False, description="Whether to clean up local files after successful upload.")

    # Bundling knobs (Phase 2) — commented, not active yet
    # These are potential future config fields to control MMGillyDataManager bundling via YAML.
    # Until implemented in this model, control bundling via MMGillyDataManager.upload_files() parameters.
    #
    # Bundling knobs (Phase 2)
    # These control MMGillyDataManager bundling via YAML, or are overridden by method args.
    # archive_small_files: Whether to bundle many small files into a single archive (.tar.zst) per folder.
    #   Default behavior is ON at the method level; YAML serves as default when method args are omitted.
    # archive_threshold_count: Minimum file count required to trigger bundling. Used with AND semantics together with total size.
    # archive_threshold_total_mb: Maximum total size (MB) allowed to trigger bundling. Used with AND semantics together with file count.
    archive_small_files: Optional[bool] = Field(
        None,
        description="Bundle many small files into a single archive (.tar.zst) per folder (default True at method-level)."
    )
    archive_threshold_count: Optional[int] = Field(
        None,
        description="Minimum file count required to trigger bundling (AND with total size)."
    )
    archive_threshold_total_mb: Optional[int] = Field(
        None,
        description="Maximum total size in MB allowed to trigger bundling (AND with file count)."
    )
    
    # Phase 3.4 (zstd tuning) — Optional knobs applied by MMGillyDataManager
    # compression_level (Optional[int], 1–19): Lower = faster, less compression; higher = slower, more compression.
    # If omitted, defaults to 3 (preserves current behavior).
    compression_level: Optional[int] = Field(
        None,
        ge=1,
        le=19,
        description="Zstd compression level (1-19). If omitted, defaults to 3."
    )
    # compression_threads (Optional[int]): 0 = single-thread (default if omitted), -1 = use all CPU cores,
    # N > 0 = use exactly N threads. Multithreading helps most on larger payloads (e.g., bundled archives).
    compression_threads: Optional[int] = Field(
        None,
        description="Zstd threads: 0=single-thread, -1=all cores, N>0 explicit threads. If omitted, defaults to 0."
    )

    # Stage B (upload) streaming multipart gate
    streaming_multipart_enabled: Optional[bool] = Field(
        None,
        description="Enable Stage B: stream-compress + multipart upload for archives (pipeline)."
    )


    @field_validator('compression_threads')
    def _validate_compression_threads(cls, v):
        if v is None:
            return v
        if v == 0 or v == -1 or v > 0:
            return v
        raise ValueError("compression_threads must be 0 (single-thread), -1 (all cores), or a positive integer")

class LoggingSettings(BaseModel):
    level: LoggingLevel = Field("WARNING", description="Logging level.")
    format: str = Field("%(asctime)s - %(name)s - %(levelname)s - %(message)s", description="Logging format string.")

class AppSettings(BaseModel):
    s3_adapter: S3AdapterSettings
    uploader: Optional[UploaderSettings] = None
    downloader: DownloaderSettings
    logging: LoggingSettings
    # Example of a top-level app-specific setting (can be expanded)
    # default_symbols: List[str] = Field([], description="Example default symbols list")

class ConfigurationError(Exception):
    """Custom exception for configuration related errors."""
    pass

def load_app_config(config_file_path: Union[str, Path]) -> AppSettings:
    """Loads application configuration from a specified YAML file and validates it.

    The path to the configuration file must be explicitly provided.
    The file must have a '.yaml' or '.yml' extension.

    Args:
        config_file_path: Path to the configuration YAML file (string or Path object).

    Returns:
        An AppSettings object with the loaded and validated configuration.

    Raises:
        ConfigurationError: If the configuration file path is invalid, the file cannot be found,
                            read, parsed, has an incorrect extension, or is invalid.
    """
    if not isinstance(config_file_path, (str, Path)):
        msg = "config_file_path must be a string or a Path object."
        logger.error(msg)
        raise ConfigurationError(msg)

    effective_config_path = Path(config_file_path).resolve()

    if not (effective_config_path.suffix.lower() == '.yaml' or effective_config_path.suffix.lower() == '.yml'):
        msg = f"Configuration file must have a '.yaml' or '.yml' extension: {effective_config_path}"
        logger.error(msg)
        raise ConfigurationError(msg)

    if not effective_config_path.exists() or not effective_config_path.is_file():
        msg = f"Configuration file not found or is not a file: {effective_config_path}"
        logger.error(msg)
        raise ConfigurationError(msg)

    try:
        with open(effective_config_path, 'r') as f:
            config_data: Dict[str, Any] = yaml.safe_load(f)
            if config_data is None:
                msg = f"Configuration file is empty or invalid (not valid YAML content): {effective_config_path}"
                logger.error(msg)
                raise ConfigurationError(msg)
    except yaml.YAMLError as e:
        logger.error(f"Error parsing YAML configuration file {effective_config_path}: {e}", exc_info=True)
        raise ConfigurationError(f"Error parsing YAML configuration file {effective_config_path}: {e}") from e
    except IOError as e:
        logger.error(f"Error reading configuration file {effective_config_path}: {e}", exc_info=True)
        raise ConfigurationError(f"Error reading configuration file {effective_config_path}: {e}") from e

    try:
        app_settings = AppSettings(**config_data)
        # Set up package-local logging (not global)
        setup_package_logging(app_settings.logging)
        logger.info(f"Application configuration loaded successfully from: {effective_config_path}")
        return app_settings
    except ValidationError as e:
        logger.error(f"Configuration validation error for {effective_config_path}: {e}", exc_info=True)
        raise ConfigurationError(f"Configuration validation error for {effective_config_path}: {e}") from e
    except Exception as e:
        logger.error(f"Unexpected error creating AppSettings from {effective_config_path}: {e}", exc_info=True)
        raise ConfigurationError(f"Unexpected error creating AppSettings from {effective_config_path}: {e}") from e

if __name__ == '__main__':
    # Example usage (for testing the loader directly)
    # Create a dummy config.yaml for this example to run
    dummy_config_content = { 
        "s3_adapter": {
            "bucket_name": "my-test-bucket",
            "region_name": "us-west-2",
            "s3_path_prefix": "test_data/"
        },
        "downloader": {
            "default_download_path": "/tmp/alphas",
            "default_alpha_flavors": ["FLAVOR_A", "FLAVOR_B"]
        },
        "uploader": {
            "default_alpha_flavors_to_process": ["FLAVOR_A"]
        },
        "logging": {
            "level": "DEBUG",
            "format": "%(levelname)s: %(message)s"
        }
    }
    dummy_file_path = Path("dummy_config.yaml")
    with open(dummy_file_path, 'w') as f:
        yaml.dump(dummy_config_content, f)

    try:
        print(f"Attempting to load configuration from {dummy_file_path.resolve()}...")
        settings = load_app_config(dummy_file_path)
        print("Configuration loaded successfully!")
        print(f"S3 Bucket: {settings.s3_adapter.bucket_name}")
        print(f"Logging Level: {settings.logging.level}")
        print(settings.json(indent=2)) 

    except ConfigurationError as e:
        print(f"ERROR loading configuration: {e}")
    finally:
        if dummy_file_path.exists():
            dummy_file_path.unlink() # Clean up dummy file
