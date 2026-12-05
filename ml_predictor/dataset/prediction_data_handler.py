from typing import List, Dict, Any
import os
import re
from pathlib import Path
import logging
logger = logging.getLogger(__name__)

import pandas as pd
import numpy as np

from ml_predictor.targets.factory import TargetCalculatorFactory


class PredictionDataHandler:

    def __init__(
        self,
        tag: str,
        reduce_every_x_ms: int,
        subsampler_cfg: Dict[str, Any],
        market_data_path: Path
    ) -> None:
        if subsampler_cfg['type'] == "every_x_step":
            ms_step_size = subsampler_cfg["every_x_step"]["ms_step_size"]
            assert ms_step_size > 0, "step_size must be positive"
            self._subsampler_folder = Path(f"step_size_{ms_step_size}")
        elif subsampler_cfg['type'] == "event_based":
            self._subsampler_folder = Path("event_based")
        else:
            raise ValueError(f"invalid subsampler type {subsampler_cfg['type']}.")

        self._market_data_path = market_data_path
        self._tag = tag
        self._reduce_every_x_ms = reduce_every_x_ms

    @property
    def subsampler_folder(self):
        return self._subsampler_folder
    
    def _get_subsampled_alpha_and_price_paths_for(self, symbol: str, date: str):

        parent_path = self.get_parent_path(symbol, date)

        alpha_path = parent_path / "alphas"
        price_path = parent_path / "prices"

        return alpha_path, price_path

    def _determine_time_column(self, alphas: pd.DataFrame):
        if "lastUpdated" in alphas.columns:
            return "lastUpdated"
        elif "Timestamp" in alphas.columns:
            return "Timestamp"
        elif "index" in alphas.columns:
            return "index"
        else:
            raise ValueError("No time column found in alphas")

    def _restore_index(self, df: pd.DataFrame):
        if df.index.name in ("index", "lastUpdated"):
            return df
        alpha_time_column = self._determine_time_column(df)
        df[alpha_time_column] = pd.to_datetime(df[alpha_time_column])
        df.set_index([alpha_time_column], inplace=True)

        return df

    def read_raw_start_point_file(self, symbol: str, date: str, file_index: int = 0):
        assert 0 <= file_index

        alpha_path, price_path = self._get_subsampled_alpha_and_price_paths_for(
            symbol, date
        )
        filenames = next(os.walk(alpha_path))[2]
        filename = sorted(filenames, key=lambda x: int(re.match(r"(\d+)\..+", x)[1]))[
            file_index
        ]

        alphas = pd.read_feather(alpha_path / filename)
        prices = pd.read_feather(price_path / filename)

        alphas = self._restore_index(alphas)
        prices = self._restore_index(prices)

        assert np.all(alphas.index == prices.index)

        return {
            "symbol": symbol,
            "date": date,
            "seq": alphas,
            "price": prices,
        }

    def read_data_start_point_file(self, symbol: str, date: str, file_index: int = 0):
        assert 0 <= file_index

        parent_path = self.get_parent_path(symbol, date)

        alpha_path = parent_path / "alphas"
        targets_path = parent_path / "targets"

        filenames = next(os.walk(alpha_path))[2]
        filename = sorted(filenames, key=lambda x: int(re.match(r"(\d+)\..+", x)[1]))[
            file_index
        ]

        alphas = pd.read_feather(alpha_path / filename)
        targets = pd.read_feather(targets_path / filename)

        alphas = self._restore_index(alphas)
        # print(f"Date: {date}, Alpha length: {len(alphas)}")
        targets = self._restore_index(targets)
        # print(f"Date: {date}, Target length: {len(targets)}")
        if len(targets) < len(alphas):
            alphas = alphas.loc[targets.index]

        # THIS IS A TEMPORARY FIX
        i_max = 176000
        alphas = alphas.iloc[:i_max]
        targets = targets.iloc[:i_max]

        return {"symbol": symbol, "date": date, "seq": alphas, "targets": targets}

    def get_parent_path(self, symbol: str, date: str):
        symbol_data_path = self._market_data_path/symbol/self._tag
        date_path = symbol_data_path/date
        return date_path/f"reduce_every_{self._reduce_every_x_ms}ms"/self._subsampler_folder

    def dump_targets(
        self, targets: pd.DataFrame, symbol: str, date: str, file_index: int = 0
    ):
        parent_path = self.get_parent_path(symbol, date)
        target_path = parent_path / "targets"
        target_path.mkdir(parents=True, exist_ok=True)
        # pandas < 2 can't write a non-default index to feather, so store it as a column
        pd.DataFrame(targets).reset_index().to_feather(target_path / f"{file_index}.feather")

    def dump_encoded_alpha(
        self, 
        encoded_alpha: pd.DataFrame, 
        symbol: str, 
        date: str, 
        file_index: int
    ):
        parent_path = self.get_parent_path(symbol, date)
        encoded_alpha_path = parent_path / "encoded_alpha"
        encoded_alpha_path.mkdir(parents=True, exist_ok=True)
        encoded_alpha.to_feather(encoded_alpha_path / f"{file_index}.feather")


class PredictionTargetsMaker:

    def __init__(
        self,
        symbols: List[str],
        tag: str,
        reduce_every_x_ms: int,
        subsampler_cfg: Dict[str, Any],
        target_calculator_cfg: dict,
        market_data_path: Path
    ) -> None:
        assert reduce_every_x_ms > 0, "subsample_period must be positive"

        self._symbols = symbols
        self._reduce_every_x_ms = reduce_every_x_ms
        self._data_handler = PredictionDataHandler(
            tag,
            reduce_every_x_ms, 
            subsampler_cfg, 
            market_data_path
        )
        self._cfg = target_calculator_cfg

    def make(self, date: str, file_index: int = 0):
        for symbol in self._symbols:
            logger.info(f"Computing targets for {symbol} on {date}")
            date_data = self._generate_targets(symbol, date, file_index)
            self._data_handler.dump_targets(
                targets=date_data["targets"],
                symbol=symbol,
                date=date,
                file_index=file_index,
            )

    def _generate_targets(self, symbol: str, date: str, file_index: int):
        seq = self._data_handler.read_raw_start_point_file(symbol, date, file_index)

        target_calculators = TargetCalculatorFactory.create_target_calculators(
            reduce_every_x_ms=self._reduce_every_x_ms,
            subsampler_folder=self._data_handler.subsampler_folder,
            target_calculator_cfg=self._cfg
        )

        TargetCalculatorFactory.append_targets_inplace(
            seq=seq, calculators=target_calculators
        )

        if self._cfg['type'] == "classification":
            seq["targets"] = seq["targets"].astype("int")
        
        return seq
