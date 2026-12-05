"""Branched encoder: a per-branch alpha encoder, as an SL backbone.

Adapter for SL, made so that encoder work with 
"""

import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
import yaml

from ..base_encoder import BaseEncoder
from .._nested_state import reset_nested_state
from .branch_mapping import (
    BranchConfig, BranchMapping, HiddenBranchEntry, InputBranchEntry,
)
from ..encoders import Encoder

_SEQUENCE_SAFE_NORMS = {"none", "layer_norm", "center"}

# Keys a branch entry may carry. Anything else is a typo or a moved key, which
# build_branch_config would otherwise drop without a word.
_BRANCH_KEYS = frozenset({
    "name", "prefixes", "cross_asset", "asset_groups", "branch_size_factor",
    "compute_pairwise_diff", "pairwise_diff_mode", "normalize_input",
    "normalization", "l2_factor", "lob",
})
# Accepted but ignored: a no-op kept as-is in an existing design
# (main_short_design's return_branch).
_NOOP_BRANCH_KEYS = frozenset({"branch_default_size_factor"})


def _check_branch_keys(branch: dict) -> None:
    unknown = sorted(set(branch) - _BRANCH_KEYS - _NOOP_BRANCH_KEYS)
    if unknown:
        hint = (" (lob_layout now lives under lob.lob_layout)"
                if "lob_layout" in unknown else "")
        raise ValueError(
            f"branch {branch.get('name')!r} has unknown key(s) {unknown}{hint}; "
            f"allowed: {sorted(_BRANCH_KEYS)}"
        )

# The default branch designs, read directly from the packaged config file.
SHARED_BRANCH_DESIGN_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "encoder_config", "branch_design.yaml",
)


def load_shared_branch_design(path: str = SHARED_BRANCH_DESIGN_PATH) -> dict:
    """Load the default branch-design file."""
    with open(path) as f:
        return yaml.safe_load(f)


def _plain(value):
    """Strip OmegaConf wrappers.

    Config-sourced values arrive as DictConfig/ListConfig. They must not be
    stored on a submodule: ``save_model`` pickles the whole model, and a stray
    DictConfig makes the checkpoint unloadable without hydra present.
    """
    try:
        from omegaconf import OmegaConf
        if OmegaConf.is_config(value):
            return OmegaConf.to_container(value, resolve=True)
    except ImportError:
        pass
    return value


def build_branch_config(design: dict) -> BranchConfig:
    """Branch-design dict -> dataclasses."""
    default_sf = design.get("branch_default_size_factor")
    hl_default_sf = design.get("second_layer_branch_default_size_factor")
    raw_branches = design.get("branches") or []
    for b in raw_branches:
        _check_branch_keys(b)
    branches = [
        InputBranchEntry(
            name=b["name"],
            prefixes=list(b["prefixes"]),
            cross_asset=b.get("cross_asset", False),
            asset_groups=b.get("asset_groups", []) or [],
            branch_size_factor=b.get("branch_size_factor", default_sf),
            compute_pairwise_diff=b.get("compute_pairwise_diff", False),
            pairwise_diff_mode=b.get("pairwise_diff_mode", "all"),
            normalize_input=b.get("normalize_input", False),
            normalization=b.get("normalization", None),
            l2_factor=b.get("l2_factor", None),
            lob=b.get("lob", None),
        )
        for b in raw_branches
    ]
    second_layer = [
        HiddenBranchEntry(
            name=h["name"],
            branches=list(h["branches"]),
            branch_size_factor=h.get("branch_size_factor", hl_default_sf),
        )
        for h in (design.get("second_layer_branches") or [])
    ]
    return BranchConfig(branches=branches, second_layer_branches=second_layer)


def select_design(design_cfg: dict, name: Optional[str]) -> dict:
    """Pick one design out of a branch-design config.

    The file holds several designs keyed by ``name`` under ``designs:``,
    plus a ``default:``. We select by name.
    """
    if not isinstance(design_cfg, dict):
        raise ValueError(f"branch_design must be a mapping, got {type(design_cfg).__name__}")
    designs = design_cfg.get("designs")
    if not designs:
        return design_cfg                      # already a single flat design
    if name is None:
        raise ValueError(
            "branch_design has several designs, so branch_design_name must say "
            f"which one: {[d.get('name') for d in designs]}"
        )
    for d in designs:
        if d.get("name") == name:
            return d
    raise ValueError(
        f"no design named {name!r}. Available: "
        f"{[d.get('name') for d in designs]}"
    )


def build_and_validate(
    alpha_names: Optional[Sequence[str]],
    input_size: int,
    design: dict,
    secondary_assets: Optional[List[str]],
    traded_asset: Optional[str],
) -> BranchMapping:
    """Every check here guards a failure that is otherwise silent."""
    if alpha_names is None:
        raise ValueError(
            "model_type='branched' needs alpha_names (the ordered feature-column "
            "names) — routing is by column name, not position. load_data "
            "returns them; make sure train.py passes them to create_model "
            "instead of discarding them."
        )
    alpha_names = [str(a) for a in alpha_names]
    if len(alpha_names) != input_size:
        raise ValueError(
            f"alpha_names has {len(alpha_names)} entries but input_size is "
            f"{input_size}. A stale or reordered column list would silently "
            "mis-route every feature."
        )
    if len(set(alpha_names)) != len(alpha_names):
        dupes = sorted({a for a in alpha_names if alpha_names.count(a) > 1})
        raise ValueError(f"duplicate alpha names break branch accounting: {dupes}")

    branch_config = build_branch_config(design)
    if not branch_config.branches:
        raise ValueError("branch design has no 'branches' entries.")

    for entry in branch_config.branches:
        norm = entry.normalization or "none"
        if norm not in _SEQUENCE_SAFE_NORMS:
            raise ValueError(
                f"branch {entry.name!r} uses normalization={norm!r}. Supervised "
                "targets are per-timestep, and batch statistics pool across "
                "timesteps, leaking the future into the past. Use one of "
                f"{sorted(_SEQUENCE_SAFE_NORMS)}."
            )
        if entry.compute_pairwise_diff and any(
            p.startswith("symbol") for p in entry.prefixes
        ):
            raise ValueError(
                f"branch {entry.name!r} combines compute_pairwise_diff with the "
                "symbol one-hot. Differencing a one-hot is meaningless, and the "
                "branch would be mis-sized."
            )

    try:
        mapping = BranchMapping(
            feature_names=alpha_names,
            branch_config=branch_config,
            secondary_assets=secondary_assets,
            traded_asset=traded_asset,
            alpha_count=len(alpha_names),
        )
    except ValueError as exc:
        raise ValueError(
            f"{exc}\n\nEvery alpha must be claimed by some branch. To see the "
            "full picture before fixing the design, add a branch with "
            'prefixes: [""] — an empty prefix claims exactly the columns no '
            "other branch matched. Use it to diagnose, not to ship: it also "
            "disables this check permanently."
        ) from exc

    # SL has no agent-state encoder, so an unrouted tail would vanish silently.
    if mapping.dynamic_state_indices:
        missing = [alpha_names[i] for i in mapping.dynamic_state_indices]
        raise ValueError(
            f"{len(missing)} column(s) were routed to the dynamic/agent-state "
            f"slice, which SL has no encoder for, so they would be dropped: "
            f"{missing[:10]}"
        )
    return mapping


class BranchedEncoder(BaseEncoder):
    """``BaseEncoder`` over the branched ``Encoder``.

    Runs in sequence mode: ``(B, T, F) -> (B, T, output_dim)``, one row per
    timestep, so SL's per-timestep head is unchanged.
    """

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        num_layers: int,
        dropout: float,
        *,
        alpha_names: Optional[Sequence[str]] = None,
        branch_design: Optional[Any] = None,
        branch_design_name: Optional[str] = None,
        secondary_assets: Optional[Sequence[str]] = None,
        traded_asset: Optional[str] = None,
        branch_type: str = "ffn",
        branch_size_factor: float = 1.0,
        encoder_ffn_hidden_sizes: Optional[Sequence[int]] = None,
        encoder_dropout: Optional[Sequence[float]] = None,
        nn_normalization: str = "layer_norm",
        encoder_activation: str = "gelu",
        feature_modulation: bool = False,
        feature_modulation_layer: int = 2,
        feature_modulation_hidden_size: int = 16,
        feature_modulation_use_beta: bool = True,
        symbol_encoding: str = "onehot",
        symbol_embedding_dim: int = 0,
        shared_rnn_type: Optional[str] = None,
        shared_rnn_hidden_size: Optional[Sequence[int]] = None,
        shared_xlstm_cfg: Optional[Dict[str, Any]] = None,
        **unused,
    ):
        super().__init__(num_layers=num_layers, hidden_size=hidden_size)

        # No explicit design (the normal case): use the packaged default file.
        design_cfg = _plain(branch_design)
        if design_cfg is None:
            design_cfg = load_shared_branch_design()
        design = select_design(design_cfg, branch_design_name)
        mapping = build_and_validate(
            alpha_names=_plain(alpha_names),
            input_size=input_size,
            design=design,
            secondary_assets=list(_plain(secondary_assets) or []) or None,
            traded_asset=_plain(traded_asset),
        )

        # The encoder's dropout is a per-layer sequence; SL's is a scalar.
        enc_dropout = _plain(encoder_dropout)
        if enc_dropout is None:
            enc_dropout = [float(dropout)] if dropout else None

        rnn_cfgs = None
        assert shared_rnn_type or not _plain(shared_rnn_hidden_size), (
            f"shared_rnn_hidden_size={_plain(shared_rnn_hidden_size)} is set but "
            "shared_rnn_type is null: the shared RNN would be silently skipped. "
            "Set shared_rnn_type (e.g. 'lstm'/'gru'/'xlstm') or clear shared_rnn_hidden_size."
        )
        if shared_rnn_type:
            rnn_cfgs = {
                "rnn_type": shared_rnn_type,
                "hidden_size": list(_plain(shared_rnn_hidden_size) or [hidden_size]),
                "xlstm_cfg": _plain(shared_xlstm_cfg),
            }

        self._encoder = Encoder(
            rnn_cfgs=rnn_cfgs,
            ffn_hidden_sizes=list(_plain(encoder_ffn_hidden_sizes) or []),
            dropout=enc_dropout,
            nn_normalization=nn_normalization,
            hidden_activation=encoder_activation,
            device="cpu",          # create_model moves the wrapper afterwards
            branch_mapping=mapping,
            branch_size_factor=branch_size_factor,
            branch_type=branch_type,
            feature_modulation=feature_modulation,
            feature_modulation_layer=feature_modulation_layer,
            feature_modulation_hidden_size=feature_modulation_hidden_size,
            feature_modulation_use_beta=feature_modulation_use_beta,
            symbol_encoding=symbol_encoding,
            symbol_embedding_dim=symbol_embedding_dim,
            sequence_output=True,
        )

        if self._encoder.output_dim < 2:
            raise ValueError(
                f"encoder output_dim is {self._encoder.output_dim}; the head "
                "halves it (Linear(D, D // 2)), so it must be at least 2."
            )
        self.branch_names: List[str] = list(mapping.branch_names)

    @property
    def output_dim(self) -> int:
        return self._encoder.output_dim

    def _reset_nonsequential(
        self, hidden_states: Any, is_sequential: torch.Tensor
    ) -> Any:
        # Branch state is a flat Dict[str, Tensor] with batch at dim 0 (rnn.py
        # transposes on the way out), which is what the helper assumes.
        return reset_nested_state(hidden_states, is_sequential)

    def _encode(
        self, seq: torch.Tensor, state: Optional[Dict[str, torch.Tensor]]
    ) -> Tuple[torch.Tensor, Any, Any]:
        out, new_state = self._encoder(seq, state)
        if not new_state:
            return out, None, None
        # rnn.py already detaches at write time; the shallow copy stops a later
        # key-level mutation crossing between the live and returned states.
        return out, new_state, dict(new_state)

    def special_param_groups(self) -> List[Dict[str, Any]]:
        """Per-branch weight-decay overrides from the branch design."""
        return self._encoder.branch_l2_param_groups()
