"""Tests for the order-book CNN encoder (cnn_encoder.py), the ``lob`` block of
a branch design (lob_spec.py) and how a lob encoder is wired into the branched
encoder (branch_mapping.py, branch_stack.py).

    python ml_predictor/models/encoder/branch/tests/test_cnn_encoder.py

The load-bearing ones:

- ``test_interleave_puts_the_sides_of_a_level_next_to_each_other``: conv2's
  (2, 1) kernel with stride 2 sees exactly one level per step only if the rows
  are bid_0, ask_0, bid_1, ask_1, ...
- ``test_cnn_branch_receives_its_named_columns``: through the whole model,
  grid cell [side, level, feature] holds column {feature}_{side}_{level}.
- ``test_cnn_branch_has_no_future_leakage``: the CNN folds time into the
  batch, so the output at t must not depend on anything after t.

The tests use tanh rather than ReLU: tanh is never flat, so "does this input
reach the output" checks cannot pass or fail because of a dead unit.
"""
import os
import pickle
import random
import sys

import torch
from torch import nn

sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../../../../.."))

from ml_predictor.models.encoder import build_encoder
from ml_predictor.models.encoder.ffn import FFNEncoder
from ml_predictor.models.encoder.branch.branch_mapping import InputBranchEntry
from ml_predictor.models.encoder.branch.branched import (
    build_branch_config, load_shared_branch_design,
)
from ml_predictor.models.encoder.branch.cnn_encoder import (
    LobCNNEncoder, LobCnnParams,
)
from ml_predictor.models.encoder.branch.lob_layout import LobLayout
from ml_predictor.models.encoder.branch.lob_spec import (
    LobBranchSpec, LobEncoderSpec,
)

MODES = ("interleave", "paired")
NORMS = ("none", "layer_norm", "center")
C = 16
BPS = LobLayout(features=["create_bps", "cancel_bps", "liq_bps", "price_bps"],
                levels=20)                                  # (2, 20, 4): even L
TICK = LobLayout(features=["create_tick", "cancel_tick", "liq_tick",
                           "price_ticks", "create_rep", "cancel_rep"],
                 levels=5)                                  # (2, 5, 6): odd L
LAYOUTS = (BPS, TICK)
TICK_CFG = {"features": list(TICK.features), "levels": TICK.levels}
OTHER_NAMES = ["lf_exec_bid_0", "lf_exec_ask_0", "tape_flow_lit_0", "sin_1", "cos_1"]


def _assert_raises(substr, fn):
    try:
        fn()
    except Exception as exc:
        assert substr in str(exc), f"expected {substr!r} in: {exc}"
        return
    raise AssertionError(f"expected an error containing {substr!r}, got none")


def _cnn(layout, mode, channels=C, activation="tanh", normalization="none"):
    torch.manual_seed(0)
    return LobCNNEncoder(layout, mode, channels, activation, "cpu", normalization)


# ── LobCNNEncoder ────────────────────────────────────────────────────────────

def test_output_shapes():
    for layout in LAYOUTS:
        for mode in MODES:
            for norm in NORMS:
                enc = _cnn(layout, mode, normalization=norm)
                assert enc.output_dim == C
                for lead in ((3,), (3, 7), (0,)):   # RL, sequence, empty batch
                    out, state = enc(torch.randn(*lead, layout.size))
                    assert tuple(out.shape) == lead + (C,), (
                        layout.shape, mode, norm, lead, tuple(out.shape))
                    assert state is None


def test_conv_shapes_follow_the_spec():
    S, L, K = TICK.shape                                    # 2, 5, 6
    enc = _cnn(TICK, "interleave")
    assert (enc.conv1.in_channels, enc.conv1.kernel_size) == (1, (1, K))
    assert (enc.conv2.kernel_size, enc.conv2.stride) == ((S, 1), (S, 1))
    assert enc.conv3.kernel_size == (L, 1)
    assert not enc._pad_odd
    enc = _cnn(TICK, "paired")
    assert (enc.conv1.in_channels, enc.conv1.kernel_size) == (S, (1, K))
    assert (enc.conv2.kernel_size, enc.conv2.stride) == ((2, 1), (2, 1))
    assert enc._pad_odd and enc.conv3.kernel_size == (3, 1)  # 5 levels + 1 zero row
    enc = _cnn(BPS, "paired")
    assert not enc._pad_odd and enc.conv3.kernel_size == (10, 1)
    for conv in (enc.conv1, enc.conv2, enc.conv3):
        assert conv.padding == (0, 0) and conv.out_channels == C


def test_interleave_puts_the_sides_of_a_level_next_to_each_other():
    S, L, K = TICK.shape
    enc = _cnn(TICK, "interleave")
    seen = []
    enc.conv1.register_forward_pre_hook(lambda module, args: seen.append(args[0]))
    # Flat input in grid order; cell (side s, level l, feature k) = 100l + 10s + k.
    cells = [[[100.0 * l + 10.0 * s + k for k in range(K)] for l in range(L)]
             for s in range(S)]
    enc(torch.tensor(cells).reshape(1, -1))
    rows = seen[0][0, 0]                                    # conv1 input (1, 1, S*L, K)
    expected = [[100.0 * l + 10.0 * s + k for k in range(K)]
                for l in range(L) for s in range(S)]        # bid_0, ask_0, bid_1, ...
    assert rows.tolist() == expected, rows


def test_paired_conv1_is_the_two_row_kernel_of_the_spec():
    """Config 2 as specified (interleave the sides, then a (2, K) kernel with
    stride (2, K)) is the same map as the implemented (1, K) kernel over the
    side channels, with the weights laid out differently."""
    S, L, K = TICK.shape
    enc = _cnn(TICK, "paired")
    outs = []
    enc.conv1.register_forward_hook(lambda module, args, out: outs.append(out))
    x = torch.randn(4, TICK.size)
    enc(x)
    spec_conv = nn.Conv2d(1, C, kernel_size=(S, K), stride=(S, K))
    with torch.no_grad():
        # (C, S, 1, K) -> (C, 1, S, K): w_spec[c, 0, s, k] = w[c, s, 0, k]
        spec_conv.weight.copy_(enc.conv1.weight.permute(0, 2, 1, 3))
        spec_conv.bias.copy_(enc.conv1.bias)
        rows = x.reshape(4, S, L, K).permute(0, 2, 1, 3).reshape(4, 1, S * L, K)
        expected = spec_conv(rows)
    assert tuple(expected.shape) == tuple(outs[0].shape) == (4, C, L, 1)
    assert torch.allclose(outs[0], expected, atol=1e-5)


def test_every_level_reaches_the_output():
    """No level is dropped, in particular the last one when paired mode pads
    an odd number of levels."""
    for layout in LAYOUTS:
        S, L, K = layout.shape
        for mode in MODES:
            enc = _cnn(layout, mode)
            x = torch.randn(8, layout.size, requires_grad=True)
            enc(x)[0].sum().backward()
            per_level = x.grad.abs().reshape(8, S, L, K).sum(dim=(0, 1, 3))
            assert bool((per_level > 0).all()), (layout.shape, mode, per_level.tolist())


def test_every_parameter_gets_a_gradient():
    for layout in LAYOUTS:
        for mode in MODES:
            for norm in NORMS:
                enc = _cnn(layout, mode, normalization=norm)
                enc(torch.randn(8, layout.size))[0].pow(2).mean().backward()
                for name, p in enc.named_parameters():
                    assert p.grad is not None and bool(p.grad.abs().sum() > 0), (
                        layout.shape, mode, norm, name)


def test_rows_stay_separate():
    """Merging (B, T) into one conv batch must not mix rows, normalization
    included (it normalizes each row on its own)."""
    for mode in MODES:
        for norm in NORMS:
            enc = _cnn(TICK, mode, normalization=norm)
            x = torch.randn(3, 7, TICK.size)
            y = x.clone()
            y[1, 4] += 5.0
            with torch.no_grad():
                changed = (enc(x)[0] - enc(y)[0]).abs().sum(-1) > 0   # (3, 7)
            expected = torch.zeros(3, 7, dtype=torch.bool)
            expected[1, 4] = True
            assert torch.equal(changed, expected), (mode, norm, changed)


def test_layer_norm_puts_the_cnn_output_on_unit_scale():
    """Before its activation, each row of the normalized output has mean 0 and
    std 1 whatever the input scale; without it the output just follows it."""
    for scale in (0.01, 1.0, 100.0):
        enc = _cnn(TICK, "paired", normalization="layer_norm")
        normed = []
        enc.out_norm.register_forward_hook(lambda module, args, out: normed.append(out))
        enc(scale * torch.randn(64, TICK.size))
        z = normed[0]                                       # (64, C), pre-activation
        assert torch.allclose(z.mean(-1), torch.zeros(64), atol=1e-4), scale
        assert torch.allclose(z.std(-1, unbiased=False), torch.ones(64), atol=1e-2), scale
    assert isinstance(_cnn(TICK, "paired").out_norm, nn.Identity)


def test_state_passes_through():
    enc = _cnn(TICK, "paired")
    state = {"hidden_0": torch.zeros(2, 3)}
    _, out_state = enc(torch.randn(2, TICK.size), state)
    assert out_state is state


def test_torchscript_matches_eager():
    for layout in LAYOUTS:
        for mode in MODES:
            for norm in NORMS:
                enc = _cnn(layout, mode, normalization=norm).eval()
                scripted = torch.jit.script(enc)
                for x in (torch.randn(3, layout.size), torch.randn(2, 5, layout.size)):
                    with torch.no_grad():
                        assert torch.allclose(enc(x)[0], scripted(x)[0], atol=1e-5), (
                            layout.shape, mode, norm, tuple(x.shape))


def test_encoder_pickles():
    """save_model pickles the whole model."""
    enc = _cnn(TICK, "paired")
    clone = pickle.loads(pickle.dumps(enc))
    x = torch.randn(2, TICK.size)
    with torch.no_grad():
        assert torch.equal(enc(x)[0], clone(x)[0])


def test_constructor_rejects_bad_arguments():
    _assert_raises("mode must be one of",
                   lambda: LobCNNEncoder(TICK, "stacked", C, "relu", "cpu"))
    _assert_raises("hidden_activation 'swish' is unknown",
                   lambda: LobCNNEncoder(TICK, "paired", C, "swish", "cpu"))
    _assert_raises("normalization must be one of",
                   lambda: LobCNNEncoder(TICK, "paired", C, "relu", "cpu", "batch_norm"))


# ── the `lob` block (lob_spec.py) ────────────────────────────────────────────

def test_lob_block_parses():
    spec = LobBranchSpec.from_config({
        "lob_layout": TICK_CFG,
        "encoder": {"type": "cnn", "mode": "paired", "channels": 8},
    })
    assert spec.layout.shape == (2, 5, 6)
    assert spec.encoder.type == "cnn"
    assert isinstance(spec.encoder.params, LobCnnParams)
    assert (spec.encoder.params.mode, spec.encoder.params.channels) == ("paired", 8)
    enc = spec.encoder.build(spec.layout, "relu", "cpu")
    assert isinstance(enc, LobCNNEncoder) and enc.output_dim == 8
    # A built spec passes through, so __post_init__ may safely run twice.
    assert LobBranchSpec.from_config(spec) is spec
    assert LobBranchSpec.from_config(None) is None


def test_lob_block_without_encoder():
    assert LobBranchSpec.from_config({"lob_layout": TICK_CFG}).encoder is None


def test_cnn_channels_default_to_16():
    assert LobEncoderSpec.from_config({"type": "cnn", "mode": "interleave"}).params.channels == 16


def test_cnn_activation_defaults_to_the_model_activation():
    layout = LobLayout.from_config(TICK_CFG)
    default = LobEncoderSpec.from_config({"type": "cnn", "mode": "paired"})
    assert default.params.activation is None
    assert type(default.build(layout, "relu", "cpu").activation) is nn.ReLU
    # The branch's own activation wins over the model's.
    own = LobEncoderSpec.from_config({"type": "cnn", "mode": "paired", "activation": "gelu"})
    assert type(own.build(layout, "relu", "cpu").activation) is nn.GELU


def test_cnn_normalization_defaults_to_none():
    layout = LobLayout.from_config(TICK_CFG)
    default = LobEncoderSpec.from_config({"type": "cnn", "mode": "paired"})
    assert default.params.normalization is None
    assert isinstance(default.build(layout, "relu", "cpu").out_norm, nn.Identity)
    normed = LobEncoderSpec.from_config(
        {"type": "cnn", "mode": "paired", "channels": 8, "normalization": "layer_norm"})
    norm_layer = normed.build(layout, "relu", "cpu").out_norm
    assert isinstance(norm_layer, nn.LayerNorm) and norm_layer.normalized_shape == (8,)


def test_parsing_leaves_the_config_untouched():
    encoder_cfg = {"type": "cnn", "mode": "paired"}
    LobBranchSpec.from_config({"lob_layout": TICK_CFG, "encoder": encoder_cfg})
    assert encoder_cfg == {"type": "cnn", "mode": "paired"}


def test_lob_block_errors():
    cnn = {"type": "cnn", "mode": "paired"}
    cases = [
        ("unknown key(s) ['layout']", {"layout": TICK_CFG}),
        ("missing required key 'lob_layout'", {"encoder": cnn}),
        ("lob must be a mapping", [TICK_CFG]),
        ("lob.encoder must be a mapping", {"lob_layout": TICK_CFG, "encoder": "cnn"}),
        ("missing required key 'type'", {"lob_layout": TICK_CFG, "encoder": {"mode": "paired"}}),
        ("'transformer' is unknown", {"lob_layout": TICK_CFG, "encoder": {"type": "transformer"}}),
        ("unknown key(s) ['kernel']", {"lob_layout": TICK_CFG, "encoder": dict(cnn, kernel=3)}),
        ("missing required key 'mode'", {"lob_layout": TICK_CFG, "encoder": {"type": "cnn"}}),
        ("mode must be one of", {"lob_layout": TICK_CFG, "encoder": dict(cnn, mode="stacked")}),
        ("channels must be >= 1", {"lob_layout": TICK_CFG, "encoder": dict(cnn, channels=0)}),
        ("activation must be one of", {"lob_layout": TICK_CFG, "encoder": dict(cnn, activation="swish")}),
        ("pool statistics across timesteps", {"lob_layout": TICK_CFG, "encoder": dict(cnn, normalization="batch_norm")}),
    ]
    for substr, cfg in cases:
        _assert_raises(substr, lambda cfg=cfg: LobBranchSpec.from_config(cfg))


def test_omegaconf_config_becomes_plain_python():
    """Hydra hands over DictConfig; nothing from OmegaConf may reach a
    pickled model."""
    try:
        from omegaconf import OmegaConf
    except ImportError:
        print("SKIP test_omegaconf_config_becomes_plain_python (no omegaconf)")
        return
    cfg = OmegaConf.create({"lob_layout": TICK_CFG,
                            "encoder": {"type": "cnn", "mode": "paired", "channels": 8}})
    spec = LobBranchSpec.from_config(cfg)
    assert type(spec.layout.features) is list
    assert all(type(f) is str for f in spec.layout.features)
    assert type(spec.encoder.params.mode) is str
    assert type(spec.encoder.params.channels) is int
    assert "type" in cfg.encoder                            # caller's config untouched


# ── branch design parsing (branch_mapping.py, branched.py) ──────────────────

def test_branch_entry_refuses_normalization_with_an_encoder():
    lob = {"lob_layout": TICK_CFG, "encoder": {"type": "cnn", "mode": "paired"}}
    for kw in ({"normalization": "layer_norm"}, {"normalize_input": True}):
        _assert_raises("not supported with lob.encoder", lambda kw=kw: InputBranchEntry(
            name="tick", prefixes=["create_tick"], lob=lob, **kw))
        _assert_raises("lob.encoder.normalization", lambda kw=kw: InputBranchEntry(
            name="tick", prefixes=["create_tick"], lob=lob, **kw))
    # Without an encoder the branch runs the FFN, which applies normalization.
    entry = InputBranchEntry(name="tick", prefixes=["create_tick"],
                             normalization="layer_norm", lob={"lob_layout": TICK_CFG})
    assert entry.lob.encoder is None


def test_design_rejects_unknown_branch_keys():
    base = {"name": "tick", "prefixes": ["create_tick"]}
    _assert_raises("lob_layout now lives under lob.lob_layout", lambda: build_branch_config(
        {"branches": [dict(base, lob_layout=TICK_CFG)]}))
    _assert_raises("unknown key(s) ['normalisation']", lambda: build_branch_config(
        {"branches": [dict(base, normalisation="layer_norm")]}))
    cfg = build_branch_config({"branches": [dict(base, lob={"lob_layout": TICK_CFG})]})
    assert cfg.branches[0].lob.layout.shape == (2, 5, 6)


def test_every_shared_design_parses():
    """The shared branch_design.yaml stays valid: known branch keys only, and
    every `lob` block parses."""
    designs = load_shared_branch_design()["designs"]
    assert designs
    for design in designs:
        try:
            build_branch_config(design)
        except Exception as exc:
            raise AssertionError(f"design {design.get('name')!r}: {exc}") from exc


# ── end to end: lob encoders inside the branched encoder ────────────────────

def _grid_names(layout):
    """The layout's columns, in data order (not grid order)."""
    return [f"{f}_{s}_{l}" for f in layout.features for s in layout.sides
            for l in range(layout.levels)]


def _names(seed=0):
    names = _grid_names(TICK) + _grid_names(BPS) + OTHER_NAMES
    random.Random(seed).shuffle(names)                      # column order must not matter
    return names


def _lob(layout, mode, normalization=None):
    block = {"lob_layout": {"features": list(layout.features), "levels": layout.levels}}
    if mode is not None:
        block["encoder"] = {"type": "cnn", "mode": mode, "channels": C}
        if normalization is not None:
            block["encoder"]["normalization"] = normalization
    return block


def _design(tick_mode="paired", bps_mode="interleave"):
    """Two grid branches (CNN, or layout-only when the mode is None; the tick
    CNN normalizes its output) and two ordinary branches."""
    return {
        "branch_default_size_factor": 1.0,
        "branches": [
            {"name": "tick_book_branch", "prefixes": list(TICK.features),
             "lob": _lob(TICK, tick_mode, normalization="layer_norm")},
            {"name": "bps_book_branch", "prefixes": list(BPS.features),
             "lob": _lob(BPS, bps_mode)},
            {"name": "exec_branch", "prefixes": ["lf_exec", "tape_flow"],
             "normalization": "layer_norm"},
            {"name": "time_branch", "prefixes": ["sin_1", "cos_1"]},
        ],
    }


def _encoder(design, branch_type="ffn", names=None):
    names = names or _names()
    torch.manual_seed(0)
    enc = build_encoder(
        model_type="branched", input_size=len(names), hidden_size=16,
        num_layers=1, dropout=0.0, alpha_names=names, branch_design=design,
        branch_type=branch_type, encoder_ffn_hidden_sizes=[8],
        encoder_activation="tanh",
    ).eval()
    return enc, names


def _layer(enc, branch_name):
    stack = enc._encoder.branches
    return stack.branch_layers[stack.branch_names.index(branch_name)]


def test_lob_encoder_replaces_the_branch_network():
    enc, _ = _encoder(_design(tick_mode="paired", bps_mode=None))
    stack = enc._encoder.branches
    tick = stack.branch_names.index("tick_book_branch")
    assert isinstance(stack.branch_layers[tick], LobCNNEncoder)
    assert stack.branch_output_dims[tick] == C
    # lob without an encoder: grid-ordered columns, default FFN.
    assert isinstance(_layer(enc, "bps_book_branch"), FFNEncoder)
    assert isinstance(_layer(enc, "exec_branch"), FFNEncoder)


def test_cnn_branches_run_and_script_for_every_branch_type():
    for branch_type in ("ffn", "gru", "lstm"):
        for mode in MODES:
            enc, names = _encoder(_design(tick_mode=mode, bps_mode=mode), branch_type)
            obs = torch.randn(2, 5, len(names))
            with torch.no_grad():
                out, _, _ = enc(obs, None)
            assert tuple(out.shape) == (2, 5, enc.output_dim), (branch_type, mode)
            scripted = torch.jit.script(enc._encoder)
            with torch.no_grad():
                s_out, _ = scripted(obs, None)
            assert torch.allclose(out, s_out, atol=1e-5), (branch_type, mode)


def test_cnn_branch_receives_its_named_columns():
    """Through the whole model (mapping -> index buffer -> gather -> LobGrid),
    grid cell [side, level, feature] holds column {feature}_{side}_{level}."""
    for seed in (0, 1):
        names = _names(seed)
        for mode in MODES:
            enc, _ = _encoder(_design(tick_mode=mode, bps_mode=mode), names=names)
            x = torch.arange(len(names), dtype=torch.float32).repeat(2, 3, 1)  # x[..., j] == j
            for branch, layout in (("tick_book_branch", TICK), ("bps_book_branch", BPS)):
                grids = []
                hook = _layer(enc, branch).grid.register_forward_hook(
                    lambda module, args, out: grids.append(out))
                with torch.no_grad():
                    enc(x, None)
                hook.remove()
                grid = grids[0]                             # (2, 3, S, L, K)
                for s, side in enumerate(layout.sides):
                    for l in range(layout.levels):
                        for k, feat in enumerate(layout.features):
                            j = int(grid[1, 2, s, l, k])
                            assert names[j] == f"{feat}_{side}_{l}", (
                                branch, mode, s, l, k, names[j])


def test_cnn_branch_has_no_future_leakage():
    for branch_type in ("ffn", "gru"):
        for mode in MODES:
            enc, names = _encoder(_design(tick_mode=mode, bps_mode=mode), branch_type)
            torch.manual_seed(1)
            obs = torch.randn(4, 9, len(names))
            perturbed = obs.clone()
            perturbed[:, 5:] += 3.0
            with torch.no_grad():
                base, _, _ = enc(obs, None)
                after, _, _ = enc(perturbed, None)
            label = f"{branch_type} {mode}"
            assert torch.equal(base[:, :5], after[:, :5]), f"future leaked ({label})"
            assert not torch.allclose(base[:, 5:], after[:, 5:], atol=1e-6), (
                f"vacuous: the perturbation had no effect ({label})")


def test_l2_factor_applies_to_the_cnn_parameters():
    design = _design()
    design["branches"][0]["l2_factor"] = 1.0e-4             # tick_book_branch
    enc, _ = _encoder(design)
    group = {g["branch_name"]: g for g in enc.special_param_groups()}["tick_book_branch"]
    assert group["weight_decay"] == 1.0e-4
    cnn = _layer(enc, "tick_book_branch")
    assert {id(p) for p in group["params"]} == {id(p) for p in cnn.parameters()}


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("all tests passed")
