from copy import deepcopy
from typing import List, Callable
import re
from functools import partial
import logging

import torch

__all__ = ['EvaluationMetricsCalculator']


class EvaluationMetricsCalculator:
    def __init__(self, metrics_cfg: dict, target_names: List[str]):
        metrics_cfg = deepcopy(metrics_cfg)
        self._set_metric_fn_list(
            metrics_cfg=metrics_cfg,
            target_names=target_names
        )
        
    def _set_metric_fn_list(self, metrics_cfg: dict, target_names: List[str]):
        self._metric_fn_list = []
        for metric_name, cfg in metrics_cfg.items():
            metric_fn = self._get_metric_fn(metric_name)
            column_names = []
            column_idx = []
            for idx, target_name in enumerate(target_names):
                if re.match(cfg["column_regex"], target_name):
                    column_names.append(target_name)
                    column_idx.append(idx)
            
            if len(column_names) == 0:
                logging.warning(f"No targets matched for metric {metric_name}")
                continue
            
            fn_args = deepcopy(cfg)
            fn_args.pop("column_regex")
            metric_fn = partial(metric_fn, **fn_args, column_names=column_names, column_idx=column_idx)
            self._metric_fn_list.append((metric_name, metric_fn))

    def _get_metric_fn(self, metric_name: str) -> Callable[[torch.Tensor, torch.Tensor], dict]:
        match metric_name:
            case "compute_classification_hit_ratio":
                from ml_predictor.metrics.compute_classification_hit_ratio import compute_classification_hit_ratio
                return compute_classification_hit_ratio
            case "compute_classification_accuracy":
                from ml_predictor.metrics.compute_classification_accuracy import compute_classification_accuracy
                return compute_classification_accuracy
            case "compute_classification_entropy":
                from ml_predictor.metrics.compute_classification_entropy import compute_classification_entropy
                return compute_classification_entropy
            case "compute_return_target_hit_ratio":
                from ml_predictor.metrics.compute_return_target_hit_ratio import compute_return_target_hit_ratio
                return compute_return_target_hit_ratio
            case _:
                raise ValueError(f"Unknown metric name: {metric_name}")
    
    def __call__(self, y_pred, y_true) -> dict:
        """
        Compute evaluation metrics for model predictions, processing each target independently.
        
        Args:
            y_pred (torch.Tensor): Model predictions in decimal format, shape (batch_size, seq_len, num_targets)
            y_true (torch.Tensor): Ground truth values in decimal format, shape (batch_size, seq_len, num_targets)
            target_names (List[str]): List of target names corresponding to the last dimension of y_pred and y_true
        Returns:
            dict: Dictionary of computed metrics, with keys as 'metric_name_target_idx',
                plus '<metric>_mean' (unweighted mean over the matched targets, e.g. the
                prediction horizons) for every metric that matched at least one target.
        """
        metrics = {}
        for metric_name, metric_fn in self._metric_fn_list:
            per_target = metric_fn(y_pred=y_pred, y_true=y_true)
            metrics.update(per_target)
            if per_target:  # also with a single target, so metric_to_optimize can always use '_mean'
                # e.g. compute_classification_hit_ratio -> classification_hit_ratio_mean
                mean_key = f"{metric_name.removeprefix('compute_')}_mean"
                metrics[mean_key] = torch.stack(
                    [torch.as_tensor(v, dtype=torch.float32) for v in per_target.values()]
                ).mean()

        return metrics 