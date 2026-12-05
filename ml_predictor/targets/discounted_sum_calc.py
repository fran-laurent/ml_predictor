from typing import Dict, Union, List

import pandas as pd
import numpy as np

from ml_predictor.targets.base_calc import TargetCalculator


class DiscountedSumCalculator(TargetCalculator):
    """
    Calculator for discounted sum of future targets.
    
    For target y_t at timestep t, computes discounted sum as:
    discounted_sum_t = y_t + γ * y_{t+1} + γ^2 * y_{t+2} + ... (until end of sequence)
    
    where γ (gamma) is the discount factor.
    
    This calculator takes already computed targets (e.g., returns) and creates 
    discounted sum targets with different discount factors.
    
    Optionally normalizes by the sum of discount factors to maintain scale:
    normalized_target_t = discounted_sum_t / (1 + γ + γ^2 + ... + γ^k)
    """

    def __init__(
        self,
        gammas: Union[float, List[float]],
        target_columns: List[str],
        reduce_every_x_ms: int,
        subsampler_folder: int,
        normalize: bool,
        end_time: str,
        target_suffix: str
    ):
        """
        Initialize the DiscountedSumCalculator.
        
        Args:
            gamma: Discount factor(s) (should be between 0 and 1). Can be a single float or list of floats.
            target_columns: List of target column names to compute discounted sum for (e.g., return columns)
            subsample_period: Subsample period in steps
            ms_step_size: Millisecond step size
            target_suffix: Suffix to append to target column names
            normalize: Whether to normalize by sum of discount factors (default: True)
        """
        super().__init__(
            reduce_every_x_ms=reduce_every_x_ms, 
            subsampler_folder=subsampler_folder
        )
        
        # Handle both single gamma and list of gammas
        if isinstance(gammas, (int, float)):
            self._gammas = [float(gammas)]
        else:
            self._gammas = list(gammas)
        
        # Validate all gamma values
        for g in self._gammas:
            if not 0 <= g <= 1:
                raise ValueError(f"All gamma values must be between 0 and 1, got: {g}")
        
        self._target_columns = target_columns
        self._target_suffix = target_suffix
        self._normalize = normalize
        self._end_time = end_time

    def _compute_discounted_sum(self, series: pd.Series, gamma: float) -> pd.Series:
        """
        Compute discounted sum of future values for a given series and gamma.
        
        For each position t, computes:
        result[t] = series[t] + gamma * series[t+1] + gamma^2 * series[t+2] + ...
        
        Optionally normalizes by the sum of discount factors to maintain scale.
        
        Args:
            series: Target time series
            gamma: Discount factor
            
        Returns:
            Series with discounted sum values (optionally normalized)
        """
        n = len(series)
        discounted_sum = np.full(n, np.nan)
        
        if self._normalize:
            norm_factor = np.full(n, np.nan)
            
            # Work backwards from the end, computing both discounted sum and normalization factor
            for i in range(n - 1, -1, -1):
                if i == n - 1:
                    # Last element: just the value itself
                    discounted_sum[i] = series.iloc[i]
                    norm_factor[i] = 1.0
                else:
                    # Current value + discounted future sum
                    discounted_sum[i] = series.iloc[i] + gamma * discounted_sum[i + 1]
                    # Sum of discount factors: 1 + γ + γ^2 + ...
                    norm_factor[i] = 1.0 + gamma * norm_factor[i + 1]
            
            # Normalize by the sum of discount factors
            result = discounted_sum / norm_factor
        else:
            # Work backwards from the end (original unnormalized approach)
            for i in range(n - 1, -1, -1):
                if i == n - 1:
                    # Last element: just the value itself
                    discounted_sum[i] = series.iloc[i]
                else:
                    # Current value + discounted future sum
                    discounted_sum[i] = series.iloc[i] + gamma * discounted_sum[i + 1]
            
            result = discounted_sum
        
        result = pd.Series(result, index=series.index)
        result = result[result.index.time < pd.to_datetime(self._end_time).time()]
        return result

    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        """
        Compute discounted sum targets for the specified target columns and gamma values.
        
        Args:
            seq: Dictionary containing DataFrames with computed targets and other data
            
        Returns:
            DataFrame with discounted sum targets for each target column and gamma combination
        """
        # Check if targets DataFrame exists
        if 'targets' not in seq or not isinstance(seq['targets'], pd.DataFrame):
            raise ValueError("No 'targets' DataFrame found in sequence. Discounted sum calculator requires computed targets.")
        
        targets_df = seq['targets']
        target_columns = []
        
        for col in self._target_columns:
            # Search for the target column in the targets DataFrame
            if col not in targets_df.columns:
                available_columns = list(targets_df.columns)
                raise ValueError(
                    f"Target column '{col}' not found in targets DataFrame. "
                    f"Available target columns: {sorted(available_columns)}"
                )
            
            # Compute discounted sum for this target column with each gamma value
            for gamma in self._gammas:
                discounted_sum = self._compute_discounted_sum(targets_df[col], gamma)
                
                # Create target column name (include normalization info if applicable)
                norm_suffix = "_norm" if self._normalize else ""
                target_col_name = f"{col}_{self._target_suffix}_gamma_{gamma}{norm_suffix}"
                discounted_sum.name = target_col_name
                
                target_columns.append(discounted_sum)
        
        # Combine all target columns into a DataFrame
        result_df = pd.concat(target_columns, axis=1)
        
        return result_df 