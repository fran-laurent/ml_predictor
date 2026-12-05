from typing import Tuple
import os
import logging

import matplotlib.pyplot as plt


def plot_target_distribution(args: Tuple):
    _, target_names, batch, split_dir = args
    assert batch["targets"].shape[0] == 1, "Batch size must be 1 for data analysis."

    date = batch["date"][0]
    symbol = batch["symbol"][0]
    targets = batch["targets"][0]
    plot_path = split_dir/f"{symbol}/{date}"
    os.makedirs(plot_path, exist_ok=True)
    logging.info(f'Plotting targets distribution for {symbol} on {date}')
    for idx, target_name in enumerate(target_names):
        plt.figure(figsize=(10, 6))
        plt.title(f"Target Distribution for {target_name}")
        plt.bar(["down", "no change", "up"], targets[:, idx].sum(dim=0)/len(targets))
        plt.ylabel("Probability")
        plt.grid()
        plt.savefig(plot_path / f"{target_name}_distribution.png")
        plt.close()
