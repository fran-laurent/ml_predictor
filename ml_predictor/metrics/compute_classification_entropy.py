from typing import List

import torch
import numpy as np

from ml_predictor.utils import calculate_entropies


def compute_classification_entropy(
    y_pred,
    y_true, 
    column_names: List[str],
    column_idx: List[int]
):
    metrics = {}
    y_pred = y_pred.view(-1, y_pred.shape[-2], y_pred.shape[-1])
    for idx, col in zip(column_idx, column_names):
        entropies = torch.tensor(calculate_entropies(y_pred[:, :, idx]))
        metrics[f'entropy_{col}'] = entropies.mean()
    
    return metrics