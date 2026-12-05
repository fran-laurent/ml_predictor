"""Tests for the vendored branched encoder and its BaseEncoder adapter.

Runs on CPU with no external deps (pytest is not installed in this repo):

    python models/encoder/tests/test_branched_encoder.py

The load-bearing one is ``test_no_future_leakage``. SL's targets are
per-timestep, so the prediction at t must not depend on anything after t. That
single property catches every rank defect the port could introduce: a flatten
that folds time into features makes every timestep read timestep 0; slicing
time with feature offsets mixes timesteps; batch statistics pooled over B*T
pull the future into the past. It is also what a missing causal mask will fail
on if attention branches are ever added.
"""
import os
import sys

import torch

<<<<<<<< HEAD:models/encoder/tests/test_branched_encoder.py
sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../../.."))
========
sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../.."))
>>>>>>>> origin/ticket/encoder_head_split:models/encoder/test_branched_encoder.py

from ml_predictor.models.encoder import build_encoder
from ml_predictor.models.encoder.branched import BranchedEncoder
from ml_predictor.models.rnn.rnn_model import RNNModel

ALPHA_NAMES = [
    "cancel_t_0", "cancel_t_1", "create_t_0",
    "returns_0", "returns_1", "returns_2",
    "sin_1_0", "range_0",
]
INPUT_SIZE = len(ALPHA_NAMES)
BATCH, SEQ_LEN, NUM_TARGETS = 4, 9, 3
BRANCH_TYPES = ("ffn", "gru", "lstm")


def _design(second_layer=False, **branch_overrides):
    branches = [
        {"name": "flow_branch", "prefixes": ["cancel_t", "create_t"],
         "normalization": "layer_norm"},
        {"name": "return_branch", "prefixes": ["returns"],
         "compute_pairwise_diff": True},
        {"name": "regime_branch", "prefixes": ["sin_1", "range"],
         "normalization": "layer_norm"},
    ]
    for b in branches:
        b.update(branch_overrides)
    design = {"branch_default_size_factor": 1.0, "branches": branches}
    if second_layer:
        design["second_layer_branches"] = [
            {"name": "flow_and_returns",
             "branches": ["flow_branch", "return_branch"],
             "branch_size_factor": 1.0}
        ]
    return design


def _encoder(branch_type="ffn", design=None, **kw):
    torch.manual_seed(0)
    return build_encoder(
        rnn_type="branched", input_size=INPUT_SIZE, hidden_size=16,
        num_layers=1, dropout=0.0,
        alpha_names=ALPHA_NAMES, branch_design=design or _design(),
        branch_type=branch_type, encoder_ffn_hidden_sizes=[8], **kw,
    ).eval()


def _obs(seq_len=SEQ_LEN):
    torch.manual_seed(1)
    return torch.randn(BATCH, seq_len, INPUT_SIZE)


def _assert_raises(substr, fn):
    try:
        fn()
    except Exception as exc:
        assert substr in str(exc), f"expected {substr!r} in: {exc}"
        return
    raise AssertionError(f"expected an error containing {substr!r}, got none")


# ── the encoder produces one row per timestep ───────────────────────────────

def test_factory_builds_a_branched_encoder():
    enc = _encoder()
    assert isinstance(enc, BranchedEncoder)
    assert enc.branch_names == ["flow_branch", "return_branch", "regime_branch"]


def test_output_is_time_resolved():
    for bt in BRANCH_TYPES:
        for second_layer in (False, True):
            enc = _encoder(bt, _design(second_layer=second_layer))
            out, _, _ = enc(_obs(), None)
            assert out.shape == (BATCH, SEQ_LEN, enc.output_dim), \
                f"{bt} second_layer={second_layer} -> {tuple(out.shape)}"


def test_no_future_leakage():
    for bt in BRANCH_TYPES:
        for second_layer in (False, True):
            enc = _encoder(bt, _design(second_layer=second_layer))
            obs, t0 = _obs(), 5
            perturbed = obs.clone()
            perturbed[:, t0:] += 3.0
            with torch.no_grad():
                base, _, _ = enc(obs, None)
                after, _, _ = enc(perturbed, None)
            label = f"{bt} second_layer={second_layer}"
            assert torch.equal(base[:, :t0], after[:, :t0]), \
                f"future leaked into the past ({label})"
            assert not torch.allclose(base[:, t0:], after[:, t0:], atol=1e-6), \
                f"vacuous - perturbation had no effect ({label})"


def test_ffn_branches_are_exactly_pointwise():
    enc = _encoder("ffn")
    obs = _obs()
    with torch.no_grad():
        full, _, _ = enc(obs, None)
        per_step = torch.cat(
            [enc(obs[:, t:t + 1], None)[0] for t in range(SEQ_LEN)], dim=1)
    assert torch.allclose(full, per_step, atol=1e-6)


# ── state threading, the way the wrapper chunks it ──────────────────────────

def test_chunked_equals_full_sequence():
    for bt in ("gru", "lstm"):
        enc = _encoder(bt)
        obs, split = _obs(), 4
        with torch.no_grad():
            full, _, _ = enc(obs, None)
            first, _, detached = enc(obs[:, :split], None)
            second, _, _ = enc(obs[:, split:], detached)
        assert torch.allclose(full[:, :split], first, atol=1e-6), bt
        assert torch.allclose(full[:, split:], second, atol=1e-6), bt


def test_ffn_carries_no_state():
    enc = _encoder("ffn")
    _, new_state, detached = enc(_obs(), None)
    assert new_state is None and detached is None


def test_reset_is_out_of_place():
    """The M0 invariant: the reset must not mutate the state the wrapper is
    holding as last_states."""
    enc = _encoder("lstm")
    _, _, detached = enc(_obs(), None)
    before = {k: v.clone() for k, v in detached.items()}
    enc._reset_nonsequential(detached, torch.zeros(BATCH, dtype=torch.bool))
    for k, v in detached.items():
        assert torch.equal(v, before[k]), f"reset mutated {k}"


# ── wiring into SL's model ──────────────────────────────────────────────────

def test_rnn_model_forward_shapes():
    for bt in ("ffn", "lstm"):
        torch.manual_seed(0)
        model = RNNModel(
            input_size=INPUT_SIZE, hidden_size=16, num_layers=1, dropout=0.0,
            num_targets=NUM_TARGETS, rnn_type="branched",
            target_calculator_cfg={"type": "regression"},
            alpha_names=ALPHA_NAMES, branch_design=_design(),
            branch_type=bt, encoder_ffn_hidden_sizes=[8],
        ).eval()
        y, _, info = model(seq=_obs(), last_states=None, is_sequential=None)
        assert y.shape == (BATCH, SEQ_LEN, NUM_TARGETS), f"{bt} {tuple(y.shape)}"
        assert info["rnn_out"].shape[-1] == model._encoder.output_dim


def test_pickle_round_trip(tmp="/tmp/_branched_roundtrip.pt"):
    """save_model pickles the whole module; a stray DictConfig on a submodule
    would make the checkpoint unloadable."""
    enc = _encoder("lstm")
    torch.save(enc, tmp)
    try:
        loaded = torch.load(tmp, weights_only=False).eval()
        obs = _obs()
        with torch.no_grad():
            assert torch.allclose(enc(obs, None)[0], loaded(obs, None)[0], atol=1e-6)
    finally:
        os.path.exists(tmp) and os.remove(tmp)


# ── construction refuses the silently-wrong configs ─────────────────────────

def test_requires_alpha_names():
    _assert_raises("needs alpha_names", lambda: build_encoder(
        rnn_type="branched", input_size=INPUT_SIZE, hidden_size=16,
        num_layers=1, dropout=0.0, branch_design=_design()))


def test_rejects_alpha_names_length_mismatch():
    _assert_raises("input_size", lambda: build_encoder(
        rnn_type="branched", input_size=INPUT_SIZE + 1, hidden_size=16,
        num_layers=1, dropout=0.0, alpha_names=ALPHA_NAMES,
        branch_design=_design()))


def test_rejects_batch_norm():
    _assert_raises("leaking the future",
                   lambda: _encoder("ffn", _design(normalization="batch_norm")))


def test_unmatched_alpha_names_the_columns_and_hints():
    design = {"branch_default_size_factor": 1.0,
              "branches": [{"name": "flow_branch", "prefixes": ["cancel_t"]}]}
    _assert_raises("did not match", lambda: _encoder("ffn", design))
    _assert_raises('prefixes: [""]', lambda: _encoder("ffn", design))


def test_empty_prefix_catch_all_claims_the_remainder():
    design = {"branch_default_size_factor": 1.0, "branches": [
        {"name": "flow_branch", "prefixes": ["cancel_t", "create_t"]},
        {"name": "catch_all", "prefixes": [""]},
    ]}
    enc = _encoder("ffn", design)
    out, _, _ = enc(_obs(), None)
    assert out.shape == (BATCH, SEQ_LEN, enc.output_dim)


def test_rejects_empty_branch_list():
    _assert_raises("no 'branches'",
                   lambda: _encoder("ffn", {"branches": []}))


def test_param_groups_are_a_subset_of_parameters():
    design = _design()
    design["branches"][0]["l2_factor"] = 1e-4
    enc = _encoder("ffn", design)
    groups = enc.special_param_groups()
    assert groups, "expected a per-branch L2 group"
    all_ids = {id(p) for p in enc.parameters()}
    for g in groups:
        assert all(id(p) in all_ids for p in g["params"])


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("all tests passed")
