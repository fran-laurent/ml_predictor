from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from typing import Dict, Any, Callable
import functools
import logging
import sys
import os
sys.path.append(str(Path(__file__).parent.parent.resolve()))

import torch
from torch.utils.data import DataLoader
import hydra
from hydra.core.hydra_config import HydraConfig
from omegaconf import DictConfig, OmegaConf

from ml_predictor.dataset.data_loader import load_data


@hydra.main(version_base=None, config_path="../config", config_name="data_analysis_config.yaml")
def main(cfg: DictConfig):
    output_dir = Path(HydraConfig.get().run.dir)
    OmegaConf.set_struct(cfg, False)

    # Extract data loaders per split
    data_loaders, _, (alpha_names, target_names) = load_data(
        **cfg.data, device=torch.device("cpu")
    )

    analysis_dir = output_dir/"data_analysis"
    os.makedirs(analysis_dir, exist_ok=True)
    for name in cfg.data_analyzer_cfg.analyzers_to_run:
        data_analysis_fn = _get_data_analysis_fn(name)
        if name == "plot_target_distribution":
            data_analysis_fn = functools.partial(
                data_analysis_fn,
                num_classes=cfg.data.target_calculator_cfg.common.num_classes,
            )
        data_analyzer_cfg = cfg.data_analyzer_cfg.get(name, {})

        with ProcessPoolExecutor() as executor:
            args = []
            for split_name, loader in data_loaders.items():
                split_dir = analysis_dir / name / split_name
                os.makedirs(split_dir, exist_ok=True)
                args.extend([(alpha_names, target_names, batch, split_dir) for batch in loader])

            for arg in args:
                data_analysis_fn(arg)
            # results = list(executor.map(data_analysis_fn, args))

    logging.info("Done.")

def _get_data_analysis_fn(
    name: str,
) -> Callable[[Dict[str, DataLoader], Any], None]:
    match name:
        case "None":
            return None
        # case "describe_targets":
        #     return describe_targets
        case "line_plot_alphas":
            from ml_predictor.data_analysis.line_plot_alphas import line_plot_alphas
            return line_plot_alphas
        case "plot_target_distribution":
            from ml_predictor.data_analysis.plot_target_distribution import plot_target_distribution
            return plot_target_distribution
        case _:
            raise ValueError(f"Unknown data analysis function: {name}")

if __name__ == "__main__":
    main()