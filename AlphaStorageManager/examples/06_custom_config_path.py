"""
Example 06: Demonstrates loading configuration from a custom path.

This script shows how to specify a path to a `config.yaml` file when
initializing the application settings. It loads the configuration from
`sample_data_for_examples/example_06/custom_config.yaml` and prints
some of the loaded settings to verify.
"""
import logging
from pathlib import Path

from alpha_storage_manager.core.config import AppSettings, load_app_config
from alpha_storage_manager.core.exceptions import ConfigurationError
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Get an instance of the logger
logger = logging.getLogger(__name__)


def main():
    """Main function to demonstrate custom config path usage."""
    logger.info("Starting Example 06: Custom Configuration Path")

    # Define the custom path to the configuration file
    # Assumes the script is run from the root of the AlphaStorageManager project
    custom_config_file_path = Path("sample_data_for_examples/example_06/custom_config.yaml")
    logger.info(f"Attempting to load configuration from: {custom_config_file_path.resolve()}")

    try:
        # Load application settings from the custom path
        # The load_app_config function also handles setting up global logging
        app_settings: AppSettings = load_app_config(config_file_path=custom_config_file_path)
        logger.info("Successfully loaded configuration from custom path.")

        # Print some settings to verify the custom configuration is active
        logger.debug("Verifying loaded settings...")
        print("\n--- Loaded Configuration Settings ---")
        print(f"S3 Bucket Name: {app_settings.s3_adapter.bucket_name}")
        print(f"S3 Region Name: {app_settings.s3_adapter.region_name}")
        print(f"S3 Path Prefix: {app_settings.s3_adapter.s3_path_prefix}")
        print(f"S3 AWS Profile Name: {app_settings.s3_adapter.aws_profile_name}")
        print(f"Downloader Default Path: {app_settings.downloader.default_download_path}")
        print(f"Uploader Max Retries: {app_settings.uploader.max_retries if app_settings.uploader else 'N/A'}")
        print(f"Logging Level: {app_settings.logging.level}")
        print(f"Logging Format: {app_settings.logging.format}")
        print("-----------------------------------")

        # Optionally, initialize an adapter to show it would use these settings
        # logger.info("Initializing S3StorageAdapter with the loaded custom settings...")
        # Note: This does not perform any S3 operations, just initializes the adapter.
        # For actual S3 operations, valid credentials for the specified profile/bucket would be needed.
        # s3_adapter = S3StorageAdapter(config=app_settings)
        # logger.info(f"S3StorageAdapter initialized. Bucket: {s3_adapter.bucket_name}, Prefix: {s3_adapter.s3_path_prefix}")

        logger.info("Example 06 completed successfully.")

    except ConfigurationError as e:
        logger.error(f"Configuration error: {e}", exc_info=True)
        print(f"ERROR: Could not load or use configuration. Details: {e}")
    except Exception as e:
        logger.error(f"An unexpected error occurred: {e}", exc_info=True)
        print(f"ERROR: An unexpected error occurred. Details: {e}")

if __name__ == "__main__":
    # Basic logging setup for script execution (if not already handled by load_app_config)
    # load_app_config now handles global logging setup, so this is mostly a fallback
    # or for messages before config is loaded.
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    main()
