from typing import List

import torch


def move_to_device(
    samples: List[dict],
    device: torch.device,
):
    # Move data to the specified device
    samples["seq"] = samples["seq"].to(torch.float32).to(device)
    samples["targets"] = samples["targets"].to(torch.float32).to(device)
    samples["mask"] = samples["mask"].to(device)
    
    return samples
