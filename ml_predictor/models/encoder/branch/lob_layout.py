
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
from torch import nn

DEFAULT_SIDES = ("bid", "ask")
DEFAULT_NAME_FORMAT = "{feature}_{side}_{level}"
_LAYOUT_KEYS = ("features", "levels", "sides", "name_format")


@dataclass
class LobLayout:
    """Column layout of an order-book branch: sides x levels x features."""
    features: List[str]
    levels: int
    sides: List[str] = field(default_factory=lambda: list(DEFAULT_SIDES))
    name_format: str = DEFAULT_NAME_FORMAT

    def __post_init__(self):
        # Config values may arrive as OmegaConf ListConfig; keep plain python
        # so the layout never drags hydra types into a pickled model.
        self.features = [str(f) for f in self.features]
        self.sides = [str(s) for s in self.sides]
        self.levels = int(self.levels)
        self.name_format = str(self.name_format)

        if not self.features:
            raise ValueError("lob_layout.features must not be empty")
        if not self.sides:
            raise ValueError("lob_layout.sides must not be empty")
        if self.levels < 1:
            raise ValueError(f"lob_layout.levels must be >= 1, got {self.levels}")
        for what, values in (("features", self.features), ("sides", self.sides)):
            if len(set(values)) != len(values):
                raise ValueError(f"lob_layout.{what} has duplicates: {values}")
        for placeholder in ("{feature}", "{side}", "{level}"):
            if placeholder not in self.name_format:
                raise ValueError(
                    f"lob_layout.name_format {self.name_format!r} must contain "
                    f"{placeholder}"
                )
        names = self.column_names()
        if len(set(names)) != len(names):
            raise ValueError(
                f"lob_layout.name_format {self.name_format!r} produces "
                "colliding column names"
            )

    @classmethod
    def from_config(cls, cfg: Any) -> Optional["LobLayout"]:
        """Build from a branch-design mapping; ``None`` passes through."""
        if cfg is None or isinstance(cfg, LobLayout):
            return cfg
        if not hasattr(cfg, "items"):
            raise ValueError(
                f"lob_layout must be a mapping, got {type(cfg).__name__}"
            )
        cfg = dict(cfg.items())
        unknown = sorted(set(cfg) - set(_LAYOUT_KEYS))
        if unknown:
            raise ValueError(
                f"lob_layout has unknown key(s) {unknown}; allowed: "
                f"{list(_LAYOUT_KEYS)}"
            )
        missing = [k for k in ("features", "levels") if k not in cfg]
        if missing:
            raise ValueError(f"lob_layout is missing required key(s) {missing}")
        return cls(**cfg)

    @property
    def shape(self) -> Tuple[int, int, int]:
        """``(sides, levels, features)``."""
        return len(self.sides), self.levels, len(self.features)

    @property
    def size(self) -> int:
        s, l, k = self.shape
        return s * l * k

    def column_name(self, side: str, level: int, feature: str) -> str:
        return self.name_format.format(feature=feature, side=side, level=level)

    def column_names(self) -> List[str]:
        """Expected base names in grid order: side, then level, then feature."""
        return [
            self.column_name(side, level, feature)
            for side in self.sides
            for level in range(self.levels)
            for feature in self.features
        ]

    def order(self, base_names: Sequence[str], branch_name: str = "") -> List[int]:
        """Positions in ``base_names`` that put the branch in grid order.

        ``base_names`` are the branch's asset-stripped column names in their
        current order. Raises unless they are exactly the layout's columns,
        each once: a silent mismatch would feed the wrong indicator to a
        weight-shared filter.
        """
        label = f"branch {branch_name!r}" if branch_name else "branch"
        base_names = list(base_names)
        position: Dict[str, int] = {}
        duplicates: List[str] = []
        for k, name in enumerate(base_names):
            if name in position:
                duplicates.append(name)
            position[name] = k
        if duplicates:
            raise ValueError(
                f"{label} has lob_layout but holds duplicate column names "
                f"{sorted(set(duplicates))[:10]}. A grid branch must hold a "
                "single asset: give it one asset per asset_groups entry, and "
                "do not set cross_asset."
            )

        expected = self.column_names()
        missing = [n for n in expected if n not in position]
        unexpected = sorted(set(base_names) - set(expected))
        if missing or unexpected:
            raise ValueError(
                f"{label} columns do not match its lob_layout "
                f"(shape {self.shape}, {self.size} columns; branch has "
                f"{len(base_names)}). Missing {len(missing)}: {missing[:10]}. "
                f"Unexpected {len(unexpected)}: {unexpected[:10]}. Narrow the "
                "branch prefixes or fix lob_layout."
            )
        return [position[n] for n in expected]


class LobGrid(nn.Module):
    """Reshape a grid-ordered branch input ``(..., S*L*K)`` -> ``(..., S, L, K)``.

    Leading dims are kept, so it works for flat ``(B, F)`` and sequence
    ``(B, T, F)`` inputs alike. Pure view: no parameters.
    """

    def __init__(self, layout: LobLayout):
        super().__init__()
        n_sides, levels, n_features = layout.shape
        self.n_sides: int = n_sides
        self.levels: int = levels
        self.n_features: int = n_features
        self.size: int = layout.size

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # Note: branch mapping sort side is the outer loop, then level, then feature
        # x:      (B, T, S*L*K)
        # lead:   [B, T]                   # x.shape[:-1]
        # result: (B, T, S, L, K)          # lead + [S, L, K]
        if x.shape[-1] != self.size:
            raise ValueError(
                "LobGrid: last dim " + str(x.shape[-1]) + " != layout size "
                + str(self.size)
            )
        lead: List[int] = list(x.shape[:-1])
        return x.reshape(lead + [self.n_sides, self.levels, self.n_features])
