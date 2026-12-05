from pathlib import Path
import os
import logging
logger = logging.getLogger(__name__) # module level logging
import argparse
# set project root directory to ensure relative paths work
os.environ["PROJECT_ROOT"] = str(Path(__file__).parent)
os.chdir(os.environ["PROJECT_ROOT"])

from dotenv import load_dotenv
import hydra
import torch
from omegaconf import DictConfig, OmegaConf
from hydra.core.hydra_config import HydraConfig
from hydra.core.global_hydra import GlobalHydra

from ml_predictor.models import create_model
from ml_predictor.dataset.data_loader import load_data
from ml_predictor.trainer import Trainer
from ml_predictor.dataset.compute_targets import compute_targets_if_misssing
from ml_predictor.alpha_encoder import encode_alpha


# options:
# - dev_config.yaml: for quick debugging codes
# - train_config.yaml: for real training
# - test_rnn_train_config.yaml: for testing rnn training
DEFAULT_HYDRA_CONFIG_NAME = "train_config.yaml"

def _initialize():
    load_dotenv()
    # parse arguments
    parser = argparse.ArgumentParser()
    parser.add_argument('-cn', '--config-name', type=str, required=False, default=DEFAULT_HYDRA_CONFIG_NAME, help='Hydra config_name')
    return parser.parse_args()

@hydra.main(version_base=None, config_path="config", config_name=DEFAULT_HYDRA_CONFIG_NAME)
def sl_train(cfg: DictConfig):
    OmegaConf.set_struct(cfg, False)

    device = torch.device(
        'cuda' if torch.cuda.is_available() else 'cpu'
    )

    # Extract data loaders per split
    data_loaders, input_size, (alpha_names, target_names) = load_data(
        **cfg.data, device=device
    )

    # Initialize model
    model = create_model(
        input_size=input_size,
        num_targets=len(target_names),
        model_cfg=cfg.model,
        device=device,
        # The branched encoder routes columns by NAME, so it needs the ordered
        # alpha names. Other encoders absorb and ignore it via **rnn_kwargs.
        alpha_names=alpha_names,
    )

    output_dir = Path(HydraConfig.get().runtime.output_dir)
    trainer = Trainer(
        model=model,
        device=device,
        trainer_cfg=cfg.trainer,
        train_loader=data_loaders["train"],
        val_loader=data_loaders["validation"],
        target_names=target_names,
        output_dir=output_dir,
        eval_metrics_cfg=cfg.eval_metrics,
        saved_model_analysis_cfg=cfg.saved_model_analysis,
        config_to_wandb_if_enabled=OmegaConf.to_container(cfg, resolve=True)
    )
    objective = trainer.train()
    
    # encode alphas for downstream consumers
    if cfg.encoded_feature_writer.enabled:
        encode_alpha(
            model=model,
            symbols=cfg.data.symbols, 
            data_split=cfg.data.data_split, 
            tag=cfg.data.tag,
            reduce_every_x_ms=cfg.data.reduce_every_x_ms, 
            subsampler_cfg=cfg.data.subsampler_cfg, 
            chunk_size=cfg.encoded_feature_writer.chunk_size,
            alpha_names_to_append=cfg.encoded_feature_writer.alpha_names_to_append,
            market_data_path=Path(cfg.data.market_data_path), 
            device=device
        )

    return objective


if __name__ == "__main__":
    args = _initialize()

    # Initialize Hydra using compose so that we can process data in a single run mode
    hydra.initialize(config_path="config", version_base=None)
    # Load the config
    cfg = hydra.compose(config_name=args.config_name)
    data_cfg = OmegaConf.to_container(cfg.data, resolve=True)
    # Set the logging level
    logging.basicConfig(level=logging.INFO)
    if DEFAULT_HYDRA_CONFIG_NAME in ["train_config.yaml", "dev_config.yaml"]:
        compute_targets_if_misssing(data_cfg)
    elif DEFAULT_HYDRA_CONFIG_NAME == "test_rnn_train_config.yaml":
        pass
    else:
        raise ValueError(f"Unknown config name: {DEFAULT_HYDRA_CONFIG_NAME}")

    GlobalHydra.instance().clear()
    sl_train()
    logging.info("Done.")
