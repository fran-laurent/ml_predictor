
from typing import Dict, Union
from abc import ABC, abstractmethod
from pathlib import Path
import re

import pandas as pd


class TargetCalculator(ABC):
    """
    Abstract base class for computing target predictions for a given DataFrame.
    NOTE: In the case that targets cannot be computed for specefici rows, the rows will return np.nan.

    Attributes:
        _args (dict): A dictionary of keyword arguments to be passed to the child class.
    """

    def __init__(
        self,
        reduce_every_x_ms: int,
        subsampler_folder: Path
    ):
        self._reduce_every_x_ms = reduce_every_x_ms
        self._subsampler_folder = subsampler_folder
        if str(subsampler_folder).startswith("step_size_"):
            step_size = re.match(r"step_size_(\d+)", str(subsampler_folder)).group(1)
            self._input_interval = int(step_size) * self._reduce_every_x_ms / 1000

    @abstractmethod
    def compute_targets(self, seq: Dict[str, Union[str, pd.DataFrame]]) -> pd.DataFrame:
        """
        Abstract method for computing target targets for a given DataFrame.

        Args:
            df (pd.DataFrame): The DataFrame for which to compute target targets.

        Returns:
            pd.DataFrame: The DataFrame with computed target targets.
        """
        pass
