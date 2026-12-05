from pathlib import Path
import shutil
import os
import re
from typing import List

import yaml


def cp_market_data(
    data_folder: Path, 
    symbols: List[str],
    tag: str,
    reduce_every_x_ms: int,
    subsampler_cfg: dict
):
    for symbol in symbols:
        src_folder = data_folder/"market_data"/symbol/tag
        tgt_folder = Path("market_data") / symbol/tag

        # remove old data
        if tgt_folder.exists():
            shutil.rmtree(tgt_folder)

        shutil.copytree(src_folder, tgt_folder)
        # copy selected_dates.yaml
        shutil.copy(Path.home()/"MMGilly/e2erunner/manifest/core_config/selected_dates.yaml", tgt_folder)

    # write the subsample period and ms step size to a file
    with open("config/data/default.yaml", "r") as data_config:
        lines = data_config.readlines()

        mod_lines = []
        for line in lines:
            line = re.sub(r"\s*(reduce_every_x_ms:)\s*\d+", rf"\1 {reduce_every_x_ms}", line)
            line = re.sub(r"(\s*type:)\s*\w+", rf"\1 {subsampler_cfg['type']}", line)
            line = re.sub(r"(\s*ms_step_size:)\s*\d+", rf"\1 {subsampler_cfg['every_x_step']['ms_step_size']}", line)
            line = re.sub(r"\s*(tag:)\s*.+", rf"\1 {tag}", line)
            mod_lines.append(line)

    with open("config/data/default.yaml", "w") as data_config:
        data_config.writelines(mod_lines)

    print(f"Updated config/data/default.yaml with reduce_every_x_ms {reduce_every_x_ms} and subsampler type {subsampler_cfg['type']}")

    # write date split to config
    with open(Path("market_data")/symbol/tag/"selected_dates.yaml", "r") as rl_selected_dates_file:
        rl_date_split = yaml.safe_load(rl_selected_dates_file)

    data_split = {}
    data_split["train"] = rl_date_split["training_dates"]
    data_split["validation"] = rl_date_split["validation_dates"]
    data_split["test"] = rl_date_split["testing_dates"]

    yaml.dump(data_split, open("config/data/data_split/default.yaml", "w"))

    print(f"Updated config/data/data_split/default.yaml with train dates {rl_date_split['training_dates']}, validation dates {rl_date_split['validation_dates']}, and test dates {rl_date_split['testing_dates']}")

    # write the symbols to config
    with open("config/data/default.yaml", "r") as symbols_config:
        lines = symbols_config.readlines()

        mod_lines = []
        for line in lines:
            line = re.sub(r"\s*(symbols:)\s*\[.*\]", rf"\1 {symbols}", line)

            mod_lines.append(line)

    with open("config/data/default.yaml", "w") as symbols_config:
        symbols_config.writelines(mod_lines)

    print(f"Updated config/data/default.yaml with symbols {symbols}")


if __name__ == "__main__":
    data_folder = Path.home() / "data"
    symbols = ["TSLA"]
    cp_market_data(data_folder, symbols)
    print("Done")