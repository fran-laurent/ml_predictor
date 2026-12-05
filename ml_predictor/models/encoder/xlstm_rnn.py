"""xLSTM as the branched encoder's shared RNN (``shared_rnn_type: xlstm``).

:class:`XlstmRnnEncoder` drops in where :class:`LstmEncoder` / :class:`GruEncoder`
sit in :class:`Encoder`: ``forward(obs, state) -> (seq_out, new_state)`` with a
flat ``Dict[str, Tensor]`` state whose tensors all carry batch at dim 0, so the
Encoder's state merge and ``reset_nested_state`` work unchanged.

Constraints (see ``document/xlstm_design.md``):

- **Supervised only.** The ``xlstm`` package is not TorchScript-compatible, so an
  Encoder holding this layer cannot be ``torch.jit.script``-ed (the RL save path).
  The package also needs Python >= 3.11 and torch >= 2.4; it is imported lazily,
  so this module stays importable (Python 3.8 parseable) when the layer is unused.
- **Chunk alignment.** The mLSTM kernel processes the sequence in chunks of
  ``chunk_size`` and zero-pads the tail. Outputs are causal, so they are
  unaffected, but the returned state is the state *after* the padded steps.
  Such a state is flagged; continuing a sequence from it raises. Keep the
  carried sub-sequence length (``sub_seq_len``) a multiple of ``chunk_size``.
"""

from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import torch
from torch import nn

_PREFIX = "xlstm."
# Set to 1 for samples whose state was produced from a zero-padded tail.
_UNALIGNED_KEY = _PREFIX + "unaligned"
# xLSTM state entries laid out (num_states, batch, ...) rather than batch-first.
_BATCH_SECOND = ("slstm_state",)

_DEFAULTS: Dict[str, Any] = {
    "num_blocks": 2,
    "num_heads": 4,
    "slstm_at": [1],
    "slstm_backend": "cuda",
    "conv1d_kernel_size": 4,
    "qkv_proj_blocksize": 4,
    "chunk_size": 64,
    "proj_factor": 1.3,
    "act_fn": "gelu",
    "bias_init": "powerlaw_blockdependent",
    "max_subseq_len": 10000,
}


class XlstmRnnEncoder(nn.Module):
    """xLSTM block stack over the concatenated branch outputs.

    ``hidden_size`` must have exactly one entry: the xLSTM embedding width
    (every block shares it). Depth is ``xlstm_cfg['num_blocks']``. Inputs whose
    width differs from ``hidden_size`` are linearly projected first.
    """

    def __init__(
        self,
        input_dim: int,
        hidden_size: Sequence[int],
        device: Union[str, int, torch.device] = "cpu",
        xlstm_cfg: Optional[Dict[str, Any]] = None,
    ):
        super().__init__()
        sizes = list(hidden_size)
        if len(sizes) != 1:
            raise ValueError(
                f"shared_rnn_type=xlstm needs exactly one shared_rnn_hidden_size "
                f"entry (the xLSTM width), got {sizes}. Set the depth with "
                f"shared_xlstm_cfg.num_blocks instead."
            )
        cfg = dict(_DEFAULTS)
        unknown = set(xlstm_cfg or {}) - set(_DEFAULTS)
        if unknown:
            raise ValueError(
                f"unknown shared_xlstm_cfg key(s) {sorted(unknown)}; "
                f"allowed: {sorted(_DEFAULTS)}"
            )
        cfg.update(xlstm_cfg or {})
        self._chunk_size = int(cfg["chunk_size"])
        self._output_dim = int(sizes[0])
        # Constructor args, for __reduce__ (see there).
        self._init_args = (int(input_dim), sizes, dict(xlstm_cfg or {}))

        from ml_predictor.models.rnn.xlstm_model import xLSTMModel

        self.xlstm = xLSTMModel(
            input_size=input_dim,
            hidden_size=self._output_dim,
            batch_first=True,
            **cfg,
        ).to(device)

    @property
    def output_dim(self) -> int:
        return self._output_dim

    @property
    def chunk_size(self) -> int:
        return self._chunk_size

    def __reduce__(self):
        """Pickle as (constructor args, state_dict) and rebuild on load.

        ``save_model`` pickles branched models whole, but the xlstm package's
        sLSTM cell holds ``ParameterProxy`` objects whose ``__getattr__``
        recurses forever during unpickling. Rebuilding from the config and
        loading the weights sidesteps that and stays correct across devices.
        """
        return (_rebuild_xlstm_rnn, (self._init_args, self.state_dict(), self.training))

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
        if not isinstance(obs, torch.Tensor):
            obs = torch.tensor(obs, dtype=torch.float)
        if obs.dim() == 2:
            obs = obs.unsqueeze(1)

        nested = self._unflatten(state)
        if nested is not None and state is not None and _UNALIGNED_KEY in state:
            if bool((state[_UNALIGNED_KEY] != 0).any()):
                raise RuntimeError(
                    "shared xLSTM: continuing a sequence from a state produced by a "
                    f"sub-sequence whose length is not a multiple of chunk_size="
                    f"{self._chunk_size}. That state includes zero-padded steps and "
                    "is wrong. Make sub_seq_len a multiple of shared_xlstm_cfg.chunk_size."
                )

        out, new_nested = self.xlstm(obs, state=nested, return_last_state=True)
        if new_nested is None:  # empty sequence: nothing advanced
            return out, dict(state) if state is not None else {}

        new_state = self._flatten(new_nested)
        unaligned = 1.0 if obs.shape[1] % self._chunk_size else 0.0
        new_state[_UNALIGNED_KEY] = torch.full(
            (obs.shape[0],), unaligned, dtype=out.dtype, device=out.device)
        return out, new_state

    # ---- state layout: nested xLSTM dict <-> flat batch-first dict ----

    @staticmethod
    def _flatten(nested: Dict[str, Dict[str, Any]]) -> Dict[str, torch.Tensor]:
        """``{block: {name: Tensor | tuple}}`` -> ``{"xlstm.block.name[.i]": Tensor}``,
        detached and batch-first."""
        flat: Dict[str, torch.Tensor] = {}
        for block, entries in nested.items():
            for name, value in entries.items():
                key = _PREFIX + block + "." + name
                if isinstance(value, (tuple, list)):
                    for i, t in enumerate(value):
                        flat[key + "." + str(i)] = _to_batch_first(name, t)
                else:
                    flat[key] = _to_batch_first(name, value)
        return flat

    @staticmethod
    def _unflatten(
        flat: Optional[Dict[str, torch.Tensor]],
    ) -> Optional[Dict[str, Dict[str, Any]]]:
        """Inverse of :meth:`_flatten`; ignores keys that are not xLSTM state
        (branch states, the unaligned flag). ``None`` when there is no xLSTM state."""
        if not flat:
            return None
        tensors: Dict[str, Dict[str, Any]] = {}
        tuples: Dict[Tuple[str, str], Dict[int, torch.Tensor]] = {}
        for key, value in flat.items():
            if not key.startswith(_PREFIX) or key == _UNALIGNED_KEY:
                continue
            parts = key[len(_PREFIX):].split(".")
            block, name = parts[0], parts[1]
            value = _from_batch_first(name, value)
            if len(parts) == 3:
                tuples.setdefault((block, name), {})[int(parts[2])] = value
            else:
                tensors.setdefault(block, {})[name] = value
        for (block, name), items in tuples.items():
            tensors.setdefault(block, {})[name] = tuple(items[i] for i in sorted(items))
        return tensors or None


def _rebuild_xlstm_rnn(init_args, state_dict, training) -> XlstmRnnEncoder:
    input_dim, hidden_size, xlstm_cfg = init_args
    first = next(iter(state_dict.values()), None)
    device = first.device if first is not None else "cpu"
    module = XlstmRnnEncoder(input_dim, hidden_size, device, xlstm_cfg)
    module.load_state_dict(state_dict)
    return module.train(training)


def _to_batch_first(name: str, t: torch.Tensor) -> torch.Tensor:
    t = t.detach()
    return t.transpose(0, 1).contiguous() if name in _BATCH_SECOND else t


def _from_batch_first(name: str, t: torch.Tensor) -> torch.Tensor:
    return t.transpose(0, 1).contiguous() if name in _BATCH_SECOND else t


def xlstm_state_keys(state: Dict[str, torch.Tensor]) -> List[str]:
    """Keys of ``state`` owned by the shared xLSTM (for tests / debugging)."""
    return [k for k in state if k.startswith(_PREFIX)]
