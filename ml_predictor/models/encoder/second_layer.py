# Vendored from MMGilly @ 08265bff+M1/M2 — ml/encoder/second_layer.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""Second-layer branch grouping.

Groups selected first-layer branch outputs and runs each group through a small
FFN, concatenating the group outputs with any first-layer branches that are not
part of a group ("passthrough"). Configured via ``second_layer_branches`` in the
branch config (each references first-layer branch names).
"""

import math
from typing import List, Optional, Sequence, Tuple

import logging

import torch
from torch import nn

from .ffn import FFNEncoder


class HiddenLayerBranches(nn.Module):
    # TorchScript class-level annotations for nested container attributes.
    _hl_index_groups: List[List[Tuple[int, int]]]
    _hl_passthrough_slices: List[Tuple[int, int]]

    def __init__(
        self,
        hl_configs,
        branch_names: Sequence[str],
        branch_name_to_slice: dict,
        branch_size_factor: float,
        dropout: Optional[Sequence[float]],
        nn_normalization: str,
        hidden_activation: str,
        device,
    ):
        super().__init__()
        self.branches = nn.ModuleList()
        self._hl_index_groups = torch.jit.annotate(List[List[Tuple[int, int]]], [])
        self._hl_branch_names: List[str] = []
        self._hl_passthrough_slices = torch.jit.annotate(List[Tuple[int, int]], [])

        hl_output_dims: List[int] = []
        hl_grouped_names: set = set()
        for hl_def in hl_configs:
            slices: List[Tuple[int, int]] = []
            hl_input_dim = 0
            for bname in hl_def.branches:
                if bname not in branch_name_to_slice:
                    logging.warning(
                        f"Second layer branch '{hl_def.name}' references "
                        f"'{bname}' which does not exist. Skipping."
                    )
                    continue
                s, e = branch_name_to_slice[bname]
                slices.append((s, e))
                hl_input_dim += e - s
                hl_grouped_names.add(bname)
            if not slices:
                continue
            self._hl_index_groups.append(slices)
            self._hl_branch_names.append(hl_def.name)
            sf = hl_def.branch_size_factor or branch_size_factor
            hl_hidden = max(2, int(math.ceil(sf * hl_input_dim))) if hl_input_dim > 1 else 1
            encoder = FFNEncoder(
                input_dim=hl_input_dim,
                hidden_sizes=[hl_hidden],
                dropout=dropout[:1] if dropout else None,
                nn_normalization=nn_normalization,
                hidden_activation=hidden_activation,
                device=device,
            )
            self.branches.append(encoder)
            hl_output_dims.append(encoder.output_dim)
            logging.info(
                f"Second layer branch [{hl_def.name}]: "
                f"input={hl_input_dim}, hidden=[{hl_hidden}]"
            )

        # First-layer branches not in any group pass through unchanged.
        passthrough_dim = 0
        for name in branch_names:
            if name not in hl_grouped_names:
                s, e = branch_name_to_slice[name]
                self._hl_passthrough_slices.append((s, e))
                passthrough_dim += e - s

        self.output_dim = sum(hl_output_dims) + passthrough_dim
        logging.info(
            f"Second layer: {len(hl_output_dims)} groups, "
            f"passthrough={passthrough_dim}, total_dim={self.output_dim}"
        )

    def forward(self, encoded: torch.Tensor) -> torch.Tensor:
        parts: List[torch.Tensor] = []
        for i, layer in enumerate(self.branches):
            slices = self._hl_index_groups[i]
            chunks = [encoded.narrow(-1, s, e - s) for s, e in slices]
            group_input = torch.cat(chunks, dim=-1)
            out, _ = layer(group_input)
            parts.append(out)
        for s, e in self._hl_passthrough_slices:
            parts.append(encoded.narrow(-1, s, e - s))
        return torch.cat(parts, dim=-1)
