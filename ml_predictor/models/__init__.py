"""Model construction.

MMGilly imports the vendored branched encoder out of ``models.encoder`` and it
runs Python 3.8, which executes this file on the way in. So this module must
stay parseable and importable under 3.8: no ``match``, and the SL-only deps
(``utils``, ``prediction_model_wrapper``) are imported inside ``create_model``
rather than at module level."""

from copy import deepcopy
from pathlib import Path

import torch
from torch import nn


__all__ = ["create_model"]


def create_model(
    input_size: int, 
    num_targets: int, 
    model_cfg: dict, 
    device: "torch.device",
    alpha_names: list = None,
) -> "PredictionModelWrapper":
    # Imported here, not at module level: this module must stay importable
    # under Python 3.8 (MMGilly consumes models.encoder), and the wrapper uses
    # a match statement.
    from .prediction_model_wrapper import PredictionModelWrapper

    model_cfg = deepcopy(model_cfg)
    loss_fn_cfg = model_cfg.pop("loss_fn_cfg")
    warm_start = model_cfg.pop("warm_start")
    sub_seq_len = model_cfg.pop("sub_seq_len")

    model = _create_from_model_name(
        **model_cfg, 
        input_size=input_size,
        num_targets=num_targets,
        alpha_names=alpha_names,
    )

    if warm_start is not None:
        checkpoint_path = Path(warm_start)
        model.load_state_dict(torch.load(checkpoint_path, map_location=device))

    return PredictionModelWrapper(
        model=model,
        sub_seq_len=sub_seq_len,
        loss_fn_cfg=loss_fn_cfg
    ).to(device)

def _create_from_model_name(name: str, **kwargs) -> nn.Module:
    if name == 'rnn_model':
        from .rnn.rnn_model import RNNModel
        model = RNNModel(**kwargs)
    else:
        raise ValueError(f"Unknown model name: {name}")

    return model