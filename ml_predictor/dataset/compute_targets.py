from typing import List, Dict, Any
from pathlib import Path
import logging
logger = logging.getLogger(__name__)
import yaml

from omegaconf import OmegaConf

from .prediction_data_handler import PredictionTargetsMaker
from .make_market_data import download_data_from_s3_if_missing


def compute_targets_if_misssing(data_cfg: dict, is_cp_market_data: bool = False):
    symbols: List[str] = data_cfg["symbols"]
    data_split: Dict[str, List[str]] = data_cfg["data_split"]
    reduce_every_x_ms: int = data_cfg["reduce_every_x_ms"]
    subsampler_cfg: Dict[str, Any] = data_cfg["subsampler_cfg"]
    tag: str = data_cfg["tag"]
    market_data_path: Path = Path(data_cfg["market_data_path"])

    # download data if missing
    if not is_cp_market_data:
        download_data_from_s3_if_missing(
            symbols=symbols,
            data_split=data_split,
            reduce_every_x_ms=reduce_every_x_ms,
            subsampler_cfg=subsampler_cfg,
            tag=tag,
            market_data_path=market_data_path
        )

    target_calculator_cfg: Dict[str, Any] = data_cfg["target_calculator_cfg"]
    # Check if config is changed for each symbol,
    # if so, run the target calculator
    symbols_to_run = _get_symbols_for_target_computation(
        market_data_path=market_data_path,
        symbols=symbols,
        target_calculator_cfg=target_calculator_cfg,
    )

    target_maker = PredictionTargetsMaker(
        symbols=symbols_to_run,
        tag=data_cfg["tag"],
        reduce_every_x_ms=reduce_every_x_ms,
        subsampler_cfg=subsampler_cfg,
        target_calculator_cfg=target_calculator_cfg,
        market_data_path=market_data_path
    )
    for _, dates in data_split.items():
        for date in dates:
            target_maker.make(date=date, file_index=0)

    # Save the config to the market data path for each symbol
    # so that we can check if the config is changed next time
    for symbol in symbols_to_run:
        logger.info(f"Saving config for {symbol}")
        config_path = market_data_path / symbol / "config.yaml"
        with open(config_path, "w") as yaml_file:
            yaml.safe_dump(data_cfg, yaml_file)

def _get_symbols_for_target_computation(
    market_data_path: Path,
    symbols: List[str],
    target_calculator_cfg: dict,
) -> List[str]:
    """
    Check if config is changed for each symbol,
    if so, run the target calculator, assume data are present
    """
    symbols_to_run = []

    for symbol in symbols:
        # Check if config file is the same
        if not (market_data_path / symbol / "config.yaml").exists():
            # config doesn't exist, we need to generate targets
            symbols_to_run.append(symbol)
        else:
            with open(market_data_path / symbol / "config.yaml", "r") as file:
                saved_config = OmegaConf.load(file)

            # only checks relevant config
            if saved_config["target_calculator_cfg"] != target_calculator_cfg:
                symbols_to_run.append(symbol)

    return symbols_to_run