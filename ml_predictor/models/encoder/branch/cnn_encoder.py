"""CNN encoder for order-book (``lob``) branches.

Takes the branch's flat, grid-ordered input ``(..., S*L*K)`` (see
``lob_layout.py``), views it as ``(N, S, L, K)`` with N = all leading dims
merged, and reduces it to ``(..., C)`` with three convolutions: no padding, the
activation after each. ``mode`` picks how the bid and ask sides are combined.

``interleave``: the sides of a level become adjacent rows
(bid_0, ask_0, bid_1, ask_1, ...) of a single-channel image::

    (N, 1, S*L, K)  -conv1 (1, K)----------------->  (N, C, S*L, 1)  one row per (level, side)
                    -conv2 (S, 1), stride (S, 1)-->  (N, C, L, 1)    one row per level
                    -conv3 (L, 1)----------------->  (N, C, 1, 1)

``paired``: the sides are the input channels, so conv1 combines them at once.
That is the same map as a (2, K) kernel with stride 2 over the interleaved
rows, with the weights laid out differently::

    (N, S, L, K)    -conv1 (1, K)----------------->  (N, C, L, 1)          one row per level
                    [one zero row if L is odd]---->  (N, C, L + 1, 1)
                    -conv2 (2, 1), stride (2, 1)-->  (N, C, ceil(L/2), 1)  one row per pair of levels
                    -conv3 (ceil(L/2), 1)--------->  (N, C, 1, 1)

An optional ``normalization`` (layer_norm or center) is applied to conv3's C
outputs before their activation, the Linear -> Norm -> Act order of the FFN
branches. Without it the default conv init shrinks the signal at every layer,
so the CNN's outputs sit far below the scale of normalized branches.

Python 3.8 compatible (see ``__init__.py``).
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

import torch
import torch.nn as nn
import torch.nn.functional as F

from .lob_layout import LobGrid, LobLayout
from ..ffn import FFNEncoder
from ..normalization import make_normalization


_CNN_MODES = ("interleave", "paired")
_CNN_KEYS = ("mode", "channels", "activation", "normalization")
# No batch_norm: the CNN merges (B, T) into one batch, so batch statistics
# would pool across timesteps and leak the future into the past.
_CNN_NORMS = ("none", "layer_norm", "center")


class LobCNNEncoder(nn.Module):
    """Three-conv encoder over one order-book grid (see the module docstring).

    Meets the lob encoder contract (``lob_spec.py``): flat grid-ordered input
    ``(..., S*L*K)``, output ``(..., output_dim)`` with the leading dims kept,
    and ``output_dim == channels``. It has no memory, so ``state`` passes
    through unchanged.
    """

    def __init__(self, layout: LobLayout, mode: str, channels: int,
                 hidden_activation: str, device: Union[str, int, torch.device],
                 normalization: str = "none"):
        super().__init__()
        if mode not in _CNN_MODES:
            raise ValueError(
                f"LobCNNEncoder mode must be one of {_CNN_MODES}, got {mode!r}")
        if normalization not in _CNN_NORMS:
            raise ValueError(
                f"LobCNNEncoder normalization must be one of {_CNN_NORMS}, got {normalization!r}")
        if hidden_activation not in FFNEncoder.activation_map:
            raise ValueError(
                f"LobCNNEncoder hidden_activation {hidden_activation!r} is unknown; "
                f"available: {sorted(FFNEncoder.activation_map)}")
        S, L, K = layout.shape
        C = int(channels)
        self.grid = LobGrid(layout)
        self.n_sides: int = S
        self.levels: int = L
        self.n_features: int = K
        self.output_dim: int = C
        self._interleave: bool = mode == "interleave"

        if self._interleave:
            self.conv1 = nn.Conv2d(1, C, kernel_size=(1, K), device=device)
            self.conv2 = nn.Conv2d(C, C, kernel_size=(S, 1), stride=(S, 1), device=device)
            self._pad_odd: bool = False
            rows3 = L
        else:  # paired
            self.conv1 = nn.Conv2d(S, C, kernel_size=(1, K), device=device)
            # conv2 pairs the levels (0-1, 2-3, ...). With an odd L (e.g. the
            # 5-level tick book) one zero row keeps the last level, which the
            # stride would otherwise drop.
            self._pad_odd = (L % 2) == 1
            self.conv2 = nn.Conv2d(C, C, kernel_size=(2, 1), stride=(2, 1), device=device)
            rows3 = (L + 1) // 2
        self.conv3 = nn.Conv2d(C, C, kernel_size=(rows3, 1), device=device)
        self.out_norm = make_normalization(normalization, C)   # Identity for "none"
        self.activation = FFNEncoder.activation_map[hidden_activation]()

    def forward(self, obs: torch.Tensor,
                state: Optional[Dict[str, torch.Tensor]] = None
                ) -> Tuple[torch.Tensor, Optional[Dict[str, torch.Tensor]]]:
        # Conv2d takes (N, C, H, W) only: merge the leading dims ([B] in
        # non-sequence mode, [B, T] in sequence mode) into N, restore them at
        # the end. N is computed because reshape(-1, ...) fails on an empty batch.
        lead: List[int] = list(obs.shape[:-1])
        n = 1
        for d in lead:
            n = n * d
        g = self.grid(obs).reshape(n, self.n_sides, self.levels, self.n_features)

        h = g
        if self._interleave:
            # (n, S, L, K) -> (n, L, S, K) -> rows bid_0, ask_0, bid_1, ask_1, ...
            h = g.permute(0, 2, 1, 3).reshape(
                n, 1, self.n_sides * self.levels, self.n_features)

        h = self.activation(self.conv1(h))
        if self._pad_odd:                                   # paired mode, odd L
            h = F.pad(h, [0, 0, 0, 1])                      # [W_left, W_right, H_top, H_bottom]
        h = self.activation(self.conv2(h))
        h = self.conv3(h).reshape(n, self.output_dim)       # (n, C, 1, 1) -> (n, C)
        h = self.activation(self.out_norm(h))

        return h.reshape(lead + [self.output_dim]), state


@dataclass
class LobCnnParams:
    """Validated params of a ``lob.encoder`` block with ``type: cnn``.

    ``activation`` follows each conv; None (the default) uses the model's
    ``encoder_activation``, like the other branches. ``normalization`` is
    applied to conv3's outputs before their activation; None = none.
    """
    mode: str
    channels: int = 16
    activation: Optional[str] = None
    normalization: Optional[str] = None

    def __post_init__(self):
        # Plain python types: the values may come from OmegaConf.
        self.mode = str(self.mode)
        self.channels = int(self.channels)
        if self.mode not in _CNN_MODES:
            raise ValueError(f"lob.encoder.mode must be one of {_CNN_MODES}, got {self.mode!r}")
        if self.channels < 1:
            raise ValueError(f"lob.encoder.channels must be >= 1, got {self.channels}")
        if self.activation is not None:
            self.activation = str(self.activation)
            if self.activation not in FFNEncoder.activation_map:
                raise ValueError(
                    f"lob.encoder.activation must be one of "
                    f"{sorted(FFNEncoder.activation_map)}, got {self.activation!r}")
        if self.normalization is not None:
            self.normalization = str(self.normalization)
            if self.normalization not in _CNN_NORMS:
                raise ValueError(
                    f"lob.encoder.normalization must be one of {_CNN_NORMS} "
                    "(batch_norm would pool statistics across timesteps), "
                    f"got {self.normalization!r}")

    @classmethod
    def from_config(cls, cfg: Dict[str, Any]) -> "LobCnnParams":
        """From the ``encoder`` mapping, without its ``type`` key."""
        unknown = sorted(set(cfg) - set(_CNN_KEYS))
        if unknown:
            raise ValueError(f"lob.encoder (cnn) has unknown key(s) {unknown}; allowed: {list(_CNN_KEYS)}")
        if "mode" not in cfg:
            raise ValueError("lob.encoder (cnn) is missing required key 'mode'")
        return cls(**cfg)


def build_lob_cnn(layout: LobLayout, params: LobCnnParams,
                  hidden_activation: str,
                  device: Union[str, int, torch.device]) -> LobCNNEncoder:
    """Builder registered under type 'cnn' in lob_spec.LOB_ENCODERS. The
    branch's own ``activation`` wins over the model's ``hidden_activation``."""
    return LobCNNEncoder(layout, params.mode, params.channels,
                         params.activation or hidden_activation, device,
                         normalization=params.normalization or "none")
