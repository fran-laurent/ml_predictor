# Vendored from MMGilly @ 08265bff+M1/M2 — ml/encoder/feature_modulation.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""FiLM (Feature-wise Linear Modulation) conditioned on the regime branch.

A small generator maps the regime-branch signal to per-feature ``(gamma, beta)``
that scale-and-shift the modulation target:
- **layer 1**: condition on the regime slice of the raw obs; target is the alpha
  (indicator) portion of the obs, modulated in place before branching.
- **layer 2**: condition on the regime branches' output slice; target is the full
  concatenated branch-output tensor, modulated after branching.

The generator is zero-initialized so FiLM starts as identity (gamma≈1, beta≈0).
It can be frozen (``freeze``/``unfreeze``) to disable modulation during warm-up.
Conditioning-index buffers are ``persistent=True`` (config-derived, saved in
the state_dict).

Both ``modulate_*`` methods act on the feature (last) axis only, so they accept
``(batch, features)`` and ``(batch, seq_len, features)`` alike — the latter is
what layer-1 FiLM sees when ``branch_type`` is recurrent. Modulation is applied
independently per timestep: the regime signal at t conditions the features at t.
"""

from typing import Dict, List, Tuple

import torch
from torch import nn


class FiLM(nn.Module):
    def __init__(
        self,
        branch_mapping,
        layer: int,
        hidden_size: int,
        indicator_dim: int,
        branch_output_dims: List[int],
        branch_name_to_slice: Dict[str, Tuple[int, int]],
        use_beta: bool = True,
    ):
        super().__init__()
        assert layer in (1, 2), "feature modulation can only be on the first or second layer"
        self.layer = int(layer)
        self._indicator_dim = int(indicator_dim)
        self._film_target_dim = 0
        self._film_active = True  # gates both modulate_* paths; toggled by freeze/unfreeze
        self._use_beta = bool(use_beta)

        # Both conditioning buffers are declared so either modulate_* method
        # scripts; only the one for `layer` is populated (the other stays empty).
        self.register_buffer('_regime_branch_index', torch.zeros(0, dtype=torch.long), persistent=True)
        self.register_buffer(
            '_regime_branch_output_index',
            torch.zeros(0, dtype=torch.long),
            persistent=True
        )

        if self.layer == 1:
            regime_branch_size = branch_mapping.combined_branch_size('regime_branch')
            self._regime_branch_index = torch.tensor(
                branch_mapping.combined_branch_idx('regime_branch'), dtype=torch.long,
            )
            self._film_target_dim = self._indicator_dim
        else:  # layer 2
            regime_output_positions: List[int] = []
            for name, (s, e) in branch_name_to_slice.items():
                if name.startswith('regime_branch'):
                    regime_output_positions.extend(range(s, e))
            if not regime_output_positions:
                raise ValueError(
                    "feature_modulation_layer=2 requires at least one branch "
                    "whose name starts with 'regime_branch'; none found in "
                    f"{list(branch_name_to_slice)}"
                )
            regime_branch_size = len(regime_output_positions)
            self._regime_branch_output_index = torch.tensor(
                regime_output_positions, dtype=torch.long,
            )
            self._film_target_dim = sum(branch_output_dims)

        self._regime_branch_size = regime_branch_size
        self.film_generator = nn.Sequential(
            nn.Linear(regime_branch_size, 2 * self._film_target_dim)
        )
        nn.init.zeros_(self.film_generator[0].weight)

    def modulate_input(self, obs: torch.Tensor) -> torch.Tensor:
        """Layer-1: modulate the alpha portion in place, return FULL-width obs."""
        if not self._film_active:
            # Frozen FiLM: equivalent to gamma=1, beta=0 — obs unchanged.
            return obs
        target_dim = self._film_target_dim
        film_params = self.film_generator(
            obs.index_select(-1, self._regime_branch_index)
        )
        gamma_raw = film_params.narrow(-1, 0, target_dim)
        beta_raw = film_params.narrow(-1, target_dim, target_dim)
        gamma = 1 + torch.tanh(gamma_raw)
        alpha_modulated = gamma * obs.narrow(-1, 0, self._indicator_dim)
        if self._use_beta:
            beta = torch.tanh(beta_raw)
            alpha_modulated = alpha_modulated + beta
        rest = obs.narrow(
            -1, self._indicator_dim, obs.size(-1) - self._indicator_dim
        )
        return torch.cat([alpha_modulated, rest], dim=-1)

    def modulate_encoded(self, encoded: torch.Tensor) -> torch.Tensor:
        """Layer-2: FiLM on branch outputs, conditioned on the regime output slice."""
        if not self._film_active:
            # Frozen FiLM: equivalent to gamma=1, beta=0 — encoded unchanged.
            return encoded
        film_params = self.film_generator(
            encoded.index_select(-1, self._regime_branch_output_index)
        )
        target_dim = self._film_target_dim
        gamma_raw = film_params.narrow(-1, 0, target_dim)
        beta_raw = film_params.narrow(-1, target_dim, target_dim)
        gamma = (1 + torch.tanh(gamma_raw)) * 0.5
        modulated = gamma * encoded
        if self._use_beta:
            beta = torch.tanh(beta_raw)
            modulated = modulated + beta
        return modulated

    @torch.jit.ignore
    def freeze(self) -> None:
        """Disable modulation and freeze the generator's parameters."""
        self._film_active = False
        for p in self.film_generator.parameters():
            p.requires_grad = False

    @torch.jit.ignore
    def unfreeze(self) -> None:
        """Enable modulation and unfreeze the generator's parameters."""
        self._film_active = True
        for p in self.film_generator.parameters():
            p.requires_grad = True

    @torch.jit.ignore
    def is_active(self) -> bool:
        return self._film_active
