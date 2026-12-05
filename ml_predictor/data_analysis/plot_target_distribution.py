from typing import List, Tuple
import os
import logging

import torch
import matplotlib.pyplot as plt


def _class_names(num_classes: int) -> List[str]:
    # Classes come from np.digitize on symmetric thresholds, so the middle
    # class is "flat" and the classes below/above it are down/up moves.
    if num_classes == 3:
        return ["down", "flat", "up"]
    mid = num_classes // 2
    return [f"{i - mid:+d}" if i != mid else "flat" for i in range(num_classes)]


def plot_target_distribution(args: Tuple, num_classes: int):
    """Bar plot of the class frequencies of each target for one symbol-day.

    Targets are integer class labels of shape (seq_len, num_targets).
    """
    _, target_names, batch, split_dir = args
    assert batch["targets"].shape[0] == 1, "Batch size must be 1 for data analysis."

    date = batch["date"][0]
    symbol = batch["symbol"][0]
    targets = batch["targets"][0]
    # drop padded steps, if any
    if "mask" in batch:
        targets = targets[batch["mask"][0].bool()]
    targets = targets.long()

    plot_path = split_dir / f"{symbol}/{date}"
    os.makedirs(plot_path, exist_ok=True)
    logging.info(f"Plotting targets distribution for {symbol} on {date}")

    class_names = _class_names(num_classes)
    for idx, target_name in enumerate(target_names):
        counts = torch.bincount(targets[:, idx], minlength=num_classes)
        assert len(counts) == num_classes, \
            f"Found class label >= num_classes ({num_classes}) in {target_name}"
        probs = counts.float() / max(int(counts.sum()), 1)

        plt.figure(figsize=(10, 6))
        plt.title(f"{target_name} | {symbol} {date} | n={int(counts.sum())}")
        bars = plt.bar(class_names, probs.numpy())
        for bar, count, prob in zip(bars, counts.tolist(), probs.tolist()):
            plt.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                     f"{prob:.1%}\n({count})", ha="center", va="bottom")
        plt.ylabel("Probability")
        plt.ylim(0, min(1.0, float(probs.max()) * 1.2 + 0.05))
        plt.grid(axis="y")
        plt.savefig(plot_path / f"{target_name}_distribution.png")
        plt.close()
