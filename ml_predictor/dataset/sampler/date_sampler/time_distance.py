from datetime import datetime, timedelta
import logging
logger = logging.getLogger(__name__)
from copy import deepcopy

import holidays
import numpy as np
from scipy.optimize import newton

from ml_predictor.dataset.sampler.date_sampler.base import BaseDateSampler


class TimeDistanceSampler(BaseDateSampler):

    def __init__(
        self, 
        min_prob: float,
        train_dates: list,
        last_validation_date: str
    ) -> None:
        assert 0 <= min_prob * len(train_dates) <= 1, \
            f"min_prob is too large or negative, it should be between 0 and {1 / len(train_dates):.2f}"
        
        self._target_prob = min_prob
        self._train_dates = train_dates
        self._last_validation_date = last_validation_date
        self._x0 = -2  # initial decay
        distances = self._compute_distances()
        bdate_decay = self._find_bday_decay(distances)

        self._probs = {date: np.exp(bdate_decay * dist) for date, dist in distances.items()}
        
        logger.info(f"The daily unnormed sampling probabilities: {self._probs}")

    def _normalize_probs(self, probs: dict) -> dict:
        prob_sum = sum(probs.values())
        probs = {date: prob / prob_sum for date, prob in probs.items()}

        return probs

    @staticmethod
    def _is_holiday(date):
        return date in holidays.NYSE() or date.weekday() >= 5

    def _compute_distances(self) -> dict:
        fmt = "%Y-%m-%d"
        distances = {}
        ref_date = datetime.strptime(self._last_validation_date, fmt)
        for date in self._train_dates:
            distance = 0
            loop_date = datetime.strptime(date, fmt)
            while loop_date < ref_date:
                if not self._is_holiday(loop_date):
                    distance += 1
                loop_date += timedelta(days=1)

            distances[date] = distance

        return distances

    def _find_bday_decay(self, distances: dict) -> float:
        # we want the farthest distance to have a probability of min_prob
        distance_array = np.array(list(distances.values()))
        if len(distance_array) == 1:  # only 1 day, all probability goes to it
            return 0

        target_distance = max(distance_array)
        
        def prob_func(x):
            formula = (
                np.sum(np.exp(x * (distance_array - target_distance))) * self._target_prob
                - 1
            )
            return formula

        def prob_func_prime(x):
            formula_prime = (
                np.sum(
                    np.exp(x * (distance_array - target_distance))
                    * (distance_array - target_distance)
                )
                * self._target_prob
            )
            return formula_prime

        bday_decay = newton(
            func=prob_func, x0=self._x0, fprime=prob_func_prime, maxiter=1000
        )
        assert bday_decay < 0  # avoid solutions > 0, which is unlikely to happen

        return bday_decay

    def sample(self, batch_size) -> str:
        sample_idx = []
        probs = deepcopy(self._probs)
        for _ in range(batch_size):
            probs = self._normalize_probs(probs)
            selected_date = str(np.random.choice(list(probs.keys()), p=list(probs.values())))
            sample_idx.append(self._train_dates.index(selected_date))
            del probs[selected_date]

        return sample_idx
         