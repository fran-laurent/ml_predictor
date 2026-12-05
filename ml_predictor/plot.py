from pathlib import Path
import os
from typing import Optional
import pandas as pd
import matplotlib.pyplot as plt

def main():
    symbols_to_plot = ['NVDA']
    dates_to_plot = None
    sub_sample = 5
    step_size = 1
    start_point = 0
    what_to_plot = "target"

    _plot(what_to_plot, symbols_to_plot, dates_to_plot, sub_sample, step_size, start_point)

def _plot(
    what_to_plot: str,
    symbols_to_plot: list[str], 
    dates_to_plot: Optional[list[str]], 
    sub_sample: int, 
    step_size: int,
    start_point: int
):
    if what_to_plot == "alpha":
        _plot_alphas(symbols_to_plot, dates_to_plot, sub_sample, step_size, start_point)
    elif what_to_plot == "target":
        _plot_target(symbols_to_plot, dates_to_plot, sub_sample, step_size, start_point)

def _plot_alphas(
    symbols_to_plot: list[str], 
    dates_to_plot: Optional[list[str]], 
    sub_sample: int, 
    step_size: int,
    start_point: int
):
    for symbol in symbols_to_plot:
        # open the data folder
        _, date_folders, _ = next(os.walk(f"market_data/{symbol}"))
        date_folders = set(date_folders)
        if dates_to_plot is None:
            dates_to_plot = date_folders
        else:
            dates_to_plot = set(dates_to_plot)
            assert dates_to_plot <= date_folders

        for date in dates_to_plot:
            # open the alpha files
            alphas = pd.read_feather(f"market_data/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}/alphas/{start_point}.feather")
            alphas = alphas.set_index('lastUpdated')
            os.makedirs(f"alpha_description/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}", exist_ok=True)
            alphas.describe().to_csv(f"alpha_description/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}/{start_point}.csv")
        
def _plot_target(
    symbols_to_plot: list[str], 
    dates_to_plot: Optional[list[str]], 
    sub_sample: int, 
    step_size: int,
    start_point: int
):
    for symbol in symbols_to_plot:
        # open the data folder
        _, date_folders, _ = next(os.walk(f"market_data/{symbol}"))
        date_folders = set(date_folders)
        if dates_to_plot is None:
            dates_to_plot = date_folders
        else:
            dates_to_plot = set(dates_to_plot)
            assert dates_to_plot <= date_folders

        for date in dates_to_plot:
            # open the alpha files
            targets = pd.read_feather(f"market_data/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}/targets/{start_point}.feather")
            targets.plot()
            os.makedirs(f"target_plot/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}", exist_ok=True)
            plt.savefig(f"target_plot/{symbol}/{date}/sub_sample_{sub_sample}/step_size_{step_size}/{start_point}.png")
            plt.close()

if __name__ == "__main__":
    main()

            

