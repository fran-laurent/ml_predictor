from typing import List, Tuple, Dict, Any
from copy import deepcopy
from datetime import datetime
from copy import deepcopy
from pathlib import Path

from torch.utils.data import Dataset

from ml_predictor.dataset.prediction_data_handler import PredictionDataHandler


class PredictionDataset(Dataset):
    def __init__(
        self,
        symbols: List[str],
        tag: str,
        dates: List[str],
        reduce_every_x_ms: int,
        subsampler_cfg: Dict[str, Any],
        columns: List[str],
        market_data_path: Path,
        seq_len_to_load: int
    ):
        assert seq_len_to_load >= 0, "seq_len_to_be_load must be positive or 0"
        self._seq_len_to_load = seq_len_to_load
        
        self._data_handler = PredictionDataHandler(tag, reduce_every_x_ms, subsampler_cfg, market_data_path)
        self._symbols = symbols
        self._columns = columns
        self._dates = sorted(
            dates, key=lambda date: datetime.strptime(date, "%Y-%m-%d")
        )
        # self._dates = sorted(
        #     dates, key=lambda date: int(date)
        # )
        self._alpha_names = None # will be set in _load_seq_at
        self._target_names = None # will be set in _load_seq_at
        seq = self.__getitem__(0)
        self._seq_len = seq["seq"].shape[0]

        for idx in range(1, len(self)):
            # use the minimum sequence length across all sequences as the dataset length
            seq = self[idx]
            self._seq_len = min(
                self._seq_len, seq["seq"].shape[0]
            )
            
    def __len__(self):
        return len(self._dates) * len(self._symbols)

    def __getitem__(self, idx: Tuple|List|int):
        if isinstance(idx, tuple):
            idx, file_index = idx # only used in encode alpha
        else:
            file_index = 0

        if isinstance(idx, list):
            return [self._load_seq_at(ii, file_index=file_index) for ii in idx]
        
        return self._load_seq_at(idx, file_index=file_index)

    def _load_seq_at(self, idx: int, file_index: int):
        assert 0 <= idx < len(self), f"Index {idx} out of range for dataset of size {len(self)}"
        # define index to be symbols-first layout
        i_date = idx // len(self._symbols)
        i_symbol = idx % len(self._symbols)

        seq = self._data_handler.read_data_start_point_file(
            date=self._dates[i_date], symbol=self._symbols[i_symbol], file_index=file_index
        )
        if self._columns is not None:
            seq["seq"] = seq["seq"][self._columns]

        if self._seq_len_to_load > 0:
            seq["seq"] = seq["seq"].iloc[:self._seq_len_to_load]
            seq["targets"] = seq["targets"].iloc[:self._seq_len_to_load]

        if self._alpha_names is None:
            self._alpha_names = list(seq["seq"].columns)
        else:
            assert (
                self._alpha_names == list(seq["seq"].columns)
            ), f"Alpha names mismatch: {self._alpha_names} != {list(seq['seq'].columns)}"
        
        if self._target_names is None:
            self._target_names = list(seq["targets"].columns)
        else:
            assert (
                self._target_names == list(seq["targets"].columns)
            ), f"Target names mismatch: {self._target_names} != {list(seq['targets'].columns)}"

        seq["targets"] = seq["targets"].to_numpy()
        seq["seq"] = seq["seq"].to_numpy()

        return seq

    @property
    def alpha_names(self) -> List[str]:
        return self._alpha_names
    
    @property
    def target_names(self) -> List[str]:
        return self._target_names

    @property
    def seq_len(self) -> int:
        return self._seq_len

    @property
    def symbols(self) -> List[str]:
        return self._symbols
    
    @property
    def dates(self) -> List[str]:
        return self._dates
    

class PreloadedPredictionDataset(PredictionDataset):
    def __init__(
        self,
        symbols: List[str],
        dates: List[str],
        subsample_period: int,
        ms_step_size: int,
        market_data_path: Path,
        seq_len_to_load: int
    ):
        super().__init__(symbols, dates, subsample_period, ms_step_size, market_data_path, seq_len_to_load)
        
        self._raw_data = []
        for idx in range(len(self)):
            self._raw_data.append(super().__getitem__(idx))

    def __getitem__(self, idx):
        assert 0 <= idx < len(self), f"Index {idx} out of range for dataset of size {len(self)}"
        if hasattr(self, "_raw_data"):
            return deepcopy(self._raw_data[idx])
        else:
            return super().__getitem__(idx)