from pathlib import Path
import logging
logger = logging.getLogger(__name__)
from typing import List, Dict
import shutil
import os
# set project root directory to ensure relative paths work
os.environ["PROJECT_ROOT"] = str(Path(__file__).parent)
os.chdir(os.environ["PROJECT_ROOT"])

import torch
from torch.utils.data._utils.collate import default_collate
import pandas as pd
from omegaconf import DictConfig, OmegaConf
from tqdm import tqdm
import hydra
import yaml

from alpha_storage_manager.core.config import load_app_config
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager

from ml_predictor.dataset.compute_targets import compute_targets_if_misssing
from ml_predictor.dataset.data_loader import load_data
from ml_predictor.models import create_model
from ml_predictor.dataset.prediction_data_handler import PredictionDataHandler
from ml_predictor.models.prediction_model_wrapper import PredictionModelWrapper
from ml_predictor.cp_market_data import cp_market_data


def encode_alpha(
    model: PredictionModelWrapper,
    symbols: List[str],
    data_split: Dict[str, List[str]],
    tag: str,
    reduce_every_x_ms: int,
    subsampler_cfg: dict,
    chunk_size: int,
    alpha_names_to_append: List[str],
    market_data_path: Path,
    device: torch.device
) -> None:
    logging.info("Running encode alpha...")
    model = model.to(device)
    model.eval()
    data_handler = PredictionDataHandler(tag, reduce_every_x_ms, subsampler_cfg, market_data_path)
    if subsampler_cfg["type"] == "event_based":
        num_start_points = 1
    elif subsampler_cfg["type"] == "every_x_step":
        num_start_points = subsampler_cfg["ms_step_size"]
    else:
        raise ValueError(f"Unknown subsampler type: {subsampler_cfg['type']}")

    for symbol in symbols:
        for _, dates in data_split.items():
            for date in dates:
                logging.info(f"Encoding {symbol} on {date}...")
                for file_index in tqdm(range(num_start_points)):
                    sample = data_handler.read_raw_start_point_file(symbol, date, file_index)
                    alphas_to_append = sample["seq"][alpha_names_to_append]
                    sample["seq"] = sample["seq"].to_numpy()
                    encoded_alpha = []
                    with torch.no_grad():
                        if chunk_size == 0:
                            chunk_size = sample["seq"].shape[0]

                        for idx in range(0, sample["seq"].shape[0], chunk_size):
                            seq = default_collate([sample["seq"][idx:idx + chunk_size]]).to(torch.float32).to(device)
                            y_pred_list = []
                            for y_pred, info in model(seq, compute_loss=False):
                                y_pred_list.append(y_pred.detach().cpu())
                            
                            y_pred = torch.cat(y_pred_list, dim=1)
                            if model.unwrapped_model.is_classification:
                                # convert the logits to probabilities
                                y_pred = y_pred.transpose(-2, -1)
                                y_pred = torch.softmax(y_pred, dim=-1)
                                y_pred = y_pred.view(y_pred.shape[0], y_pred.shape[1], -1)

                            encoded_alpha.append(_construct_encoded_alpha_array(y_pred, info))
                    
                    encoded_alpha = pd.concat(encoded_alpha, axis=0, ignore_index=True)
                    encoded_alpha.index = alphas_to_append.index
                    encoded_alpha = pd.concat([encoded_alpha, alphas_to_append], axis=1)
                    data_handler.dump_encoded_alpha(
                        encoded_alpha=encoded_alpha.reset_index(), # reset index so that rl pipeline can handle it
                        symbol=sample["symbol"],
                        date=sample["date"],
                        file_index=file_index
                    )

                _upload_encoded_alphas_to_s3(
                    symbol=symbol,
                    tag=tag,
                    date=date,
                    reduce_every_x_ms=reduce_every_x_ms,
                    subsampler_cfg=subsampler_cfg,
                    market_data_path=market_data_path
                )

def _upload_encoded_alphas_to_s3(
    symbol: str,
    tag: str,
    date: str,
    reduce_every_x_ms: int,
    subsampler_cfg: dict,
    market_data_path: Path
):
    mmgilly_data_downloader_cfg = load_app_config(Path(os.environ["PROJECT_ROOT"]) / "config/data/mmgilly_data_manager.yaml")
    mmgilly_data_s3_adapter = S3StorageAdapter(config=mmgilly_data_downloader_cfg)
    mmgilly_data_manager = MMGillyDataManager(storage_adapter=mmgilly_data_s3_adapter, config=mmgilly_data_downloader_cfg)

    if subsampler_cfg['type'] == "every_x_step":
        ms_step_size_int = subsampler_cfg['every_x_step']['ms_step_size']
        subsample_str = f"step_size_{ms_step_size_int}"                        
    elif subsampler_cfg['type'] == "event_based":
        subsample_str = "event_based"
    else:
        raise ValueError(f"invalid subsampler type {subsampler_cfg['type']}.")
    
    mmgilly_data_manager.upload_files(
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=market_data_path,
        extra_subfolders=[f"reduce_every_{reduce_every_x_ms}ms", subsample_str, "encoded_alpha"],
        compress=True,
        overwrite=True,
        streaming_multipart_enabled=True
    )
    logger.info(f"Uploaded encoded alphas for {symbol} on {date}")

def _construct_encoded_alpha_array(y_pred, info):
    # append the probability distribution
    encoded_alpha = y_pred[0].cpu().numpy()
    columns=[f"y_pred_{i}" for i in range(encoded_alpha.shape[1])]
    encoded_alpha = pd.DataFrame(encoded_alpha, columns=columns)
    # append the hidden states
    hidden_states = info["rnn_out"][0].cpu().numpy()
    columns=[f"rnn_out_{i}" for i in range(hidden_states.shape[1])]
    hidden_states = pd.DataFrame(hidden_states, columns=columns)
    encoded_alpha = pd.concat([encoded_alpha, hidden_states], axis=1)
    return encoded_alpha

def cp_encoded_alpha(
    rl_data_folder: Path,
    symbols: List[str],
    data_split: Dict[str, List[str]],
    tag: str,
    reduce_every_x_ms: int,
    subsampler_cfg: dict
):
    # first aggregate all dates
    dates = []
    for _, split_dates in data_split.items():
        dates.extend(split_dates)

    if subsampler_cfg["type"] == "event_based":
        subsampler_folder = "event_based"
    elif subsampler_cfg["type"] == "every_x_step":
        subsampler_folder = f"step_size_{subsampler_cfg['every_x_step']['ms_step_size']}"
    else:
        raise ValueError(f"Unknown subsampler type: {subsampler_cfg['type']}")

    for symbol in symbols:
        for date in dates:
            logger.info(f"Copying encoded alpha for {symbol} on {date}...")
            # copy encoded alpha
            src_alpha_folder = Path("market_data")/symbol/tag/date \
                /f"reduce_every_{reduce_every_x_ms}ms"/subsampler_folder/"encoded_alpha"
            tgt_alpha_folder = rl_data_folder/"market_data"/symbol/tag/date \
                /f"reduce_every_{reduce_every_x_ms}ms"/subsampler_folder/"alphas"

            # remove old data
            if tgt_alpha_folder.exists():
                shutil.rmtree(tgt_alpha_folder)

            shutil.copytree(src_alpha_folder, tgt_alpha_folder)

            # copy prices
            src_price_folder = Path("market_data")/symbol/tag/date \
                /f"reduce_every_{reduce_every_x_ms}ms"/subsampler_folder/"prices"
            tgt_price_folder = rl_data_folder/"market_data"/symbol/tag/date \
                /f"reduce_every_{reduce_every_x_ms}ms"/subsampler_folder/"prices"

            # remove old data
            if tgt_price_folder.exists():
                shutil.rmtree(tgt_price_folder)

            shutil.copytree(src_price_folder, tgt_price_folder)

def main(data_path: Path): # wrapper function to pass parameters
    
    @hydra.main(version_base=None, config_path="config", config_name="encode_alpha_only.yaml")
    def _main(cfg: DictConfig):
        OmegaConf.set_struct(cfg, False)
        device = torch.device(
            'cuda' if torch.cuda.is_available() else 'cpu'
        )
        compute_targets_if_misssing(
            OmegaConf.to_container(cfg.data, resolve=True), # important to dict so that it can be saved by yaml
            is_cp_market_data=True
        ) # make sure the targets are computed for model creation
        _, input_size, (alpha_names, target_names) = load_data(
            **cfg.data, device=device
        )
        model = create_model(
            input_size=input_size,
            num_targets=len(target_names),
            model_cfg=cfg.model,
            device=device,
            alpha_names=alpha_names,
        )
        del model._loss_fn # remove loss func as it is not needed
            
        encode_alpha(
            model=model,
            symbols=cfg.data.symbols, 
            data_split=cfg.data.data_split, 
            tag=cfg.data.tag,
            reduce_every_x_ms=cfg.data.reduce_every_x_ms, 
            subsampler_cfg=cfg.data.subsampler_cfg, 
            chunk_size=cfg.alpha_encoder.chunk_size,
            alpha_names_to_append=cfg.alpha_encoder.alpha_names_to_append,
            market_data_path=Path(cfg.data.market_data_path), 
            device=device
        )
        cp_encoded_alpha(
            rl_data_folder=data_path,
            symbols=cfg.data.symbols,
            data_split=cfg.data.data_split,
            tag=cfg.data.tag,
            reduce_every_x_ms=cfg.data.reduce_every_x_ms, 
            subsampler_cfg=cfg.data.subsampler_cfg
        )

    _main()


if __name__ == "__main__":
    # first copy market data
    # input("Manually generate alphas first and then press any key to copy alphas...")
    rl_pipeline_folder = Path.home() / "MMGilly/"
    # open the config file to get the symbols data path 
    rl_common_cfg = yaml.safe_load(open(rl_pipeline_folder / "e2erunner/manifest/core_config/common.yaml"))
    subsampler_cfg = rl_common_cfg["jobparameters"]["COMPUTE_SAVE_NORM_FACTORS"]["subsampler"]
    reduce_every_x_ms = rl_common_cfg["jobparameters"]["REDUCE_DATA"]["every_ms"]
    data_path = Path.home() / rl_common_cfg["paths"]["path"][1:]
    symbols = rl_common_cfg["assets"]
    tag = rl_common_cfg["AG_s3_tag"]
    # copy market data
    cp_market_data(data_path, symbols, tag, reduce_every_x_ms, subsampler_cfg)
    main(data_path)
    logger.info("Done encoding alphas.")