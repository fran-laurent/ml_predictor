# Vendored from MMGilly @ 08265bff+M1/M2 — ml/encoder/ffn.py
# Only local edit: imports rewritten to package-relative (from .x import y).
# Re-sync: diff against that path in MMGilly, ignoring the import lines.
"""Feed-forward (MLP) encoder.

A stack of Linear + Norm + Activation + Dropout blocks, optionally preceded by
an input normalization layer.
"""

from typing import Dict, Optional, Sequence, Tuple, Union

import torch
from torch import nn

from .normalization import make_normalization


class FFNEncoder(nn.Module):
    """Standalone MLP encoder. No hooks — just Linear+Norm+Act+Dropout blocks."""

    activation_map = {
        "relu": nn.ReLU,
        "tanh": nn.Tanh,
        "sigmoid": nn.Sigmoid,
        "softmax": nn.Softmax,
        "leaky_relu": nn.LeakyReLU,
        "gelu": nn.GELU,
        "none": nn.Identity,
    }

    def __init__(
        self,
        input_dim: int,
        hidden_sizes: Sequence[int],
        dropout: Sequence[float],
        nn_normalization: str = "none",
        hidden_activation: str = "relu",
        device: Union[str, int, torch.device] = "cpu",
        normalize_input: bool = False,
    ):
        super().__init__()
        if not hidden_sizes or len(hidden_sizes) == 0: # For tkorscript, self.model has to be assigned
            self.model = nn.Identity()
            self.output_dim = input_dim
            return

        layers = []
        dims = [input_dim] + [int(h) for h in hidden_sizes]
        if normalize_input:
            input_norm = make_normalization(nn_normalization, input_dim, has_parameters=False)
            if not isinstance(input_norm, nn.Identity):
                layers.append(input_norm)

        for i in range(len(dims) - 1):
            layers.append(nn.Linear(dims[i], dims[i+1], device=device))
            norm = make_normalization(nn_normalization, dims[i+1])
            if not isinstance(norm, nn.Identity):
                layers.append(norm)
            layers.append(self.activation_map[hidden_activation]())
            if dropout and i < len(dropout):
                layers.append(nn.Dropout(p=dropout[i]))

        self.model = nn.Sequential(*layers)
        self.output_dim = int(hidden_sizes[-1])

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Optional[Dict[str, torch.Tensor]]]:
        # Acts on the feature (last) axis only, so (B, F) and (B, T, F) both work.
        # Callers are responsible for the rank they hand in.
        return self.model(obs), state
