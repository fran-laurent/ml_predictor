from pathlib import Path
import os
import logging
from typing import List

import numpy as np
import matplotlib.pyplot as plt
import torch
import wandb

from ml_predictor.utils import calculate_entropies
from ml_predictor.metrics.compute_classification_hit_ratio import compute_classification_hit_ratio


def plot_hit_ratio_vs_entropy_ths(
    model,
    epoch: int,
    data_loaders: dict,
    saved_model_analysis_dir: Path,
    column_names: List[str],
    column_idx: List[int],
    compute_classification_hit_ratio_cfg: dict,
    use_wandb: bool,
):
    saved_model_analysis_dir = saved_model_analysis_dir / "hit_ratio_vs_entropy_ths"
    os.makedirs(saved_model_analysis_dir, exist_ok=True)

    with torch.no_grad():
        for split, loader in data_loaders.items():
            split_dir = saved_model_analysis_dir / split
            os.makedirs(split_dir, exist_ok=True)

            for batch in loader:
                y_pred_list = []
                for y_pred, _ in model(**batch, compute_loss=False):
                    y_pred_list.append(y_pred.cpu())
                    
                y_pred = torch.cat(y_pred_list, dim=1)
                
                # for each sample in batch, we calculate the entropy and hit ratio
                for date, symbol, single_date_y_pred, single_date_y_true in zip(batch["date"], batch["symbol"], y_pred, batch["targets"]):
                    logging.info(f"Plotting hit ratio vs entropy threshold for {symbol} on {date}...")
                    plot_dir = split_dir / symbol / date
                    os.makedirs(plot_dir, exist_ok=True)
                    
                    for target_idx, target_name in zip(column_idx, column_names):
                        single_target_y_pred = single_date_y_pred[:, :, target_idx]
                        single_target_y_true = single_date_y_true[:, target_idx]
                        entropies = calculate_entropies(single_target_y_pred)
                        # save the timestamp entropy
                        fig1 = plt.figure()
                        plt.plot(entropies)
                        plt.title(f"{target_name} Entropy")
                        plt.xlabel("Timestamp")
                        plt.ylabel("Entropy")
                        plt.savefig(plot_dir / f"{target_name}_timestamp_entropy.png")
                        
                        ths = np.linspace(0.8, 1, 100)
                        hit_ratios = []
                        num_points = []
                        for th in ths:
                            num_points.append(int(sum(entropies <= th)))
                            metrics = compute_classification_hit_ratio(
                                y_pred=single_target_y_pred[None, :, :, None], 
                                y_true=single_target_y_true[None, :, None],
                                column_names=[target_name],
                                column_idx=[0],
                                entropy_ths=th,
                                num_classes=compute_classification_hit_ratio_cfg["num_classes"]
                            )
                            hit_ratios.append(metrics[f"hit_ratio_{target_name}"].item())
                        
                        # plot the hit ratio vs entropy threshold
                        fig2 = plt.figure(figsize=(10, 12))
                        plt.suptitle(f"{target_name}")
                        plt.subplot(2, 1, 1)
                        plt.plot(ths, hit_ratios)
                        plt.title(f"Hit Ratio vs Entropy Threshold")
                        plt.xlabel("Entropy Threshold")
                        plt.ylabel("Hit Ratio")

                        # find the largest hit ratio index
                        max_hit_ratio_idx = np.argmax(hit_ratios)
                        num_points_at_max_hit_ratio = num_points[max_hit_ratio_idx]
                        plt.annotate(
                            f"{num_points_at_max_hit_ratio} points", 
                            (ths[max_hit_ratio_idx], hit_ratios[max_hit_ratio_idx]),
                            fontsize=14
                        )

                        plt.subplot(2, 1, 2)
                        plt.plot(ths, num_points)
                        plt.title(f"Number of Points vs Entropy Threshold")
                        plt.xlabel("Entropy Threshold")
                        plt.ylabel("Number of Points")

                        plt.savefig(plot_dir / f"{target_name}.png")
                
                        if use_wandb:
                            wandb.log({
                                f"Saved_model_analysis/{split}-{symbol}-{date}": wandb.Image(fig1),
                                f"Saved_model_analysis/{split}-{symbol}-{date}": wandb.Image(fig2),
                            }, step=epoch)

                        plt.close(fig1)
                        plt.close(fig2)
                        