from typing import Dict, Union, List

import pandas as pd
import numpy as np

from ml_predictor.targets.base_calc import TargetCalculator


class SpreadBpsCalculator(TargetCalculator):

    def __init__(
        self,
        prediction_horizon_seconds: List[int],
        reduce_every_x_ms: int,
        subsampler_folder: int,
    ):
        super().__init__(
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder
        )

        # self._prediction_horizon = [
        #     pd.Timedelta(seconds=dt) for dt in prediction_horizon_seconds
        # ]

        self._prediction_horizon = prediction_horizon_seconds
        #     pd.Timedelta(seconds=dt) for dt in prediction_horizon_seconds

        self._horizon_x = list()  # First n_steps is the horizon / subsampling period
        for idx in range(len(self._prediction_horizon)):
            n_step = self._prediction_horizon[idx] / self._input_interval
            assert (
                n_step.is_integer()
            ), "Prediction horizon must be a multiple of the previous one"
            self._horizon_x.append(int(n_step))

    def _compute_target_per_row(self, x: pd.Series, price_df: pd.DataFrame):
        prediction_time = x.name + self._prediction_horizon
        if prediction_time in price_df.index:
            spread = (
                price_df.askprice.loc[prediction_time]
                - price_df.bidprice.loc[prediction_time]
            )
            return spread / price_df.midprice.loc[prediction_time]
        else:
            return np.nan

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]):
        price_df = seq["price"]
        spread = (price_df.askprice - price_df.bidprice) / price_df.midprice

        all_horizons = list()
        # We sum the log returns using the previous "horizon" log return
        for idx, n_steps in enumerate(self._horizon_x):
            h_spread_bps = spread.shift(-n_steps).rename(
                f"spread_bps_{self._prediction_horizon[idx]}s"
            )
            all_horizons.append(h_spread_bps * 1000)  # scale = .1 bps

        targets = pd.concat(all_horizons, axis=1)

        return targets
