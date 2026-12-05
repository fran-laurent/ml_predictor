from abc import abstractmethod, ABC

__all__ = ['EntropyScheduler']


class EntropyScheduler(ABC):

    @staticmethod
    def get_scheduler(
        type: str,
        **kwargs
    ):
        match type:
            case 'linear':
                from .linear import LinearEntropyScheduler
                return LinearEntropyScheduler(**kwargs)
            case _:
                raise ValueError(f"Unknown scheduler type: {type}")

    @abstractmethod
    def step(self):
        pass
        