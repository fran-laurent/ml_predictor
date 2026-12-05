import logging
logger = logging.getLogger(__name__)
from pathlib import Path
import os
from typing import Optional, Dict, Any, List
import csv
from copy import deepcopy
from contextlib import ExitStack

from tqdm import tqdm
import torch
import torch.nn as nn
import torch.optim as optim
import wandb
import numpy as np
from hydra.core.hydra_config import HydraConfig
from omegaconf.errors import MissingMandatoryValue

from ml_predictor.metrics import EvaluationMetricsCalculator
from ml_predictor.saved_model_analysis import SavedModelAnalyzer


class Trainer:

    def __init__(
        self,
        model: nn.Module,
        device: torch.device,
        trainer_cfg: Dict[str, Any],
        train_loader: torch.utils.data.DataLoader, 
        val_loader: torch.utils.data.DataLoader,
        target_names: List[str],
        output_dir: Path,
        eval_metrics_cfg: dict,
        saved_model_analysis_cfg: dict,
        config_to_wandb_if_enabled: Optional[Dict[str, Any]] = None
    ):
        self._model = model
        self._device = device
        self._parse_trainer_cfg(trainer_cfg, config_to_wandb_if_enabled, output_dir)
        self._train_loader = train_loader
        self._val_loader = val_loader
        self._target_names = target_names
        self._output_dir = output_dir
        self._model_output_folder = output_dir/model.unwrapped_model.__class__.__name__
        self._best_epoch = None
        self._metric_to_optimize = eval_metrics_cfg.metric_to_optimize
        self._set_lr_scheduler(trainer_cfg.get("lr_scheduler"))
        self._eval_metrics_calculator = EvaluationMetricsCalculator(
            metrics_cfg=eval_metrics_cfg.metrics_cfg, 
            target_names=target_names
        )

        if saved_model_analysis_cfg.enabled:
            saved_model_analysis_cfg = deepcopy(saved_model_analysis_cfg)
            saved_model_analysis_cfg.pop("enabled")
            self._saved_model_analyzer = SavedModelAnalyzer(
                saved_model_analysis_dir=output_dir / "saved_model_analysis",
                device=device,
                use_wandb=trainer_cfg.wandb.use_wandb,
                **saved_model_analysis_cfg
            )

        os.makedirs(self._model_output_folder)
        
        # Initialize CSV logging for HPO runs (detect by presence of multirun in output path)
        self._csv_writers = None
        self._csv_files = None
        self._is_hpo_run = "multirun" in str(output_dir)
        # Log target names being trained on
        logger.info(f"Training targets: {', '.join(self._target_names)}")

    @property
    def best_model_path(self) -> Path:
        assert self._best_epoch is not None
        
        return self._model_output_folder/f"epoch_{self._best_epoch}.pth"

    def _set_optimizer(self, optimizer_cfg: Dict[str, Any]):
        self._optimizer = optim.AdamW(
            self._model.parameters(), 
            lr=optimizer_cfg.lr, 
            weight_decay=optimizer_cfg.weight_decay
        )

    def _set_lr_scheduler(self, lr_scheduler_cfg: Optional[Dict[str, Any]]):
        """Build the LR scheduler. It is stepped once per epoch on a validation
        metric (see `_step_lr_scheduler`), not on the epoch count.

        `lr_scheduler_cfg.metric: null` falls back to the checkpoint metric
        (`eval_metrics.metric_to_optimize`), and `mode: null` to its direction.
        """
        self._lr_scheduler = None
        if lr_scheduler_cfg is None or lr_scheduler_cfg.get("type") is None:
            return

        match lr_scheduler_cfg.type:
            case "reduce_on_plateau":
                metric = lr_scheduler_cfg.get("metric") or self._metric_to_optimize.name
                mode = lr_scheduler_cfg.get("mode")
                if mode is None:
                    if metric != self._metric_to_optimize.name:
                        raise ValueError(
                            f"lr_scheduler.mode must be set (max | min) when lr_scheduler.metric "
                            f"({metric}) differs from metric_to_optimize ({self._metric_to_optimize.name})"
                        )
                    mode = {"maximize": "max", "minimize": "min"}[self._metric_to_optimize.direction]
                if mode not in ("max", "min"):
                    raise ValueError(f"lr_scheduler.mode must be 'max' or 'min', got {mode!r}")

                self._lr_scheduler_metric = metric
                self._lr_scheduler = optim.lr_scheduler.ReduceLROnPlateau(
                    self._optimizer,
                    mode=mode,
                    factor=lr_scheduler_cfg.factor,
                    patience=lr_scheduler_cfg.patience,
                    threshold=lr_scheduler_cfg.threshold,
                    threshold_mode="abs",
                    cooldown=lr_scheduler_cfg.cooldown,
                    min_lr=lr_scheduler_cfg.min_lr,
                )
                logger.info(
                    f"LR scheduler: ReduceLROnPlateau on validation '{metric}' (mode={mode}, "
                    f"factor={lr_scheduler_cfg.factor}, patience={lr_scheduler_cfg.patience}, "
                    f"threshold={lr_scheduler_cfg.threshold}, min_lr={lr_scheduler_cfg.min_lr})"
                )
            case _:
                raise ValueError(f"Unknown lr_scheduler type: {lr_scheduler_cfg.type}")

    @property
    def _current_lr(self) -> float:
        return self._optimizer.param_groups[0]["lr"]

    def _step_lr_scheduler(self, avg_val_metrics: Dict[str, float]):
        if self._lr_scheduler is None:
            return
        if self._lr_scheduler_metric not in avg_val_metrics:
            raise KeyError(
                f"lr_scheduler.metric '{self._lr_scheduler_metric}' is not a validation metric. "
                f"Available: {sorted(avg_val_metrics)}"
            )
        lr_before = self._current_lr
        self._lr_scheduler.step(float(avg_val_metrics[self._lr_scheduler_metric]))
        if self._current_lr < lr_before:
            logger.info(
                f"Validation '{self._lr_scheduler_metric}' plateaued: "
                f"lr {lr_before:.3g} -> {self._current_lr:.3g}"
            )

    def _parse_trainer_cfg(
        self, 
        trainer_cfg: Dict[str, Any],
        config_to_wandb_if_enabled: Optional[Dict[str, Any]],
        output_dir: Path,
    ):
        self._epochs = trainer_cfg.epochs
        self._set_optimizer(trainer_cfg.optimizer)
        self._use_wandb = trainer_cfg.wandb.use_wandb
        if self._use_wandb:
            assert config_to_wandb_if_enabled is not None
            self._config_to_wandb = config_to_wandb_if_enabled
            self._wandb_dir = str(output_dir / "wandb")
            self._wandb_cfg = trainer_cfg.wandb

    def _init_csv_logging_files(self, stack: ExitStack):
        """Setup CSV logging for HPO runs"""
        # Ensure the output directory exists
        self._output_dir.mkdir(parents=True, exist_ok=True)
        
        # Open files and create writers
        self._train_csv_file = stack.enter_context(open(self._output_dir / "train_metrics.csv", 'w', newline=''))
        self._val_csv_file = stack.enter_context(open(self._output_dir / "val_metrics.csv", 'w', newline=''))
        
        logger.info(f"HPO CSV logging setup - Output dir: {self._output_dir}")
        
        # We'll initialize the actual CSV writers after we know the metric names
        # from the first epoch
        self._csv_initialized = False

    def _initialize_csv_writers(self, train_metrics: Dict[str, float], val_metrics: Dict[str, float]):
        """Initialize CSV writers with headers based on actual metric names"""
            
        # Create headers: epoch + loss + other metrics
        train_headers = ["epoch", "loss"] + sorted([k for k in train_metrics.keys() if k != "loss"])
        val_headers = ["epoch", "loss"] + sorted([k for k in val_metrics.keys() if k != "loss"])
        
        self._train_csv_writer = csv.DictWriter(self._train_csv_file, fieldnames=train_headers)
        self._val_csv_writer = csv.DictWriter(self._val_csv_file, fieldnames=val_headers)
        
        # Write headers
        self._train_csv_writer.writeheader()
        self._val_csv_writer.writeheader()
        
        self._csv_initialized = True
        logger.info(f"Initialized CSV logging: {self._train_csv_file.name} and {self._val_csv_file.name}")

    def _write_metrics_to_csv(self, epoch: int, train_metrics: Dict[str, float], val_metrics: Dict[str, float], 
                             train_loss: float, val_loss: float):
        """Write metrics to CSV files"""
        assert self._csv_initialized
        
        # Prepare train metrics row
        train_row = {"epoch": epoch, "loss": train_loss}
        train_row.update(train_metrics)
        
        # Prepare val metrics row  
        val_row = {"epoch": epoch, "loss": val_loss}
        val_row.update(val_metrics)
        
        # Write rows
        self._train_csv_writer.writerow(train_row)
        self._val_csv_writer.writerow(val_row)
        
        # Flush to ensure data is written
        self._train_csv_file.flush()
        self._val_csv_file.flush()

    def _init_wandb(self, stack: ExitStack):
        # Set offline mode if specified
        if self._wandb_cfg.offline:
            os.environ["WANDB_MODE"] = "offline"
        
        wandb_name = self._wandb_cfg.run_name_prefix + "_" + str(self._output_dir.name)
        try:
            job_id = HydraConfig.get().job.id
            wandb_name += f"_job_id_{job_id}"
            wandb_tags = self._wandb_cfg.tags + [job_id]
        except MissingMandatoryValue:
            wandb_tags = self._wandb_cfg.tags

        stack.enter_context(wandb.init(
            project=self._wandb_cfg.project,
            dir=self._wandb_dir,
            entity=self._wandb_cfg.entity,
            name=wandb_name,
            tags=wandb_tags,
            notes=self._wandb_cfg.notes,
            config=self._config_to_wandb
        ))

    def _log_to_wandb(
        self,
        epoch: int,
        avg_train_metrics: Dict[str, float],
        avg_val_metrics: Dict[str, float],
        avg_train_loss: float,
        avg_val_loss: float,
    ):
        # Log metrics
        log_dict = {
            "epoch": epoch,
            "eval_metrics_train/loss": avg_train_loss,
            "eval_metrics_validation/loss": avg_val_loss,
            "lr": self._current_lr,
        }
        # Add training metrics
        for metric_name, value in avg_train_metrics.items():
            log_dict[f"eval_metrics_train/{metric_name}"] = value
        # Add validation metrics
        for metric_name, value in avg_val_metrics.items():
            log_dict[f"eval_metrics_validation/{metric_name}"] = value

        wandb.log(log_dict)

    def _save_model_if_improved(self, avg_val_metrics: dict, best_val_metric: float, epoch: int):
        """
        Check if the current model performs better than the previous best and save it if so.
        
        Args:
            avg_val_metrics: Dictionary of validation metrics
            best_val_metric: Current best metric value
            epoch: Current epoch number
            
        Returns:
            Updated best_val_metric value
        """
        # Select the metric to use for checkpoint saving
        checkpoint_metric = avg_val_metrics[self._metric_to_optimize.name]
        
        if self._metric_to_optimize.direction == "maximize":
            is_improvement = checkpoint_metric > best_val_metric if best_val_metric is not None else True
        elif self._metric_to_optimize.direction == "minimize":
            is_improvement = checkpoint_metric < best_val_metric if best_val_metric is not None else True
        else:
            raise ValueError(f"Invalid direction: {self._metric_to_optimize.direction}")

        if is_improvement:
            self._best_epoch = epoch
            
            # Always save model when it improves
            self._save_model()
            logger.info(f"Saved new best model with avg best metric = {checkpoint_metric:.4f}")
            if hasattr(self, "_saved_model_analyzer"):
                self._saved_model_analyzer.run(self._model, epoch)

            # Log best model to wandb
            if self._use_wandb:
                wandb.run.summary["best_epoch"] = epoch
                wandb.run.summary["best_metric"] = checkpoint_metric
                
            return checkpoint_metric
        else:
            return best_val_metric

    def train(self):
        with ExitStack() as stack:
            if self._use_wandb:
                self._init_wandb(stack)
            if self._is_hpo_run:
                self._init_csv_logging_files(stack)

            best_val_metric = None
            for epoch, avg_train_metrics, avg_val_metrics, avg_train_loss, avg_val_loss in self._train_loop():
                # Save best model
                avg_val_metrics["validation_loss"] = avg_val_loss
                with torch.no_grad():
                    self._model.eval()
                    best_val_metric = self._save_model_if_improved(avg_val_metrics, best_val_metric, epoch)
                    self._model.train()
        
                # Enhanced logging with all metrics
                log_message = f"Epoch {epoch}: avg. train loss = {avg_train_loss:.4f}, "
                log_message += f"avg. val loss = {avg_val_loss:.4f}, lr = {self._current_lr:.3g}."
                logger.info(log_message)

                if self._use_wandb:
                    # logs the lr this epoch was trained with, before the scheduler updates it
                    self._log_to_wandb(epoch, avg_train_metrics, avg_val_metrics, avg_train_loss, avg_val_loss)

                self._step_lr_scheduler(avg_val_metrics)

                # Initialize CSV writers on first epoch (when we know metric names)
                if self._is_hpo_run and not self._csv_initialized:
                    self._initialize_csv_writers(avg_train_metrics, avg_val_metrics)
                
                # Write metrics to CSV for HPO runs
                if self._is_hpo_run:
                    self._write_metrics_to_csv(epoch, avg_train_metrics, avg_val_metrics, avg_train_loss, avg_val_loss)

            logger.info("Training complete!")
            return best_val_metric

    def _train_loop(self):
        """
        Train the model for the specified number of epochs.
        
        Args:
            None
        
        Returns:
            Epoch metrics
        """
        for epoch in range(self._epochs):
            self._model.train()
            self._model.start_epoch(epoch)

            train_loss = 0
            train_metrics = {}
            for batch in tqdm(self._train_loader, desc=f"Epoch {epoch}"):
                y_pred_list = []
                targets = batch["targets"]
                # Forward pass
                for y_pred, _, loss in self._model(**batch, compute_loss=True):
                    y_pred_list.append(y_pred.detach().cpu())
                    self._optimizer.zero_grad() # resets the gradients of all optimized parameters to zero 
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(self._model.parameters(), 1.0)  # Gradient clipping
                    self._optimizer.step()
                    assert loss.item() != torch.nan, "Loss is nan"
                    train_loss += loss.item()

                y_pred = torch.cat(y_pred_list, dim=1)
                with torch.no_grad():
                    # compute metrics on cpu
                    train_batch_metrics = self._eval_metrics_calculator(y_pred, targets)
                    self._log_new_metrics(train_batch_metrics, train_metrics)

            # Validation step
            val_loss, val_metrics = self.validate(epoch)

            avg_train_loss = train_loss / len(self._train_loader)
            avg_val_loss = val_loss / len(self._val_loader)
            avg_train_metrics = {metric: float(value.mean()) for metric, value in train_metrics.items()}
            avg_val_metrics = {metric: float(value.mean()) for metric, value in val_metrics.items()}
            
            # Return the best validation metric for HPO, or None for regular training
            yield (
                epoch, 
                avg_train_metrics,
                avg_val_metrics,
                avg_train_loss,
                avg_val_loss
            )

    def validate(self, epoch:int) -> dict:
        self._model.eval()
        val_loss = 0
        metrics = {}
        with torch.no_grad():
            for batch in tqdm(self._val_loader, desc=f"Validation {epoch}"):
                y_pred_list = []
                targets = batch["targets"]
                for y_pred, _, loss in self._model(**batch, compute_loss=True):
                    y_pred_list.append(y_pred.cpu())
                    val_loss += loss.item()

                y_pred = torch.cat(y_pred_list, dim=1)
                if self._eval_metrics_calculator is not None:
                    batch_metrics = self._eval_metrics_calculator(y_pred, targets)
                    self._log_new_metrics(batch_metrics, metrics)

        return val_loss, metrics
    
    def _log_new_metrics(self, new_metrics:dict, metrics_out: dict):
        if metrics_out == {}:
            for metric_name, value in new_metrics.items():
                metrics_out[metric_name] = value.cpu().numpy()
        else: # accumulate results
            for metric_name, value in new_metrics.items():
                metrics_out[metric_name] = np.vstack([metrics_out[metric_name], value.cpu().numpy()])

    def _save_model(self):
        self._model.save_model(self.best_model_path)
        if self._use_wandb:
            # save the model to wandb
            wandb.save(self.best_model_path)
