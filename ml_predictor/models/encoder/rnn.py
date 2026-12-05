"""Recurrent encoders (LSTM / GRU).

Two concrete encoders, :class:`LstmEncoder` and :class:`GruEncoder`, share
construction, weight init, and input-shape handling through the common base
:class:`_BaseRnnEncoder`. A :func:`make_rnn_encoder` factory selects the type.

TorchScript notes:
- Each encoder holds its layers in a homogeneous ``nn.ModuleList`` and iterates
  with ``enumerate`` (variable indexing of a ModuleList is not allowed).
- ``_BaseRnnEncoder`` is the common *static* type callers annotate against (the
  scripted ``Encoder`` stores ``Optional[_BaseRnnEncoder]``); the concrete
  subclass's ``forward`` is resolved from the actual submodule instance.
"""

from typing import Dict, List, Optional, Sequence, Tuple, Union

import torch
from torch import nn


def _init_rnn_weights(layers: nn.ModuleList) -> None:
    """Xavier-normal init for weights, zeros for biases (matches legacy init)."""
    for name, param in layers.named_parameters():
        if 'weight' in name:
            nn.init.xavier_normal_(param)
        elif 'bias' in name:
            nn.init.constant_(param, 0)
        else:
            raise ValueError(f"Invalid parameter name: {name}")


class _BaseRnnEncoder(nn.Module):
    """Shared plumbing for the stacked LSTM/GRU encoders.

    Builds the layer stack from ``cell`` (``nn.LSTM`` or ``nn.GRU``), initializes
    weights, and normalizes the input shape. Subclasses implement the per-cell
    recurrence in their own ``forward``; both call :meth:`_as_sequence` first.

    ``cell`` is only used at construction (``__init__`` runs in eager Python and
    is not scripted), so passing the module class here is TorchScript-safe.
    """

    def __init__(
        self,
        cell,
        input_dim: int,
        hidden_size: Sequence[int],
        device: Union[str, int, torch.device] = "cpu",
    ):
        super().__init__()
        layers: List[nn.Module] = []
        dim = input_dim
        for h in hidden_size:
            layers.append(cell(
                input_size=dim, hidden_size=h, batch_first=True, device=device))
            dim = h
        self.layers = nn.ModuleList(layers)
        self._output_dim = int(hidden_size[-1])
        _init_rnn_weights(self.layers)

    @property
    def output_dim(self) -> int:
        return self._output_dim

    def _as_sequence(self, obs: torch.Tensor) -> torch.Tensor:
        """Coerce input to a [bsz, seq_len, features] float tensor.

        Handles the numpy->tensor path (eager collector) and the
        [bsz, features] -> [bsz, 1, features] reshape used for single-step
        action sampling; already-3D input passes through unchanged.
        """
        if not isinstance(obs, torch.Tensor):
            obs = torch.tensor(obs, dtype=torch.float)
        if len(obs.shape) == 2:
            obs = obs.view(obs.shape[0], -1, obs.shape[1])
        return obs


class LstmEncoder(_BaseRnnEncoder):
    """Stacked LSTM; returns the full sequence output plus per-layer hidden/cell
    state keyed ``hidden_{i}`` / ``cell_{i}``."""

    def __init__(
        self,
        input_dim: int,
        hidden_size: Sequence[int],
        device: Union[str, int, torch.device] = "cpu",
    ):
        super().__init__(nn.LSTM, input_dim, hidden_size, device)

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
        x = self._as_sequence(obs)
        new_state: Dict[str, torch.Tensor] = {}
        for i, layer in enumerate(self.layers):
            h_key = "hidden_" + str(i)
            c_key = "cell_" + str(i)
            if state is not None and h_key in state:
                h = state[h_key].transpose(0, 1).contiguous()
                c = state[c_key].transpose(0, 1).contiguous()
                x, (h_out, c_out) = layer(x, (h, c))
            else:
                x, (h_out, c_out) = layer(x)
            new_state[h_key] = h_out.transpose(0, 1).detach()
            new_state[c_key] = c_out.transpose(0, 1).detach()
        return x, new_state


class GruEncoder(_BaseRnnEncoder):
    """Stacked GRU; returns the full sequence output plus per-layer hidden state
    keyed ``hidden_{i}``."""

    def __init__(
        self,
        input_dim: int,
        hidden_size: Sequence[int],
        device: Union[str, int, torch.device] = "cpu",
    ):
        super().__init__(nn.GRU, input_dim, hidden_size, device)

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
        x = self._as_sequence(obs)
        new_state: Dict[str, torch.Tensor] = {}
        for i, layer in enumerate(self.layers):
            h_key = "hidden_" + str(i)
            if state is not None and h_key in state:
                h = state[h_key].transpose(0, 1).contiguous()
                x, h_out = layer(x, h)
            else:
                x, h_out = layer(x)
            new_state[h_key] = h_out.transpose(0, 1).detach()
        return x, new_state


def make_rnn_encoder(
    rnn_type: str,
    input_dim: int,
    hidden_size: Sequence[int],
    device: Union[str, int, torch.device] = "cpu",
    xlstm_cfg: Optional[Dict] = None,
) -> nn.Module:
    """Build the concrete recurrent encoder for ``rnn_type`` ('lstm', 'gru' or
    'xlstm'). ``xlstm_cfg`` is only read for 'xlstm'.

    'xlstm' is supervised-only: it cannot be TorchScript-compiled (see
    ``xlstm_rnn.py``), so it is imported lazily and never reached by the
    scripted lstm/gru path."""
    if rnn_type == 'lstm':
        return LstmEncoder(input_dim, hidden_size, device)
    elif rnn_type == 'gru':
        return GruEncoder(input_dim, hidden_size, device)
    elif rnn_type == 'xlstm':
        from .xlstm_rnn import XlstmRnnEncoder
        return XlstmRnnEncoder(input_dim, hidden_size, device, xlstm_cfg)
    raise ValueError(f"Invalid RNN type: {rnn_type}")
