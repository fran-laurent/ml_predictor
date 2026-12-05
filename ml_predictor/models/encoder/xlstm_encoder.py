from typing import Any, Optional, Tuple

import torch

from .base_encoder import BaseEncoder
from ._nested_state import reset_nested_state


class XLSTMEncoder(BaseEncoder):
    """xLSTM backbone. Hidden state is a nested dict keyed by block index; each
    block state is a dict whose ``mlstm_state`` entry is a tuple of tensors and
    whose other entries are single tensors."""

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        num_layers: int,
        dropout: float,
        **rnn_kwargs,
    ):
        super().__init__(num_layers=num_layers, hidden_size=hidden_size)
        from ml_predictor.models.rnn.xlstm_model import xLSTMModel

        self._rnn = xLSTMModel(
            input_size=input_size,
            hidden_size=hidden_size,
            num_blocks=rnn_kwargs.get('num_blocks', num_layers),
            num_heads=rnn_kwargs.get('num_heads', 4),
            slstm_at=rnn_kwargs.get('slstm_at', [1]),
            slstm_backend=rnn_kwargs.get('slstm_backend', 'cuda'),
            conv1d_kernel_size=rnn_kwargs.get('conv1d_kernel_size', 4),
            qkv_proj_blocksize=rnn_kwargs.get('qkv_proj_blocksize', 4),
            chunk_size=rnn_kwargs.get('chunk_size', 128),
            proj_factor=rnn_kwargs.get('proj_factor', 1.3),
            act_fn=rnn_kwargs.get('act_fn', 'gelu'),
            bias_init=rnn_kwargs.get('bias_init', 'powerlaw_blockdependent'),
            max_subseq_len=rnn_kwargs.get('max_subseq_len', 10000),
            batch_first=True,
        )
        # xLSTM exposes its depth as ``num_blocks``.
        self._num_layers = self._rnn.num_blocks

    def _reset_nonsequential(self, hidden_states: Any, is_sequential: torch.Tensor) -> Any:
        return reset_nested_state(hidden_states, is_sequential)

    def _encode(self, seq: torch.Tensor, state: Optional[Any]) -> Tuple[torch.Tensor, Any, Any]:
        rnn_out, new_state = self._rnn(seq, state=state, return_last_state=True)
        detached_state = {}
        for block_idx, block_state in new_state.items():
            detached_block_state = {}
            for name, value in block_state.items():
                if name == "mlstm_state":
                    detached_block_state[name] = tuple(s.detach() for s in value)
                else:
                    detached_block_state[name] = value.detach()
            detached_state[block_idx] = detached_block_state
        return rnn_out, new_state, detached_state
