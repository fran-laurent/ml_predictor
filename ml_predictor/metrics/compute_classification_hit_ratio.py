from typing import List

import torch
import numpy as np

from ml_predictor.utils import calculate_entropies


def compute_classification_hit_ratio(
    y_pred,
    y_true, 
    column_names: List[str],
    column_idx: List[int],
    entropy_ths: float,
    num_classes: int
):
    assert 0 < entropy_ths <= 1, "Entropy threshold must be between 0 and 1"
    assert num_classes >= 3, "Number of classes must be greater than 3"

    metrics = {}
    y_true = y_true.view(-1, y_true.shape[-1]) # flatten batch and sequence dimensions
    y_pred = y_pred.view(-1, y_pred.shape[-2], y_pred.shape[-1])
    for idx, col in zip(column_idx, column_names):
        if entropy_ths == 1:
            entropy_mask = np.ones(y_pred.shape[0], dtype=bool)
        else:
            entropies = calculate_entropies(y_pred[:, :, idx])
            entropy_mask = entropies <= entropy_ths
        
        y_true = y_true[entropy_mask]
        y_pred = y_pred[entropy_mask]
        total_samples = y_true.shape[0]
        
        if total_samples == 0:
            metrics[f'hit_ratio_{col}'] = torch.tensor(0.0)
        else:
            # Calculate hit_ratio
            target_y_true = y_true[:, idx].long()
            target_y_pred = torch.argmax(y_pred[:, :, idx], dim=-1)
            metrics[f'hit_ratio_{col}'] = _compute_hit_ratio(target_y_true, target_y_pred, num_classes) / total_samples
    
    return metrics

def _compute_hit_ratio(y_true, y_pred, num_classes):
    mid_idx = num_classes // 2

    move_up = y_true > mid_idx
    move_down = y_true < mid_idx
    neutral = y_true == mid_idx
    y_true[move_up] = 1
    y_true[move_down] = -1
    y_true[neutral] = 0

    move_up = y_pred > mid_idx
    move_down = y_pred < mid_idx
    neutral = y_pred == mid_idx
    y_pred[move_up] = 1
    y_pred[move_down] = -1
    y_pred[neutral] = 0
    
    return (y_pred == y_true).float().sum()