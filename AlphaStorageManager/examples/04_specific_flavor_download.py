"""Example script for downloading specific multiple alpha flavors.

This script demonstrates how to use the AlphaDownloader to download a specified
list of alpha flavors (e.g., RAW_ROOT_PARENT and ROOT_PARENT) and their
shared JSON configuration file for a given symbol, tag, and date.

It assumes:
1.  The alpha flavors and their configuration file have already been uploaded to S3,
    for instance, by running the `examples/03_multi_flavor_upload.py` script with
    `SAMPLE_SYM_MULTI`, tag `v1.0.1`, date `2023-11-02`.
2.  You have a `config.yaml` (or `example_config.yaml`) properly configured for your S3 bucket
    and AWS credentials (see `sample_data_for_examples/example_04/example_config.yaml`).
    The S3 bucket and prefix in this config should match where the alpha was uploaded.
3.  The `AlphaStorageManager` package is installed, or your PYTHONPATH is set correctly
    to include the project root.

To run this example:
1.  Ensure the prerequisites above are met. Specifically, run `examples/03_multi_flavor_upload.py`
    first if you haven't uploaded the relevant data for `SAMPLE_SYM_MULTI`.
2.  Locate and update `sample_data_for_examples/example_04/example_config.yaml` with your
    S3 bucket details and AWS credentials. The script is pre-configured to use this file.
3.  Execute the script from the root of the AlphaStorageManager project:
    `python3 examples/04_specific_flavor_download.py`
4.  Check the `downloaded_alphas_example/example_04/results/2023-11-02/SAMPLE_SYM_MULTI/output/v1.0.1/`
    directory (relative to the project root) for the downloaded Feather files and JSON config.

Note:
- S3 layout uses tag folders by design: <tag>/<symbol>/<date>/...
- This example downloads to a path that already includes the tag (see 'destination_folder').
- AlphaDataManager's local tag-folder flag (use_local_tag_folder=True) applies only to AlphaDataManager APIs and is not used here.

"""

import logging
from pathlib import Path
import shutil  # For cleaning up the directory (optional)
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

def example_04_specific_flavor_download():
    """
    Example 4: Specific Multiple Flavor Alpha Download.
    Downloads a list of specified alpha flavors and their configuration file,
    presumably uploaded by '03_multi_flavor_upload.py'.
    """
    logger.info("Starting Example 4: Specific Multiple Flavor Alpha Download...")

    # --- Parameters for the alpha to download ---
    symbol = "SAMPLE_SYM_MULTI"
    tag = "v1.0.1"
    date_str = "2023-11-02"
    alpha_flavors_to_download = [AlphaFlavor.RAW_ROOT_PARENT, AlphaFlavor.ROOT_PARENT]

    # Path to your AlphaStorageManager configuration file
    config_file_path = project_root / "sample_data_for_examples/example_04" / "example_config.yaml"

    if not config_file_path.exists():
        logger.error(f"Configuration file not found at {config_file_path}")
        logger.error("Please create or copy an example_config.yaml to the specified path.")
        logger.error("Refer to `sample_data_for_examples/example_04/example_config.yaml` for structure.")
        return

    logger.info(f"Using ASM config file: {config_file_path}")

    # --- Initialize AlphaDownloader ---
    try:
        # 1. Load AppSettings from the configuration file
        app_settings: AppSettings = load_app_config(config_file_path=config_file_path)

        # 2. Initialize S3StorageAdapter with settings from AppSettings
        s3_adapter = S3StorageAdapter(config=app_settings)

        # 3. Initialize AlphaDownloader with the S3StorageAdapter and AppSettings
        downloader = AlphaDownloader(
            storage_adapter=s3_adapter,
            app_settings=app_settings,
            use_local_tag_folder=True
        )
    except Exception as e:
        logger.error("Error during AlphaDownloader initialization!", exc_info=True)
        return

    # --- Perform Download ---
    logger.info(f"Attempting to download for Symbol: {symbol}, Tag: {tag}, Date: {date_str}")
    requested_flavor_names = [flavor.name for flavor in alpha_flavors_to_download]
    logger.info(f"Requested alpha flavors: {', '.join(requested_flavor_names)}")

    try:
        destination_folder = (project_root /
                              "downloaded_alphas_example/example_04/results" / date_str / symbol / "output" / tag)

        # Optional: Clean up or create destination directory before download
        if not destination_folder.exists():
            destination_folder.mkdir(parents=True, exist_ok=True)
            logger.info(f"Ensured download destination folder exists: '{destination_folder}'")
        # else:
        #     logger.info(f"Destination folder '{destination_folder}' already exists. Cleaning it up...")
        #     shutil.rmtree(destination_folder)

        logger.info(f"Attempting to download alpha data...")
        downloaded_files = downloader.download(
            symbol=symbol,
            tag=tag,
            date=date_str,
            destination_folder_path=str(destination_folder),
            alpha_flavors=alpha_flavors_to_download, # Pass the list of specific flavors
            skip_existing=False
        )

        if downloaded_files:
            logger.info("Download successful!")
            logger.info("Downloaded files reported by downloader:")
            for file_path_str in downloaded_files:
                logger.info(f" - {Path(file_path_str).name}") # Log only filename for brevity
            logger.info(f"Please check the contents of '{destination_folder}' to verify the actual files.")
        else:
            logger.warning("Download command executed, but no files were reported as downloaded. "
                           "This might happen if all requested files were missing on S3 or if skip_existing=True and all files existed.")

    except FileNotFoundError as fnf_err:
        logger.error(f"A required file or directory was not found: {fnf_err}", exc_info=True)
    except Exception as e:
        logger.error(f"An error occurred during the download process: {e}", exc_info=True)
        logger.error(
            f"Ensure the alpha data (Symbol: {symbol}, Tag: {tag}, Date: {date_str}, "
            f"Flavors: {', '.join(requested_flavor_names)}) was successfully uploaded, "
            "e.g., by '03_multi_flavor_upload.py', before running this example."
        )

if __name__ == "__main__":
    example_04_specific_flavor_download()
