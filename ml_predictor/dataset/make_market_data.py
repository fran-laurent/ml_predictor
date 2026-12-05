from pathlib import Path
from typing import List, Dict, Any
import os
import shutil
import logging
logger = logging.getLogger(__name__)

import pandas as pd
from omegaconf import OmegaConf

from alpha_storage_manager.core.config import load_app_config
from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager


def download_data_from_s3_if_missing(
    symbols: List[str],
    data_split: Dict[str, List[str]],
    reduce_every_x_ms: int,
    subsampler_cfg: Dict[str, Any],
    tag: str,
    market_data_path: Path
):
    symbols_to_download = []
    dates = []
    for dates_ in data_split.values():
        dates.extend(dates_)
    
    data_generation_cfg = {
        "data_split": data_split,
        "reduce_every_x_ms": reduce_every_x_ms,
        "subsampler_cfg": subsampler_cfg,
        "tag": tag
    }
    symbols_to_download = _get_symbols_for_data_download(
        market_data_path=market_data_path,
        symbols=symbols,
        data_generation_cfg=data_generation_cfg
    )
    
    if symbols_to_download == []:
        return
        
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

    for symbol in symbols_to_download:
        # remove old data if exists
        if (market_data_path/symbol).exists():
            shutil.rmtree(market_data_path/symbol)

        for date in dates:
            logger.info(f"Downloading data for {symbol} on {date}")
            # destination_folder_path=market_data_path/symbol/date
            # os.makedirs(destination_folder_path, exist_ok=True)
            # wait for mukesh to finish compare configs
            # download alphas
            mmgilly_data_manager.download_files(
                symbol=symbol,
                tag=tag,
                date=date,
                local_path=os.environ["PROJECT_ROOT"]/market_data_path,
                extra_subfolders=[f"reduce_every_{reduce_every_x_ms}ms", subsample_str, "alphas"],
                decompress=True,
                overwrite=True
            )
            mmgilly_data_manager.download_files(
                symbol=symbol,
                tag=tag,
                date=date,
                local_path=os.environ["PROJECT_ROOT"]/market_data_path,
                extra_subfolders=[f"reduce_every_{reduce_every_x_ms}ms", subsample_str, "prices"],
                decompress=True,
                overwrite=True
            )

def _get_symbols_for_data_download(
    market_data_path: Path,
    symbols: List[str],
    data_generation_cfg: Dict[str, Any]
):
    symbols_to_download = []
    
    for symbol in symbols:
        # Check if config file is the same
        if not (market_data_path / symbol / "config.yaml").exists():
            # config doesn't exist, we need to generate targets
            symbols_to_download.append(symbol)
        else:
            with open(market_data_path / symbol / "config.yaml", "r") as file:
                saved_config = OmegaConf.load(file)

            # only checks relevant config
            for key, value in data_generation_cfg.items():
                if saved_config.get(key) != value: # non-existing key will be None
                    symbols_to_download.append(symbol)
                    break

    return symbols_to_download

def _align_raw_alphas_prices(raw_alphas, raw_prices):
    assert raw_alphas.index.is_monotonic_increasing
    assert raw_prices.index.is_monotonic_increasing

    # first make sure that raw_prices starts eariler than alphas so that ffill will work
    alpha_start_time = raw_prices.index[0] + pd.Timedelta(seconds=1)
    raw_alphas = raw_alphas.between_time(alpha_start_time.strftime("%H:%M:%S"), "16:00")
    # caveat: after the selection the alphas may become empty. We ignore the check since it is very unlikely.
    
    raw_prices, _ = raw_prices.align(raw_alphas, join="outer", axis=0)
    raw_prices.fillna(method='ffill', inplace=True)
    raw_prices = raw_prices.loc[raw_alphas.index] # align prices index to alphas
    
    return raw_alphas, raw_prices

def _subsample(data, subsample_period: int):
    subsample_func = lambda x: x.resample(f'{subsample_period}ms').ffill().dropna()
    
    #  Apply the resampling function to each day of data
    data = data.groupby(data.index.date).apply(subsample_func)

    # Remove the date level from the index
    data.index = data.index.droplevel(0)

    # limit the range
    data = data.between_time('09:00', '16:00')

    return data

def subsample_if_absent(
    symbol: str, 
    dates: List[str], 
    subsample_period: int,
    raw_data_path: Path
) -> List[str]:
    dates_subsampled = []
    for date in dates:
        destination_folder_path = raw_data_path / symbol / date
        if (destination_folder_path/"subsampled_root_parent_alphas.feather").exists() and \
            (destination_folder_path/"subsampled_prices.feather").exists():
            continue

        # read raw data
        raw_alphas = pd.read_feather(destination_folder_path/"raw_root_parent_alphas.feather")
        raw_prices = pd.read_feather(destination_folder_path/"raw_prices.feather")
        
        # restore index
        raw_alphas = raw_alphas.set_index("Timestamp")
        
        aligned_alphas, aligned_prices = _align_raw_alphas_prices(raw_alphas, raw_prices)

        # subsample
        subsampled_alphas = _subsample(aligned_alphas, subsample_period)
        subsampled_prices = _subsample(aligned_prices, subsample_period)
        
        # save
        subsampled_alphas.to_feather(destination_folder_path/"subsampled_root_parent_alphas.feather")
        subsampled_prices.to_feather(destination_folder_path/"subsampled_prices.feather")
        
        dates_subsampled.append(date)

    return dates_subsampled