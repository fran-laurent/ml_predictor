from typing import List
from datetime import datetime
from copy import deepcopy

from .time_distance import TimeDistanceSampler


__all__ = ["get_date_sampler"]

def get_date_sampler(
    cfg: dict, 
    train_dates: List[str], 
    validation_dates: List[str],
    test_dates: List[str]
):
    """
    Get a dates sampler based on the configuration.
    """
    cfg = deepcopy(cfg) # avoid modifying the original config
    name = cfg.pop("name")
    
    match name:
        case "time_distance":
            date_objs = [datetime.strptime(date, "%Y-%m-%d") for date in validation_dates]
            last_validation_date = max(date_objs).strftime("%Y-%m-%d")
            return TimeDistanceSampler(
                train_dates=train_dates,
                last_validation_date=last_validation_date,
                **cfg
            )
        case _:
            raise ValueError(f"Unknown dates sampler type: {name}")