"""Class balance of the current classification targets, per split and per day.

Same two tables as Appendix A of project/stanford/milestone/main.tex (tab:splits and
tab:days), produced for every target column of the current config, i.e. every
(gamma, thresholds) pair of `data/target_calculator_cfg`.

The targets are the ones training uses: the cached target files of the market data.
They are first refreshed with `compute_targets_if_misssing`, which recomputes them only
if the target config changed since they were written (same call as train.py).

Rows          = events of the day (subsampled alphas file)
Labelled rows = events with a label (target file; events after `end_time` are dropped)

Usage (from anywhere, with the repo venv):
    python data_analysis/class_balance_tables.py [--config-name train_config.yaml]

Results are printed and written to <output-dir>/class_balance.txt (same text as the
console) and <output-dir>/class_balance.csv (one line per day/split x target).
"""
from pathlib import Path
from typing import Dict, List, Optional
import argparse
import logging
import math
import os

import numpy as np
import pandas as pd
from hydra import compose, initialize_config_dir
from omegaconf import OmegaConf

from ml_predictor.dataset.compute_targets import compute_targets_if_misssing
from ml_predictor.dataset.prediction_data_handler import PredictionDataHandler

PACKAGE_DIR = Path(__file__).resolve().parent.parent  # ml_predictor/ml_predictor
SPLIT_ORDER = ["train", "validation", "test"]
TIME_COLUMNS = ("index", "lastUpdated")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config-name", default="train_config.yaml", help="Hydra config giving the data and targets.")
    parser.add_argument("--output-dir", type=Path, default=PACKAGE_DIR / "outputs" / "class_balance",
                        help="Where class_balance.txt and class_balance.csv are written.")
    return parser.parse_args()


def class_names(num_classes: int) -> List[str]:
    if num_classes == 3:
        return ["Down", "Flat", "Up"]
    mid = num_classes // 2
    return [f"{i - mid:+d}" if i != mid else "Flat" for i in range(num_classes)]


def _load_data_cfg(config_name: str) -> dict:
    with initialize_config_dir(config_dir=str(PACKAGE_DIR / "config"), version_base=None):
        cfg = compose(config_name=config_name)
    return OmegaConf.to_container(cfg.data, resolve=True)


def _describe_column(column: str, target_cfg: dict) -> str:
    """Human-readable description of a target column (gamma, half-life, thresholds)."""
    dlr = target_cfg.get("discounted_ln_return_move")
    if dlr and "discounted_ln_return_move" in target_cfg["targets_to_run"]:
        for gamma, ths in zip(dlr["gammas"], dlr["classification_thresholds"]):
            if f"gamma_{gamma}_" in column:
                ths = ths if isinstance(ths, (list, tuple)) else [ths]
                half_life = math.log(0.5) / math.log(gamma)
                return (f"gamma={gamma}  half-life={half_life:.0f} events  "
                        f"thresholds=+/-{', '.join(f'{t:g}' for t in ths)} bps")
    return "(see target config)"


def _read_day(handler: PredictionDataHandler, symbol: str, date: str) -> Dict[str, object]:
    parent = handler.get_parent_path(symbol, date)
    n_rows = len(pd.read_feather(parent / "alphas" / "0.feather"))
    targets = pd.read_feather(parent / "targets" / "0.feather")
    targets = targets.drop(columns=[c for c in TIME_COLUMNS if c in targets.columns])
    return {"rows": n_rows, "targets": targets}


def _pct(counts: np.ndarray) -> List[float]:
    total = counts.sum()
    return [round(100 * c / total, 1) if total else float("nan") for c in counts]


def build_tables(day_data: List[dict], column: str, names: List[str], num_classes: int):
    day_rows, split_counts = [], {}
    for d in day_data:
        labels = d["targets"][column].to_numpy().astype(int)
        assert labels.min() >= 0 and labels.max() < num_classes, \
            f"{column} on {d['date']}: labels outside [0, {num_classes - 1}]"
        counts = np.bincount(labels, minlength=num_classes)
        day_rows.append([d["date"], d["split"], d["rows"], len(labels)] + _pct(counts))

        agg = split_counts.setdefault(d["split"], {"days": 0, "rows": 0, "labelled": 0,
                                                   "counts": np.zeros(num_classes, dtype=int)})
        agg["days"] += 1
        agg["rows"] += d["rows"]
        agg["labelled"] += len(labels)
        agg["counts"] += counts

    pct_cols = [f"{n} (%)" for n in names]
    days_df = pd.DataFrame(day_rows, columns=["Date", "Split", "Rows", "Labelled rows"] + pct_cols)
    splits_df = pd.DataFrame(
        [[s.capitalize(), a["days"], a["rows"], a["labelled"]] + _pct(a["counts"])
         for s, a in ((s, split_counts[s]) for s in SPLIT_ORDER if s in split_counts)],
        columns=["Split", "Days", "Rows", "Labelled rows"] + pct_cols,
    )
    return splits_df, days_df


def _fmt(df: pd.DataFrame) -> str:
    out = df.copy()
    for col in ("Rows", "Labelled rows"):
        out[col] = out[col].map(lambda x: f"{x:,}")
    return out.to_string(index=False, float_format=lambda x: f"{x:.1f}")


def main(config_name: str = "train_config.yaml", output_dir: Optional[Path] = None):
    logging.basicConfig(level=logging.WARNING)
    os.chdir(PACKAGE_DIR)  # config paths (market_data) are relative to the package, as in train.py
    output_dir = output_dir or PACKAGE_DIR / "outputs" / "class_balance"

    data_cfg = _load_data_cfg(config_name)
    target_cfg = data_cfg["target_calculator_cfg"]
    assert target_cfg["type"] == "classification", "The config must use a classification target."
    num_classes = target_cfg["common"]["num_classes"]
    names = class_names(num_classes)

    # make sure the cached targets match the current target config (recomputed only if changed)
    compute_targets_if_misssing(data_cfg)

    handler = PredictionDataHandler(
        data_cfg["tag"], data_cfg["reduce_every_x_ms"], data_cfg["subsampler_cfg"],
        Path(data_cfg["market_data_path"]),
    )

    report, csv_frames = [], []
    for symbol in data_cfg["symbols"]:
        day_data = []
        for split in SPLIT_ORDER:
            for date in data_cfg["data_split"].get(split, []):
                day_data.append({"date": date, "split": split, **_read_day(handler, symbol, date)})

        columns = list(day_data[0]["targets"].columns)
        for d in day_data:
            assert list(d["targets"].columns) == columns, \
                f"Target columns differ on {d['date']}: {list(d['targets'].columns)} != {columns}"

        report.append(f"{'=' * 100}\n{symbol}: {len(columns)} target(s), "
                      f"tag={data_cfg['tag']}, subsampler={data_cfg['subsampler_cfg']['type']}\n{'=' * 100}")
        for k, column in enumerate(columns, 1):
            splits_df, days_df = build_tables(day_data, column, names, num_classes)
            report.append(f"\n--- Target {k}/{len(columns)}: {column}\n    {_describe_column(column, target_cfg)}")
            report.append("\nSize and class balance of the splits:\n" + _fmt(splits_df))
            report.append("\nSize and class balance of each day:\n" + _fmt(days_df) + "\n")

            for level, df in (("split", splits_df), ("day", days_df)):
                df = df.copy()
                df.insert(0, "level", level)
                df.insert(0, "target", column)
                df.insert(0, "symbol", symbol)
                csv_frames.append(df)

    text = "\n".join(report)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "class_balance.txt").write_text(text + "\n")
    pd.concat(csv_frames, ignore_index=True).to_csv(output_dir / "class_balance.csv", index=False)

    print(text)
    print(f"Written: {output_dir / 'class_balance.txt'}")
    print(f"Written: {output_dir / 'class_balance.csv'}")


if __name__ == "__main__":
    args = _parse_args()
    main(config_name=args.config_name, output_dir=args.output_dir)
