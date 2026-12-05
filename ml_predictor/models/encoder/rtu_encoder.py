from typing import Any, List, Optional, Tuple

import torch

from .base_encoder import BaseEncoder
from ._nested_state import detach_nested_state, reset_nested_state


class RTUEncoder(BaseEncoder):
    """Stacked Recurrent Unit (RTU) backbone. Hidden state is a list with one
    ``(h, c)`` tuple per layer."""

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        num_layers: int,
        dropout: float,
        **rnn_kwargs,
    ):
        super().__init__(num_layers=num_layers, hidden_size=hidden_size)
        from ml_predictor.models.rnn.rtu.stacked_rtu import StackedRTU

        rtu_ff_mult = rnn_kwargs.get('rtu_ff_mult', 2)
        rtu_glu = rnn_kwargs.get('rtu_glu', True)
        rtu_hidden_size = rnn_kwargs.get('rtu_hidden_size', hidden_size // 2)
        assert rtu_ff_mult > 0, "RTU feed-forward multiplier must be greater than 0"
        assert rtu_hidden_size > 0, "RTU hidden size must be greater than 0"
        self._rnn = StackedRTU(
            input_size=input_size,
            d_model=hidden_size,
            hidden_state=rtu_hidden_size,
            depth=num_layers,
            ff_mult=rtu_ff_mult,
            glu=rtu_glu,
            dropout=dropout,
        )

    def _reset_nonsequential(
        self, hidden_states: List[Tuple[torch.Tensor, torch.Tensor]], is_sequential: torch.Tensor
    ) -> Any:
        return reset_nested_state(hidden_states, is_sequential)

    def _encode(self, seq: torch.Tensor, state: Optional[Any]) -> Tuple[torch.Tensor, Any, Any]:
        rnn_out, new_state = self._rnn(seq, h0=state)
        detached_state = detach_nested_state(new_state)
        return rnn_out, new_state, detached_state
