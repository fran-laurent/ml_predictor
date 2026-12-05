"""Tests for the order-book grid branches (lob_layout.py + BranchMapping).

    python ml_predictor/models/encoder/branch/tests/test_lob_layout.py

The load-bearing one is ``test_grid_cells_hold_the_named_column``: after the
mapping's gather and ``LobGrid``'s reshape, cell ``[side, level, feature]``
must hold exactly the column ``{feature}_{side}_{level}``, whatever order the
columns arrive in. That is what a weight-shared filter over levels relies on.

The design is defined here (``_design``), not read from the shared
branch_design.yaml, so editing the shared designs cannot break these tests.
Its grid branches have no ``lob.encoder``; the lob encoders are tested in
``test_cnn_encoder.py``.
"""
import os
import random
import sys

import torch

sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../../../../.."))

from ml_predictor.models.encoder import build_encoder
from ml_predictor.models.encoder.branch.branch_mapping import BranchMapping
from ml_predictor.models.encoder.branch.branched import build_branch_config
from ml_predictor.models.encoder.branch.lob_layout import LobGrid, LobLayout

SIDES = ["bid", "ask"]
BPS_FEATURES = ["create_bps", "cancel_bps", "liq_bps", "price_bps"]
TICK_FEATURES = ["create_tick", "cancel_tick", "liq_tick", "price_ticks",
                 "create_rep", "cancel_rep"]
SECONDARY = ["SPY", "QQQ"]


def _grid_names(features, levels):
    return [f"{f}_{s}_{l}" for f in features for s in SIDES for l in range(levels)]


def _raw_short_memory_names(shuffle_seed=0):
    """Column names the raw_short_memory indicator folder produces."""
    names = _grid_names(BPS_FEATURES, 20) + _grid_names(TICK_FEATURES, 5)
    names += ["spread", "micro_bid", "micro_ask", "returns_0", "price_tape_bid",
              "price_tape_ask", "mid_l1_normed", "support_day", "support_10m",
              "resistance_day", "resistance_10m", "level", "sin_1", "cos_1"]
    exec_names = ["lf_exec_bid_0", "lf_exec_ask_0", "tape_binary_flow_lit_0",
                  "tape_binary_flow_dark_0", "tape_flow_lit_0", "tape_flow_dark_0"]
    names += exec_names
    for a in SECONDARY:
        names += [f"{n}_{a}" for n in
                  ["returns_0", "mid_l1_normed", "level"] + exec_names]
    random.Random(shuffle_seed).shuffle(names)   # column order must not matter
    return names


def _design():
    """The raw_short_memory design, with layout-only grid branches (no encoder)."""
    def lob(features, levels):
        return {"lob_layout": {"features": list(features), "levels": levels,
                               "sides": list(SIDES)}}

    return {
        "branch_default_size_factor": 1,
        "branches": [
            {"name": "bps_book_branch", "prefixes": list(BPS_FEATURES),
             "asset_groups": [["traded"]], "branch_size_factor": 0.25,
             "lob": lob(BPS_FEATURES, 20)},
            {"name": "tick_book_branch", "prefixes": list(TICK_FEATURES),
             "asset_groups": [["traded"]], "branch_size_factor": 0.5,
             "lob": lob(TICK_FEATURES, 5)},
            {"name": "exec_branch", "prefixes": ["lf_exec", "tape_flow", "tape_binary"],
             "asset_groups": [["traded"], ["SPY", "QQQ"]],
             "branch_size_factor": 0.7, "normalization": "layer_norm"},
            {"name": "price_branch",
             "prefixes": ["spread", "micro", "price_tape", "mid_l1", "support",
                          "resistance", "returns", "level"],
             "asset_groups": [["traded"], ["SPY", "QQQ"]],
             "branch_size_factor": 0.7, "normalization": "layer_norm"},
            {"name": "time_branch", "prefixes": ["sin_1", "cos_1"]},
        ],
    }


def _mapping(names, design=None):
    return BranchMapping(
        feature_names=names,
        branch_config=build_branch_config(design or _design()),
        secondary_assets=SECONDARY,
        alpha_count=len(names),
    )


def _branch(mapping, prefix):
    (bi,) = [i for i, n in enumerate(mapping.branch_names) if n.startswith(prefix)]
    return bi


def _assert_raises(substr, fn):
    try:
        fn()
    except Exception as exc:
        assert substr in str(exc), f"expected {substr!r} in: {exc}"
        return
    raise AssertionError(f"expected an error containing {substr!r}, got none")


# ── layout ──────────────────────────────────────────────────────────────────

def test_layout_order_is_side_level_feature():
    layout = LobLayout(features=["a", "b"], levels=2)
    assert layout.shape == (2, 2, 2)
    assert layout.column_names() == [
        "a_bid_0", "b_bid_0", "a_bid_1", "b_bid_1",
        "a_ask_0", "b_ask_0", "a_ask_1", "b_ask_1",
    ]


def test_layout_from_config_validates_keys():
    assert LobLayout.from_config(None) is None
    _assert_raises("unknown key", lambda: LobLayout.from_config(
        {"features": ["a"], "levels": 2, "level": 3}))
    _assert_raises("missing required", lambda: LobLayout.from_config(
        {"features": ["a"]}))
    _assert_raises("{level}", lambda: LobLayout.from_config(
        {"features": ["a"], "levels": 2, "name_format": "{feature}_{side}"}))


# ── mapping on the raw_short_memory columns ─────────────────────────────────

def test_design_claims_every_raw_short_memory_column():
    names = _raw_short_memory_names()
    m = _mapping(names)
    assert sum(m.branch_input_dims) == len(names)
    bps, tick = _branch(m, "bps_book_branch"), _branch(m, "tick_book_branch")
    assert m.branch_input_dims[bps] == 160
    assert m.branch_input_dims[tick] == 60
    assert m.branch_lob_layouts[bps].shape == (2, 20, 4)
    assert m.branch_lob_layouts[tick].shape == (2, 5, 6)


def test_grid_cells_hold_the_named_column():
    for seed in (0, 1, 2):
        names = _raw_short_memory_names(seed)
        m = _mapping(names)
        # Encode every column's identity as its value: x[..., j] == j.
        x = torch.arange(len(names), dtype=torch.float32).expand(3, 7, -1)
        for prefix, features, levels in (
            ("bps_book_branch", BPS_FEATURES, 20),
            ("tick_book_branch", TICK_FEATURES, 5),
        ):
            bi = _branch(m, prefix)
            layout = m.branch_lob_layouts[bi]
            idx = torch.tensor(m.branch_indices[bi])
            grid = LobGrid(layout)(x.index_select(-1, idx))
            assert grid.shape == (3, 7, 2, levels, len(features))
            for s, side in enumerate(SIDES):
                for l in range(levels):
                    for k, feat in enumerate(features):
                        j = int(grid[0, 0, s, l, k])
                        assert names[j] == f"{feat}_{side}_{l}", (
                            prefix, s, l, k, names[j])
            # Base names and asset labels were permuted with the indices.
            assert m.branch_base_names[bi] == layout.column_names()
            assert m.branch_base_names[bi] == [names[j] for j in m.branch_indices[bi]]


def test_missing_column_is_rejected():
    names = [n for n in _raw_short_memory_names() if n != "liq_bps_ask_7"]
    _assert_raises("Missing 1: ['liq_bps_ask_7']", lambda: _mapping(names))


def test_unexpected_column_is_rejected():
    names = _raw_short_memory_names() + ["liq_bps_bid_20"]
    _assert_raises("Unexpected 1: ['liq_bps_bid_20']", lambda: _mapping(names))


def test_multi_asset_grid_branch_is_rejected():
    names = _raw_short_memory_names()
    names += [f"{n}_SPY" for n in _grid_names(BPS_FEATURES, 20)]
    design = _design()
    design["branches"][0] = dict(design["branches"][0],
                                 asset_groups=[["traded", "SPY"]])
    _assert_raises("single asset", lambda: _mapping(names, design))


def test_pairwise_diff_on_grid_branch_is_rejected():
    design = _design()
    design["branches"][0] = dict(design["branches"][0], compute_pairwise_diff=True)
    _assert_raises("compute_pairwise_diff",
                   lambda: _mapping(_raw_short_memory_names(), design))


# ── end to end: the branched encoder builds and runs on the design ──────────

def test_branched_encoder_runs_and_scripts():
    names = _raw_short_memory_names()
    torch.manual_seed(0)
    enc = build_encoder(
        model_type="branched", input_size=len(names), hidden_size=16,
        num_layers=1, dropout=0.0, alpha_names=names,
        branch_design=_design(),
        secondary_assets=SECONDARY, branch_type="ffn",
        encoder_ffn_hidden_sizes=[8],
    ).eval()
    obs = torch.randn(2, 5, len(names))
    out, _, _ = enc(obs, None)
    assert out.shape == (2, 5, enc.output_dim)
    scripted = torch.jit.script(enc._encoder)
    s_out, _ = scripted(obs, None)
    assert torch.allclose(out, s_out, atol=1e-6)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("all tests passed")
