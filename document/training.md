# Training

## Overview

The `Trainer` class in `trainer.py` orchestrates the full training loop: epoch iteration, forward/backward passes, validation, model checkpointing, evaluation metrics, and logging to Weights & Biases (W&B) and CSV. It receives pre-built DataLoaders, a wrapped model, and configuration, then runs training for a configured number of epochs.

---

## 1. Trainer Initialization

```python
# train.py:sl_train()
trainer = Trainer(
    model=model,                    # PredictionModelWrapper
    device=device,
    trainer_cfg=cfg.trainer,
    train_loader=data_loaders["train"],
    val_loader=data_loaders["validation"],
    target_names=target_names,
    output_dir=output_dir,          # Hydra output directory
    eval_metrics_cfg=cfg.eval_metrics,
    saved_model_analysis_cfg=cfg.saved_model_analysis,
    config_to_wandb_if_enabled=OmegaConf.to_container(cfg, resolve=True)
)
objective = trainer.train()
```

### Initialization Steps

1. **Optimizer setup**: Creates `AdamW` with configured learning rate and weight decay.
   ```python
   # config/trainer/default.yaml
   optimizer:
       lr: 0.0001
       weight_decay: 1e-3
   ```

2. **W&B setup**: Stores config for deferred initialization (initialized lazily in `train()`).

3. **Evaluation metrics**: Creates an `EvaluationMetricsCalculator` that matches target columns by regex and dispatches to metric functions (see Section 6).

4. **Model analysis** (optional): If `saved_model_analysis.enabled`, creates a `SavedModelAnalyzer` that runs post-hoc analysis on the best model whenever it improves.

5. **Output directory**: Creates `<output_dir>/<ModelClassName>/` for saving model checkpoints.

6. **HPO detection**: If `"multirun"` appears in the output path, enables CSV logging for hyperparameter optimization runs.

---

## 2. Training Configuration

```yaml
# config/trainer/default.yaml
epochs: 500
wandb:
    project: Supervised_Feature_Learning
    entity: null
    run_name_prefix: ${now:%Y-%m-%d}
    offline: false
optimizer: # AdamW
    lr: 0.0001
    weight_decay: 1e-3
lr_scheduler: # ReduceLROnPlateau on a validation metric, see config/trainer/default.yaml
    type: reduce_on_plateau
    metric: classification_accuracy_mean
```

---

## 3. The `train()` Method

```python
def train(self):
    with ExitStack() as stack:
        if self._use_wandb:
            self._init_wandb(stack)
        if self._is_hpo_run:
            self._init_csv_logging_files(stack)

        best_val_metric = None
        for epoch, avg_train_metrics, avg_val_metrics, avg_train_loss, avg_val_loss in self._train_loop():
            # Save best model
            best_val_metric = self._save_model_if_improved(...)
            # Log to W&B and CSV
            ...

    return best_val_metric
```

The method uses `ExitStack` to manage W&B and CSV file contexts. It returns the best validation metric value (used as the objective for HPO).

---

## 4. Training Loop: `_train_loop()`

This is a generator that yields epoch results. For each epoch:

### 4.1 Epoch Setup

```python
self._model.train()
self._model.start_epoch(epoch)  # updates entropy scheduler threshold
```

### 4.2 Training Pass

```python
for batch in tqdm(self._train_loader):
    y_pred_list = []
    targets = batch["targets"]

    for y_pred, _, loss in self._model(**batch, compute_loss=True):
        y_pred_list.append(y_pred.detach().cpu())
        self._optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self._model.parameters(), 1.0)
        self._optimizer.step()
        train_loss += loss.item()

    # Compute metrics on full prediction
    y_pred = torch.cat(y_pred_list, dim=1)
    train_batch_metrics = self._eval_metrics_calculator(y_pred, targets)
```

**Key details:**

- The model's `forward()` is a **generator** that yields sub-sequence chunks (see model_creation.md). Each yielded chunk triggers an independent gradient update. This means a single batch may produce multiple optimizer steps if `seq_len > sub_seq_len`.

- **Gradient clipping**: `clip_grad_norm_(model.parameters(), 1.0)` prevents gradient explosion, common in RNN training.

- **Sub-sequence predictions are concatenated** (`torch.cat(y_pred_list, dim=1)`) before computing evaluation metrics, so metrics reflect the full sequence.

### 4.3 Validation Pass

```python
def validate(self, epoch) -> (val_loss, metrics):
    self._model.eval()
    with torch.no_grad():
        for batch in self._val_loader:
            for y_pred, _, loss in self._model(**batch, compute_loss=True):
                val_loss += loss.item()
            # Compute metrics
            batch_metrics = self._eval_metrics_calculator(y_pred, targets)
```

Same structure as training but:
- Model is in `eval()` mode (dropout disabled, batch norm uses running stats).
- No gradient computation (`torch.no_grad()`).
- No optimizer step.

### 4.4 Epoch Summary

Metrics are averaged:
```python
avg_train_loss = train_loss / len(self._train_loader)
avg_val_loss = val_loss / len(self._val_loader)
avg_train_metrics = {metric: value.mean() for ...}
avg_val_metrics = {metric: value.mean() for ...}
```

Metrics from individual batches are accumulated via `np.vstack` and then averaged across all batches at epoch end.

---

## 5. Model Checkpointing

### `_save_model_if_improved()`

After each epoch, the validation metric specified by `metric_to_optimize` is compared against the current best:

```yaml
# config/eval_metrics/classification.yaml
metric_to_optimize:
    name: hit_ratio_ln_return_discounted_sum_gamma_0.99999498284_classification
    direction: maximize
```

| Parameter | Description |
|---|---|
| `name` | Key in `avg_val_metrics` to track |
| `direction` | `"maximize"` or `"minimize"` |

If the current epoch's metric improves:
1. Saves the model to `<output_dir>/<ModelClass>/epoch_<N>.pth`.
2. If `SavedModelAnalyzer` is configured, runs model analysis (e.g., hit-ratio-vs-entropy plots).
3. Logs the best epoch and metric to W&B summary.

---

## 6. Evaluation Metrics

### `EvaluationMetricsCalculator` (`metrics/__init__.py`)

This class dispatches metric computation to specialized functions based on config. Each metric function is matched to target columns via regex.

```yaml
# Classification metrics example
metrics_cfg:
    compute_classification_hit_ratio:
        column_regex: .*_classification
        entropy_ths: 1       # 1 = disabled
        num_classes: 3

    compute_classification_accuracy:
        column_regex: .*_classification
        entropy_ths: 1

    compute_classification_entropy:
        column_regex: .*_classification
```

### Available Metrics

#### `compute_classification_hit_ratio`

Measures directional prediction accuracy (up/down/neutral), collapsing multi-class predictions into 3 directions:
- Classes above middle index -> "up" (+1)
- Classes below middle index -> "down" (-1)
- Middle class -> "neutral" (0)

Hit ratio = (correct direction predictions) / (total predictions).

Optionally filters by prediction entropy: only evaluates predictions with normalized entropy <= `entropy_ths`.

#### `compute_classification_accuracy`

Standard multi-class accuracy: `argmax(y_pred) == y_true`. Also supports entropy filtering.

#### `compute_classification_entropy`

Average normalized entropy of the model's softmax predictions. Values near 0 indicate high confidence; values near 1 indicate uniform (uncertain) predictions.

Entropy formula:
```
H = -sum(p * log2(p)) / log2(num_classes)
```

#### `compute_return_target_hit_ratio` (Regression)

For regression targets, discretizes predictions and true values into up/flat/down using a basis-point threshold, then computes:
- `hit_ratio`: fraction of correct direction predictions.
- `dir_hit_ratio`: same but excluding flat cases (only evaluates when true movement is non-flat).

---

## 7. Logging

### W&B Logging

If enabled (`trainer.wandb.use_wandb: true`):

- **Per-epoch log**: `eval_metrics_train/<metric>`, `eval_metrics_validation/<metric>`, plus train/val loss.
- **Summary**: `best_epoch` and `best_metric` are stored in the W&B run summary.
- **Model artifacts**: Best model checkpoint is saved to W&B via `wandb.save()`.
- **Config**: Full Hydra config is logged as W&B config for reproducibility.

### CSV Logging (HPO Runs)

For hyperparameter optimization runs (detected by `"multirun"` in the output path), metrics are written to:
- `<output_dir>/train_metrics.csv`
- `<output_dir>/val_metrics.csv`

Each row contains: `epoch`, `loss`, and all computed metrics.

---

## 8. Saved Model Analysis

When `saved_model_analysis.enabled: true`, a `SavedModelAnalyzer` runs after each model improvement. It:

1. Creates its own DataLoaders (using all splits with `torch_loader` sampler, no shuffle, batch_size=10).
2. Runs configured analysis functions on the model's predictions.

Available analyses:
- `plot_hit_ratio_vs_entropy_ths`: Sweeps entropy thresholds and plots hit ratio vs. entropy threshold curves, showing how prediction quality varies with confidence.
- `analyze_prediction`: General prediction analysis.

Results are saved to `<output_dir>/saved_model_analysis/` and optionally logged to W&B.

---

## 9. Complete Training Flow

```
train()
  |
  | Initialize W&B, CSV
  v
_train_loop() [generator, yields per epoch]
  |
  | for epoch in range(epochs):
  |   |
  |   |-- model.train()
  |   |-- model.start_epoch(epoch)  # entropy scheduler step
  |   |
  |   |-- Training pass:
  |   |     for batch in train_loader:
  |   |       for sub_seq_chunk in model(**batch, compute_loss=True):
  |   |         zero_grad -> backward -> clip_grad -> optimizer.step
  |   |       compute train metrics on full prediction
  |   |
  |   |-- Validation pass:
  |   |     model.eval(), torch.no_grad()
  |   |     for batch in val_loader:
  |   |       forward pass, accumulate val_loss and metrics
  |   |
  |   |-- yield (epoch, train_metrics, val_metrics, train_loss, val_loss)
  |   |
  |   v
  | Back in train():
  |   |-- _save_model_if_improved()
  |   |     if improved: save checkpoint, run saved_model_analysis
  |   |-- Log to W&B
  |   |-- Write to CSV (HPO)
  |
  v
return best_val_metric  # objective for HPO
```
