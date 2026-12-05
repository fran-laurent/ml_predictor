# DataLoader Creation

## Overview

The `load_data()` function in `dataset/data_loader.py` is the bridge between on-disk market data and the PyTorch training loop. It creates one DataLoader (or sampler) per data split (train, validation, test), each wrapping a `PredictionDataset` and a `CollateFnSeq` collate function. This document details how DataLoaders are constructed and how samples flow from disk to batched tensors.

---

## 1. Function Signature

```python
def load_data(
    market_data_path, symbols, data_split, tag, reduce_every_x_ms,
    subsampler_cfg, preload_datasets, columns, target_calculator_cfg,
    sampler_cfg, validation_batch_size, seq_lens_to_load, device, **kwargs
) -> (data_loaders, input_size, (alpha_names, target_names))
```

Called from `train.py:sl_train()`:
```python
data_loaders, input_size, (_, target_names) = load_data(**cfg.data, device=device)
```

---

## 2. Dataset Instantiation

For each split, a `PredictionDataset` or `PreloadedPredictionDataset` is created:

```python
dataset = PredictionDataset(
    symbols=symbols,          # e.g., ['PLTR']
    tag=tag,                  # S3 data tag
    dates=dates,              # list of date strings for this split
    reduce_every_x_ms=...,
    subsampler_cfg=...,
    columns=columns,          # optional column filter (null = all)
    market_data_path=...,
    seq_len_to_load=seq_lens_to_load[split]
)
```

### PredictionDataset Internals

**Index layout:** `idx = i_date * len(symbols) + i_symbol` (symbols-first). For 1 symbol and 7 train dates, indices are 0-6.

**Initialization side effects:** During `__init__`, the dataset iterates over *every* item to:
- Discover `alpha_names` and `target_names` from the first loaded DataFrame.
- Compute `seq_len` as the **minimum** sequence length across all (symbol, date) pairs. This ensures all items can be safely indexed up to `seq_len`.

**`__getitem__` returns:**
```python
{
    "symbol": str,
    "date": str,
    "seq": np.ndarray,      # shape (seq_len, num_features)
    "targets": np.ndarray   # shape (seq_len, num_targets)
}
```

### PreloadedPredictionDataset

When `preload_datasets: true`, all items are loaded into memory during `__init__`. Subsequent `__getitem__` calls return deep copies from the cache, avoiding repeated disk I/O.

---

## 3. Consistency Validation

After creating each split's dataset, `load_data()` asserts cross-split consistency:

| Property | Assertion |
|---|---|
| `input_size` | `dataset[0]["seq"].shape[1]` must match across splits |
| `alpha_names` | Feature column names must be identical |
| `target_names` | Target column names must be identical |

This ensures the model receives the same feature space regardless of the split.

---

## 4. Collate Function: `CollateFnSeq`

A collate function is created per split:

```python
collate_fn_seq = CollateFnSeq(
    target_calculator_cfg=target_calculator_cfg,
    device=device
)
```

### Collate Pipeline

The collate function is called by the DataLoader to assemble a list of individual samples into a batch. The pipeline is:

1. **`pad_samples(samples)`** (`collate_fn/pad_samples.py`):
   - Finds `max_length` across all samples in the batch.
   - For each sample shorter than `max_length`:
     - Zero-pads `seq` and `targets` arrays to `max_length`.
   - Creates a binary `mask` per sample: `[1]*seq_len + [0]*pad_size`.
   - The mask is critical for the loss function to ignore padded positions.

2. **`default_collate(samples)`** (PyTorch built-in):
   - Stacks all samples into batched tensors.
   - Final batch shape:
     ```
     {
         "symbol": list of strings,
         "date": list of strings,
         "seq": Tensor (batch_size, max_seq_len, num_features),
         "targets": Tensor (batch_size, max_seq_len, num_targets),
         "mask": Tensor (batch_size, max_seq_len)
     }
     ```

---

## 5. Train Split: Sampler Selection

The train DataLoader is created via `get_train_data_sampler()` (`dataset/sampler/__init__.py`), which dispatches based on `sampler_cfg.name`:

### Option A: `torch_loader` (Standard DataLoader)

```yaml
# config/data/sampler_cfg/torch_loader.yaml
name: torch_loader
shuffle: true
batch_size: 32
```

Creates a standard `torch.utils.data.DataLoader`:
```python
DataLoader(dataset, batch_size=32, shuffle=True, collate_fn=collate_fn_seq)
```

Each batch contains `batch_size` full sequences (one per date/symbol pair). The DataLoader manages shuffling and iteration natively.

### Option B: `random_offset` (Custom Windowed Sampler)

```yaml
# config/data/sampler_cfg/random_offset.yaml
name: random_offset
shuffle: true
batch_size: 16
window_len: 8000
batches_per_epoch: 5
p_scroll: 0.2
p_jump_same: 0.4
p_jump_new: 0.4
```

Creates a `RandomOffsetSampler` (`dataset/sampler/random_offset.py`), a custom `torch.utils.data.Sampler` that provides fine-grained control over how sequences are sampled.

#### RandomOffsetSampler Mechanics

**Initialization:**
- Selects an initial set of `batch_size` date indices using a `TimeDistanceSampler` (more recent dates have higher probability).
- For each batch slot, selects a random starting position within `[0, seq_len - window_len]`.

**Epoch iteration (`__iter__`):**
- Yields exactly `batches_per_epoch` batches per epoch.
- Each batch contains `batch_size` windowed sub-sequences of length `window_len`.

**Between batches (`_set_pos_and_new_seq`):**

For each sample slot in the batch, one of three actions is taken (probabilities are configurable):

| Action | Probability | Description |
|---|---|---|
| **Scroll** | `p_scroll` | Continue the same date from where the previous window ended. Sets `is_sequential=True` so the RNN preserves its hidden state. |
| **Jump same** | `p_jump_same` | Stay on the same date but jump to a random position. Resets hidden state. |
| **Jump new** | `p_jump_new` | Switch to a different date (sampled via `TimeDistanceSampler`) at a random position. Resets hidden state. |

If the current position has reached the end of the sequence (`pos + window_len >= seq_len`), scrolling is not possible; the sampler falls back to jump-same or jump-new.

#### TimeDistanceSampler (Date Selection)

The `TimeDistanceSampler` (`dataset/sampler/date_sampler/time_distance.py`) assigns sampling probabilities to training dates based on their temporal distance from the most recent validation date.

**Algorithm:**
1. Computes the business-day distance from each training date to the last validation date (skipping NYSE holidays and weekends).
2. Finds a decay parameter `b` such that `P(farthest_date) = min_prob` using Newton's method on:
   ```
   P(date) ∝ exp(b * distance)
   ```
3. More recent dates receive higher probability. The `min_prob` parameter (default `0.005`) controls how much the oldest date is down-weighted.
4. Sampling is without replacement within a batch: once a date is selected, it is removed from the pool for that batch.

---

## 6. Validation/Test Splits: Standard DataLoader

```python
DataLoader(dataset, batch_size=bz, collate_fn=collate_fn_seq, shuffle=False)
```

- `shuffle=False`: Validation/test data is always processed in chronological order.
- `batch_size`:
  - If `validation_batch_size == 0`: uses `len(dates)` (all dates in one batch).
  - Otherwise: uses the configured value (e.g., `1`).

---

## 7. Return Values

```python
return data_loaders, input_size, (alpha_names, target_names)
```

| Value | Type | Description |
|---|---|---|
| `data_loaders` | `Dict[str, DataLoader]` | Keys: `"train"`, `"validation"`, `"test"` |
| `input_size` | `int` | Number of feature columns (e.g., 251) |
| `alpha_names` | `List[str]` | Feature column names |
| `target_names` | `List[str]` | Target column names |

The caller (`sl_train`) uses `input_size` to set the model's input dimension and `target_names` for metric computation and logging.

---

## 8. Batch Lifecycle Summary

```
PredictionDataset[idx]
  -> {"symbol", "date", "seq": np.ndarray, "targets": np.ndarray}

Sampler (torch_loader or random_offset)
  -> selects indices, optionally windows sub-sequences

CollateFnSeq(list_of_samples)
  -> pad_samples(): pads to max_length, creates mask
  -> default_collate(): stacks into tensors

Final batch dict:
  "seq":     Tensor (B, T, F)    # B=batch, T=max_seq_len, F=features
  "targets": Tensor (B, T, N)    # N=num_targets
  "mask":    Tensor (B, T)       # 1=real, 0=padding
  "symbol":  List[str]
  "date":    List[str]
```
