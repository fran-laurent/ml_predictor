# Vendored from MMGilly @ 08265bff+M1/M2 — ml/encoder/pairwise_diff.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""Per-branch pairwise-difference preprocessing.

When a branch enables ``compute_pairwise_diff`` (InputBranchEntry flag), its input is
replaced with unordered differences ``x[i]-x[j]`` before the branch encoder:
- mode ``"all"``: all ``n*(n-1)/2`` pairs (i<j).
- mode ``"traded_vs_rest"``: only traded-vs-secondary pairs matched by base name.

Pair indices for every branch are stored in a single pair of padded 2D buffers
(``_pair_i_indices`` / ``_pair_j_indices``) plus a per-branch length vector
(``_pair_sizes``) — the standard TorchScript-friendly encoding of a ragged list.
The buffers are ``persistent=True``: deterministic from the branch config but
saved in the state_dict so a checkpoint loads them directly (branch config must
match).
"""

from typing import List, Tuple

import logging

import torch
from torch import nn


class PairwiseDiff(nn.Module):
    def __init__(self, branch_mapping, num_branches: int):
        super().__init__()
        per_branch_pairs, effective_input_dims = self._compute_pairs(branch_mapping)
        # Exposed for the caller (BranchStack) to size the per-branch encoders.
        self.effective_input_dims: List[int] = effective_input_dims

        max_pairs = max((len(i) for i, _ in per_branch_pairs), default=0)
        if max_pairs == 0:
            max_pairs = 1  # avoid zero-width buffer; _pair_sizes guards reads
        pair_i_padded = torch.zeros(num_branches, max_pairs, dtype=torch.long)
        pair_j_padded = torch.zeros(num_branches, max_pairs, dtype=torch.long)
        pair_sizes = torch.zeros(num_branches, dtype=torch.long)
        for bi, (i_idx, j_idx) in enumerate(per_branch_pairs):
            if i_idx:
                pair_i_padded[bi, :len(i_idx)] = torch.tensor(i_idx, dtype=torch.long)
                pair_j_padded[bi, :len(j_idx)] = torch.tensor(j_idx, dtype=torch.long)
                pair_sizes[bi] = len(i_idx)
        self.register_buffer('_pair_i_indices', pair_i_padded, persistent=True)
        self.register_buffer('_pair_j_indices', pair_j_padded, persistent=True)
        self.register_buffer('_pair_sizes', pair_sizes, persistent=True)

    @staticmethod
    def _compute_pairs(branch_mapping) -> Tuple[List[Tuple[List[int], List[int]]], List[int]]:
        """Return (per_branch (i_idx, j_idx) pairs, effective per-branch input dims)."""
        raw_input_dims = branch_mapping.branch_input_dims
        diff_flags = branch_mapping.compute_pairwise_diff_flags
        diff_modes = branch_mapping.pairwise_diff_modes
        base_names_per_branch = branch_mapping.branch_base_names
        asset_labels_per_branch = branch_mapping.branch_asset_labels
        effective_input_dims: List[int] = []
        per_branch_pairs: List[Tuple[List[int], List[int]]] = []
        for bi, (n, flag) in enumerate(zip(raw_input_dims, diff_flags)):
            mode = diff_modes[bi]
            if flag and n >= 2:
                if mode == "traded_vs_rest":
                    bn = base_names_per_branch[bi]
                    al = asset_labels_per_branch[bi]
                    traded_pos_by_basename = {
                        b: k for k, (b, a) in enumerate(zip(bn, al))
                        if a == "traded"
                    }
                    i_idx: List[int] = []
                    j_idx: List[int] = []
                    for k, (b, a) in enumerate(zip(bn, al)):
                        if a != "traded" and b in traded_pos_by_basename:
                            i_idx.append(traded_pos_by_basename[b])
                            j_idx.append(k)
                    if not i_idx:
                        logging.warning(
                            f"Branch [{branch_mapping.branch_names[bi]}] "
                            f"has pairwise_diff_mode='traded_vs_rest' "
                            f"but no traded/secondary base-name matches; "
                            f"skipping pairwise diff."
                        )
                        per_branch_pairs.append(([], []))
                        effective_input_dims.append(n)
                    else:
                        per_branch_pairs.append((i_idx, j_idx))
                        effective_input_dims.append(len(i_idx))
                else:  # "all"
                    i_idx, j_idx = torch.triu_indices(n, n, offset=1).tolist()
                    per_branch_pairs.append((i_idx, j_idx))
                    effective_input_dims.append(n * (n - 1) // 2)
            else:
                if flag and n < 2:
                    logging.warning(
                        f"Branch [{branch_mapping.branch_names[bi]}] "
                        f"has compute_pairwise_diff=True but only {n} "
                        f"feature(s); skipping pairwise diff."
                    )
                per_branch_pairs.append(([], []))
                effective_input_dims.append(n)
        return per_branch_pairs, effective_input_dims

    def forward(self, x: torch.Tensor, i: int) -> torch.Tensor:
        """Replace branch ``i``'s input with its pairwise diffs (no-op if disabled).

        Handles both 2D ``[batch, features]`` (ffn) and 3D
        ``[batch, seq, features]`` (rnn) inputs.
        """
        psz = int(self._pair_sizes[i].item())
        if psz > 0:
            pi = self._pair_i_indices[i, :psz]
            pj = self._pair_j_indices[i, :psz]
            if x.dim() == 3:
                return x[:, :, pi] - x[:, :, pj]
            return x[:, pi] - x[:, pj]
        return x
