import random
from typing import Tuple, List, Optional

import torch
from torch.utils.data import Dataset, random_split


################################################################################
# Utility helpers
################################################################################

def _split_sizes(total: int, train_frac: float, val_frac: float) -> Tuple[int, int, int]:
    """Return number of samples in train/val/test given total and fractions."""
    n_train = int(total * train_frac)
    n_val = int(total * val_frac)
    n_test = total - n_train - n_val
    assert n_train > 0 and n_val > 0 and n_test > 0, "Fractions must leave >=1 example per split"
    return n_train, n_val, n_test


def _torch_rng(seed: int) -> torch.Generator:
    g = torch.Generator()
    g.manual_seed(seed)
    return g


################################################################################
# 1. Delayed‑Recall (T‑Maze) Dataset
################################################################################

class DelayedRecallDataset(Dataset):
    """Binary delayed‑recall / T‑maze synthetic dataset.

    Each sequence:
        token_0      – cue bit {0,1}
        token_1..L   – filler token (=2) or optional distractors
    Target label      – cue bit (0/1)

    Args
    ----
    num_samples : number of sequences to pre‑generate
    delay       : number of filler steps (sequence length = delay+1)
    seed        : global seed   → reproducible sequences
    start_idx / end_idx : slice indices (used by ``splits``)
    """

    PAD_TOKEN   = 2  # value for filler steps

    def __init__(
        self,
        num_samples: int,
        delay: int,
        *,
        seed: int = 0,
        start_idx: int = 0,
        end_idx: Optional[int] = None,
    ) -> None:
        super().__init__()
        self.num_samples = num_samples
        self.delay = delay
        self.seed = seed

        # pre‑generate full dataset deterministically
        self._seqs, self._labels = self._generate_all(num_samples, delay, seed)

        # slice for (train/val/test)
        end_idx = num_samples if end_idx is None else end_idx
        self._seqs = self._seqs[start_idx:end_idx]
        self._labels = self._labels[start_idx:end_idx]

    # ---------------------------------------------------------------------
    @staticmethod
    def _generate_all(num_samples: int, delay: int, seed: int):
        rng = random.Random(seed)
        seqs: List[torch.Tensor] = []
        labels: List[int] = []
        seq_len = delay + 1
        for _ in range(num_samples):
            cue = rng.randint(0, 1)  # 0/1 equally likely
            seq = torch.full((seq_len,), DelayedRecallDataset.PAD_TOKEN, dtype=torch.long)
            seq[0] = cue
            seqs.append(seq)
            labels.append(cue)
        labels = torch.tensor(labels, dtype=torch.long)
        return seqs, labels

    # ------------------------------------------------------------------
    def __len__(self):
        return len(self._seqs)

    def __getitem__(self, idx: int):
        return self._seqs[idx], self._labels[idx]

    # ------------------------------------------------------------------
    @classmethod
    def splits(
        cls,
        num_samples: int,
        delay: int,
        *,
        train_frac: float = 0.8,
        val_frac: float = 0.1,
        seed: int = 0,
    ) -> Tuple["DelayedRecallDataset", "DelayedRecallDataset", "DelayedRecallDataset"]:
        n_train, n_val, _ = _split_sizes(num_samples, train_frac, val_frac)
        train = cls(num_samples, delay, seed=seed, start_idx=0, end_idx=n_train)
        val   = cls(num_samples, delay, seed=seed, start_idx=n_train, end_idx=n_train + n_val)
        test  = cls(num_samples, delay, seed=seed, start_idx=n_train + n_val)
        return train, val, test


################################################################################
# 2. Running‑Majority (Counting) Dataset
################################################################################

class MajorityDataset(Dataset):
    """Binary majority‑vote dataset (integrator).

    Sequence tokens: {0 (pad), 1 ("+1"), 2 ("‑1")}
    Label = 1  if count(1) > count(2)   else 0.

    Args
    ----
    length       : total sequence length (fixed)
    nonzero_prob : probability that a given position is ±1 (else pad)
    """

    PAD, POS, NEG = 0, 1, 2

    def __init__(
        self,
        num_samples: int,
        length: int,
        *,
        nonzero_prob: float = 0.3,
        seed: int = 0,
        start_idx: int = 0,
        end_idx: Optional[int] = None,
    ) -> None:
        super().__init__()
        self.num_samples, self.length = num_samples, length
        self.nonzero_prob = nonzero_prob
        self.seed = seed

        seqs, labels = self._generate_all(num_samples, length, nonzero_prob, seed)
        end_idx = num_samples if end_idx is None else end_idx
        self._seqs = seqs[start_idx:end_idx]
        self._labels = labels[start_idx:end_idx]

    # -------------------------------------------------------------------
    @staticmethod
    def _generate_all(num_samples, length, nonzero_prob, seed):
        rng = random.Random(seed)
        seqs, labels = [], []
        for _ in range(num_samples):
            # mask deciding which positions carry ±1 vs pad
            mask = torch.rand(length) < nonzero_prob
            signs = torch.where(torch.rand(length) < 0.5,
                                 MajorityDataset.NEG,
                                 MajorityDataset.POS)
            seq = torch.where(mask, signs, MajorityDataset.PAD)
            pos_cnt = (seq == MajorityDataset.POS).sum().item()
            neg_cnt = (seq == MajorityDataset.NEG).sum().item()
            label = int(pos_cnt > neg_cnt)
            seqs.append(seq.long())
            labels.append(label)
        labels = torch.tensor(labels, dtype=torch.long)
        return seqs, labels

    # -------------------------------------------------------------------
    def __len__(self):
        return len(self._seqs)

    def __getitem__(self, idx):
        return self._seqs[idx], self._labels[idx]

    # -------------------------------------------------------------------
    @classmethod
    def splits(
        cls,
        num_samples: int,
        length: int,
        *,
        train_frac: float = 0.8,
        val_frac: float = 0.1,
        nonzero_prob: float = 0.3,
        seed: int = 0,
    ):
        n_train, n_val, _ = _split_sizes(num_samples, train_frac, val_frac)
        train = cls(num_samples, length, nonzero_prob=nonzero_prob, seed=seed,
                    start_idx=0, end_idx=n_train)
        val   = cls(num_samples, length, nonzero_prob=nonzero_prob, seed=seed,
                    start_idx=n_train, end_idx=n_train + n_val)
        test  = cls(num_samples, length, nonzero_prob=nonzero_prob, seed=seed,
                    start_idx=n_train + n_val)
        return train, val, test


################################################################################
# 3. Balanced‑Parentheses (Dyck‑1) Dataset
################################################################################

class DyckDataset(Dataset):
    """Dyck‑1 balanced‑parentheses membership (binary).

    Token mapping: 0 = "(" , 1 = ")".
    Label: 1 if sequence is well‑formed, else 0.

    n_pairs gives maximum nesting length; sequence length = 2 * n_pairs.
    """

    OPEN, CLOSE = 0, 1

    def __init__(
        self,
        num_samples: int,
        n_pairs: int,
        *,
        seed: int = 0,
        neg_fraction: float = 0.5,
        start_idx: int = 0,
        end_idx: Optional[int] = None,
    ) -> None:
        super().__init__()
        self.num_samples, self.n_pairs = num_samples, n_pairs
        self.seed = seed
        seqs, labels = self._generate_all(num_samples, n_pairs, seed, neg_fraction)
        end_idx = num_samples if end_idx is None else end_idx
        self._seqs = seqs[start_idx:end_idx]
        self._labels = labels[start_idx:end_idx]

    # -------------------------------------------------------------------
    @staticmethod
    def _gen_balanced(gen: random.Random, n_pairs: int) -> List[int]:
        seq, bal = [], 0
        for _ in range(2 * n_pairs):
            if bal == 0 or (bal < n_pairs and gen.random() < 0.5):
                seq.append(DyckDataset.OPEN); bal += 1
            else:
                seq.append(DyckDataset.CLOSE); bal -= 1
        return seq

    @classmethod
    def _generate_all(cls, num_samples, n_pairs, seed, neg_fraction):
        gen = random.Random(seed)
        seqs, labels = [], []
        for _ in range(num_samples):
            seq = cls._gen_balanced(gen, n_pairs)
            label = 1
            # corrupt to create a negative example
            if gen.random() < neg_fraction:
                idx = gen.randrange(len(seq))
                seq[idx] = cls.CLOSE if seq[idx] == cls.OPEN else cls.OPEN
                label = 0
            seqs.append(torch.tensor(seq, dtype=torch.long))
            labels.append(label)
        labels = torch.tensor(labels, dtype=torch.long)
        return seqs, labels

    # -------------------------------------------------------------------
    def __len__(self):
        return len(self._seqs)

    def __getitem__(self, idx):
        return self._seqs[idx], self._labels[idx]

    # -------------------------------------------------------------------
    @classmethod
    def splits(
        cls,
        num_samples: int,
        n_pairs: int,
        *,
        train_frac: float = 0.8,
        val_frac: float = 0.1,
        seed: int = 0,
        neg_fraction: float = 0.5,
    ):
        n_train, n_val, _ = _split_sizes(num_samples, train_frac, val_frac)
        train = cls(num_samples, n_pairs, seed=seed, neg_fraction=neg_fraction,
                    start_idx=0, end_idx=n_train)
        val   = cls(num_samples, n_pairs, seed=seed, neg_fraction=neg_fraction,
                    start_idx=n_train, end_idx=n_train + n_val)
        test  = cls(num_samples, n_pairs, seed=seed, neg_fraction=neg_fraction,
                    start_idx=n_train + n_val)
        return train, val, test


################################################################################
# Example usage
################################################################################
if __name__ == "__main__":
    # quick smoke test
    dr_train, dr_val, dr_test = DelayedRecallDataset.splits(1000, delay=50, seed=42)
    maj_train, maj_val, maj_test = MajorityDataset.splits(1000, length=100, seed=42)
    dyck_train, dyck_val, dyck_test = DyckDataset.splits(1000, n_pairs=50, seed=42)

    print("DelayedRecall: ", len(dr_train), len(dr_val), len(dr_test))
    print("Majority    : ", len(maj_train), len(maj_val), len(maj_test))
    print("Dyck        : ", len(dyck_train), len(dyck_val), len(dyck_test))

    # sample
    print("DelayedRecall sample length:", dr_train[0][0].shape, "label:", dr_train[0][1].item())
    print("Majority sample length:", maj_train[0][0].shape, "label:", maj_train[0][1].item())
    x, y = dyck_train[0]
    print("Dyck sample length:", x.shape, "label:", y.item())

