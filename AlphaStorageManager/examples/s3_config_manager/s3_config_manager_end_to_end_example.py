"""
End-to-End Example: S3ConfigManager Usage

This script demonstrates the full workflow of using S3ConfigManager:
1. Initialization
2. Manifest cleaning (static method)
3. Data availability check
4. Config upload to S3
5. Config download from S3
6. Config comparison (instance and static)
7. Data deletion from S3

Paths and sample data are set up as per project conventions.

To use for manual testing, run:
    python3 examples/s3_config_manager/s3_config_manager_end_to_end_example.py
"""

import sys
from pathlib import Path
import os
from alpha_storage_manager.s3_config_manager import S3ConfigManager
import yaml
import copy

# --- Project root setup (for local imports) ---
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Debug print to check which file is being imported
import alpha_storage_manager.s3_config_manager as scm
print("S3ConfigManager loaded from:", scm.__file__)


def run_s3_config_manager_flow_for_format(
    manager, manifest, symbol, tag, date, extra_subfolders, file_name, upload_path, download_path, file_ext, format_label
):
    print(f"\n{'='*40}\nRunning S3ConfigManager workflow for {format_label}\n{'='*40}")
    # Section 2: Manifest Cleaning (Static Method)
    manifest_copy = copy.deepcopy(manifest)
    cleaned_manifest = S3ConfigManager.remove_unnecessary_keys_from_dict(manifest_copy)
    print("Original manifest keys:", list(manifest.keys()))
    print("Cleaned manifest keys:", list(cleaned_manifest.keys()))
    assert manifest == manifest_copy, "Input manifest should not be mutated!"

    # Section 3: Data Availability Check
    available = manager.check_data_availability_in_s3(
        symbol=symbol,
        tag=tag,
        dates_list=[date],
        extra_subfolders=extra_subfolders,
        expected_file_list=[file_name]
    )
    print(f"Data available in S3 before upload? {available}")

    # Section 4: Create and Upload Config File
    manager.create_and_upload_cfg_file(
        manifest=manifest,
        file_name=file_name,
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=upload_path.parent.parent.parent,  # sample_data_for_examples/s3_config_manager
        extra_subfolders=extra_subfolders
    )
    print(f"Uploaded {file_name} to S3 at {symbol}/{tag}/{date}/{extra_subfolders[0]}/")

    # Section 5: Download Config File from S3
    success, downloaded_cfg = manager.download_and_store_cfg_file(
        file_name=file_name,
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=download_path.parent.parent.parent,  # downloaded_alphas_example/s3_config_manager
        extra_subfolders=extra_subfolders
    )
    print(f"Downloaded {file_name} from S3: {success}")
    print(f"Downloaded {format_label} config: {downloaded_cfg}")

    # Section 6: Compare Configs (Unified Method)
    match, loaded_cfg = S3ConfigManager.compare_cfg_against_file(
        src_manifest=manifest,
        file_name=file_name,
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=download_path.parent.parent.parent,  # downloaded_alphas_example/s3_config_manager (base)
        extra_subfolders=extra_subfolders,
        use_local_tag_folder=True,
    )
    print(f"Manifest matches downloaded config? (compare_cfg_against_file): {match}")
    print(f"Config loaded for comparison: {loaded_cfg}")

    # Static method comparison (dict vs dict)
    match_static = S3ConfigManager.compare_cfg(manifest, downloaded_cfg)
    print(f"Manifest matches downloaded config? (static method): {match_static}")

    # Section 7: Delete Data from S3
    manager.delete_data(
        symbol=symbol,
        tag=tag,
        date_list=[date],
        extra_subfolders=extra_subfolders
    )
    print(f"Deleted data for {symbol}/{tag}/{date}/{extra_subfolders[0]} from S3.")


def run_s3_config_manager_end_to_end():
    """
    Runs the end-to-end workflow for S3ConfigManager for both YAML and JSON config files.
    """
    symbol = "TESTSYM"
    tag = "v1.0"
    date = "2025-08-10"
    extra_subfolders = ["sample_manifest_cfgs"]
    sample_dir = project_root / "sample_data_for_examples/s3_config_manager"
    download_dir = project_root / "downloaded_alphas_example/s3_config_manager"
    s3_cfg_path = sample_dir / "sample_s3_settings.yaml"
    manifest = {
        "paths": {"path": f"/{symbol}/{date}"},
        "algo_config": {
            "param1": 42,
            "param2": "foo",
            "learning_rate": 0.001,
            "batch_size": 64,
            "optimizer": "adam",
            "layers": [128, 64, 32],
            "dropout": 0.2
        },
        "jobparameters": {
            "GENERATE_RAW_INDICATORS": {
                "enabled": True,
                "indicator_list": [
                    {"name": "sma", "window": 20},
                    {"name": "ema", "window": 10, "alpha": 0.2},
                    {"name": "rsi", "period": 14}
                ],
                "output_format": "parquet"
            },
            "TRAIN_GYM_RL": {
                "env_cfgs": {
                    "reward_cfgs": {
                        "marked_pnl_reward_init_params": {
                            "trading_cost_cfgs": {
                                "live_cost_ratio": {},
                                "commission": 0.0005
                            }
                        }
                    }
                },
                "seed": 123,
                "num_workers": 4,
                "other": 5,
                "env_name": "AlphaGym-v0",
                "max_steps": 10000
            }
        },
        "metadata": {
            "created_by": "example_user",
            "created_at": "2025-08-10T18:30:00Z",
            "description": "Sample manifest for S3ConfigManager end-to-end test."
        },
        "datasets": [
            {
                "name": "market_data",
                "features": [
                    {"name": "price", "type": "float", "shape": [1000]},
                    {"name": "volume", "type": "int", "shape": [1000]},
                    {"name": "timestamps", "type": "datetime", "shape": [1000]}
                ],
                "source": "s3://deepr-cheetah/market_data/"
            },
            {
                "name": "signals",
                "features": [
                    {"name": "alpha", "type": "float", "shape": [500]},
                    {"name": "beta", "type": "float", "shape": [500]},
                    {"name": "gamma", "type": "float", "shape": [500, 3]}
                ],
                "source": "s3://deepr-cheetah/signals/"
            }
        ],
        "version": tag
    }
    manager = S3ConfigManager(str(s3_cfg_path), use_local_tag_folder=True)
    for file_ext, format_label in [(".yaml", "YAML"), (".json", "JSON")]:
        file_name = f"sample_manifest{file_ext}"
        upload_path = sample_dir / symbol / tag / date / extra_subfolders[0]
        download_path = download_dir / symbol / tag / date / extra_subfolders[0]
        upload_path.mkdir(parents=True, exist_ok=True)
        download_path.mkdir(parents=True, exist_ok=True)
        run_s3_config_manager_flow_for_format(
            manager, manifest, symbol, tag, date, extra_subfolders, file_name, upload_path, download_path, file_ext, format_label
        )


def main():
    """Entry point for manual testing of S3ConfigManager end-to-end example."""
    run_s3_config_manager_end_to_end()

if __name__ == "__main__":
    main()
