from pathlib import Path
import logging
from typing import Dict, Any
import os
import sys
sys.path.append(str(Path(__file__).parent.parent.resolve()))
from copy import deepcopy
from functools import partial
import re

import torch
import hydra
from omegaconf import DictConfig, OmegaConf

from ml_predictor.dataset.data_loader import load_data
from ml_predictor.models.prediction_model_wrapper import PredictionModelWrapper

__all__ = [
    "SavedModelAnalyzer",
]


class SavedModelAnalyzer():

    def __init__(
        self,
        saved_model_analysis_dir: Path,
        data_cfg: Dict[str, Any],
        device: torch.device,
        use_wandb: bool,
        **analysis_cfgs,
    ) -> None:
        os.makedirs(saved_model_analysis_dir, exist_ok=True)

        data_cfg = deepcopy(data_cfg)
        data_cfg["seq_lens_to_load"]["train"] = data_cfg["seq_lens_to_load"]["validation"]
        data_cfg["sampler_cfg"] = {
            "name": "torch_loader",
            "shuffle": False,
            "batch_size": 10
        } # go over all training dates

        data_loaders, _, (_, target_names) = load_data(
            **data_cfg, device=device
        )

        self._analysis_fn_list = []
        for name in analysis_cfgs["analyses_to_run"]:
            analysis_cfg = analysis_cfgs.get(name, {})
            match name:
                case "plot_hit_ratio_vs_entropy_ths":
                    from ml_predictor.saved_model_analysis.plot_hit_ratio_vs_entropy_ths import plot_hit_ratio_vs_entropy_ths
                    
                    column_names = []
                    column_idx = []
                    for idx, target_name in enumerate(target_names):
                        if re.match(analysis_cfg["column_regex"], target_name):
                            column_names.append(target_name)
                            column_idx.append(idx)
                    
                    if len(column_names) == 0:
                        logging.warning(f"No targets matched for {name}, skipped.")
                        continue
                    
                    analysis_cfg = deepcopy(analysis_cfg)
                    analysis_cfg.pop("column_regex")
                    
                    self._analysis_fn_list.append(
                        partial(
                            plot_hit_ratio_vs_entropy_ths,
                            data_loaders=data_loaders,
                            saved_model_analysis_dir=saved_model_analysis_dir,
                            column_names=column_names,
                            column_idx=column_idx,
                            use_wandb=use_wandb,
                            **analysis_cfg
                        )
                    )
                case "analyze_prediction":
                    from ml_predictor.saved_model_analysis.analyze_prediction import analyze_prediction
                    self._analysis_fn_list.append(
                        partial(
                            analyze_prediction,
                            data_loaders=data_loaders,
                            saved_model_analysis_dir=saved_model_analysis_dir,
                            use_wandb=use_wandb,
                            **analysis_cfg
                        )
                    )
                case _:
                    raise ValueError(f"Unknown model analysis function: {name}")

    def run(self, model: PredictionModelWrapper, epoch: int):
        for analysis_fn in self._analysis_fn_list:
            analysis_fn(model, epoch)

@hydra.main(version_base=None, config_path="../config", config_name="saved_model_analysis_only.yaml")
def main(cfg: DictConfig):
    OmegaConf.set_struct(cfg, False)
    model = torch.load(cfg.saved_model_analysis.trained_model_path, weights_only=False)
    model = PredictionModelWrapper(model)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    analyzer = SavedModelAnalyzer(
        saved_model_analysis_dir=Path(cfg.saved_model_analysis.output_dir),
        device=device,
        use_wandb=False,
        **cfg.saved_model_analysis
    )
    analyzer.run(model, 0)
    logging.info("Running model analysis...")
        
if __name__ == "__main__":
    main()
    