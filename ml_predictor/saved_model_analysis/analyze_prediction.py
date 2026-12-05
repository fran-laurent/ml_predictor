from pathlib import Path
import os

import wandb
import torch
from sklearn.metrics import confusion_matrix, classification_report
import numpy as np


def analyze_prediction(
    model,
    epoch: int,
    data_loaders: dict,
    saved_model_analysis_dir: Path,
    use_wandb: bool
):
    saved_model_analysis_dir = saved_model_analysis_dir / "analyze_prediction"
    os.makedirs(saved_model_analysis_dir, exist_ok=True)

    for _, loader in data_loaders.items():
        for batch in loader:
            y_pred_list = []
            for y_pred, _ in model(**batch, compute_loss=False):
                y_pred_list.append(y_pred.cpu())
                
            y_pred = torch.cat(y_pred_list, dim=1)
            
            _analyze_prediction(y_pred, batch, saved_model_analysis_dir, use_wandb)

def _analyze_prediction(y_pred, batch, saved_model_analysis_dir: Path, use_wandb: bool):
    for date_idx, date in enumerate(batch["date"]):
        output_folder = saved_model_analysis_dir / date
        output_folder.mkdir(exist_ok=True, parents=True)
        y_true = batch["targets"][date_idx].cpu()
        y_pred_date = y_pred[date_idx].cpu()
        num_classes = y_pred_date.shape[-2]
        for target_idx in range(y_pred_date.shape[-1]):
            output_filename = f"{output_folder}/y_pred_vs_y_true_target_{target_idx}.txt"
            with open(output_filename, "w") as output_file:
                target_y_true = y_true[:, target_idx]
                # target_y_true = torch.argmax(target_y_true, dim=-1)
                y_true_class_counts = [int(count) for count in np.bincount(target_y_true, minlength=num_classes)]
                target_y_pred = y_pred_date[:, :, target_idx]
                target_y_pred = torch.argmax(target_y_pred, dim=-1)
                y_pred_class_counts = [int(count) for count in np.bincount(target_y_pred, minlength=num_classes)]

                output_file.write(f"Classes: {num_classes}\n")
                output_file.write(f"y_pred_class_counts: {y_pred_class_counts}\n")
                output_file.write(f"y_true_class_counts: {y_true_class_counts}\n\n")

                class_names = [str(ii) for ii in range(num_classes)]
                
                # confusion matrix
                target_y_true = target_y_true.long().tolist()
                target_y_pred = target_y_pred.tolist()
                cm = confusion_matrix(target_y_true, target_y_pred, labels=class_names)
                output_file.write("Confusion matrix:\n")
                output_file.write(str(cm) + "\n\n")
                
                # per class scores
                output_file.write("Per class scores:\n")
                output_file.write(classification_report(target_y_true, target_y_pred, labels=class_names, zero_division=np.nan))
                output_file.write("\n\n")
        
            if use_wandb:
                wandb.save(output_filename, policy="now")
