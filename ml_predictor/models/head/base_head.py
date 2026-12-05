from abc import ABC, abstractmethod

import torch
import torch.nn as nn


class BaseHead(nn.Module, ABC):
    """Prediction head mapping encoder output (``input_dim``) to per-target
    logits/values. Subclasses implement ``forward``."""

    def __init__(self, input_dim: int, num_targets: int):
        super().__init__()
        self.input_dim = input_dim
        self.num_targets = num_targets

    @abstractmethod
    def forward(self, rnn_out: torch.Tensor) -> torch.Tensor:
        ...
