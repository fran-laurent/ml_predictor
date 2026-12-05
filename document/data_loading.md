# Data Loading Pipeline

## Overview

The data loading pipeline is responsible for fetching market data (alphas and prices) from S3 storage, organizing it on disk, and serving it to the training loop as PyTorch DataLoaders. The pipeline is triggered from `train.py` and flows through several layers: S3 download, disk-based data handler, PyTorch Dataset, collate functions, and finally DataLoaders.

---

## 1. Entry Point: `train.py`

The entry point performs two sequential phases:

### Phase 1 - Data Preparation (`__main__` block)

```
compute_targets_if_misssing(data_cfg)
```

Before Hydra launches the training function, the `__main__` block calls `compute_targets_if_misssing()` (defined in `dataset/compute_targets.py`). This function:
1. Downloads raw market data from S3 if missing (alphas + prices).
2. Computes target labels from the raw data if missing or if the config has changed.

### Phase 2 - Data Loading (`sl_train` function)

```python
data_loaders, input_size, (_, target_names) = load_data(**cfg.data, device=device)
```

The `load_data()` function (in `dataset/data_loader.py`) creates PyTorch DataLoaders for each data split (train, validation, test). It returns:
- `data_loaders`: A dict mapping split names to DataLoader/sampler objects.
- `input_size`: The number of feature columns (alpha columns).
- `alpha_names` / `target_names`: Column name lists for features and targets.

---

## 2. Configuration (`config/data/default.yaml`)

Key configuration parameters:

| Parameter | Description | Example |
|---|---|---|
| `symbols` | List of stock ticker symbols | `['PLTR']` |
| `market_data_path` | Root directory for market data on disk | `market_data` |
| `columns` | Subset of alpha columns to use (null = all) | `null` |
| `reduce_every_x_ms` | Data reduction period during generation (ms) | `1` |
| `subsampler_cfg.type` | Subsampling strategy | `event_based` or `every_x_step` |
| `subsampler_cfg.every_x_step.ms_step_size` | Step size for time-based subsampling (ms) | `200` |
| `tag` | S3 data tag identifier | `proc_Feb11_2026_alphas_sub_main_event_based_auto` |
| `preload_datasets` | Whether to load all data into memory upfront | `false` |
| `validation_batch_size` | Batch size for validation (0 = all dates in one batch) | `1` |
| `seq_lens_to_load.train` | Max rows to load per sequence for training (0 = all) | `0` |
| `seq_lens_to_load.validation` | Max rows for validation | `0` |

### Data Split Configuration (`config/data/data_split/default.yaml`)

Dates are organized into three splits:

```yaml
train: ['2026-02-09', '2026-02-05', '2026-02-03', ...]
validation: ['2026-02-06', '2026-02-04']
test: ['2026-02-11', '2026-02-10']
```

Each date represents one trading day of data for each symbol.

---

## 3. S3 Download (`dataset/make_market_data.py`)

### `download_data_from_s3_if_missing()`

This function is called before target computation. It checks whether data needs to be (re-)downloaded by comparing the current config against a saved `config.yaml` per symbol. If any of the following config keys differ, the symbol's data is re-downloaded: `data_split`, `reduce_every_x_ms`, `subsampler_cfg`, `tag`.

**Download process:**
1. Uses `AlphaStorageManager` (an external submodule) to connect to S3 bucket `deepr-cheetah` under the prefix `MMGillyData/`.
2. For each symbol and each date across all splits, downloads two types of data:
   - **Alphas**: Feature/indicator files (e.g., `market_data/<symbol>/<tag>/<date>/reduce_every_<X>ms/<subsampler>/alphas/0.feather`)
   - **Prices**: Price files (e.g., `.../<subsampler>/prices/0.feather`)
3. Files are decompressed and stored locally.
4. If re-downloading, old data for that symbol is fully removed first (`shutil.rmtree`).

### On-Disk Directory Structure

After download, data is organized as:

```
market_data/
  <symbol>/                         # e.g., PLTR
    config.yaml                     # saved config for change detection
    <tag>/                          # e.g., proc_Feb11_2026_alphas_sub_main_event_based_auto
      <date>/                       # e.g., 2026-02-09
        reduce_every_<X>ms/         # e.g., reduce_every_1ms
          <subsampler>/             # e.g., event_based or step_size_200
            alphas/
              0.feather             # alpha/feature data (Feather format)
            prices/
              0.feather             # price data (Feather format)
            targets/
              0.feather             # computed targets (created by target computation)
```

---

## 4. Data Handler (`dataset/prediction_data_handler.py`)

### `PredictionDataHandler`

This class is the core abstraction for reading data from disk. It encapsulates the directory structure logic and provides methods to read raw data or processed data.

**Key path construction** (via `get_parent_path()`):
```
market_data_path / symbol / tag / date / reduce_every_{X}ms / {subsampler_folder}
```

Where `subsampler_folder` is either:
- `step_size_{ms_step_size}` for time-based subsampling
- `event_based` for event-based subsampling

**Two reading modes:**

1. **`read_raw_start_point_file(symbol, date, file_index)`** - Used during target computation.
   - Reads alphas and prices from their respective Feather files.
   - Restores the datetime index from column `lastUpdated`, `Timestamp`, or `index`.
   - Asserts that alpha and price indices are aligned.
   - Returns: `{"symbol", "date", "seq" (alphas DataFrame), "price" (prices DataFrame)}`

2. **`read_data_start_point_file(symbol, date, file_index)`** - Used during training.
   - Reads alphas and pre-computed targets (not prices).
   - Aligns lengths if targets are shorter than alphas.
   - Applies a hard cap of 176,000 rows (temporary fix).
   - Returns: `{"symbol", "date", "seq" (alphas DataFrame), "targets" (targets DataFrame)}`

---

## 5. PyTorch Dataset (`dataset/prediction_dataset.py`)

### `PredictionDataset`

A standard PyTorch `Dataset` that maps integer indices to `(symbol, date)` pairs.

**Initialization:**
1. Creates a `PredictionDataHandler` for disk I/O.
2. Sorts dates chronologically.
3. Loads every item once to determine:
   - `alpha_names`: column names of the feature DataFrame.
   - `target_names`: column names of the target DataFrame.
   - `seq_len`: minimum sequence length across all (symbol, date) pairs.

**Index layout (symbols-first):**
```
idx = i_date * len(symbols) + i_symbol
```
So for 2 symbols and 3 dates, indices 0-1 are date 0 (symbol 0, symbol 1), indices 2-3 are date 1, etc.

**`__getitem__(idx)`:**
1. Computes `(i_date, i_symbol)` from the flat index.
2. Reads data via `PredictionDataHandler.read_data_start_point_file()`.
3. Optionally filters to a subset of columns (if `columns` is set in config).
4. Optionally truncates to `seq_len_to_load` rows (if > 0).
5. Validates that alpha/target column names are consistent across all items.
6. Converts `seq` and `targets` from Pandas DataFrames to NumPy arrays.
7. Returns: `{"symbol", "date", "seq" (np.ndarray), "targets" (np.ndarray)}`

**Dataset length:** `len(dates) * len(symbols)`

### `PreloadedPredictionDataset`

A subclass of `PredictionDataset` that loads all data into memory during `__init__`. On `__getitem__`, it returns a deep copy of the cached data instead of re-reading from disk. This is useful when `preload_datasets: true` is set in the config.

---

## 6. DataLoader Construction (`dataset/data_loader.py`)

### `load_data()`

Iterates over each split (`train`, `validation`, `test`) and:

1. **Creates the dataset** - Either `PredictionDataset` or `PreloadedPredictionDataset` based on the `preload_datasets` flag.
2. **Validates consistency** - Asserts that `input_size`, `alpha_names`, and `target_names` are the same across all splits.
3. **Creates the collate function** - `CollateFnSeq` (see below).
4. **Creates the DataLoader/Sampler:**
   - **Train split**: Uses `get_train_data_sampler()` from `dataset/sampler/`, which dispatches to either:
     - `torch_loader`: Standard PyTorch `DataLoader` with configurable batch size and shuffle.
     - `random_offset`: A custom `RandomOffsetSampler` that generates batches with windowed sequences, supporting scrolling and date-jumping strategies.
   - **Validation/Test splits**: Standard PyTorch `DataLoader` with no shuffle. Batch size is either `validation_batch_size` from config or the number of dates in the split (if set to 0).

---

## 7. Collate Function (`collate_fn/`)

### `CollateFnSeq`

The collate function transforms a list of individual samples into a batched tensor. It is applied by the DataLoader when assembling a batch.

**Pipeline:**
1. **Pad samples** (`collate_fn/pad_samples.py`): Sequences in a batch may have different lengths. This step:
   - Finds the maximum sequence length in the batch.
   - Pads shorter sequences with zeros (both `seq` and `targets`).
   - Creates a binary `mask` array per sample: `1` for real data, `0` for padding.
2. **Default collate** (`torch.utils.data._utils.collate.default_collate`): Stacks the padded samples into batched tensors.

The final batch is a dictionary of tensors with keys: `symbol`, `date`, `seq`, `targets`, `mask`.

---

## 8. Data Flow Summary

```
S3 (deepr-cheetah bucket)
  |
  | download_data_from_s3_if_missing()
  v
Local Feather files (market_data/<symbol>/<tag>/<date>/...)
  |
  | PredictionDataHandler.read_data_start_point_file()
  v
Per-sample dicts: {"symbol", "date", "seq": np.ndarray, "targets": np.ndarray}
  |
  | PredictionDataset.__getitem__()
  v
PyTorch DataLoader (with CollateFnSeq)
  |
  | pad_samples() -> default_collate()
  v
Batched tensors: {"symbol", "date", "seq": Tensor, "targets": Tensor, "mask": Tensor}
  |
  v
Training loop (Trainer)
```
