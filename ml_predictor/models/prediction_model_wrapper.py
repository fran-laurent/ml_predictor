from copy import deepcopy
from typing import List, Tuple, Optional
from pathlib import Path

import torch
import torch.nn as nn
import numpy as np

from ml_predictor.utils import calculate_entropies
from .entropy_scheduler import EntropyScheduler


class PredictionModelWrapper(nn.Module):
    
    def __init__(
        self, 
        model: nn.Module, 
        sub_seq_len: int,
        loss_fn_cfg: dict
    ):
        assert sub_seq_len > 0, "sub_seq_len must be positive"
        
        super().__init__()
        self._info = {}
        self._model = model
        self._sub_seq_len = sub_seq_len
        self._set_loss_fn(loss_fn_cfg)

    @property
    def unwrapped_model(self):
        return self._model
    
    def _set_loss_fn(self, loss_fn_cfg: dict):
        self._warm_up_steps = loss_fn_cfg['warm_up_steps']
        assert self._warm_up_steps >= 0, "Warm up steps must be non-negative"
        
        loss_fn_cfg = loss_fn_cfg[loss_fn_cfg['type']]
        fn_name = loss_fn_cfg["fn_name"]
        match fn_name:
            # set reduction to none to apply mask
            case 'mse':
                self._loss_fn = nn.MSELoss(reduction="none")
            case 'mae':
                self._loss_fn = nn.L1Loss(reduction="none")
            case 'huber':
                self._loss_fn = nn.HuberLoss(reduction="none")
            case 'cross_entropy':
                self._loss_fn = nn.CrossEntropyLoss(reduction="none")
                
                if loss_fn_cfg['entropy_threshold_scheduler']["type"] is not None:
                    entropy_scheduler_cfg = deepcopy(loss_fn_cfg['entropy_threshold_scheduler'])
                    self._min_points = entropy_scheduler_cfg.pop("min_points")
                    assert self._min_points >= 0, "min_points must be non-negative"
                    entropy_scheduler_cfg.update(entropy_scheduler_cfg.pop("common"))
                    self._entropy_scheduler = EntropyScheduler.get_scheduler(**entropy_scheduler_cfg)
                    self._step_entropy_scheduler = True
            case _:
                raise ValueError(f"Unknown loss function: {fn_name}")
    
    def _compute_loss(self, y_pred, y_true, mask, apply_warm_up_mask: bool):
        """
        Args:
            (classification)y_pred: (batch_size, seq_len, num_classes, num_targets(horizons))
            (regression)y_pred: (batch_size, seq_len, num_targets(horizons))
            y_true: (batch_size, num_targets)
            mask: (batch_size, seq_len)
        """
        mask = mask.to(y_pred.device)
        y_true = y_true.to(torch.long).to(y_pred.device)
        # remove warm up steps
        if self.training and apply_warm_up_mask:
            mask[:, 0:self._warm_up_steps] = 0

        # special handle of cross entropy loss
        if self._loss_fn.__class__.__name__ == 'CrossEntropyLoss':
            # adjust the shapes of y_pred, y_true and mask for torch cross entropy loss
            # reshape y_pred to (batch_size*seq_len, num_classes, num_targets)
            y_pred = y_pred.view(
                -1,
                y_pred.shape[-2],
                y_pred.shape[-1]
            )
            # (batch_size, seq_len, num_targets, num_classes) -> (batch_size, seq_len, num_classes, num_targets)
            # as required by the cross_entropy loss
            # y_true = y_true.transpose(-2, -1)  
            # reshape y_true to (batch_size*seq_len, num_classes, num_targets)
            y_true = y_true.view(
                -1,
                # y_true.shape[-2],
                y_true.shape[-1]
            )
            # reshape mask to (batch_size * seq_len)
            mask = mask.reshape(-1)
            if hasattr(self, '_entropy_scheduler'):
                entropy_mask = self._get_entropy_mask(y_pred.cpu().detach())
                entropy_mask = torch.tensor(np.all(entropy_mask, axis=-1), device=mask.device)
                mask *= entropy_mask

                if self._step_entropy_scheduler:
                    self._step_entropy_scheduler = torch.sum(entropy_mask).item() >= self._min_points

        return (self._loss_fn(y_pred, y_true).sum(dim=-1) * mask).sum() / mask.sum()

    def _get_entropy_mask(self, y_pred):
        entropies = calculate_entropies(y_pred.transpose(-2, -1))
        return entropies < self._entropy_th
       
    def forward(
        self,
        seq: torch.Tensor,
        compute_loss: bool,
        symbol: Optional[List[str]] = None,
        date: Optional[List[str]] = None,
        targets: Optional[torch.Tensor] = None,
        is_sequential: Optional[torch.Tensor] = None,
        mask: Optional[torch.Tensor] = None
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor], torch.Tensor]:

        # handle long sequences, break it into multiple smaller sub-sequences
        start_idx = 0
        last_states = None
        apply_warm_up_mask = True

        # TBPTT
        while start_idx < seq.shape[1]:
            sub_seq = seq[:, start_idx:start_idx + self._sub_seq_len]
            y_pred, last_states, info = self._model(
                seq=sub_seq,
                last_states=last_states,
                is_sequential=is_sequential
            )

            if self._model.is_classification:
                # reshape y_pred to (batch_size, seq_len, num_classes, num_targets)
                y_pred = y_pred.view(
                    y_pred.shape[0],
                    y_pred.shape[1],
                    self._model.num_classes,
                    self._model.num_targets
                )

            if compute_loss:
                assert targets is not None and mask is not None, "targets and mask must be provided when loss function is set"
                sub_targets = targets[:, start_idx:start_idx + self._sub_seq_len]
                sub_mask = mask[:, start_idx:start_idx + self._sub_seq_len]
                yield y_pred, info, self._compute_loss(y_pred, sub_targets, sub_mask, apply_warm_up_mask)
            else:
                yield y_pred, info

            apply_warm_up_mask = False
            start_idx += self._sub_seq_len

    def start_epoch(self, epoch: int):
        if hasattr(self, '_entropy_scheduler') and self._step_entropy_scheduler:
            self._entropy_th = self._entropy_scheduler.step()
    
    def save_model(self, best_model_path: Path):
        # branched is pickled whole: rebuilding it needs alpha_names and the
        # branch design, which a bare state_dict does not carry.
        if self.unwrapped_model.model_type in ("lstm", "branched"): # save as pickle object
            torch.save(self.unwrapped_model, best_model_path)
        elif self.unwrapped_model.model_type == "xlstm": # save state dict
            torch.save(self.unwrapped_model.state_dict(), best_model_path)
