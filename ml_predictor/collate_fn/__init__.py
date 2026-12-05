from typing import List
import functools

import torch
from torch.utils.data._utils.collate import default_collate

from .move_to_device import move_to_device
from .pad_samples import pad_samples
from .to_one_hot import to_one_hot


__all__ = [
    "CollateFnSeq",
]

class CollateFnSeq:
    def __init__(
        self, 
        target_calculator_cfg: dict,
        device: torch.device
    ):
        self._move_to_device = functools.partial(move_to_device, device=device)
        self._fill_collate_fn_list(target_calculator_cfg)

    def _fill_collate_fn_list(
        self, 
        target_calculator_cfg: dict
    ):
        self._fns = []
        # if target_calculator_cfg["type"] == "classification":
        #     to_one_hot_ = functools.partial(
        #         to_one_hot, 
        #         num_classes=target_calculator_cfg["common"]["num_classes"]
        #     )
        #     self._fns.append(to_one_hot_)

        self._fns.append(pad_samples)

    def __call__(self, samples: List[dict]):
        # pad sequences to the maximum length
        for fn in self._fns:
            samples = fn(samples)
            
        # move data to the specified device
        return default_collate(samples)