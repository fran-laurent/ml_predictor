from typing import Dict, List, Union
from copy import deepcopy
from pathlib import Path

import pandas as pd

from ml_predictor.targets.base_calc import TargetCalculator


class TargetCalculatorFactory():

    @classmethod
    def _create_from_name(
        cls, 
        name: str,
        reduce_every_x_ms: int,
        subsampler_folder: Path,
        params: Dict[str, dict],
    ) -> TargetCalculator:
        match name:
            case 'return':
                from .return_calc import ReturnCalculator
                return ReturnCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'spread_bps':
                from .spread_return_calc import SpreadBpsCalculator
                return SpreadBpsCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'shifted_column':
                from .shifted_column_calc import ShiftedColumnCalculator
                return ShiftedColumnCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'price_move':
                from .price_move_calc import PriceMoveCalculator
                return PriceMoveCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'discounted_sum':
                from .discounted_sum_calc import DiscountedSumCalculator
                return DiscountedSumCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'discounted_ln_return_move':
                from .discounted_ln_return_move_calc import DiscountedLnReturnMoveCalculator
                return DiscountedLnReturnMoveCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case 'return_target_move':
                from .return_move_calc import ReturnMoveCalculator
                return ReturnMoveCalculator(
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_folder=subsampler_folder,
                    **params
                )
            case _:
                raise NotImplementedError
        
    @classmethod
    def create_target_calculators(
        cls, 
        reduce_every_x_ms: int,
        subsampler_folder: Path,
        target_calculator_cfg: Dict[str, dict],
    ) -> List[TargetCalculator]:
        calculators = []
        target_calculator_cfg = deepcopy(target_calculator_cfg)
        common_params = target_calculator_cfg.pop("common", {})
        for target in target_calculator_cfg["targets_to_run"]:
            params = target_calculator_cfg[target]
            params.update(common_params)
            calculators.append(cls._create_from_name(
                name=target, 
                reduce_every_x_ms=reduce_every_x_ms,
                subsampler_folder=subsampler_folder,
                params=params)
            )

        return calculators
    
    @classmethod
    def append_targets_inplace(
        cls, 
        seq: Dict[str, Union[str, pd.DataFrame]], 
        calculators: List[TargetCalculator]
    ):
        total_targets_df = pd.DataFrame()
        for calculator in calculators:
            targets_df = calculator.compute_targets(seq)
            total_targets_df = pd.concat([total_targets_df, targets_df], axis=1)
            
            # Update seq['targets'] incrementally so later calculators can access earlier results
            seq['targets'] = total_targets_df.dropna(axis=0)

        # Final update (though it should already be current from the loop)
        seq['targets'] = total_targets_df.dropna(axis=0)
