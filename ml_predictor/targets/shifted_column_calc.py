from typing import Dict, Union, List
import math

import pandas as pd

from ml_predictor.targets.base_calc import TargetCalculator


class ShiftedColumnCalculator(TargetCalculator):

    def __init__(
        self,
        reduce_every_x_ms: int, # in ms
        subsampler_folder: int,
        shift_column_mapping: Dict[int, List[str]],
    ):
        super().__init__(
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder
        )
        self._shift_column_mapping = shift_column_mapping

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        seq = seq['seq']

        targets = pd.DataFrame(index=seq.index)
        for shift, columns in self._shift_column_mapping.items():
            assert isinstance(shift, str), "Shift must be a string"
            shift = int(shift)
            assert shift > 0, "Shift must be positive"

            # Convert shift from seconds to rows
            rows_to_shift = math.ceil(shift / self._input_interval)

            shifted_df = seq[columns].shift(-rows_to_shift)
            new_column_names = {col: f"{col}_shifted_{rows_to_shift}_rows" for col in columns}
            shifted_df.rename(columns=new_column_names, inplace=True)
            targets = pd.concat([targets, shifted_df], axis=1)
        
        return targets