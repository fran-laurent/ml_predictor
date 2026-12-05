from typing import Tuple
import os
import logging

import pandas as pd
import matplotlib.pyplot as plt


def line_plot_alphas(args: Tuple):
    """
    Plots the alphas for a single batch and saves the plots to the analysis directory.
    It is implemented as a closure to capture required augments to allow parallel processing.
    """
    alpha_names, _, batch, split_dir = args
    assert batch["targets"].shape[0] == 1, "Batch size must be 1 for data analysis."
    alphas_df = pd.DataFrame(
        batch["seq"][0].cpu().numpy(),
        columns=alpha_names
    )
    date = batch["date"][0]
    symbol = batch["symbol"][0]
    plot_path = split_dir/f"{symbol}/{date}"
    os.makedirs(plot_path, exist_ok=True)
    alpha_names = list(alphas_df.columns)
    logging.info(f'Plotting alphas for {symbol} on {date}')
    for alpha_name in alpha_names:
        plt.figure(figsize=(10, 15))
        plt.suptitle(alpha_name)

        # Plot alphas
        plt.subplot(2, 1, 1)
        plt.plot(alphas_df[alpha_name], color='r', label='alpha values')
        plt.legend()

        # Plot density
        plt.subplot(2, 1, 2)
        plt.hist(alphas_df[alpha_name], bins=100, density=True, color='g', label='histogram')

        plt.savefig(plot_path/f'{alpha_name}.png')
        plt.close()
