from typing import Dict, Union, List

import pandas as pd
import numpy as np
from pathlib import Path

from .return_calc import ReturnCalculator


class ReturnMoveCalculator(ReturnCalculator):
    def __init__(
        self,
        prediction_horizon_steps: List[int],
        prediction_horizon_seconds: List[int],
        classification_thresholds: List[List[float]],
        num_classes: int,
        reduce_every_x_ms: int,
        subsampler_folder: Path,
    ):
        assert num_classes >= 3, "Number of classes must be at least 3 for classification targets."
        assert num_classes % 2 == 1, "Number of classes must be odd for classification targets."
        
        self._classification_thresholds = []
        for ths in classification_thresholds:
            ths = sorted(ths)
            assert ths[0] != 0, "Threshold must not contain 0."
            assert 2*len(ths) + 1 == num_classes, \
                f"Number of thresholds must be {(num_classes - 1) // 2} for {num_classes} classes."
            self._classification_thresholds.append(
                [-th for th in reversed(ths)] + ths
            )

        super().__init__(
            prediction_horizon_steps=prediction_horizon_steps,
            prediction_horizon_seconds=prediction_horizon_seconds,
            reduce_every_x_ms=reduce_every_x_ms,
            subsampler_folder=subsampler_folder,
        )

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        return_targets = super().compute_targets(seq)
        return_targets = return_targets.dropna()
        
        assert len(return_targets.columns) == len(self._classification_thresholds), \
            "Number of return targets must match number of classification thresholds."

        targets = []
        for column, ths in zip(return_targets.columns, self._classification_thresholds):
            targets.append(np.digitize(return_targets[column], ths, right=False))

        targets = np.column_stack(targets)
        columns = [f"{column}_classification" for column in return_targets.columns]
        targets = pd.DataFrame(
            targets, 
            index=return_targets.index,
            columns=columns
        )

        return targets.dropna().astype("int")
