"""
Example script for uploading feather files using MMGillyDataManager.

This script demonstrates how to use MMGillyDataManager to upload all .feather files from a local directory to S3.

Assumptions:
- You have a config.yaml with S3 credentials/settings at sample_data_for_examples/mmgilly_data_manager/example_upload/config.yaml
- Feather files for upload should be in sample_data_for_examples/mmgilly_data_manager/example_upload/<symbol>/<tag>/<date>/ (e.g., sample_data_for_examples/mmgilly_data_manager/example_upload/AAPL/v1/2025-07-25/)

S3 Key Structure:
- Files will be uploaded to S3 under: MMGilly_Data/<tag>/<symbol>/<date>/<filename>.zst

Generating Feather Files:
- You can generate sample feather files with pandas:
    import pandas as pd; df = pd.DataFrame({'a':[1,2]}); df.to_feather('a.feather')

To run this example:
1. Ensure AlphaStorageManager is installed or your PYTHONPATH is set correctly.
2. Update the config.yaml with your S3 credentials.
3. Run: python3 examples/mmgilly_data_manager/example_upload/upload_example.py
"""

import sys
from pathlib import Path
import yaml
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.config import AppSettings

# --- Project root setup (for local imports) ---
project_root = Path(__file__).resolve().parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


def example_mmgilly_upload():
    # --- Example parameters ---
    symbol = "AAPL"
    tag = "v1"
    date = "2025-07-25"
    # To upload from a subfolder, use the extra_subfolders argument:
    # result = manager.upload_files(symbol, tag, date, local_path, extra_subfolders=['foo', 'bar'])
    # Files must be present in: sample_data_for_examples/mmgilly_data_manager/example_upload/AAPL/v1/2025-07-25/foo/bar/
    local_path = project_root / "sample_data_for_examples/mmgilly_data_manager/example_upload"

    # --- Config path ---
    config_file_path = local_path / "config.yaml"
    if not config_file_path.exists():
        print(f"ERROR: Config file not found at {config_file_path}")
        return
    print(f"Using config file: {config_file_path}")

    # --- Load config and initialize ---
    with open(config_file_path, 'r') as f:
        config_dict = yaml.safe_load(f)
    settings = AppSettings(**config_dict)
    adapter = S3StorageAdapter(settings)
    manager = MMGillyDataManager(adapter, settings, use_local_tag_folder=True)

    # --- Perform upload ---
    print(f"Uploading for Symbol: {symbol}, Tag: {tag}, Date: {date}")
    print(f"Uploading all .feather files from: {local_path}")
    try:
        result = manager.upload_files(
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=str(local_path),
            compress=True,
            overwrite=False,
            file_extension='.feather'   # Default, can be omitted
        )
        print(f"Uploaded files: {result}")
    except Exception as e:
        print(f"Upload failed: {e}")

if __name__ == "__main__":
    example_mmgilly_upload()
