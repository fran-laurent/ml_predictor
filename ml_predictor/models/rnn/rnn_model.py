from typing import Any, Dict, Optional, Tuple, Union

import torch
import torch.nn as nn

from ml_predictor.models.encoder import build_encoder
from ml_predictor.models.head import build_head


class RNNModel(nn.Module):
    """A sequence model composed of an encoder backbone and a prediction head.

    This replaces the former inheritance-based ``BaseMultiHorizonRNN`` /
    ``SingleHeadRNN`` pair: the RNN backbone lives in ``models/encoder`` and the
    FFN head in ``models/head``, wired together here by composition.

    The public contract expected by ``PredictionModelWrapper`` is preserved:
    the attributes ``is_classification`` / ``num_classes`` / ``num_targets`` /
    ``rnn_type`` and the call
    ``forward(seq, last_states, is_sequential) -> (y_pred, hidden_states, info)``.
    """

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        num_layers: int,
        dropout: float,
        num_targets: int,
        rnn_type: str,
        target_calculator_cfg: dict,
        **rnn_kwargs,
    ):
        assert input_size > 0, "Input size must be greater than 0"
        assert hidden_size > 0, "Hidden size must be greater than 0"
        assert num_layers > 0, "Number of layers must be greater than 0"
        assert dropout >= 0, "Dropout must be non-negative"
        assert dropout < 1, "Dropout must be less than 1"
        assert num_targets > 0, "Number of targets must be greater than 0"

        super().__init__()
        self.hidden_states = None  # assigned once the batch is seen; None resets
        self.rnn_type = rnn_type
        self.num_targets = num_targets
        self.is_classification = target_calculator_cfg['type'] == 'classification'
        if self.is_classification:
            self.num_classes = target_calculator_cfg["common"]["num_classes"]

        self._encoder = build_encoder(
            rnn_type=rnn_type,
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout,
            **rnn_kwargs,
        )
        self._dropout = nn.Dropout(float(dropout))
        self._head = build_head(
            head_type=target_calculator_cfg["type"],
            input_dim=self._encoder.output_dim,
            num_targets=num_targets,
            num_classes=self.num_classes if self.is_classification else None,
        )

    def forward(
        self,
        seq: torch.Tensor,
        last_states: Any,
        is_sequential: Optional[torch.Tensor] = None,
    ) -> Tuple[torch.Tensor, Any, Dict[str, torch.Tensor]]:

        self.hidden_states = self._encoder.reset_state(self.hidden_states, is_sequential)
        if last_states is not None:
            self.hidden_states = last_states

        rnn_out, self.hidden_states, detached_hidden_states = self._encoder(
            seq, self.hidden_states
        )

        info = {"rnn_out": rnn_out.detach().cpu()}

        if is_sequential is None:
            self.hidden_states = None

        rnn_out = self._dropout(rnn_out)
        y_pred = self._head(rnn_out)
        # (rnn_out, hidden_state) are for rl agents; we only use unidirectional
        # RNNs. hidden_state is (h, c) for lstm, a nested dict for xlstm, and a
        # per-layer list for rtu.
        return y_pred, detached_hidden_states, info
