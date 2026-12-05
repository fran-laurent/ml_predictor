from typing import Dict, Union, List
from math import ceil

import pandas as pd
import numpy as np

from ml_predictor.targets.base_calc import TargetCalculator


class PriceMoveCalculator(TargetCalculator):

    def __init__(
        self,
        num_classes: int,
        classification_horizon_and_thresholds: Dict[float, List[float]],
        reduce_every_x_ms: int,
        subsampler_folder: int
    ):  
        assert num_classes >= 3, "Number of classes must be at least 3 for classification targets."
        assert num_classes % 2 == 1, "Number of classes must be odd for classification targets."

        super().__init__(
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder
        )
        self._classification_horizon_and_thresholds = {}

        for second, thresholds in classification_horizon_and_thresholds.items():
            assert 2*len(thresholds)+1 == num_classes, \
                f"Number of thresholds must be {(num_classes - 1) // 2} for {num_classes} classes."
            assert sorted(thresholds) == thresholds, \
                "Thresholds must be sorted in ascending order."
            
            self._classification_horizon_and_thresholds[second] = [ -th for th in reversed(thresholds)] + thresholds

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        price_df = seq["price"]

        targets = pd.DataFrame(index=price_df.index)
        for second, ths in self._classification_horizon_and_thresholds.items():
            shift_steps = ceil(second / self._input_interval)
            # compute price change in bps
            price_diff = 10000 * (price_df["midprice"] - price_df["midprice"].shift(-shift_steps)) / price_df["midprice"]
            price_diff = price_diff.dropna()
            price_diff[:] = np.digitize(price_diff, ths, right=False)
            new_column_name = {"midprice": f"mid_move_in_{second}s"}
            targets = pd.concat([targets, price_diff], axis=1)
            targets.rename(columns=new_column_name, inplace=True)

        return targets.dropna().astype("int")
    