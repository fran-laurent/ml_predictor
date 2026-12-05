from typing import List

import numpy as np


def pad_samples(samples: List[dict]):
    max_length = max([len(sample["seq"]) for sample in samples])
    # Pad sequences to the maximum length
    for sample in samples:
        seq_len = len(sample["seq"])
        mask = [1]*seq_len + [0]*(max_length - seq_len)
        sample["mask"] = np.array(mask, dtype=np.float32)
        if seq_len < max_length:
            # assert sample["is_sequential"], f"Sample is new sequence but length {seq_len} is less than window length {max_length}" 
            pad_size = max_length - seq_len
            sample["seq"] = np.concatenate([sample["seq"], np.zeros((pad_size, sample["seq"].shape[1]))])
            pad_shape = list(sample["targets"].shape)
            pad_shape[0] = pad_size
            sample["targets"] = np.concatenate([sample["targets"], np.zeros(pad_shape)])
    
    return samples