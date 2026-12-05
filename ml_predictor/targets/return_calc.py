from typing import Dict, Union, List
from pathlib import Path

import pandas as pd
import numpy as np

from ml_predictor.targets.base_calc import TargetCalculator


class ReturnCalculator(TargetCalculator):

    def __init__(
        self,
        prediction_horizon_steps: List[int],
        prediction_horizon_seconds: List[int],
        reduce_every_x_ms: int,
        subsampler_folder: Path
    ):
        super().__init__(
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder
        )

        if str(subsampler_folder) == "event_based":
            self._horizon_x = prediction_horizon_steps
        elif str(subsampler_folder).startswith("step_size"):
            self._prediction_horizon = prediction_horizon_seconds

            self._horizon_x = []  # First n_steps is the horizon / subsampling period
            for hz in self._prediction_horizon:
                if hz == 0:
                    n_step = 0.0
                else:
                    n_step = hz / self._input_interval - 1

                assert (
                    n_step.is_integer()
                ), "Prediction horizon must be a multiple of the previous one"
                n_step = int(n_step)
                assert n_step >= 0
                assert n_step not in self._horizon_x
                self._horizon_x.append(n_step)
        else:
            raise ValueError(f"Unknown subsampler folder: {subsampler_folder}")

    def _compute_target_per_row(
        self,
        x: pd.Series,
        price_df: pd.DataFrame,
        prediction_horizon: pd.Timedelta
    ):
        """
        x: pd.Series
            A row of the input DF
        prediction_horizon: pd.Timedelta
            The prediction horizon
        """
        time = x.name
        prediction_time = time + prediction_horizon
        if prediction_time in price_df.index:
            return (
                price_df.midprice.loc[prediction_time] / price_df.midprice.loc[time] - 1
            )
        else:
            return np.nan

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        price_df = seq["price"]

        ln_return = (
            price_df.midprice.apply(np.log)
            .diff()
            .shift(
                -1
            )  # compute log returns, shift first return (so that it is at the 'current' timestamp)
            .dropna()  # fill NaN with 0 for rollig sum
            .rename("ln_return")
        )

        all_horizons = []
        # rows_to_remove = pd.Series(np.ones(len(price_df), dtype=bool), index=price_df.index)
        # rows_to_remove = rows_to_remove.iloc[:-1]
        # We sum the log returns using the previous "horizon" log return
        for n_steps in self._horizon_x:
            if n_steps == 0: # 0 means no rolling sum
                h_ln_returns = ln_return.copy()
            else:
                h_ln_returns = (
                    ln_return.rolling(window=n_steps+1)
                    .sum()
                    .shift(-n_steps)
                    .rename(f"return_sum_{n_steps}_steps")
                )
            
            # convert to bps, using the taylor series approximation
            # if the return (p_t / p_{t-1} - 1) is small
            all_horizons.append(h_ln_returns * 10000)

            # computing consecutive returns to remove
            # h_ln_returns_consecutive = h_ln_returns == h_ln_returns.shift(1)
            # rows_to_remove = np.logical_and(rows_to_remove, h_ln_returns_consecutive)

        targets = pd.concat(all_horizons, axis=1)

        # return targets[~rows_to_remove]
        return targets