from typing import List
import re

import torch


def compute_return_target_hit_ratio(
    y_true, 
    y_pred, 
    column_names: List[str],
    column_idx: List[int],
    threshold: float,
    scaling_factor: int
):
    metrics = {}
    for idx, name in zip(column_idx, column_names):
        # Extract the target across all sequence positions
        # Reshape to flatten batch and sequence dimensions
        target_y_true = y_true[:, :, idx]
        target_y_pred = y_pred[:, :, idx]
        
        # Calculate hit ratio (standard) for this target
        metrics[f'hit_ratio_{name}'] = _hit_ratio(target_y_true, target_y_pred, threshold, scaling_factor)
        
        # Calculate directional hit ratio (ignoring flat cases) for this target
        metrics[f'dir_hit_ratio_{name}'] = _directional_hit_ratio(target_y_true, target_y_pred, threshold, scaling_factor)

    if len(column_names) > 0:
        # Also calculate aggregated metrics across all targets
        metrics['hit_ratio_avg'] = sum(metrics[f'hit_ratio_{name}'] for name in column_names) /\
            len(column_names)
        metrics['dir_hit_ratio_avg'] = sum(metrics[f'dir_hit_ratio_{name}'] for name in column_names) /\
            len(column_names)
    
    return metrics

def _convert_to_bps(values, scaling_factor):
    """Convert decimal values to basis points (1 bp = 0.01%)."""
    return values * scaling_factor

def _classify_direction(returns_bps, threshold):
    """
    Classify returns into Up, Flat, or Down based on threshold in basis points.
    
    Args:
        returns_bps (torch.Tensor): Returns in basis points
        threshold (float): Threshold in basis points (default: 1.0)
        
    Returns:
        torch.Tensor: Direction labels (1: Up, 0: Flat, -1: Down)
    """
    directions = torch.zeros_like(returns_bps)
    directions[returns_bps > threshold] = 1  # Up
    directions[returns_bps < -threshold] = -1  # Down
    return directions

def _hit_ratio(y_true, y_pred, threshold, scaling_factor):
    """
    Calculate hit ratio (how often the model correctly predicts direction).
    
    Args:
        y_true (torch.Tensor): True returns in decimal format
        y_pred (torch.Tensor): Predicted returns in decimal format
        threshold (float): Threshold in basis points to classify directions
        scaling_factor (int): Factor to convert decimal to basis points
        
    Returns:
        torch.Tensor: Binary tensor indicating correct predictions (1.0 where direction is predicted correctly, 0.0 otherwise)
    """
    # Convert from decimal to bps
    y_true_bps = _convert_to_bps(y_true, scaling_factor)
    y_pred_bps = _convert_to_bps(y_pred, scaling_factor)
    
    # Get direction labels
    true_directions = _classify_direction(y_true_bps, threshold)
    pred_directions = _classify_direction(y_pred_bps, threshold)
    
    correct_predictions = (true_directions == pred_directions).float()
    # Average over sequence length but sum over batch
    return correct_predictions

def _directional_hit_ratio(y_true, y_pred, threshold, scaling_factor):
    """
    Calculate directional hit ratio (ignoring flat cases).
    
    Args:
        y_true (torch.Tensor): True returns in decimal format
        y_pred (torch.Tensor): Predicted returns in decimal format
        threshold (float): Threshold in basis points to classify directions
        scaling_factor (int): Factor to convert decimal to basis points
        
    Returns:
        torch.Tensor: Binary tensor indicating correct non-flat predictions (1.0 where non-flat direction is predicted correctly, 0.0 otherwise).
                     Returns tensor(0.0) if there are no non-flat cases.
    """
    # Convert from decimal to bps
    y_true_bps = _convert_to_bps(y_true, scaling_factor)
    y_pred_bps = _convert_to_bps(y_pred, scaling_factor)
    
    # Get direction labels
    true_directions = _classify_direction(y_true_bps, threshold)
    pred_directions = _classify_direction(y_pred_bps, threshold)
    
    non_flat_mask = (true_directions != 0)
    if torch.sum(non_flat_mask) == 0:
        return torch.tensor(0.0)  # No non-flat cases, return 0 for summing
    
    correct_predictions = ((true_directions == pred_directions) & non_flat_mask).float()
    # Average over sequence length but sum over batch
    return correct_predictions