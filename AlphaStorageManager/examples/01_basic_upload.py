"""Example script for basic single-flavor alpha upload.

This script demonstrates how to use the AlphaUploader to upload a single alpha flavor
(e.g., RAW_ROOT_PARENT) for a given symbol, tag, and date, along with its
corresponding JSON configuration file.

It assumes:
1.  You have a `config.yaml` (or `example_config.yaml`) properly configured for your S3 bucket
    and AWS credentials (see `sample_data_for_examples/example_01/example_config.yaml`).
2.  You have sample alpha data in CSV format located in a directory specified by
    `base_alpha_data_path` / `symbol` / `AlphaFlavor.source_folder_name`.
    For this example, using `symbol = "ABC"` and `AlphaFlavor.RAW_ROOT_PARENT`,
    it expects data in:
    `sample_data_for_examples/example_01/results/2023-01-01/ABC/output/raw_root_parent_alpha_values/`
    (Note: The script uses a `base_alpha_data_path` pointing to `sample_data_for_examples/example_01/`
    and constructs `alpha_data_root_for_upload` as
    `base_alpha_data_path / "results" / date_str / symbol / "output"` before
    the uploader appends the flavor-specific part like `raw_root_parent_alpha_values`).
3.  A corresponding JSON configuration file for the symbol exists, e.g.,
    `sample_data_for_examples/example_01/models/ABC.json`.

To run this example:
1.  Ensure `AlphaStorageManager` is installed or your PYTHONPATH is set correctly.
2.  Ensure the sample data directories and files exist as described in the assumptions above
    (e.g., CSVs in `.../raw_root_parent_alpha_values/` and `ABC.json` in `.../models/`).
3.  Locate and update `sample_data_for_examples/example_01/example_config.yaml` with your S3 bucket
    details and AWS credentials. The script is pre-configured to use this file.
4.  Execute the script from the root of the AlphaStorageManager project:
    `python3 examples/01_basic_upload.py`

Note:
- S3 layout uses tag folders by design: <tag>/<symbol>/<date>/...
- MMGillyDataManager (not used in this example) now defaults to placing local files under symbol/tag/date when interacting with local paths (use_local_tag_folder=True).
- AlphaUploader local CSV layout is unchanged; you point it to your CSV root and it manages S3 keys including the tag.
"""

import logging
import sys
from pathlib import Path

# Attempt to import ConfigManager - this path might need adjustment
from alpha_storage_manager.core.config import load_app_config, AppSettings
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Determine project root dynamically
project_root = Path(__file__).resolve().parent.parent

# Add project root to sys.path to allow for local imports
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


def example_01_basic_upload():
    """
    Example 1: Basic Alpha Upload.
    Demonstrates uploading a single alpha flavor for a given symbol, tag, and date.
    """
    print("Starting Example 1: Basic Alpha Upload...")

    # --- Configuration ---
    # Symbol for which the alpha is being uploaded
    symbol = "ABC"
    # Tag for this version of the alpha (e.g., "v1.0", "experimental_run_02")
    tag = "v1.1"
    # Date for which the alpha data is relevant (YYYY-MM-DD)
    date_str = "2023-01-01"

    # Base path where your symbol-specific data folders are located
    # e.g., if your data is in 'sample_data_for_examples/example_01/ABC/',
    # this path should point to 'sample_data_for_examples/example_01/'
    base_alpha_data_path = project_root / "sample_data_for_examples/example_01/"

    # The specific flavor of alpha you are uploading.
    # Assumes CSV files for this flavor are in:
    # base_alpha_data_path / symbol / AlphaFlavor.RAW_ROOT_PARENT.folder_name_suffix / *.csv
    alpha_flavor_to_upload = AlphaFlavor.RAW_ROOT_PARENT

    # Path to your AlphaStorageManager configuration file (example_config.yaml)
    # For this example, we assume it's in 'sample_data_for_examples/example_01' directory.
    config_file_path = project_root / "sample_data_for_examples/example_01" / "example_config.yaml"

    if not config_file_path.exists():
        print(f"ERROR: Configuration file not found at {config_file_path}")
        print("Please create an example_config.yaml in the 'sample_data_for_examples/example_01' directory.")
        print("Refer to accompanying documentation for a sample example_config.yaml structure.")
        return

    print(f"Using ASM config file: {config_file_path}")

    # --- Initialize AlphaUploader ---
    try:
        # 1. Load AppSettings from the configuration file
        app_settings: AppSettings = load_app_config(config_file_path=config_file_path)

        # 2. Initialize S3StorageAdapter with settings from AppSettings
        s3_adapter = S3StorageAdapter(config=app_settings) # Corrected: pass full app_settings as 'config'

        # 3. Initialize AlphaUploader with the S3StorageAdapter and AppSettings
        uploader = AlphaUploader(
            storage_adapter=s3_adapter,
            config=app_settings, # Pass the loaded AppSettings object
            use_local_tag_folder=True
        )
    except Exception as e:
        print(f"--- Error during AlphaUploader initialization! ---")
        print(f"Error: {e}")
        print("Please ensure AppSettings, S3StorageAdapter, and AlphaUploader are correctly defined and initialized.")
        import traceback
        traceback.print_exc() # Add traceback for more details
        return

    # --- Perform Upload ---
    print(f"Uploading for Symbol: {symbol}, Tag: {tag}, Date: {date_str}")
    print(f"Base alpha data path: {base_alpha_data_path}")
    print(f"Alpha flavor to upload: {alpha_flavor_to_upload.name}") # Use .name for enum string

    try:
        # This path structure (.../results/DATE/SYMBOL/output) is indicated by the uploader logs
        # as the base to which it appends the flavor-specific suffix.
        alpha_data_root_for_upload = (
            base_alpha_data_path / "results" / date_str / symbol / "output"
        )

        # Path to the symbol's JSON configuration file
        symbol_config_json_path = base_alpha_data_path / "models" / f"{symbol}.json"
        
        
        print(f"Symbol JSON config: {symbol_config_json_path}")

        # Preliminary checks for essential data files and directories
        if not symbol_config_json_path.exists():
            print(f"ERROR: Symbol JSON configuration file not found: {symbol_config_json_path}")
            print(f'Ensure {symbol}.json exists in {base_alpha_data_path / "models"}/')
            return

        expected_flavor_dir = alpha_data_root_for_upload / alpha_flavor_to_upload.folder_name_suffix
        if not expected_flavor_dir.exists() or not expected_flavor_dir.is_dir():
            print(f"ERROR: Alpha data folder for flavor {alpha_flavor_to_upload.name} not found or not a directory: {expected_flavor_dir}")
            print(f"Ensure your CSV data for {alpha_flavor_to_upload.name} is in: {expected_flavor_dir}")
            return

        uploader.upload(
            symbol=symbol,
            tag=tag,
            date=date_str,
            base_alpha_data_path=alpha_data_root_for_upload,
            config_file_path=symbol_config_json_path,
            alpha_flavors=[alpha_flavor_to_upload],
            overwrite_existing=True
        )

        print(f"Upload process completed for {symbol} {tag} on {date_str} for flavor {alpha_flavor_to_upload.name} with overwrite_existing=False.")
        print(f"Check logs or S3 to confirm behavior if files already existed.")

    except Exception as e:
        print(f"--- An unexpected error occurred! ---")
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    example_01_basic_upload()