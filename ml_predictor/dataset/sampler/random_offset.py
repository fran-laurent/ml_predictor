from typing import Callable, List

from torch.utils.data import Sampler
import torch

from ml_predictor.dataset.prediction_dataset import PredictionDataset
from ml_predictor.dataset.sampler.date_sampler import get_date_sampler


class RandomOffsetSampler(Sampler):

    def __init__(
        self, 
        dataset: PredictionDataset,
        validation_dates: List[str],
        test_dates: List[str],
        date_sampler_cfg: dict,
        sample_offset: Callable,
        shuffle: bool,
        batch_size: int,
        window_len: int,
        p_scroll: float,
        p_jump_same: float,
        p_jump_new: float,
        create_view: bool,
        collate_fn: Callable,
        batches_per_epoch: int,
    ):
        assert batch_size > 0, "num_samples must be greater than 0"
        assert window_len >= 0, "window_len must be greater than or equal to 0"
        assert batches_per_epoch > 0, "batches_per_epoch must be greater than 0"
        assert p_jump_same >= 0, "p_jump_same must be >= 0"
        assert p_jump_new >= 0, "p_jump_new must be >= 0"
        assert p_scroll + p_jump_same + p_jump_new == 1, "p_scroll + p_jump_same + p_jump_new must equal 1"

        if len(dataset) <= batch_size:
            batch_size = len(dataset)
            # in this case, p_jump_new and p_jump_same are merged
            # note: assume non-representable float numbers will be rounded to the
            # nearest representable number, which is true for ieee 754. It is not a problem
            # if the sum is meant to be 1, as the result will be rounded to 1 (representable).
            p_jump_same += p_jump_new
            p_jump_new = 0

        self._dataset = dataset
        self._seq_len = self._dataset.seq_len
        
        if window_len == 0:
            window_len = self._seq_len
        assert self._seq_len >= window_len, f"window_len must be less than seq_len, max: {self._seq_len}"
        
        self._shuffle = shuffle
        self._batch_size = batch_size
        self._window_len = window_len
        self._batches_per_epoch = batches_per_epoch
        self._date_sampler = get_date_sampler(
            cfg=date_sampler_cfg,
            train_dates=dataset.dates,
            validation_dates=validation_dates,
            test_dates=test_dates,
        )
        self._sample_offset = sample_offset
        self._p_scroll = p_scroll
        self._p_jump_same = p_jump_same
        self._p_jump_new = p_jump_new
        self._create_view = create_view
        self._collate_fn = collate_fn

    def __iter__(self):
        if self._shuffle: # this shuffle dates based on a pdf => change name
            self._selected_seq_ids = self._date_sampler.sample(self._batch_size)
        else:
            # use the original order
            self._selected_seq_ids = list(range(self._batch_size))

        self._pos = [self._sample_offset(self._seq_len - self._window_len) 
                     for _ in range(self._batch_size)]
        self._is_sequential = [False] * self._batch_size
        for _ in range(self._batches_per_epoch): # provides batches for the full epoch
            yield self._create_samples() # batches outputed from the loader
            self._set_pos_and_new_seq()

    def _create_samples(self):
        samples = self._dataset[self._selected_seq_ids] # Get the data for the given days in _selected_seq_ids given 
        for idx, sample in enumerate(samples):
            sample["seq"] = sample["seq"][self._pos[idx]:self._pos[idx] + self._window_len]
            sample["targets"] = sample["targets"][self._pos[idx]:self._pos[idx] + self._window_len]
            sample["is_sequential"] = self._is_sequential[idx]
        
        return self._collate_fn(samples)

    def _set_pos_and_new_seq(self):
        for idx, pos in enumerate(self._pos): # number of elements = batch size, idx represents the batch index
            if pos + self._window_len >= self._seq_len:
                # the current sequence is fully processed, continuation is not possible
                if torch.rand(1).item() >= self._p_scroll + self._p_jump_same:
                    # sample a new sequence. 
                    # Note: use >= to handle draw == 0, 
                    # as self._p_scroll + self._p_jump_same == 0 means always choose a new sequence
                    self._selected_seq_ids[idx] = self._sample_a_new_seq(self._selected_seq_ids[idx])

                self._pos[idx] = self._sample_offset(self._seq_len - self._window_len)
                self._is_sequential[idx] = False
            else:
                draw = torch.rand(1).item()
                if draw < self._p_scroll:
                    # note: use < to handle draw == 0, 
                    # as self._p_scroll == 0 means never scroll
                    # continue the sequence, no need to update the selected sequence
                    self._pos[idx] += self._window_len
                    self._is_sequential[idx] = True
                elif draw < self._p_scroll + self._p_jump_same:
                    # use the same selected sequence, no need to update the selected sequence
                    self._pos[idx] = self._sample_offset(self._seq_len - self._window_len)
                    self._is_sequential[idx] = False
                else:
                    self._selected_seq_ids[idx] = self._sample_a_new_seq(self._selected_seq_ids[idx])
                    self._pos[idx] = self._sample_offset(self._seq_len - self._window_len)
                    self._is_sequential[idx] = False
    
    def _sample_a_new_seq(self, current_seq_id: int):
        # sample a new sequence from the remaining sequences
        new_seq_id = self._date_sampler.sample(1)[0]
        while new_seq_id == current_seq_id:
            new_seq_id = self._date_sampler.sample(1)[0]
        return new_seq_id
    
    def __len__(self):
        return self._batches_per_epoch