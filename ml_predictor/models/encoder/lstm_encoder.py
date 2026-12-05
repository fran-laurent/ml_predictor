from typing import Any, Optional, Tuple

import torch
import torch.nn as nn

from .base_encoder import BaseEncoder


class LSTMEncoder(BaseEncoder):
    """``nn.LSTM`` backbone. Hidden state is a ``(h, c)`` tuple, each of shape
    ``(num_layers, batch_size, hidden_size)``."""

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        num_layers: int,
        dropout: float,
        **rnn_kwargs,
    ):
        super().__init__(num_layers=num_layers, hidden_size=hidden_size)
        self._rnn = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0,
        )

    def _reset_nonsequential(
        self, hidden_states: Tuple[torch.Tensor, torch.Tensor], is_sequential: torch.Tensor
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        # Out-of-place: ``detach()`` shares storage with the state the caller is
        # still holding as ``last_states``, so zeroing in place would reach back
        # into it. Batch is dim 1 here, hence the (1, B, 1) mask.
        keep = (is_sequential != 0).detach()
        return tuple(
            h.detach() * keep.to(device=h.device, dtype=h.dtype).view(1, -1, 1)
            for h in hidden_states  # h and c
        )

    def _encode(
        self, seq: torch.Tensor, state: Optional[Tuple[torch.Tensor, torch.Tensor]]
    ) -> Tuple[torch.Tensor, Any, Any]:
        rnn_out, new_state = self._rnn(seq, state)
        detached_state = tuple(s.detach() for s in new_state)
        return rnn_out, new_state, detached_state
