"""Encoder backbones for the sequence models.

Each encoder wraps one backbone (LSTM / RTU / xLSTM / branched) behind a uniform
interface (see ``BaseEncoder``) and owns its hidden-state reset semantics.
Use ``build_encoder`` to construct one from a ``model_type`` string.


**Python 3.8 constraint.** The branched encoder (``branch`` sub-package) and
``encoders`` must stay importable from Python 3.8, which executes this file on
the way in. So this
module — and everything it imports at module level — must stay parseable under
3.8: no ``match``, no 3.9+ syntax. Backbone imports below are deliberately lazy
so that a 3.11-only dependency (xLSTM) is only touched when selected.
``models/__init__.py`` and ``branch/__init__.py`` carry the same
constraint for the same reason.
"""
from .base_encoder import BaseEncoder

__all__ = ["BaseEncoder", "build_encoder"]


def build_encoder(
    model_type: str,
    input_size: int,
    hidden_size: int,
    num_layers: int,
    dropout: float,
    **rnn_kwargs,
) -> BaseEncoder:
    if model_type == "lstm":
        from .lstm_encoder import LSTMEncoder
        encoder_cls = LSTMEncoder
    # gru is intentionally unsupported (kept parity with the previous design)
    elif model_type == "rtu":
        from .rtu_encoder import RTUEncoder
        encoder_cls = RTUEncoder
    elif model_type == "xlstm":
        from .xlstm_encoder import XLSTMEncoder
        encoder_cls = XLSTMEncoder
    elif model_type == "branched":
        # Per-branch alpha encoder. Needs `alpha_names` in
        # rnn_kwargs — it routes columns by name, not position.
        from .branch.branched import BranchedEncoder
        encoder_cls = BranchedEncoder
    else:
        raise ValueError(f"Unsupported model type: {model_type}")

    return encoder_cls(
        input_size=input_size,
        hidden_size=hidden_size,
        num_layers=num_layers,
        dropout=dropout,
        **rnn_kwargs,
    )
