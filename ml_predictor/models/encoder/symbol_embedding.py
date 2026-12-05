# Vendored from MMGilly @ 08265bff+M1/M2 — ml/rl/symbol_embedding.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""Optional learned embedding for the traded-symbol one-hot.

The symbol identity is fed to the network as a one-hot vector (a block of
``symbol*`` columns). Because ``one_hot @ W == nn.Embedding(argmax(one_hot))``,
we can keep that one-hot in the observation and, *inside the network*, swap the
one-hot block for a learned ``nn.Embedding`` lookup. This module does exactly
that for a feature slice:

    out = cat([ x[..., nonsymbol_positions],
                embedding(argmax(x[..., symbol_positions])) ], dim=-1)

so the output dim is ``len(nonsymbol_positions) + embedding_dim``. Indexing is
on the last axis only, so the same module serves a 2-D ``(batch, features)``
slice (FFN branches) and a 3-D ``(batch, seq_len, features)`` one (recurrent
branches).

It is used at whichever site currently consumes the one-hot:
  * the ``regime_branch`` input inside ``Encoder`` (merged multi-asset mode), or
  * the agent-state slice inside ``AgentStateEncoder`` (legacy multi-asset mode).

TorchScript-friendly: only ``index_select`` / ``argmax`` / ``cat`` / ``nn.Embedding``.
"""
from typing import List, Union

import torch
from torch import nn


class SymbolOneHotEmbedder(nn.Module):
    """Replace a one-hot sub-block of the feature axis with an embedding lookup.

    Args:
        num_classes: vocabulary size = length of the one-hot block.
        embedding_dim: width of the learned embedding.
        symbol_positions: column positions (within the input slice) of the
            one-hot block, in any order.
        nonsymbol_positions: the remaining column positions, preserved as-is.
        device: target device for the embedding table.
    """

    def __init__(
        self,
        num_classes: int,
        embedding_dim: int,
        symbol_positions: List[int],
        nonsymbol_positions: List[int],
        device: Union[str, int, torch.device] = "cpu",
    ):
        super().__init__()
        # max_norm caps each row's L2 norm at 1.0 (renormalized on every lookup),
        # keeping the embedding at a scale comparable to the one-hot it replaces.
        self.embedding = nn.Embedding(
            int(num_classes), int(embedding_dim), max_norm=1.0, device=device
        )
        # Small init: nn.Embedding defaults to N(0,1) (dense, ~unit magnitude),
        # far larger than the small Kaiming column the one-hot fed through. Start
        # small so early training is ~symbol-agnostic and differentiates gradually.
        nn.init.normal_(self.embedding.weight, std=0.02)
        # Buffers so .to(device) / state_dict carry them.
        self.register_buffer(
            "_symbol_positions",
            torch.tensor(list(symbol_positions), dtype=torch.long),
        )
        self.register_buffer(
            "_nonsymbol_positions",
            torch.tensor(list(nonsymbol_positions), dtype=torch.long),
        )
        # output_dim = #non-symbol cols + embedding width.
        self._output_dim = int(len(nonsymbol_positions)) + int(embedding_dim)

    @property
    def output_dim(self) -> int:
        return self._output_dim

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (..., features) — (batch, features) for FFN branches, or
        # (batch, seq_len, features) for recurrent ones. Everything below acts
        # on the feature axis only, so the leading dims pass through untouched.
        one_hot = x.index_select(-1, self._symbol_positions)
        rest = x.index_select(-1, self._nonsymbol_positions)
        idx = torch.argmax(one_hot, dim=-1)
        emb = self.embedding(idx)
        return torch.cat([rest, emb], dim=-1)
