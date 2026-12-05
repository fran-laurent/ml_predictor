# Target Computation Pipeline

## Overview

The target computation pipeline computes the labels (targets) that the model is trained to predict. Targets are derived from raw price and alpha data and are stored as Feather files alongside the input features. The pipeline supports two modes: **regression** and **classification**, each with multiple target calculator types. Targets are computed once and cached; they are recomputed only when the configuration changes.

---

## 1. Entry Point

Target computation is triggered in `train.py` before the Hydra training function runs:

```python
# In __main__
compute_targets_if_misssing(data_cfg)
```

This function (defined in `dataset/compute_targets.py`) orchestrates the entire process:
1. Downloads raw data from S3 if missing (alphas + prices).
2. Determines which symbols need target recomputation.
3. Computes and saves targets for each (symbol, date) pair.

---

## 2. Change Detection (`dataset/compute_targets.py`)

### `_get_symbols_for_target_computation()`

Before computing targets, the system checks whether the current `target_calculator_cfg` matches the previously saved config for each symbol. It does this by reading `market_data/<symbol>/config.yaml` and comparing the `target_calculator_cfg` section.

**A symbol is recomputed if:**
- No `config.yaml` exists (first run).
- The saved `target_calculator_cfg` differs from the current one (config change).

After successful computation, the full data config is saved to `market_data/<symbol>/config.yaml` so that subsequent runs can skip unchanged symbols.

---

## 3. Target Generation (`dataset/prediction_data_handler.py :: PredictionTargetsMaker`)

### `PredictionTargetsMaker`

This class iterates over all symbols and dates and uses the factory pattern to compute targets.

**`make(date, file_index)`:**
For each symbol:
1. Reads raw data via `PredictionDataHandler.read_raw_start_point_file()`, which returns:
   ```python
   {"symbol": str, "date": str, "seq": pd.DataFrame (alphas), "price": pd.DataFrame (prices)}
   ```
2. Creates target calculators from config via `TargetCalculatorFactory.create_target_calculators()`.
3. Appends targets to the sequence dict via `TargetCalculatorFactory.append_targets_inplace()`.
4. If classification mode, converts targets to integers.
5. Saves targets to disk as `targets/0.feather` in the same directory structure as alphas/prices.

---

## 4. Target Calculator Factory (`targets/factory.py`)

### `TargetCalculatorFactory`

A factory class that creates and orchestrates target calculators.

**`create_target_calculators()`:**
1. Reads the `targets_to_run` list from config (e.g., `["return", "discounted_sum"]`).
2. Extracts `common` params (e.g., `num_classes`) and merges them into each calculator's params.
3. Instantiates the named calculator via `_create_from_name()`.

**`append_targets_inplace(seq, calculators)`:**
1. Iterates over calculators in order.
2. Each calculator's `compute_targets(seq)` returns a DataFrame of target columns.
3. All target DataFrames are concatenated horizontally.
4. After each calculator, `seq['targets']` is updated with NaN rows dropped. This allows later calculators to access earlier targets (important for chained calculators like `discounted_sum` which depends on `return` targets).

**Available calculators:**

| Name | Class | Mode | Description |
|---|---|---|---|
| `return` | `ReturnCalculator` | Regression | Forward log-returns at various horizons |
| `spread_bps` | `SpreadBpsCalculator` | Regression | Future bid-ask spread in basis points |
| `shifted_column` | `ShiftedColumnCalculator` | Regression | Future values of specified alpha columns |
| `discounted_sum` | `DiscountedSumCalculator` | Regression | Discounted sum of future target values |
| `price_move` | `PriceMoveCalculator` | Classification | Discretized price movement direction |
| `return_target_move` | `ReturnMoveCalculator` | Classification | Discretized return-based movement |
| `discounted_ln_return_move` | `DiscountedLnReturnMoveCalculator` | Classification | Discretized discounted log-return movement |

---

## 5. Configuration

### Regression Config (`config/data/target_calculator_cfg/regression.yaml`)

```yaml
type: regression
targets_to_run: ["return", "discounted_sum"]

return:
    prediction_horizon_seconds: [1, 5]

spread_bps:
    prediction_horizon_seconds: [1, 5, 10]

shifted_column:
    shift_column_mapping:
      "1": [liq_ask_0, liq_bid_0, ...]
      "5": [liq_ask_0, liq_bid_0, ..., tape_flow_lit_0, tape_flow_dark_0]

discounted_sum:
    gamma: [0.6]
    target_columns: ["return_1s", "return_5s"]
    target_suffix: "discounted_sum"
    normalize: true
```

### Classification Config (`config/data/target_calculator_cfg/classification.yaml`)

```yaml
type: classification
targets_to_run: ["discounted_ln_return_move"]
common:
    num_classes: 3

price_move:
    classification_horizon_and_thresholds:
      1: [1]    # 1-second horizon, 1 bps threshold

return_target_move:
    prediction_horizon_steps: [0]
    prediction_horizon_seconds: [300]
    classification_thresholds: [[0.5]]

discounted_ln_return_move:
    gammas: [0.9330, 0.9862, 0.9965]   # half-lives of 10, 50, 200 steps
    target_suffix: "discounted_sum"
    normalize: false
    end_time: "09:55:00"
    classification_thresholds: [[0.5, 1.11, 2.24]]  # thresholds in bps
```

---

## 6. Target Calculators - Detailed Description

### 6.1 `ReturnCalculator` (`targets/return_calc.py`)

Computes forward-looking log-returns at configurable horizons.

**Algorithm:**
1. Computes one-step forward log-returns from midprice: `ln_return[t] = log(midprice[t+1]) - log(midprice[t])`.
2. For each horizon `n_steps`:
   - If `n_steps == 0`: Uses the raw one-step log-return.
   - If `n_steps > 0`: Computes a rolling sum of log-returns over a window of `n_steps + 1` and shifts backward by `n_steps`, effectively giving the cumulative log-return from time `t` to time `t + n_steps`.
3. Scales all returns by 1000 (units of 0.1 basis points).

**Horizon computation (time-based subsampling):**
Given `prediction_horizon_seconds` and the input interval (`ms_step_size * reduce_every_x_ms / 1000`), the horizon in steps is:
```
n_steps = prediction_horizon_seconds / input_interval - 1
```

**Horizon computation (event-based subsampling):**
Uses `prediction_horizon_steps` directly.

**Output columns:** `ln_return` (for 0-step), `return_sum_{n}_steps` (for n > 0).

---

### 6.2 `SpreadBpsCalculator` (`targets/spread_return_calc.py`)

Computes future bid-ask spread in basis points.

**Algorithm:**
1. Computes spread at each timestamp: `spread = (askprice - bidprice) / midprice`.
2. For each horizon, shifts the spread forward by `n_steps`.
3. Scales by 1000 (units of 0.1 bps).

**Output columns:** `spread_bps_{seconds}s`.

**Note:** Only works with time-based subsampling (`step_size_*`), as it uses `_input_interval`.

---

### 6.3 `ShiftedColumnCalculator` (`targets/shifted_column_calc.py`)

Creates targets by shifting specified alpha (feature) columns into the future. This allows the model to predict future values of any input feature.

**Algorithm:**
1. For each `(shift_seconds, column_list)` pair in the config:
   - Converts `shift_seconds` to rows: `rows = ceil(shift_seconds / input_interval)`.
   - Shifts the specified columns forward (negative shift = future values).
2. Resulting NaN values at the end of the series (where future data doesn't exist) are preserved.

**Output columns:** `{column_name}_shifted_{rows}_rows`.

**Note:** Only works with time-based subsampling.

---

### 6.4 `DiscountedSumCalculator` (`targets/discounted_sum_calc.py`)

Computes discounted sum of future target values. This is a **chained calculator** - it operates on targets already computed by earlier calculators (e.g., returns).

**Algorithm:**
For each target column and each gamma value, computes (working backwards from the end of the sequence):

```
discounted_sum[t] = target[t] + gamma * discounted_sum[t+1]
```

Which expands to:
```
discounted_sum[t] = target[t] + gamma * target[t+1] + gamma^2 * target[t+2] + ...
```

**Normalization (optional):**
When `normalize: true`, the result is divided by the sum of discount factors:
```
normalized[t] = discounted_sum[t] / (1 + gamma + gamma^2 + ... + gamma^(T-t))
```
This keeps the target scale comparable to individual returns regardless of sequence length.

**Time filtering:** Results are filtered to timestamps before `end_time` (e.g., `"09:55:00"`), discarding end-of-day edge effects.

**Output columns:** `{target_col}_{suffix}_gamma_{gamma}` (with `_norm` suffix if normalized).

---

### 6.5 `PriceMoveCalculator` (`targets/price_move_calc.py`)

Classification target based on raw price movement direction.

**Algorithm:**
1. For each horizon (in seconds), computes price change in basis points:
   ```
   price_diff[t] = 10000 * (midprice[t] - midprice[t + shift]) / midprice[t]
   ```
2. Discretizes using symmetric thresholds. For 3 classes with threshold `[th]`, the bins are `[-th, th]`:
   - Class 0: price_diff < -th (down move)
   - Class 1: -th <= price_diff < th (no move)
   - Class 2: price_diff >= th (up move)

**Threshold symmetry:** The config specifies only positive thresholds. Negative counterparts are generated automatically. For `num_classes = 3` and `thresholds = [1]`, the effective bins are `[-1, 1]`.

**Output columns:** `mid_move_in_{seconds}s`.

**Note:** Only works with time-based subsampling.

---

### 6.6 `ReturnMoveCalculator` (`targets/return_move_calc.py`)

Classification target based on discretized log-returns. Extends `ReturnCalculator`.

**Algorithm:**
1. Computes forward log-returns at the configured horizons (inherits from `ReturnCalculator`).
2. Discretizes each return column using `np.digitize` with symmetric thresholds (same pattern as `PriceMoveCalculator`).

**Output columns:** `{return_column}_classification`.

---

### 6.7 `DiscountedLnReturnMoveCalculator` (`targets/discounted_ln_return_move_calc.py`)

Classification target based on discretized discounted log-returns. Extends `DiscountedSumCalculator`.

**Algorithm:**
1. Computes one-step forward log-returns using an internal `ReturnCalculator` (with `prediction_horizon_steps=[0]`).
2. Computes discounted sums of those log-returns using the parent class `DiscountedSumCalculator`, with potentially multiple gamma values.
3. Discretizes the discounted sums using symmetric thresholds and `np.digitize`.

**Gamma values** are typically derived from half-lives: `gamma = 0.5^(1/half_life)`. For example:
- half_life=10 -> gamma=0.9330
- half_life=50 -> gamma=0.9862
- half_life=200 -> gamma=0.9965

**Classification thresholds** are defined as `sqrt(half_life)` in basis points (Brownian motion scaling), e.g., `[0.5, 1.11, 2.24]`.

**Output columns:** `{discounted_col}_classification`.

---

## 7. Target Computation Flow

```
Raw Feather files (alphas + prices)
  |
  | PredictionDataHandler.read_raw_start_point_file()
  v
seq = {"symbol", "date", "seq": alphas_df, "price": prices_df}
  |
  | TargetCalculatorFactory.create_target_calculators()
  v
List[TargetCalculator]  (ordered as in targets_to_run)
  |
  | TargetCalculatorFactory.append_targets_inplace()
  |   for each calculator:
  |     targets_df = calculator.compute_targets(seq)
  |     seq['targets'] = concat(all_targets).dropna()
  v
seq["targets"] = DataFrame with all computed target columns
  |
  | (classification mode: .astype("int"))
  |
  | PredictionDataHandler.dump_targets()
  v
targets/0.feather  (saved to disk)
```

---

## 8. Chained Calculator Dependencies

Some calculators depend on targets computed by earlier calculators. The `targets_to_run` order matters:

### Regression example:
```yaml
targets_to_run: ["return", "discounted_sum"]
```
1. `return` computes `return_1s`, `return_5s` from prices.
2. `discounted_sum` reads `return_1s`, `return_5s` from `seq['targets']` (available because return was computed first) and produces discounted sum columns.

### Classification example:
```yaml
targets_to_run: ["discounted_ln_return_move"]
```
1. `discounted_ln_return_move` internally creates its own `ReturnCalculator` to compute one-step log-returns, then applies discounted sum and discretization. It is self-contained and does not depend on other entries in `targets_to_run`.

---

## 9. NaN Handling

Rows where any target is NaN are dropped (`dropna(axis=0)`) in `append_targets_inplace()`. This is because:
- Forward-looking targets at the end of a sequence have no future data.
- Rolling sums require a minimum window.
- Discounted sums may be filtered by `end_time`.

This means the target DataFrame may be shorter than the alpha DataFrame. During data loading, `PredictionDataHandler.read_data_start_point_file()` aligns alphas to match the target index when this happens.

---

## 10. Storage Format

Targets are stored as Apache Feather files at:
```
market_data/<symbol>/<tag>/<date>/reduce_every_<X>ms/<subsampler>/targets/0.feather
```

The `file_index` (default `0`) allows for multiple files per (symbol, date) pair, though currently only index 0 is used during target computation.
