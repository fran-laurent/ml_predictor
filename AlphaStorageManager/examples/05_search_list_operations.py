"""
Example script to demonstrate search and list operations using AlphaStorageManager.

This script shows how to:
1. List available tags for a given symbol and date using search.find_versions().
2. List available dates for a given symbol and tag using search.find_dates().
"""
import logging
from pathlib import Path
import sys

from alpha_storage_manager import search
from alpha_storage_manager.core.config import load_app_config, AppSettings
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Configure logging for the example
# Determine project root dynamically
project_root = Path(__file__).resolve().parent.parent

# Add project root to sys.path to allow for local imports
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Configure basic logging for the example script itself
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def search_list_operations():
    """
    Example 5: Search Operation.
    Demonstrates search operations for a given symbol, tag and date.
    """
    logger.info("Starting Example 5: Search/List Operations")
    
    config_file_path = project_root / "sample_data_for_examples/example_05" / "example_config.yaml"
    
    if not config_file_path.exists():
        logger.info(f"ERROR: Configuration file not found at {config_file_path}")
        logger.info("Please create an example_config.yaml in the 'sample_data_for_examples/example_05' directory.")
        logger.info("Refer to accompanying documentation for a sample example_config.yaml structure.")
        return

    logger.info(f"Using ASM config file: {config_file_path}")

    try:
        # 1. Load AppSettings from the configuration file
        app_settings: AppSettings = load_app_config(config_file_path=config_file_path)

        # 2. Initialize S3StorageAdapter with settings from AppSettings
        s3_adapter = S3StorageAdapter(config=app_settings) # Corrected: pass full app_settings as 'config'

        logger.info(f"S3StorageAdapter initialized for bucket: {s3_adapter.bucket_name}")
    except Exception as e:
        print(f"Error: {e}")
        print("Please ensure AppSettings & S3StorageAdapter are correctly defined and initialized.")
        import traceback
        traceback.print_exc() # Add traceback for more details
        return

    # --- Step 2: Define Parameters for Search ---
    # These are example parameters. You should replace them with values
    # that correspond to data you have uploaded for testing (see Task 5.2 in the plan).
    example_symbol = "TESTSMBL"
    date_to_list_tags = "2023-10-01"
    tag_to_list_dates = "release_1.0"

    logger.info(f"\n--- Demonstrating search.find_versions ---")
    logger.info(f"Listing available tags for symbol '{example_symbol}' on date '{date_to_list_tags}':")

    try:
        available_tags = search.find_versions(
            symbol=example_symbol,
            date=date_to_list_tags,
            storage_adapter=s3_adapter
        )
        if available_tags:
            logger.info(f"Found tags: {available_tags}")
            for tag in available_tags:
                print(f"  - Tag: {tag}")
        else:
            logger.info(f"No tags found for {example_symbol} on {date_to_list_tags}.")
            print(f"  No tags found.")
    except Exception as e:
        logger.error(f"Error during find_versions: {e}", exc_info=True)
        print(f"  Error finding versions: {e}")

    logger.info(f"\n--- Demonstrating search.find_dates ---")
    logger.info(f"Listing available dates for symbol '{example_symbol}' with tag '{tag_to_list_dates}':")

    try:
        available_dates = search.find_dates(
            symbol=example_symbol,
            tag=tag_to_list_dates,
            storage_adapter=s3_adapter
        )
        if available_dates:
            logger.info(f"Found dates: {available_dates}")
            for date_val in available_dates:
                print(f"  - Date: {date_val}")
        else:
            logger.info(f"No dates found for {example_symbol} with tag {tag_to_list_dates}.")
            print(f"  No dates found.")
    except Exception as e:
        logger.error(f"Error during find_dates: {e}", exc_info=True)
        print(f"  Error finding dates: {e}")

    logger.info("\nExample 5: Search/List Operations finished.")

if __name__ == "__main__":
    search_list_operations()
