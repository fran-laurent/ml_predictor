from abc import ABC, abstractmethod


def get_date_sampler(sampler_cfg):
    sampler_type = sampler_cfg.get("type")
    

class BaseDateSampler(ABC):
    """
    Base class for dates samplers.
    """

    def __init__(self, start_date, end_date):
        self.start_date = start_date
        self.end_date = end_date

    @abstractmethod
    def sample(self, num_samples):
        pass