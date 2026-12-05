"""Example script for uploading multiple alpha flavors.

This script demonstrates how to use the AlphaUploader to upload multiple alpha flavors
(e.g., RAW_ROOT_PARENT and ROOT_PARENT) for a given symbol, tag, and date,
_along with a single shared configuration file_.

It assumes:
1.  You have an `example_config.yaml` in `sample_data_for_examples/example_03/`
    properly configured for your S3 bucket and AWS credentials.
2.  You have sample alpha data in CSV format located in flavor-specific subdirectories.
    For the default parameters (symbol="SAMPLE_SYM_MULTI", date_str="2023-11-02"),
    the script expects data in:
    `sample_data_for_examples/example_03/results/2023-11-02/SAMPLE_SYM_MULTI/output/raw_root_parent_alpha_values/`
    `sample_data_for_examples/example_03/results/2023-11-02/SAMPLE_SYM_MULTI/output/root_parent_alpha_values/`
3.  A corresponding JSON configuration file for the symbol exists at:
    `sample_data_for_examples/example_03/models/SAMPLE_SYM_MULTI.json`

To run this example:
1.  Ensure `AlphaStorageManager` is installed or your PYTHONPATH is set correctly.
2.  Ensure the `sample_data_for_examples/example_03/` directory is structured as described above
    with an `example_config.yaml` and the necessary alpha data and symbol config JSON.
    Update `example_config.yaml` with your S3 details.
3.  Execute the script from the root of the AlphaStorageManager project:
    `python3 examples/03_multi_flavor_upload.py`

Note:
- S3 layout uses tag folders by design: <tag>/<symbol>/<date>/...
- MMGillyDataManager (not used in this example) defaults to placing local files under symbol/tag/date when
  interacting with local paths (use_local_tag_folder=True).
- AlphaUploader local CSV layout is unchanged; you point it to your CSV root and it manages S3 keys including the tag.
"""
import logging
from pathlib import Path
import sys

# Add project root to sys.path to allow for local imports of alpha_storage_manager
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from alpha_storage_manager.core.config import load_app_config, AppSettings
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter

# Configure basic logging for the script itself before global config is applied
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def example_03_multi_flavor_upload():
    """
    Example 3: Multi-Flavor Alpha Upload.
    Uploads multiple alpha flavors and their shared symbol configuration file.
    """
    logger.info("Starting Example 3: Multi-Flavor Alpha Upload...")

    # --- Configuration Section (defined within the function) ---
    # Symbol, tag, and date for the upload
    symbol = "SAMPLE_SYM_MULTI"
    tag = "v1.0.1"
    date_str = "2023-11-02"

    # Base path for this example's data files (contains 'models/' and '{symbol}/' subdirectories)
    # This is also the path that AlphaUploader.upload() expects as its 'base_alpha_data_path' argument.
    base_alpha_data_path = project_root / "sample_data_for_examples/example_03/"
    
    # The specific flavors of alpha you are uploading.
    # Assumes CSV files for these flavors are in:
    #   base_alpha_data_path / symbol / AlphaFlavor.RAW_ROOT_PARENT.source_folder_name / *.csv
    #   base_alpha_data_path / symbol / AlphaFlavor.ROOT_PARENT.source_folder_name / *.csv
    alpha_flavor_to_upload = [AlphaFlavor.RAW_ROOT_PARENT, AlphaFlavor.ROOT_PARENT]

    # Path to your AlphaStorageManager configuration file (example_config.yaml)
    config_file_path = project_root / "sample_data_for_examples/example_03" / "example_config.yaml"

    if not config_file_path.exists():
        print(f"ERROR: Configuration file not found at {config_file_path}")
        print("Please create an example_config.yaml in the 'sample_data_for_examples/example_03' directory.")
        print("Refer to accompanying documentation for a sample example_config.yaml structure.")
        return

    print(f"Using ASM config file: {config_file_path}")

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
    print(f"Base path for example data: {base_alpha_data_path}")
    print(f"Alpha flavors to upload: {[f.name for f in alpha_flavor_to_upload]}")

    
    try:        
        # This path structure (.../results/DATE/SYMBOL/output) is indicated by the uploader logs
        # as the base to which it appends the flavor-specific suffix.
        alpha_data_root_for_upload = (
            base_alpha_data_path / "results" / date_str / symbol / "output"
        )

        # Path to the symbol's JSON configuration file, located in the 'models' subdirectory
        symbol_config_json_path = base_alpha_data_path / "models" / f"{symbol}.json"
        
        print(f"Symbol JSON config: {symbol_config_json_path}")

        # Preliminary checks for essential data files and directories
        if not symbol_config_json_path.exists():
            print(f"ERROR: Symbol JSON configuration file not found: {symbol_config_json_path}")
            print(f'Ensure {symbol}.json exists in {base_alpha_data_path / "models"}/')
            return

        for flavor_item in alpha_flavor_to_upload:
            expected_flavor_dir = alpha_data_root_for_upload / flavor_item.folder_name_suffix
            if not expected_flavor_dir.exists() or not expected_flavor_dir.is_dir():
                print(f"ERROR: Alpha data folder for flavor {flavor_item.name} not found or not a directory: {expected_flavor_dir}")
                print(f"Ensure your CSV data for {flavor_item.name} is in: {expected_flavor_dir}")
                return

        uploader.upload(
            symbol=symbol,
            tag=tag,
            date=date_str,
            base_alpha_data_path=alpha_data_root_for_upload,
            config_file_path=symbol_config_json_path,
            alpha_flavors=alpha_flavor_to_upload,
            overwrite_existing=False
        )

        print(f"Upload process completed for {symbol} {tag} on {date_str} for flavors {[f.name for f in alpha_flavor_to_upload]} with overwrite_existing=False.")
        print(f"Check logs or S3 to confirm behavior if files already existed.")

    except Exception as e:
        print(f"--- An unexpected error occurred! ---")
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    example_03_multi_flavor_upload()