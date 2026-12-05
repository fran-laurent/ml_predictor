from copy import deepcopy

import torch

from .random_offset import RandomOffsetSampler

__all__ = [
    "get_train_data_sampler",
]

def get_train_data_sampler(
    dataset,
    validation_dates,
    test_dates,
    sampler_cfg,
    sample_offset,
    create_view,
    collate_fn
):
    sampler_cfg = deepcopy(sampler_cfg) # avoid modifying the original config
    name = sampler_cfg.pop("name")
    match name:
        case "torch_loader":
            return torch.utils.data.DataLoader(
                dataset,
                batch_size=sampler_cfg["batch_size"],
                shuffle=sampler_cfg["shuffle"],
                collate_fn=collate_fn,
            )
        case "random_offset":
            return RandomOffsetSampler(
                dataset=dataset,
                validation_dates=validation_dates,
                test_dates=test_dates,
                sample_offset=sample_offset,
                create_view=create_view,
                collate_fn=collate_fn,
                **sampler_cfg
            )
        case _:
            raise ValueError(f"Unknown sampler name: {name}")
        