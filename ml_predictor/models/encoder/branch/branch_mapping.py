from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple
import logging

from .lob_layout import LobLayout
from .lob_spec import LobBranchSpec


# Fallback used when no branch config is supplied: one branch holding every
# market indicator (see `default_branch_config`).
DEFAULT_BRANCH_NAME = "all_indicators_branch"
DEFAULT_BRANCH_SIZE_FACTOR = 0.5


@dataclass
class InputBranchEntry:
    """A single branch definition with a name and prefix list."""
    name: str
    prefixes: List[str]
    cross_asset: bool = False
    asset_groups: List[List[str]] = field(default_factory=list)
    branch_size_factor: Optional[float] = None
    compute_pairwise_diff: bool = False
    pairwise_diff_mode: str = "all"
    normalize_input: bool = False
    normalization: Optional[str] = None
    # Per-branch L2 (AdamW weight_decay) override for this branch's first-layer
    l2_factor: Optional[float] = None
    # Order-book branch: the branch's `lob` block, parsed into a LobBranchSpec
    # (lob_spec.py); None for an ordinary branch. It holds
    #   .layout  (LobLayout): which columns form the (side, level, feature) grid
    #            and in what order; BranchMapping checks and reorders them.
    #   .encoder (LobEncoderSpec or None): the network that processes the grid
    #            (e.g. type: cnn), built by BranchStack; None = default FFN/RNN.
    # Accepts the raw branch-design mapping; normalized here.
    lob: Optional[Any] = None

    def __post_init__(self):
        self.lob = LobBranchSpec.from_config(self.lob)
        # A lob encoder replaces the FFN/RNN, which is what applies these two
        # settings: refuse them rather than drop them silently.
        if self.lob is not None and self.lob.encoder is not None:
            if self.normalization or self.normalize_input:
                raise ValueError(
                    f"branch {self.name!r}: normalization/normalize_input are not "
                    "supported with lob.encoder (the encoder would ignore them); "
                    "set the encoder's own instead (cnn: lob.encoder.normalization)")


@dataclass
class HiddenBranchEntry:
    """A second layer branch that groups first layer branch outputs."""
    name: str
    branches: List[str]
    branch_size_factor: Optional[float] = None


@dataclass
class BranchConfig:
    """Configuration for branched encoder.

    Attributes:
        branches: List of InputBranchEntry for the first layer.
        second_layer_branches: List of HiddenLayerBranchEntry
            for the second layer. Each references first layer
            branch names.
    """
    branches: List[InputBranchEntry] = field(default_factory=list)
    second_layer_branches: List[HiddenBranchEntry] = field(
        default_factory=list
    )


def split_asset_label(
    name: str,
    traded_asset: Optional[str] = None,
    secondary_assets: Optional[Sequence[str]] = None,
) -> Tuple[str, str]:
    """Return (base_alpha_name, asset_label) for branch matching.

    - Traded asset prefix in merged mode: "AAPL_spread_0" → ("spread_0", "traded")
    - Secondary asset suffix: "returns_0_SPY" → ("returns_0", "SPY")
    - Plain alpha: "spread_0" → ("spread_0", "traded")
    """
    # Strip traded asset prefix (merged multi-asset mode)
    if traded_asset:
        prefix = f"{traded_asset}_"
        if name.startswith(prefix):
            name = name[len(prefix):]
    # Check for secondary asset suffix
    for asset in secondary_assets or []:
        suffix = f"_{asset}"
        if name.endswith(suffix):
            return name[:-len(suffix)], asset
    return name, "traded"


def default_branch_config(
    alpha_names: Sequence[str],
    secondary_assets: Optional[Sequence[str]] = None,
    traded_asset: Optional[str] = None,
    branch_size_factor: float = DEFAULT_BRANCH_SIZE_FACTOR,
    name: str = DEFAULT_BRANCH_NAME,
) -> BranchConfig:
    """Build the fallback config: every market indicator in a single branch.
    """
    # `alpha_names` may be a pandas Index (alpha_ob.alpha_names), which has no
    # unambiguous truth value — materialize it as a list first.
    alpha_names = list(alpha_names)
    if not alpha_names:
        raise ValueError(
            "default_branch_config: the environment exposes no alpha "
            "features, so no default branch can be built."
        )

    #  prefixes: asset-stripped alpha names themselves, not a catch-all "". That matters: an empty prefix would also match in pass 1b 
    # of _compute and swallow the dynamic-state features (position, symbol one-hot), killing the AgentStateEncoder path. 
    prefixes = sorted({
        split_asset_label(n, traded_asset, secondary_assets)[0]
        for n in alpha_names
    })
    logging.info(
        f"No branch config supplied — defaulting to a single branch "
        f"[{name}] over all {len(alpha_names)} market indicators "
        f"({len(prefixes)} distinct names), "
        f"branch_size_factor={branch_size_factor}"
    )
    return BranchConfig(
        branches=[
            InputBranchEntry(
                name=name,
                prefixes=prefixes,
                cross_asset=True,
                branch_size_factor=branch_size_factor,
            )
        ],
    )


class BranchMapping:
    """Computes the mapping from flattened observation indices to branch groups.

    Given the full feature_names tuple and a BranchConfig, produces:
    - branch_indices: List[List[int]] — indices per branch
    - dynamic_state_indices: List[int] — indices of non-alpha features

    In merged multi-asset mode, all alpha columns are prefixed with
    "{ASSET}_". The traded_asset parameter allows stripping that prefix
    before matching against branch prefixes.
    """

    def __init__(
        self,
        feature_names: Sequence[str],
        branch_config: BranchConfig,
        secondary_assets: Optional[List[str]] = None,
        traded_asset: Optional[str] = None,
        alpha_count: Optional[int] = None,
    ):
        self._feature_names = list(feature_names)
        self._branch_config = branch_config
        self._secondary_assets = secondary_assets or []
        self._traded_asset = traded_asset
        self._alpha_count = alpha_count

        self._branch_indices: List[List[int]] = []
        self._branch_names: List[str] = []
        self._branch_size_factors: List[Optional[float]] = []
        self._branch_l2_factors: List[Optional[float]] = []
        self._compute_pairwise_diff_flags: List[bool] = []
        self._pairwise_diff_modes: List[str] = []
        self._normalize_input_flags: List[bool] = []
        self._branch_normalizations: List[str] = []
        self._branch_base_names: List[List[str]] = []
        self._branch_asset_labels: List[List[str]] = []
        self._branch_lob_specs: List[Optional[LobBranchSpec]] = []
        self._dynamic_state_indices: List[int] = []

        self._compute()
        # One lob spec per built branch (None for ordinary branches). A missed
        # append in _compute would shift every later spec onto the wrong branch.
        assert len(self._branch_lob_specs) == len(self._branch_indices), (
            f"BranchMapping: {len(self._branch_lob_specs)} lob specs for "
            f"{len(self._branch_indices)} branches"
        )

    def _get_base_name_and_asset(self, name: str) -> tuple:
        """Return (base_alpha_name, asset_label) for branch matching."""
        return split_asset_label(
            name, self._traded_asset, self._secondary_assets
        )

    def _apply_asset_groups(
        self,
        branch_idx: int,
        branch_def: InputBranchEntry,
        alpha_assignments: dict,
        alpha_base_names: dict,
    ):
        """Create branches from explicit asset groupings.

        Each group in asset_groups becomes one branch. Assets not
        listed in any group are excluded from this branch entirely
        (they are filtered out in pass 1 of `_compute`).
        """
        for grp_idx, group in enumerate(branch_def.asset_groups):
            assets_in_group = set(group)
            indices = sorted(
                i for i, assignments
                in alpha_assignments.items()
                if any(
                    bi == branch_idx and al in assets_in_group
                    for bi, al in assignments
                )
            )
            if not indices:
                continue
            asset_labels = [
                next(
                    al for bi, al in alpha_assignments[i]
                    if bi == branch_idx and al in assets_in_group
                )
                for i in indices
            ]
            base_names = [alpha_base_names[i] for i in indices]
            self._branch_indices.append(indices)
            self._branch_size_factors.append(
                branch_def.branch_size_factor
            )
            self._branch_l2_factors.append(branch_def.l2_factor)
            self._compute_pairwise_diff_flags.append(
                branch_def.compute_pairwise_diff
            )
            self._pairwise_diff_modes.append(
                branch_def.pairwise_diff_mode
            )
            self._normalize_input_flags.append(
                branch_def.normalize_input
            )
            self._branch_normalizations.append(
                branch_def.normalization or "none"
            )
            self._branch_base_names.append(base_names)
            self._branch_asset_labels.append(asset_labels)
            self._branch_lob_specs.append(branch_def.lob)
            label = f"{branch_def.name}_g{grp_idx}"
            self._branch_names.append(label)
            logging.info(
                f"Branch [{label}] "
                f"(assets: {group}): "
                f"{len(indices)} features"
            )
    
    def _match_branches(self, base_name: str, asset_label: str) -> List[int]:
        """Longest-prefix match across configured branches."""
        best_prefix_len = 0
        best_branches: List[int] = []
        for branch_idx, branch_def in enumerate(
            self._branch_config.branches
        ):
            if branch_def.asset_groups:
                allowed_assets = {
                    a for grp in branch_def.asset_groups for a in grp
                }
                if asset_label not in allowed_assets:
                    continue
            for p in branch_def.prefixes:
                if base_name.startswith(p):
                    if len(p) > best_prefix_len:
                        best_prefix_len = len(p)
                        best_branches = [branch_idx]
                    elif (
                        len(p) == best_prefix_len
                        and branch_idx not in best_branches
                    ):
                        best_branches.append(branch_idx)
        return best_branches

    def _compute(self):
        """Compute branch index assignments."""

        alpha_names = self._feature_names[:self._alpha_count]
        dynamic_indices_full = list(
            range(self._alpha_count, len(self._feature_names)) # the first indices are static
        )

        asset_order = ["traded"] + list(self._secondary_assets)

        # Pass 1a: For each alpha, find the longest matching prefix and
        # assign to ALL branches that match at that length. This prevents
        # short prefixes like "create_t" from stealing alphas that should
        # match "create_to_book"
        alpha_assignments = {}  # i -> List[(branch_idx, asset_label)]
        alpha_base_names = {}   # i -> base_name (post asset strip)
        for i, name in enumerate(alpha_names):
            base_name, asset_label = self._get_base_name_and_asset(name)
            alpha_base_names[i] = base_name
            for bi in self._match_branches(base_name, asset_label):
                alpha_assignments.setdefault(i, []).append(
                    (bi, asset_label)
                )

        # Pass 1b: Same prefix match over dynamic-state features
        # (indices past alpha_count, e.g. symbol_0, symbol_1, ...).
        # Unmatched dynamic features stay in _dynamic_state_indices and
        # flow through the AgentStateEncoder (ml/encoder/agent_state_encoder.py),
        # which mixes them into the A head only.
        routed_dynamic = set() # in the branch config
        for i in dynamic_indices_full:
            name = self._feature_names[i]
            base_name, asset_label = self._get_base_name_and_asset(name)
            matched = self._match_branches(base_name, asset_label)
            if matched:
                routed_dynamic.add(i)
                alpha_base_names[i] = base_name
                for bi in matched:
                    alpha_assignments.setdefault(i, []).append( # for feature i indicate branch and asset
                        (bi, asset_label)
                    )

        self._dynamic_state_indices = [
            i for i in dynamic_indices_full if i not in routed_dynamic
        ]

        # Group by (branch_idx, asset) and create branches.
        for branch_idx, branch_def in enumerate(
            self._branch_config.branches
        ):
            if branch_def.asset_groups:
                self._apply_asset_groups(
                    branch_idx, branch_def, alpha_assignments,
                    alpha_base_names,
                )
            elif branch_def.cross_asset:
                # Cross-asset: combine all matched indices
                indices = sorted(
                    i for i, assignments
                    in alpha_assignments.items()
                    if any(
                        bi == branch_idx
                        for bi, _al in assignments
                    )
                )
                if indices:
                    asset_labels = [
                        next(
                            al for bi, al in alpha_assignments[i]
                            if bi == branch_idx
                        )
                        for i in indices
                    ]
                    base_names = [alpha_base_names[i] for i in indices]
                    self._branch_indices.append(indices)
                    self._branch_size_factors.append(
                        branch_def.branch_size_factor
                    )
                    self._branch_l2_factors.append(branch_def.l2_factor)
                    self._compute_pairwise_diff_flags.append(
                        branch_def.compute_pairwise_diff
                    )
                    self._pairwise_diff_modes.append(
                        branch_def.pairwise_diff_mode
                    )
                    self._normalize_input_flags.append(
                        branch_def.normalize_input
                    )
                    self._branch_normalizations.append(
                        branch_def.normalization or "none"
                    )
                    self._branch_base_names.append(base_names)
                    self._branch_asset_labels.append(asset_labels)
                    self._branch_lob_specs.append(branch_def.lob)
                    self._branch_names.append(branch_def.name)
                    logging.info(
                        f"Branch [{branch_def.name}] "
                        f"(cross-asset): "
                        f"{len(indices)} features"
                    )
            else:
                # Per-asset: separate branch for each asset
                mode = branch_def.pairwise_diff_mode
                if (
                    branch_def.compute_pairwise_diff
                    and mode == "traded_vs_rest"
                ):
                    logging.warning(
                        f"Branch [{branch_def.name}] is per-asset "
                        f"(single-asset features); pairwise_diff_mode="
                        f"'traded_vs_rest' is meaningless here. "
                        f"Falling back to 'all'."
                    )
                    mode = "all"
                for asset_label in asset_order:
                    indices = sorted(
                        i for i, assignments
                        in alpha_assignments.items()
                        if any(
                            bi == branch_idx
                            and al == asset_label
                            for bi, al in assignments
                        )
                    )
                    if not indices:
                        continue
                    base_names = [alpha_base_names[i] for i in indices]
                    self._branch_indices.append(indices)
                    self._branch_size_factors.append(
                        branch_def.branch_size_factor
                    )
                    self._branch_l2_factors.append(branch_def.l2_factor)
                    self._compute_pairwise_diff_flags.append(
                        branch_def.compute_pairwise_diff
                    )
                    self._pairwise_diff_modes.append(mode)
                    self._normalize_input_flags.append(
                        branch_def.normalize_input
                    )
                    self._branch_normalizations.append(
                        branch_def.normalization or "none"
                    )
                    self._branch_base_names.append(base_names)
                    self._branch_asset_labels.append(
                        [asset_label] * len(indices)
                    )
                    self._branch_lob_specs.append(branch_def.lob)
                    if asset_label == "traded":
                        label = branch_def.name
                    else:
                        label = (
                            f"{branch_def.name}_{asset_label}"
                        )
                    self._branch_names.append(label)
                    logging.info(
                        f"Branch [{label}]: "
                        f"{len(indices)} features"
                    )

        # Every alpha must be claimed by at least one configured branch.
        unmatched = [
            i for i in range(len(alpha_names))
            if i not in alpha_assignments
        ]
        if unmatched:
            unmatched_names = [alpha_names[i] for i in unmatched]
            raise ValueError(
                f"BranchMapping: {len(unmatched)} alpha feature(s) did "
                f"not match any branch prefix in the branch config. "
                f"Unmatched features: {unmatched_names}"
            )

        self._apply_lob_layouts()

        logging.info(
            f"BranchMapping: {self.num_branches} alpha branches, "
            f"dynamic_state_dim={self.dynamic_state_dim}, "
            f"total_alpha_features={sum(self.branch_input_dims)}"
        )

    def _apply_lob_layouts(self):
        """Put every grid branch's columns in (side, level, feature) order.

        Indices, base names and asset labels are permuted together, so every
        consumer of the mapping (FiLM, pairwise diff, symbol lookup) sees one
        consistent order.
        """
        for bi, layout in enumerate(self.branch_lob_layouts):
            if layout is None:
                continue
            name = self._branch_names[bi]
            if self._compute_pairwise_diff_flags[bi]:
                raise ValueError(
                    f"branch {name!r} sets both lob_layout and "
                    "compute_pairwise_diff; pairwise differences destroy the "
                    "grid layout."
                )
            base_names = self._branch_base_names[bi]
            if any(bn.startswith("symbol") for bn in base_names):
                raise ValueError(
                    f"branch {name!r} sets lob_layout but holds symbol "
                    "one-hot columns; route them to another branch."
                )
            perm = layout.order(base_names, name)
            self._branch_indices[bi] = [self._branch_indices[bi][k] for k in perm] # indices of the features
            self._branch_base_names[bi] = [base_names[k] for k in perm]
            self._branch_asset_labels[bi] = [
                self._branch_asset_labels[bi][k] for k in perm
            ]
            logging.info(
                f"Branch [{name}]: lob_layout (sides, levels, features)="
                f"{layout.shape}, features={layout.features}"
            )

    @property
    def branch_lob_specs(self) -> List[Optional[LobBranchSpec]]:
        """Per-branch `lob` block (None for ordinary branches)."""
        return self._branch_lob_specs

    @property
    def branch_lob_layouts(self) -> List[Optional[LobLayout]]:
        """Per-branch grid layout (None for ordinary branches)."""
        return [s.layout if s is not None else None for s in self._branch_lob_specs]

    @property
    def branch_indices(self) -> List[List[int]]:
        return self._branch_indices

    @property
    def branch_input_dims(self) -> List[int]:
        return [len(indices) for indices in self._branch_indices]

    @property
    def static_states_dim(self) -> int:
        return self._alpha_count

    @property
    def dynamic_state_indices(self) -> List[int]:
        return self._dynamic_state_indices

    @property
    def dynamic_state_dim(self) -> int:
        return len(self._dynamic_state_indices)

    @property
    def num_branches(self) -> int:
        return len(self._branch_indices)

    @property
    def branch_names(self) -> List[str]:
        return self._branch_names

    @property
    def branch_size_factors(self) -> List[Optional[float]]:
        return self._branch_size_factors

    @property
    def branch_l2_factors(self) -> List[Optional[float]]:
        return self._branch_l2_factors

    @property
    def compute_pairwise_diff_flags(self) -> List[bool]:
        return self._compute_pairwise_diff_flags

    @property
    def pairwise_diff_modes(self) -> List[str]:
        return self._pairwise_diff_modes

    @property
    def normalize_input_flags(self) -> List[bool]:
        return self._normalize_input_flags

    @property
    def branch_normalizations(self) -> List[str]:
        """Per-branch in-network normalization name ("none" when unset)."""
        return self._branch_normalizations

    @property
    def branch_base_names(self) -> List[List[str]]:
        return self._branch_base_names

    @property
    def branch_asset_labels(self) -> List[List[str]]:
        return self._branch_asset_labels

    def branch_size(self, branch_name) -> int:
        for i, name in enumerate(self._branch_names):
            if name == branch_name:
                return len(self._branch_indices[i])
        raise KeyError(
            f"Branch '{branch_name}' not found. "
            f"Available: {self._branch_names}"
        )

    def branch_idx(self, branch_name) -> List[int]:
        for i, name in enumerate(self._branch_names):
            if name == branch_name:
                return self._branch_indices[i]
        raise KeyError(
            f"Branch '{branch_name}' not found. "
            f"Available: {self._branch_names}"
        )

    def find_branches(self, prefix: str) -> List[str]:
        """Return all branch names starting with prefix."""
        return [
            n for n in self._branch_names
            if n.startswith(prefix)
        ]

    def combined_branch_idx(self, prefix: str) -> List[int]:
        """Unique indices from all branches matching prefix."""
        indices = []
        for i, name in enumerate(self._branch_names):
            if name.startswith(prefix):
                indices.extend(self._branch_indices[i])
        return sorted(set(indices))

    def combined_branch_size(self, prefix: str) -> int:
        """Count of unique features across branches matching prefix."""
        return len(self.combined_branch_idx(prefix))

    def symbol_branch(self) -> Tuple[int, List[int]]:
        """Locate the branch that owns the symbol one-hot columns.

        Returns ``(branch_index, symbol_positions)`` for the first branch whose
        base feature names include any starting with ``"symbol"``; the positions
        are indices within that branch's feature list. Returns ``(-1, [])`` when
        no branch carries symbol columns.
        """
        for bi, base_names in enumerate(self._branch_base_names):
            pos = [k for k, bn in enumerate(base_names) if bn.startswith("symbol")]
            if pos:
                return bi, pos
        return -1, []

