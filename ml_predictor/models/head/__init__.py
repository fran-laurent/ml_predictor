"""Prediction heads for the sequence models.

A head maps the encoder output to per-target predictions. Use ``build_head``
to construct one from the head type (``classification`` / ``regression``)."""
from typing import Optional

from ml_predictor.models.head.base_head import BaseHead

__all__ = ["BaseHead", "build_head"]


def build_head(
    head_type: str,
    input_dim: int,
    num_targets: int,
    num_classes: Optional[int] = None,
) -> BaseHead:
    match head_type:
        case "classification" | "regression":
            from ml_predictor.models.head.single_head import SingleHead
            return SingleHead(
                input_dim=input_dim,
                num_targets=num_targets,
                head_type=head_type,
                num_classes=num_classes,
            )
        case _:
            raise ValueError(f"Unsupported head type: {head_type}")
