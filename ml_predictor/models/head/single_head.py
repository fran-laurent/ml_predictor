from typing import Optional

import torch
import torch.nn as nn

from ml_predictor.models.head.base_head import BaseHead


class SingleHead(BaseHead):
    """A single feed-forward head shared across all targets.

    - regression:     emits ``num_targets`` values.
    - classification: emits ``num_classes * num_targets`` flat logits; the
      reshape to ``(batch, seq_len, num_classes, num_targets)`` happens
      downstream in ``PredictionModelWrapper``.
    """

    def __init__(
        self,
        input_dim: int,
        num_targets: int,
        head_type: str,
        num_classes: Optional[int] = None,
    ):
        super().__init__(input_dim=input_dim, num_targets=num_targets)

        if head_type == "classification":
            assert num_classes is not None, "num_classes is required for a classification head"
            out_features = num_classes * num_targets
        elif head_type == "regression":
            out_features = num_targets
        else:
            raise ValueError(f"Unsupported head type: {head_type}")

        self._head_nn = nn.Sequential(
            nn.Linear(input_dim, input_dim // 2),
            nn.SiLU(),
            nn.Dropout(0.1),
            nn.Linear(input_dim // 2, out_features),
        )

    def forward(self, rnn_out: torch.Tensor) -> torch.Tensor:
        # regression output shape: (batch_size, seq_len, num_targets)
        return self._head_nn(rnn_out)
