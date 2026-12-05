from typing import Dict, List
from pathlib import Path
import os

from torch.utils.data import DataLoader
import pandas as pd


def describe_targets(
    data_loaders: Dict[str, DataLoader], 
    alpha_names: List[str],
    target_names: List[str],
    analysis_dir: Path, 
    percentiles: List[float]
) -> None:
    with open(analysis_dir/"target_description.txt", "w") as f:
        for split, loader in data_loaders.items():
            f.write(f"===================={split}====================\n")
            for batch in loader:
                assert batch["targets"].shape[0] == 1, "Batch size must be 1 for data analysis."

                seq_df = pd.DataFrame(batch["targets"][0].cpu().numpy(), columns=target_names)
                description = seq_df.describe(percentiles=percentiles)
                date = batch["date"][0]
                symbol = batch["symbol"][0]
                f.write(f"Description of {symbol} on {date}:\n")
                f.write(str(description))
                f.write("\n\n")