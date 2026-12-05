from abc import ABC, abstractmethod
from typing import Any, Optional, Tuple

import torch
import torch.nn as nn


class BaseEncoder(nn.Module, ABC):
    """Uniform interface over the RNN backbones (LSTM / RTU / xLSTM).

    An encoder owns its backbone module, its hidden-state reset semantics, and
    its forward dispatch. It is stateless with respect to the running hidden
    state — the composed model holds ``hidden_states`` and threads it through
    ``reset_state`` and ``forward``.

    Concrete subclasses implement:
      - ``_encode(seq, state) -> (rnn_out, new_state, detached_state)``
      - ``_reset_nonsequential(hidden_states, is_sequential) -> hidden_states``
    """

    def __init__(self, num_layers: int, hidden_size: int):
        super().__init__()
        self._num_layers = num_layers
        self._hidden_size = hidden_size

    @property
    def num_layers(self) -> int:
        return self._num_layers

    @property
    def hidden_size(self) -> int:
        return self._hidden_size

    @property
    def output_dim(self) -> int:
        """Feature dimension of ``rnn_out`` — feeds the head's ``input_dim``."""
        return self._hidden_size

    def _prepare_input(self, seq: torch.Tensor) -> torch.Tensor:
        device = next(self.parameters()).device
        return seq.to(torch.float32).to(device)

    def reset_state(self, hidden_states: Any, is_sequential: Optional[torch.Tensor]) -> Any:
        """Return the hidden state to use for the next forward, applying the
        per-sample reset for samples that begin a new sequence.

        - ``is_sequential is None`` (e.g. plain torch loader): no carry-over.
        - first batch (``hidden_states is None``): all samples must be
          non-sequential; modern backbones initialize state internally.
        """
        if is_sequential is None:
            return None
        if hidden_states is None:
            assert torch.all(is_sequential == False).item()
            return None
        return self._reset_nonsequential(hidden_states, is_sequential)

    @abstractmethod
    def _reset_nonsequential(self, hidden_states: Any, is_sequential: torch.Tensor) -> Any:
        ...

    @abstractmethod
    def _encode(self, seq: torch.Tensor, state: Any) -> Tuple[torch.Tensor, Any, Any]:
        """Run the backbone. Returns ``(rnn_out, new_state, detached_state)``."""
        ...

    def forward(self, seq: torch.Tensor, state: Any) -> Tuple[torch.Tensor, Any, Any]:
        seq = self._prepare_input(seq)
        return self._encode(seq, state)
