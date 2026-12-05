from typing import Dict, List, Any
import random
from pathlib import Path

import torch

from ml_predictor.dataset.prediction_dataset import PredictionDataset, PreloadedPredictionDataset
from ml_predictor.collate_fn import CollateFnSeq
from ml_predictor.dataset.sampler import get_train_data_sampler


def load_data(
    market_data_path: str,
    symbols: List[str],
    data_split: Dict[str, List[str]],
    tag: str,
    reduce_every_x_ms: int,
    subsampler_cfg: Dict[str, Any],
    preload_datasets: bool,
    columns: List[str],
    target_calculator_cfg: Dict[str, Any],
    sampler_cfg: Dict[str, Any],
    validation_batch_size: int,
    seq_lens_to_load: Dict[str, int],
    device: torch.device,
    **kwargs
) -> Dict[str, List[Dict]]:
    assert validation_batch_size >= 0, "validation_batch_size must be >= 0"
    data_loaders = {}

    input_size = None
    alpha_names = None
    target_names = None
    for split, dates in data_split.items():
        if preload_datasets:
            dataset = PreloadedPredictionDataset(
                symbols=symbols,
                tag=tag,
                dates=dates,
                reduce_every_x_ms=reduce_every_x_ms,
                subsampler_cfg=subsampler_cfg,
                columns=columns,
                market_data_path=Path(market_data_path),
                seq_len_to_load=seq_lens_to_load[split]
            )
        else:
            dataset = PredictionDataset(
                symbols=symbols,
                tag=tag,
                dates=dates,
                reduce_every_x_ms=reduce_every_x_ms,
                subsampler_cfg=subsampler_cfg,
                columns=columns,
                market_data_path=Path(market_data_path),
                seq_len_to_load=seq_lens_to_load[split]
            )

        # Get input size from the first dataset
        if input_size is None:
            input_size = dataset[0]["seq"].shape[1]
        else:
            # Verify that all datasets have the same input size
            assert (
                input_size == dataset[0]["seq"].shape[1]
            ), f"Input size mismatch: {input_size} != {dataset[0]['seq'].shape[1]}"

        if alpha_names is None:
            alpha_names = dataset.alpha_names
        else:
            # Verify that all datasets have the same alpha names
            assert (
                alpha_names == dataset.alpha_names
            ), f"Alpha names mismatch: {alpha_names} != {dataset.alpha_names}"
        
        if target_names is None:
            target_names = dataset.target_names
        else:
            # Verify that all datasets have the same target names
            assert (
                target_names == dataset.target_names
            ), f"Target names mismatch: {target_names} != {dataset.target_names}"
        
        collate_fn_seq = CollateFnSeq(
            target_calculator_cfg=target_calculator_cfg,
            device=device
        )
        match split:
            case "train":
                data_loaders[split] = get_train_data_sampler(
                    dataset,
                    validation_dates=data_split["validation"],
                    test_dates=data_split["test"],
                    sampler_cfg=sampler_cfg,
                    sample_offset=lambda max_int: random.randint(0, max_int), # max_int inclusive
                    create_view=preload_datasets,
                    collate_fn=collate_fn_seq
                )
            case "validation" | "test":
                if validation_batch_size == 0:
                    bz = len(data_split[split])
                else:
                    bz = validation_batch_size

                data_loaders[split] = torch.utils.data.DataLoader(
                    dataset,
                    batch_size=bz,
                    collate_fn=collate_fn_seq,
                    shuffle=False
                )

    return data_loaders, input_size, (alpha_names, target_names)
