"""Example script for basic single-flavor alpha download.

This script demonstrates how to use the AlphaDownloader to download a single
alpha flavor (e.g., RAW_ROOT_PARENT) and its associated JSON configuration file
for a given symbol, tag, and date.

It assumes:
1.  The alpha flavor and its configuration file have already been uploaded to S3,
    for instance, by running the `examples/01_basic_upload.py` script.
2.  You have a `config.yaml` (or `example_config.yaml`) properly configured for your S3 bucket
    and AWS credentials (see `sample_data_for_examples/example_02/example_config.yaml`).
    The S3 bucket and prefix in this config should match where the alpha was uploaded.
3.  The `AlphaStorageManager` package is installed, or your PYTHONPATH is set correctly
    to include the project root.

To run this example:
1.  Ensure the prerequisites above are met. Specifically, run `examples/01_basic_upload.py`
    first if you haven't uploaded the "ABC" symbol, "v1.0" tag, "2023-01-01" date data.
2.  Locate and update `sample_data_for_examples/example_02/example_config.yaml` with your S3 bucket
    details and AWS credentials. The script is pre-configured to use this file.
3.  Execute the script from the root of the AlphaStorageManager project:
    `python3 examples/02_basic_download.py`
4.  Check the `downloaded_alphas_example/example_01/results/2023-01-01/ABC/output/v1.0/` directory
    (relative to the project root) for the downloaded Feather file and JSON config.

Note:
- S3 layout uses tag folders by design: <tag>/<symbol>/<date>/...
- AlphaDownloader example already downloads to a path that includes the tag.
- MMGillyDataManager's local tag-folder flag (use_local_tag_folder=True) applies to its own APIs and is not used here.

"""

import logging
from pathlib import Path
import shutil  # For cleaning up the directory
import sys

from alpha_storage_manager.core.config import load_app_config, AppSettings
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.downloader import AlphaDownloader
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Configure basic logging for the example script itself
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Determine project root dynamically
project_root = Path(__file__).resolve().parent.parent

# Add project root to sys.path to allow for local imports
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


def example_02_basic_download():
    """
    Example 2: Basic Alpha Download.
    It downloads an alpha and its configuration file that was presumably
    uploaded by the '01_basic_upload.py' example.
    """
    logger.info("Starting Example 2: Basic Alpha Download...")

    # --- Parameters for the alpha to download ---
    symbol = "ABC"
    tag = "v1.1"
    date_str = "2023-01-01"
    alpha_flavors_to_download = AlphaFlavor.RAW_ROOT_PARENT

    # Path to your AlphaStorageManager configuration file (example_config.yaml)
    # For this example, we assume it's in 'sample_data_for_examples/example_02' directory.
    config_file_path = project_root / "sample_data_for_examples/example_02" / "example_config.yaml"

    if not config_file_path.exists():
        print(f"ERROR: Configuration file not found at {config_file_path}")
        print("Please create an example_config.yaml in the 'sample_data_for_examples/example_02' directory.")
        print("Refer to accompanying documentation for a sample example_config.yaml structure.")
        return

    print(f"Using ASM config file: {config_file_path}")

    # --- Initialize AlphaUploader ---
    try:
        # 1. Load AppSettings from the configuration file
        app_settings: AppSettings = load_app_config(config_file_path=config_file_path)

        # 2. Initialize S3StorageAdapter with settings from AppSettings
        s3_adapter = S3StorageAdapter(config=app_settings) # Corrected: pass full app_settings as 'config'

        # 3. Initialize AlphaDownloader with the S3StorageAdapter and AppSettings
        downloader = AlphaDownloader(
            storage_adapter=s3_adapter,
            app_settings=app_settings, # Pass the loaded AppSettings object
            use_local_tag_folder=True
        )
    except Exception as e:
        print(f"--- Error during AlphaDownloader initialization! ---")
        print(f"Error: {e}")
        print("Please ensure AppSettings, S3StorageAdapter, and AlphaDownloader are correctly defined and initialized.")
        import traceback
        traceback.print_exc() # Add traceback for more details
        return
    
    # --- Perform Download ---
    print(f"Downloading for Symbol: {symbol}, Tag: {tag}, Date: {date_str}")
    print(f"Alpha flavor to download: {alpha_flavors_to_download.name}")

    try:
        # --- Define download destination ---
        destination_folder = project_root / "downloaded_alphas_example/example_02/results" / date_str / symbol / "output" / tag
    
        # --- Clean up or create destination directory ---
        if not destination_folder.exists():
            destination_folder.mkdir(parents=True, exist_ok=True)
            logger.info(f"Ensured download destination folder exists: '{destination_folder}'")
        # else:
        #     logger.info(f"Destination folder '{destination_folder}' already exists. Cleaning it up...")
        #     shutil.rmtree(destination_folder)

        # 3. Perform the Download
        logger.info(f"Attempting to download alpha for Symbol: {symbol}, Tag: {tag}, Date: {date_str}")
        logger.info(f"Requested flavors: {alpha_flavors_to_download}")
        logger.info(f"Download destination: {destination_folder}")

        downloaded_files = downloader.download(
            symbol=symbol,
            tag=tag,
            date=date_str, # Corrected from date_str
            destination_folder_path=str(destination_folder), # Converted to string
            alpha_flavors=alpha_flavors_to_download,
            skip_existing=False
        )

        if downloaded_files:
            logger.info("Download successful!")
            logger.info("Downloaded files reported:")
            for file_path_str in downloaded_files:
                logger.info(f" - {file_path_str}")
            logger.info(f"Please check the contents of '{destination_folder}' to verify the actual files.")
        else:
            logger.warning("Download command executed, but no files were reported as downloaded. "
                           "This might happen if all requested files were missing on S3 or skipped.")

    except FileNotFoundError as fnf_err:
        logger.error(f"A required file was not found: {fnf_err}")
    except Exception as e:
        logger.error(f"An error occurred during the download process: {e}", exc_info=True)
        logger.error(
            "Ensure the alpha (Symbol: %s, Tag: %s, Date: %s, Flavor: %s) "
            "was successfully uploaded by '01_basic_upload.py' before running this example.",
            symbol, tag, date_str, alpha_flavors_to_download
        )


if __name__ == "__main__":
    example_02_basic_download()
