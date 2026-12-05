from typing import Dict, Union, List

import pandas as pd
import numpy as np

from .discounted_sum_calc import DiscountedSumCalculator
from .return_calc import ReturnCalculator


class DiscountedLnReturnMoveCalculator(DiscountedSumCalculator):

    def __init__(
        self,
        num_classes: int,
        classification_thresholds: List[List[float]],
        reduce_every_x_ms: int,
        subsampler_folder: int,
        gammas: list[float],
        normalize: bool,
        end_time: str,
        target_suffix: str,
    ):  
        assert num_classes >= 3, "Number of classes must be at least 3 for classification targets."
        assert num_classes % 2 == 1, "Number of classes must be odd for classification targets."
        assert len(classification_thresholds) == len(gammas), \
            f"Need one threshold list per gamma: got {len(classification_thresholds)} lists for {len(gammas)} gammas."

        self._num_classes = num_classes

        super().__init__(
            gammas=gammas,
            target_columns=["ln_return"],
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder,
            normalize=normalize,
            end_time=end_time,
            target_suffix=target_suffix,
        )
        self._set_return_calculator(
            reduce_every_x_ms, 
            subsampler_folder
        )

        # One symmetric threshold set per gamma, in the same order as `gammas`
        # (DiscountedSumCalculator emits one column per gamma in that order).
        self._classification_thresholds = []
        for ths in classification_thresholds:
            assert not isinstance(ths, (int, float)), \
                "classification_thresholds must be a list of lists (one per gamma), e.g. [[1], [1.22], [1.73]]."
            assert 2 * len(ths) + 1 == num_classes, \
                f"Number of thresholds must be {(num_classes - 1) // 2} for {num_classes} classes, got {list(ths)}."
            ths = sorted(ths)  # ascending
            assert ths[0] > 0, "Thresholds must be strictly positive (they are mirrored around 0)."
            self._classification_thresholds.append(
                [-th for th in reversed(ths)] + ths
            )

    def _set_return_calculator(
        self, 
        subsample_period, 
        ms_step_size
    ):
        # first set the targets for discounted sum
        self._return_calculator = ReturnCalculator(
            prediction_horizon_steps=[0], 
            prediction_horizon_seconds=[0],
            reduce_every_x_ms=subsample_period, 
            subsampler_folder=ms_step_size,
        )

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        return_targets = self._return_calculator.compute_targets(seq)
        return_targets = return_targets.dropna()
        discounted_sum_targets = super().compute_targets({"targets": return_targets})
        # discounted_sum_targets = return_targets
        assert len(discounted_sum_targets.columns) == len(self._classification_thresholds), \
            "Number of discounted sum targets must match number of classification thresholds."
        
        targets = []
        for column, ths in zip(discounted_sum_targets.columns, self._classification_thresholds):
            targets.append(np.digitize(discounted_sum_targets[column], ths, right=False))
        
        targets = np.column_stack(targets)
        columns = [f"{column}_classification" for column in discounted_sum_targets.columns]
        targets = pd.DataFrame(
            targets, 
            index=discounted_sum_targets.index,
            columns=columns
        )

        return targets.dropna().astype("int")
    