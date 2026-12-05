# Vendored from MMGilly @ 08265bff+M1/M2 — ml/encoder/normalization.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""
In-network normalization layers and a factory to build them by name.
"""

from typing import Optional

from torch import nn


class RelativeAmplitudeNorm(nn.Module):
    """
    Centers the input features without scaling or learnable parameters.
    Ideal for pre-transformed (Symlog/Rank-Gauss) financial features.
    """
    def __init__(self, dim=-1):
        super().__init__()
        self.dim = dim

    def forward(self, x):
        # x is assumed to be (Batch, Seq, Features) or (Batch, Features)
        # We subtract the mean across the 'Features' dimension
        return x - x.mean(dim=-1, keepdim=True)


def _auto_group_norm_groups(num_features: int, max_groups: int = 32) -> int:
    if num_features <= 1:
        return 1
    for g in (32, 16, 8, 4, 2):
        if g <= max_groups and num_features % g == 0:
            return g
    return 1


def make_normalization(name: Optional[str], num_features: int, has_parameters=True) -> nn.Module:
    """Build a normalization layer for a 2-D input of shape (batch, num_features).

    Supported names: "none"/None, "layer_norm", "batch_norm", "group_norm".
    For "group_norm" the number of groups is auto-selected as the largest
    divisor of `num_features` in {32, 16, 8, 4, 2}, falling back to 1.
    """
    key = (name or "none").lower()
    if key in ("none", "identity", ""):
        return nn.Identity()
    if key in ("layer_norm", "layernorm"):
        return nn.LayerNorm(num_features, elementwise_affine=has_parameters)
    if key in ("batch_norm", "batchnorm", "batch_norm_1d"):
        return nn.BatchNorm1d(num_features, affine=has_parameters)
    if key in ("center",):
        return RelativeAmplitudeNorm(num_features)
    # if key in ("group_norm", "groupnorm"):
    #     return nn.GroupNorm(_auto_group_norm_groups(num_features), num_features)
    raise ValueError(
        f"Unknown normalization '{name}'. "
        f"Expected one of: none, layer_norm, batch_norm, group_norm."
    )
