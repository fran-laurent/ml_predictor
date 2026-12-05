class LinearEntropyScheduler:
    
    def __init__(
        self,
        start_epoch: int,
        end_epoch: int,
        initial_threshold: float,
        final_threshold: float,
    ):
        assert start_epoch >= 0, "Start epoch must be non-negative"
        assert end_epoch > start_epoch, "End epoch must be greater than start epoch"
        assert initial_threshold <= 1, "Initial threshold must be between 0 and 1"
        assert 0 < final_threshold < initial_threshold, "Final threshold must be between 0 and initial threshold"

        self._start_epoch = start_epoch
        self._end_epoch = end_epoch
        self._initial_threshold = initial_threshold
        self._final_threshold = final_threshold
        self._slope = (final_threshold - initial_threshold) / (end_epoch - start_epoch)
        self._epochs = 0

    def step(self):
        if self._epochs <= self._start_epoch:
            th = self._initial_threshold
        elif self._epochs >= self._end_epoch:
            th = self._final_threshold
        else:
            th = self._initial_threshold + (self._slope * (self._epochs - self._start_epoch))
        
        self._epochs += 1
        return th