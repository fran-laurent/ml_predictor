"""Print the design of the predictor that a training config would build.
"""
import argparse
import logging
import os
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Same convention as train.py: config paths (market_data) are relative to here.
os.environ["PROJECT_ROOT"] = str(Path(__file__).parent)
os.chdir(os.environ["PROJECT_ROOT"])

import hydra
import torch
from omegaconf import OmegaConf
from torch import nn

from ml_predictor.dataset.prediction_data_handler import PredictionDataHandler
from ml_predictor.models import create_model
from ml_predictor.models.encoder.branch.lob_spec import LobBranchSpec

DEFAULT_HYDRA_CONFIG_NAME = "train_config.yaml"
UNMATCHED_BRANCH = "UNMATCHED"


# ---------------------------------------------------------------- helpers ----

def _n_params(module: Optional[nn.Module]) -> int:
    if module is None:
        return 0
    return sum(p.numel() for p in module.parameters())


def _table(headers: List[str], rows: List[List[Any]]) -> str:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]

    def is_num(s: str) -> bool:
        return s.replace(",", "").replace(".", "").replace("-", "").isdigit()

    def fmt(row):
        return "  ".join(
            c.rjust(w) if is_num(c) else c.ljust(w) for c, w in zip(row, widths)
        ).rstrip()

    return "\n".join([fmt(headers), "  ".join("-" * w for w in widths)] + [fmt(r) for r in cells])


def _title(text: str) -> None:
    print(f"\n{text}\n{'=' * len(text)}")


def _layers(module: nn.Module) -> str:
    """One-line summary of a small Sequential-like block."""
    parts = []
    for m in module.modules():
        if isinstance(m, nn.Linear):
            parts.append(f"Linear({m.in_features}->{m.out_features})")
        elif isinstance(m, (nn.LSTM, nn.GRU)):
            parts.append(f"{type(m).__name__}({m.input_size}->{m.hidden_size})")
        elif isinstance(m, nn.Dropout):
            if m.p > 0:
                parts.append(f"Dropout({m.p:g})")
        elif not list(m.children()) and not isinstance(m, nn.Identity):
            parts.append(type(m).__name__)
    return " -> ".join(parts) if parts else "identity"


def _prefix_summary(features: List[str], prefixes: List[str]) -> str:
    """Count features per design prefix (longest matching prefix wins)."""
    ordered = sorted((p for p in prefixes if p), key=len, reverse=True)
    counts: Counter = Counter()
    for f in features:
        counts[next((p for p in ordered if f.startswith(p)), "(other)")] += 1
    return ", ".join(f"{p} x{n}" for p, n in sorted(counts.items()))


# ------------------------------------------------------------------- data ----

def read_column_names(data_cfg: dict) -> Tuple[List[str], List[str], str, str]:
    """Alpha and target column names, read the way the dataset reads them."""
    symbol = data_cfg["symbols"][0]
    date = next(d for dates in data_cfg["data_split"].values() for d in (dates or []))
    handler = PredictionDataHandler(
        data_cfg["tag"], data_cfg["reduce_every_x_ms"], data_cfg["subsampler_cfg"],
        Path(data_cfg["market_data_path"]),
    )
    seq = handler.read_data_start_point_file(symbol=symbol, date=date, file_index=0)
    alphas = seq["seq"]
    if data_cfg.get("columns") is not None:
        alphas = alphas[list(data_cfg["columns"])]
    return list(alphas.columns), list(seq["targets"].columns), symbol, date


# ------------------------------------------------------------------ build ----

def build_model(model_cfg: dict, alpha_names: List[str], num_targets: int):
    """Build the model; on an incomplete branch design fall back to a design
    with a catch-all branch. Returns (wrapper, design_or_None, unmatched)."""
    unmatched: List[str] = []
    design = None
    if model_cfg.get("model_type") == "branched":
        from ml_predictor.models.encoder.branch.branched import (
            load_shared_branch_design, select_design,
        )
        design_cfg = model_cfg.get("branch_design") or load_shared_branch_design()
        design = deepcopy(select_design(design_cfg, model_cfg.get("branch_design_name")))

    def _create(cfg):
        return create_model(
            input_size=len(alpha_names), num_targets=num_targets, model_cfg=cfg,
            device=torch.device("cpu"), alpha_names=alpha_names,
        )

    try:
        return _create(model_cfg), design, unmatched
    except ValueError as exc:
        if design is None or "did not match any branch prefix" not in str(exc):
            raise
    # Diagnose: an empty prefix claims exactly the columns no branch matched.
    design["branches"] = list(design["branches"]) + [
        {"name": UNMATCHED_BRANCH, "prefixes": [""]}
    ]
    cfg = deepcopy(model_cfg)
    cfg["branch_design"] = design
    wrapper = _create(cfg)
    stack = _find(wrapper, "BranchStack")
    for name, idx in zip(stack.branch_names, _branch_feature_indices(stack)):
        if name.startswith(UNMATCHED_BRANCH):
            unmatched += [alpha_names[i] for i in idx]
    return wrapper, design, unmatched


def _find(root: nn.Module, class_name: str) -> Optional[nn.Module]:
    return next((m for m in root.modules() if type(m).__name__ == class_name), None)


def _lob_label(lob) -> str:
    """'-' for an ordinary branch, else the grid shape and, if any, its encoder."""
    if lob is None:
        return "-"
    grid = "x".join(str(d) for d in lob.layout.shape)
    if lob.encoder is None:
        return f"grid {grid}"
    mode = getattr(lob.encoder.params, "mode", None)
    return f"{lob.encoder.type}{':' + mode if mode else ''} {grid}"


def _branch_feature_indices(stack: nn.Module) -> List[List[int]]:
    """Input column indices per branch, from the buffers the model really uses."""
    return [
        stack._branch_indices[i, : int(n)].tolist()
        for i, n in enumerate(stack._branch_sizes.tolist())
    ]


# --------------------------------------------------------------- reporting ----

def describe_branches(
    predictor: nn.Module, design: dict, alpha_names: List[str],
    model_cfg: dict, list_features: bool,
) -> None:
    encoder = _find(predictor, "Encoder")
    stack = encoder.branches
    mapping_idx = _branch_feature_indices(stack)
    names = list(stack.branch_names)
    eff_in = list(stack.pairwise.effective_input_dims)
    out_dims = list(stack.branch_output_dims)
    entries = {b["name"]: b for b in design["branches"]}
    default_sf = design.get("branch_default_size_factor")
    global_sf = model_cfg.get("branch_size_factor", 1.0)

    def entry_for(branch_name: str) -> dict:
        # A design entry can expand into several branches (asset groups /
        # cross_asset), named <entry>_<suffix>; match on the longest entry name.
        hits = [n for n in entries if branch_name == n or branch_name.startswith(n)]
        return entries[max(hits, key=len)] if hits else {}

    _title(f"Branches — design '{design.get('name', '(inline)')}', "
           f"branch_type={model_cfg.get('branch_type')}")
    rows = []
    for i, name in enumerate(names):
        e = entry_for(name)
        lob = LobBranchSpec.from_config(e.get("lob"))
        # A lob encoder replaces the FFN/RNN, so size_factor does not apply.
        sf = ("-" if lob is not None and lob.encoder is not None
              else e.get("branch_size_factor", default_sf) or global_sf)
        # ... and brings its own normalization (cnn: lob.encoder.normalization).
        norm = (getattr(lob.encoder.params, "normalization", None)
                if lob is not None and lob.encoder is not None
                else e.get("normalization")) or "none"
        rows.append([
            i, name, len(mapping_idx[i]), eff_in[i], out_dims[i], sf, _lob_label(lob),
            norm,
            "yes" if e.get("normalize_input") else "no",
            e.get("l2_factor", "-") if e.get("l2_factor") is not None else "-",
            (e.get("pairwise_diff_mode", "all") if e.get("compute_pairwise_diff") else "no"),
            "yes" if e.get("cross_asset") else "no",
            f"{_n_params(stack.branch_layers[i]):,}",
        ])
    rows.append(["", "TOTAL", sum(len(x) for x in mapping_idx), sum(eff_in), sum(out_dims),
                 "", "", "", "", "", "", "", f"{_n_params(stack.branch_layers):,}"])
    print(_table(
        ["#", "branch", "alphas", "input_dim", "output_dim", "size_factor", "lob",
         "norm", "input_norm", "l2", "pairwise_diff", "cross_asset", "params"],
        rows,
    ))
    print("\ninput_dim differs from alphas when pairwise diff or a symbol embedding "
          "reshapes the branch input.\noutput_dim = ceil(size_factor * input_dim), min 2; "
          "for a lob encoder (e.g. cnn) it is set by the encoder instead (cnn: channels).\n"
          "lob = order-book grid (sides x levels x features), prefixed by its encoder "
          "when it has one.")

    empty = [n for n in entries if not any(b == n or b.startswith(n) for b in names)]
    if empty:
        print(f"\nDesign branches dropped because no alpha matches their prefixes: {empty}")

    claimed = Counter(i for idx in mapping_idx for i in idx)
    shared = [alpha_names[i] for i, n in claimed.items() if n > 1]
    if shared:
        print(f"\n{len(shared)} alpha(s) feed more than one branch, e.g. {shared[:8]}")

    _title("Branch contents")
    for i, name in enumerate(names):
        e = entry_for(name)
        feats = [alpha_names[j] for j in mapping_idx[i]]
        print(f"\n[{i}] {name}  ({len(feats)} alphas)")
        if e.get("asset_groups"):
            print(f"    asset_groups: {e['asset_groups']}")
        print(f"    layers:   {_layers(stack.branch_layers[i])}")
        print(f"    prefixes: {_prefix_summary(feats, list(e.get('prefixes', [])))}")
        if list_features:
            for f in feats:
                print(f"      {f}")

    second = design.get("second_layer_branches") or []
    if second:
        _title("Second-layer branches")
        print(_table(["name", "merges", "size_factor"], [
            [h["name"], ", ".join(h["branches"]),
             h.get("branch_size_factor", design.get("second_layer_branch_default_size_factor"))]
            for h in second
        ]))


def describe_pipeline(predictor: nn.Module, input_size: int) -> None:
    _title("Pipeline")
    rows: List[List[Any]] = []
    encoder_wrapper = predictor._encoder
    inner = _find(predictor, "Encoder")
    if inner is not None:  # branched
        stack = inner.branches
        rows.append(["branches (concat)", input_size, stack.output_dim,
                     f"{len(stack.branch_names)} x {stack._branch_type}",
                     f"{_n_params(stack):,}"])
        dim = stack.output_dim
        if inner.second_layer is not None:
            rows.append(["second-layer branches", dim, inner.second_layer.output_dim,
                         _layers(inner.second_layer), f"{_n_params(inner.second_layer):,}"])
            dim = inner.second_layer.output_dim
        if inner.film is not None:
            rows.append([f"FiLM (layer {inner._feature_modulation_layer})", dim, dim,
                         "feature modulation", f"{_n_params(inner.film):,}"])
        if inner.rnn is not None:
            rows.append(["shared RNN", dim, inner.rnn.output_dim, _layers(inner.rnn),
                         f"{_n_params(inner.rnn):,}"])
            dim = inner.rnn.output_dim
        else:
            rows.append(["shared RNN", dim, dim, "none (disabled)", 0])
        if inner.ffn is not None:
            rows.append(["shared FFN", dim, inner.ffn.output_dim, _layers(inner.ffn),
                         f"{_n_params(inner.ffn):,}"])
        else:
            rows.append(["shared FFN", dim, dim, "none (disabled)", 0])
    else:
        rows.append([f"encoder ({type(encoder_wrapper).__name__})", input_size,
                     encoder_wrapper.output_dim, _layers(encoder_wrapper),
                     f"{_n_params(encoder_wrapper):,}"])
    enc_out = encoder_wrapper.output_dim
    rows.append(["dropout", enc_out, enc_out, f"p={predictor._dropout.p:g}", 0])
    head = predictor._head
    head_out = [m for m in head.modules() if isinstance(m, nn.Linear)][-1].out_features
    rows.append([f"head ({type(head).__name__})", enc_out, head_out, _layers(head),
                 f"{_n_params(head):,}"])
    rows.append(["TOTAL", input_size, head_out, "", f"{_n_params(predictor):,}"])
    print(_table(["stage", "in", "out", "layers", "params"], rows))

    has_memory = any(isinstance(m, (nn.LSTM, nn.GRU, nn.RNN, nn.LSTMCell, nn.GRUCell))
                     for m in predictor.modules())
    if inner is not None and not has_memory:
        print("\nNote: no recurrent layer anywhere (ffn branches, no shared RNN), so each "
              "timestep is predicted from that timestep's alphas only.")


def _layer_widths(module: nn.Module) -> List[Tuple[str, int]]:
    """(kind, output features) of every Linear / LSTM / GRU layer, in order."""
    out: List[Tuple[str, int]] = []
    for m in module.modules():
        if isinstance(m, nn.Linear):
            out.append(("Linear", m.out_features))
        elif isinstance(m, (nn.LSTM, nn.GRU)):
            out += [(type(m).__name__, m.hidden_size)] * m.num_layers
    return out


def describe_layer_features(predictor: nn.Module, input_size: int) -> None:
    """Number of inputs entering and features (units) leaving each layer.

    For a branched model the input layer is what the branch encoders really
    receive: a branch with pairwise diff gets its n*(n-1)/2 differences instead
    of its n raw alphas, and those differences are counted in the total.
    """
    _title("Features per layer")
    rows: List[List[Any]] = []
    prev: Optional[int] = None  # features leaving the previous layer

    def add(layer: str, features: int, detail: str = "") -> None:
        # A layer's inputs are the previous layer's features; for the branch
        # layer that is the sum of the inputs of all branches.
        nonlocal prev
        rows.append([len(rows), layer, "" if prev is None else prev, features, detail])
        prev = features

    encoder_wrapper = predictor._encoder
    inner = _find(predictor, "Encoder")
    if inner is not None:  # branched
        stack = inner.branches
        routed = [int(s) for s in stack._branch_sizes.tolist()]
        eff_in = list(stack.pairwise.effective_input_dims)
        pair_sizes = [int(s) for s in stack.pairwise._pair_sizes.tolist()]
        n_diffs = sum(pair_sizes)
        n_replaced = sum(r for r, p in zip(routed, pair_sizes) if p > 0)
        n_direct = sum(e for e, p in zip(eff_in, pair_sizes) if p == 0)
        detail = f"{n_direct} alphas fed as is"
        if n_diffs:
            detail += (f" + {n_diffs} pairwise differences "
                       f"(computed from {n_replaced} alphas, which they replace)")
        if sum(routed) != input_size:
            detail += f"; {sum(routed)} routed alphas vs {input_size} data columns"
        add("input", sum(eff_in), detail)
        add(f"branches ({stack._branch_type}, concat)", stack.output_dim,
            f"{len(stack.branch_names)} branches: "
            + " + ".join(str(d) for d in stack.branch_output_dims))
        if inner.second_layer is not None:
            add("second-layer branches", inner.second_layer.output_dim)
        if inner.rnn is not None:
            for i, (kind, width) in enumerate(_layer_widths(inner.rnn), 1):
                add(f"shared RNN {i}", width, kind)
        if inner.ffn is not None:
            for i, (kind, width) in enumerate(_layer_widths(inner.ffn), 1):
                add(f"shared FFN {i}", width, kind)
    else:
        add("input", input_size, "alphas")
        widths = _layer_widths(encoder_wrapper)
        if widths and widths[-1][1] == encoder_wrapper.output_dim:
            for i, (kind, width) in enumerate(widths, 1):
                add(f"encoder {i}", width, kind)
        else:  # layers this script cannot itemize (e.g. xlstm, rtu)
            add(f"encoder ({type(encoder_wrapper).__name__})", encoder_wrapper.output_dim,
                "output only")
    head_widths = _layer_widths(predictor._head)
    for i, (kind, width) in enumerate(head_widths, 1):
        last = i == len(head_widths)
        add("output (head)" if last else f"head hidden {i}", width, kind)
    print(_table(["#", "layer", "inputs", "features", "detail"], rows))
    print("\ninputs = features entering the layer (for the branch layer, summed over "
          "branches);\nfeatures = units leaving it.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-cn", "--config-name", default=DEFAULT_HYDRA_CONFIG_NAME)
    parser.add_argument("--features", action="store_true",
                        help="list every alpha routed to each branch")
    parser.add_argument("--modules", action="store_true",
                        help="also print the torch module tree")
    parser.add_argument("overrides", nargs="*", help="hydra overrides, e.g. model=single_head_lstm")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    with hydra.initialize(config_path="config", version_base=None):
        cfg = hydra.compose(config_name=args.config_name, overrides=args.overrides)
    data_cfg = OmegaConf.to_container(cfg.data, resolve=True)
    model_cfg = OmegaConf.to_container(cfg.model, resolve=True)

    alpha_names, target_names, symbol, date = read_column_names(data_cfg)
    wrapper, design, unmatched = build_model(model_cfg, alpha_names, len(target_names))
    predictor = wrapper._model

    _title("Predictor design")
    tcfg = model_cfg["target_calculator_cfg"]
    summary = [
        ["config", args.config_name + (f"  overrides={args.overrides}" if args.overrides else "")],
        ["model_type", model_cfg.get("model_type")],
        ["data", f"{data_cfg['symbols']}  tag={data_cfg['tag']}"],
        ["columns read from", f"{symbol} {date}"],
        ["input alphas", len(alpha_names)],
        ["targets", f"{len(target_names)}: {target_names}"],
        ["task", tcfg["type"] + (f", {tcfg['common']['num_classes']} classes"
                                 if tcfg["type"] == "classification" else "")],
        ["sub_seq_len", model_cfg.get("sub_seq_len")],
        ["loss", model_cfg["loss_fn_cfg"][tcfg["type"]]["fn_name"]],
        ["warm_start", model_cfg.get("warm_start")],
        ["parameters", f"{_n_params(predictor):,}"],
    ]
    print(_table(["item", "value"], summary))

    if unmatched:
        print(f"\n!! The design does NOT cover {len(unmatched)} alpha(s); train.py will fail "
              f"with this config.\n!! They are shown below in a temporary '{UNMATCHED_BRANCH}' "
              "branch. Unmatched alphas:")
        for f in unmatched:
            print(f"     {f}")

    describe_pipeline(predictor, len(alpha_names))
    describe_layer_features(predictor, len(alpha_names))
    if design is not None:
        describe_branches(predictor, design, alpha_names, model_cfg, args.features)

    if args.modules:
        _title("Module tree")
        print(predictor)


if __name__ == "__main__":
    main()
