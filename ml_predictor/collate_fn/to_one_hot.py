from typing import List

import torch
import numpy as np


def to_one_hot(samples: List[dict], num_classes: int) -> List[dict]:
    for sample in samples:
        targets = sample["targets"]
        one_hot_targets = []
        for tgt_idx in range(targets.shape[1]):
            class_idx = targets[:, tgt_idx]
            one_hot_targets.append(torch.nn.functional.one_hot(
                torch.tensor(class_idx), num_classes=num_classes
            ))

        sample["targets"] = torch.stack(one_hot_targets, dim=1).cpu().numpy() # shape: (batch_size, num_classes, num_targets)
    
    return samples
