# Model Creation

## Overview

Model creation is handled by `create_model()` in `models/__init__.py`. The pipeline builds a recurrent neural network (RNN) core, wraps it in a `PredictionModelWrapper` that manages sub-sequence processing and loss computation, and optionally loads pre-trained weights. The architecture supports multiple RNN backends (LSTM, xLSTM, RTU) and two head types (regression, classification).

---

## 1. Entry Point

```python
# train.py:sl_train()
model = create_model(
    input_size=input_size,        # num feature columns (from load_data)
    num_targets=len(target_names), # num target columns
    model_cfg=cfg.model,
    device=device,
)
```

---

## 2. `create_model()` Function

```python
def create_model(input_size, num_targets, model_cfg, device) -> PredictionModelWrapper:
```

**Steps:**
1. Extracts `loss_fn_cfg`, `warm_start`, and `sub_seq_len` from `model_cfg`.
2. Builds the raw model directly as `PredictorModel(**model_cfg, ...)`.
3. If `warm_start` is set (path to a `.pth` file), loads pre-trained weights via `model.load_state_dict()`.
4. Wraps the model in `PredictionModelWrapper` and moves it to the target device.

Currently, only one model name is supported: `single_head_rnn` -> `SingleHeadRNN`.

---

## 3. Configuration Hierarchy

Model config is assembled via Hydra defaults:

```
config/model/single_head_lstm.yaml
  -> inherits from config/model/rnn.yaml
    -> inherits from config/model/prediction_model.yaml
```

### Resolved Config Example (single_head_lstm)

```yaml
# From prediction_model.yaml
loss_fn_cfg:
    type: classification        # or regression (from data config)
    warm_up_steps: 100
    classification:
        fn_name: cross_entropy
        entropy_threshold_scheduler:
            type: null           # null, linear
            min_points: 20
            common:
                start_epoch: 0
                end_epoch: 500
                initial_threshold: 1
                final_threshold: 0.85
    regression:
        fn_name: mse

# From rnn.yaml
hidden_size: 128
num_layers: 4
dropout: 0
target_calculator_cfg: ${data.target_calculator_cfg}
sub_seq_len: 500

# From single_head_lstm.yaml
name: single_head_rnn
model_type: lstm
warm_start: null
```

### Available Model Configs

| Config File | RNN Type | Extra Parameters |
|---|---|---|
| `single_head_lstm.yaml` | LSTM | (default) |
| `single_head_rtu.yaml` | RTU | `rtu_ff_mult: 2`, `rtu_glu: True` |
| `single_head_xlstm.yaml` | xLSTM | `num_heads: 4`, `num_blocks: 7`, `slstm_at: [1]`, etc. |

---

## 4. Model Architecture

### 4.1 `BaseMultiHorizonRNN` (Abstract Base)

Defined in `models/rnn/base_rnn.py`. This class sets up the RNN core and manages hidden state across sub-sequences.

**Constructor flow:**
1. Determines `is_classification` from `target_calculator_cfg['type']`.
2. Creates the RNN backbone based on `model_type`.
3. Adds a dropout layer.
4. Calls `_set_head()` to create the output head (classification or regression).

#### RNN Backends

| `model_type` | Implementation | Hidden State Shape |
|---|---|---|
| `lstm` | `torch.nn.LSTM` | Tuple of `(h, c)`, each `(num_layers, batch_size, hidden_size)` |
| `rtu` | `StackedRTU` (custom) | List of per-layer state tuples |
| `xlstm` | `xLSTMModel` (custom) | Dictionary of per-block states |

All backends use `batch_first=True` and produce output shape `(batch_size, seq_len, hidden_size)`.

**LSTM configuration:**
```python
nn.LSTM(
    input_size=input_size,
    hidden_size=hidden_size,     # 128
    num_layers=num_layers,       # 4
    batch_first=True,
    dropout=dropout if num_layers > 1 else 0
)
```

#### Hidden State Management

The `_set_hidden_state(is_sequential)` method handles RNN state continuity:
- If `is_sequential` is `None` (standard DataLoader): resets hidden state to `None` every batch.
- If `is_sequential` is a bool tensor (RandomOffsetSampler): for each batch element:
  - `True`: detaches and keeps the hidden state (sequence continuation).
  - `False`: zeros out the hidden state (new sequence start).

This enables the `RandomOffsetSampler`'s scroll behavior where the RNN can process a long sequence across multiple windows while maintaining state.

#### Forward Pass (`BaseMultiHorizonRNN.forward`)

```python
def forward(self, seq, last_states, is_sequential):
    self._set_hidden_state(is_sequential)
    if last_states is not None:
        self.hidden_states = last_states

    rnn_out, self.hidden_states = self._rnn(seq, self.hidden_states)
    rnn_out = self._dropout(rnn_out)
    y_pred = self._head_forward(rnn_out)

    return y_pred, detached_hidden_states, info
```

Returns:
- `y_pred`: Model predictions `(batch_size, seq_len, output_dim)`.
- `detached_hidden_states`: For passing to the next sub-sequence.
- `info`: Dict with `"rnn_out"` tensor for diagnostics.

### 4.2 `SingleHeadRNN`

Defined in `models/rnn/single_head_rnn.py`. Extends `BaseMultiHorizonRNN` with a single shared output head for all targets.

**Classification head:**
```python
nn.Sequential(
    nn.Linear(hidden_size, hidden_size // 2),  # 128 -> 64
    nn.SiLU(),
    nn.Dropout(0.1),
    nn.Linear(hidden_size // 2, num_classes * num_targets)  # 64 -> 3 * N
)
```
Output shape: `(batch_size, seq_len, num_classes * num_targets)`.

**Regression head:**
```python
nn.Sequential(
    nn.Linear(hidden_size, hidden_size // 2),  # 128 -> 64
    nn.SiLU(),
    nn.Dropout(0.1),
    nn.Linear(hidden_size // 2, num_targets)   # 64 -> N
)
```
Output shape: `(batch_size, seq_len, num_targets)`.

---

## 5. `PredictionModelWrapper`

Defined in `models/prediction_model_wrapper.py`. This wrapper adds:
1. **Sub-sequence processing**: Splits long sequences into chunks of `sub_seq_len`.
2. **Loss computation**: Manages loss function setup and masked loss calculation.
3. **Entropy scheduling**: Optional curriculum-based entropy thresholding for classification.

### 5.1 Sub-Sequence Processing

The `forward()` method is a **generator** that yields results for each sub-sequence chunk:

```python
def forward(self, seq, compute_loss, targets=None, mask=None, ...):
    start_idx = 0
    last_states = None
    while start_idx < seq.shape[1]:
        sub_seq = seq[:, start_idx:start_idx + self._sub_seq_len]
        y_pred, last_states, info = self._model(sub_seq, last_states, ...)

        if compute_loss:
            yield y_pred, info, self._compute_loss(y_pred, sub_targets, sub_mask, ...)
        else:
            yield y_pred, info

        start_idx += self._sub_seq_len
```

For a sequence of length 5000 with `sub_seq_len=500`, this yields 10 chunks. The `last_states` from each chunk are passed to the next, maintaining RNN continuity. This avoids memory issues with very long sequences while preserving temporal context.

The first sub-sequence applies the warm-up mask; subsequent sub-sequences do not.

### 5.2 Loss Function Setup

Loss is configured via `loss_fn_cfg`:

| `fn_name` | PyTorch Class | Mode |
|---|---|---|
| `mse` | `nn.MSELoss(reduction="none")` | Regression |
| `mae` | `nn.L1Loss(reduction="none")` | Regression |
| `huber` | `nn.HuberLoss(reduction="none")` | Regression |
| `cross_entropy` | `nn.CrossEntropyLoss(reduction="none")` | Classification |

All losses use `reduction="none"` so that the mask can be applied per-element.

### 5.3 Loss Computation: `_compute_loss()`

```python
def _compute_loss(self, y_pred, y_true, mask, apply_warm_up_mask):
```

**Steps:**
1. **Warm-up masking** (training only, first sub-sequence only): Sets `mask[:, 0:warm_up_steps] = 0`, zeroing out the first N timesteps where the RNN hidden state hasn't stabilized.
2. **Shape handling for cross-entropy**:
   - Reshapes `y_pred` from `(B, T, num_classes, num_targets)` to `(B*T, num_classes, num_targets)`.
   - Reshapes `y_true` from `(B, T, num_targets)` to `(B*T, num_targets)`.
   - Flattens mask to `(B*T,)`.
3. **Entropy masking** (optional): If an entropy scheduler is active, masks out predictions with entropy above the current threshold. This implements a curriculum where the model only trains on samples it's confident about.
4. **Masked mean loss**: `(loss * mask).sum() / mask.sum()` -- averages loss over non-masked positions only.

### 5.4 Entropy Threshold Scheduler

For classification with `entropy_threshold_scheduler.type = "linear"`:

```python
class LinearEntropyScheduler:
    # Threshold decays linearly from initial_threshold to final_threshold
    # over [start_epoch, end_epoch]
```

- At each epoch, `model.start_epoch(epoch)` calls `scheduler.step()` to update the threshold.
- Predictions with normalized entropy above the threshold are masked out of the loss.
- Entropy is computed as: `H = -sum(p * log2(p)) / log2(num_classes)`, normalized to [0, 1].
- The scheduler stops stepping if fewer than `min_points` samples pass the entropy filter (prevents training on too few points).

### 5.5 Classification Output Reshaping

For classification, the raw model output `(B, T, num_classes * num_targets)` is reshaped inside the wrapper to `(B, T, num_classes, num_targets)`. This separates the class logits from target horizons for proper cross-entropy computation.

### 5.6 Model Saving

```python
def save_model(self, best_model_path):
    if model_type == "lstm":
        torch.save(self.unwrapped_model, best_model_path)  # pickle
    elif model_type == "xlstm":
        torch.save(self.unwrapped_model.state_dict(), best_model_path)  # state dict
```

---

## 6. Architecture Diagram

```
Input: seq (B, T, F)
        |
        v
+-------------------+
| RNN Backbone      |    LSTM / xLSTM / RTU
| (num_layers deep) |    hidden_size = 128
+-------------------+
        |
        v
   rnn_out (B, T, hidden_size)
        |
        v
+-------------------+
| Dropout           |
+-------------------+
        |
        v
+-------------------+
| Output Head       |    Linear(128, 64) -> SiLU -> Dropout(0.1) -> Linear(64, output_dim)
+-------------------+
        |
        v
   y_pred (B, T, output_dim)

   Classification: output_dim = num_classes * num_targets
   Regression:     output_dim = num_targets
```

Wrapped by `PredictionModelWrapper`:
```
seq (B, T_full, F)
  |
  | split into chunks of sub_seq_len
  v
for each chunk:
  -> RNN forward (with state continuity)
  -> reshape (classification only)
  -> compute masked loss
  -> yield (y_pred, info, loss)
```
