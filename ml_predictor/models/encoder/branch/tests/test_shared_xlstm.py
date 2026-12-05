"""Tests for ``shared_rnn_type: xlstm`` (the branched encoder's shared xLSTM).

Plain script (pytest is not installed in this repo):

    python models/encoder/branch/tests/test_shared_xlstm.py

Needs the ``xlstm`` package (Python >= 3.11, torch >= 2.4); skips otherwise.
The pinned fork runs mLSTM through a Triton GPU kernel only, so on a CPU-only
machine the tests swap in mlstm_kernels' native PyTorch chunkwise kernel (same
signature and maths). The production code path is untouched by that swap.
"""
import io
import os
import sys

import torch

# tests -> branch -> encoder -> models -> ml_predictor (package) -> repo root
sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../../../../.."))

try:
    import xlstm  # noqa: F401
except Exception as e:  # ImportError, or the torch-version error it raises
    print(f"SKIP test_shared_xlstm: xlstm unavailable ({type(e).__name__}: {e})")
    sys.exit(0)

from ml_predictor.models.encoder import build_encoder
from ml_predictor.models.encoder.xlstm_rnn import XlstmRnnEncoder, xlstm_state_keys

ALPHA_NAMES = [
    "cancel_t_0", "cancel_t_1", "create_t_0",
    "returns_0", "returns_1", "returns_2",
    "sin_1_0", "range_0",
]
INPUT_SIZE = len(ALPHA_NAMES)
BATCH = 3
CHUNK = 16
XLSTM_CFG = {
    "num_blocks": 2, "num_heads": 4, "slstm_at": [1], "chunk_size": CHUNK,
    "slstm_backend": "cuda" if torch.cuda.is_available() else "vanilla",
}
DESIGN = {
    "branch_default_size_factor": 1.0,
    "branches": [
        {"name": "flow_branch", "prefixes": ["cancel_t", "create_t"],
         "normalization": "layer_norm"},
        {"name": "return_branch", "prefixes": ["returns"]},
        {"name": "regime_branch", "prefixes": ["sin_1", "range"]},
    ],
}


def _cpu_kernels(module):
    """Swap the GPU-only Triton mLSTM kernel for the native one on CPU hosts."""
    if torch.cuda.is_available():
        return module
    from mlstm_kernels.torch.chunkwise.native import mlstm_chunkwise__native_autograd
    from xlstm.blocks.mlstm.cell import mLSTMCell
    for m in module.modules():
        if isinstance(m, mLSTMCell):
            m.backend_fn = mlstm_chunkwise__native_autograd
    return module


def _branched(**kw):
    torch.manual_seed(0)
    cfg = dict(XLSTM_CFG)
    cfg.update(kw.pop("shared_xlstm_cfg", {}))
    enc = build_encoder(
        model_type="branched", input_size=INPUT_SIZE, hidden_size=16,
        num_layers=1, dropout=0.0, alpha_names=ALPHA_NAMES, branch_design=DESIGN,
        branch_type="ffn", encoder_ffn_hidden_sizes=[8],
        shared_rnn_type="xlstm", shared_rnn_hidden_size=[32],
        shared_xlstm_cfg=cfg, **kw,
    )
    return _cpu_kernels(enc).eval()


def _obs(seq_len, seed=1):
    torch.manual_seed(seed)
    return torch.randn(BATCH, seq_len, INPUT_SIZE)


def _assert_raises(fragment, fn, exc=Exception):
    try:
        fn()
    except exc as e:
        assert fragment in str(e), f"expected {fragment!r} in {e!r}"
        return
    raise AssertionError(f"expected {exc.__name__} containing {fragment!r}")


def test_builds_and_shapes():
    enc = _branched()
    assert isinstance(enc._encoder.rnn, XlstmRnnEncoder)
    with torch.no_grad():
        out, state, detached = enc(_obs(2 * CHUNK), None)
    assert out.shape == (BATCH, 2 * CHUNK, 8), out.shape
    keys = xlstm_state_keys(state)
    assert "xlstm.block_1.slstm_state" in keys and "xlstm.block_0.mlstm_state.0" in keys, keys
    for k in keys:  # batch-first everywhere, incl. the batch-second sLSTM state
        assert state[k].shape[0] == BATCH, (k, tuple(state[k].shape))
    assert all(not v.requires_grad for v in detached.values())


def test_carried_state_matches_full_pass():
    """Two chunk-aligned halves with carried state == one pass over the whole."""
    enc = _branched()
    x = _obs(4 * CHUNK)
    with torch.no_grad():
        full, _, _ = enc(x, None)
        a, _, st = enc(x[:, :2 * CHUNK], None)
        b, _, _ = enc(x[:, 2 * CHUNK:], st)
    diff = (torch.cat([a, b], 1) - full).abs().max().item()
    assert diff < 1e-4, f"carried state diverges from full pass: {diff}"


def test_no_future_leakage():
    enc = _branched()
    x = _obs(2 * CHUNK)
    t = 9
    y = x.clone()
    y[:, t + 1:] += 5.0 * torch.randn_like(y[:, t + 1:])
    with torch.no_grad():
        ox, _, _ = enc(x, None)
        oy, _, _ = enc(y, None)
    assert torch.allclose(ox[:, :t + 1], oy[:, :t + 1], atol=1e-5), "future leaks into the past"
    assert not torch.allclose(ox[:, t + 1:], oy[:, t + 1:]), "perturbation had no effect"


def test_unaligned_state_is_rejected_unless_reset():
    enc = _branched()
    with torch.no_grad():
        _, _, st = enc(_obs(CHUNK + 5), None)  # zero-padded tail -> poisoned state
        assert bool((st["xlstm.unaligned"] == 1).all())
        _assert_raises("multiple of", lambda: enc(_obs(CHUNK), st), RuntimeError)

        # Samples starting a new sequence are reset, which clears the flag too.
        fresh = enc.reset_state(st, torch.zeros(BATCH, dtype=torch.bool))
        assert bool((fresh["xlstm.unaligned"] == 0).all())
        enc(_obs(CHUNK), fresh)

        # A partial reset still rejects the samples that keep the bad state.
        partial = enc.reset_state(st, torch.tensor([False, True, False]))
        _assert_raises("multiple of", lambda: enc(_obs(CHUNK), partial), RuntimeError)


def test_reset_zeroes_only_new_sequences():
    """reset_nested_state assumes batch at dim 0; the sLSTM state is stored
    transposed so this holds, and only the reset samples are zeroed."""
    enc = _branched()
    with torch.no_grad():
        _, _, st = enc(_obs(CHUNK), None)
    keep = torch.tensor([True, False, True])
    out = enc.reset_state(st, keep)
    for k in xlstm_state_keys(st):
        if k == "xlstm.unaligned":
            continue
        assert torch.equal(out[k][1], torch.zeros_like(out[k][1])), k
        assert torch.equal(out[k][0], st[k][0]) and torch.equal(out[k][2], st[k][2]), k


def test_does_not_mutate_input_state():
    enc = _branched()
    with torch.no_grad():
        _, _, st = enc(_obs(CHUNK), None)
        before = {k: v.clone() for k, v in st.items()}
        enc(_obs(CHUNK, seed=2), st)
    for k, v in before.items():
        assert torch.equal(st[k], v), f"input state {k} was modified in place"


def test_backward():
    enc = _branched().train()
    out, _, _ = enc(_obs(CHUNK), None)
    out.sum().backward()
    grads = [p.grad for p in enc._encoder.rnn.parameters() if p.requires_grad]
    assert any(g is not None and g.abs().sum() > 0 for g in grads), "no gradient reached the xLSTM"


def test_pickle_roundtrip():
    """save_model pickles branched models whole."""
    enc = _branched()
    x = _obs(CHUNK)
    with torch.no_grad():
        ref, _, _ = enc(x, None)
    buf = io.BytesIO()
    torch.save(enc, buf)
    buf.seek(0)
    loaded = _cpu_kernels(torch.load(buf, weights_only=False)).eval()
    with torch.no_grad():
        got, _, _ = loaded(x, None)
    assert torch.allclose(ref, got), "pickled model differs"


def _wrapped(sub_seq_len):
    from ml_predictor.models.predictor_model import PredictorModel
    from ml_predictor.models.prediction_model_wrapper import PredictionModelWrapper
    torch.manual_seed(0)
    model = PredictorModel(
        input_size=INPUT_SIZE, hidden_size=16, num_layers=1, dropout=0.0,
        num_targets=2, model_type="branched",
        target_calculator_cfg={"type": "regression"},
        alpha_names=ALPHA_NAMES, branch_design=DESIGN, branch_type="ffn",
        encoder_ffn_hidden_sizes=[8], shared_rnn_type="xlstm",
        shared_rnn_hidden_size=[32], shared_xlstm_cfg=XLSTM_CFG,
    )
    _cpu_kernels(model)
    loss_cfg = {"warm_up_steps": 0, "type": "regression",
                "regression": {"fn_name": "mse"}}
    return PredictionModelWrapper(model, sub_seq_len, loss_cfg).eval()


def test_wrapper_tbptt_matches_single_pass():
    """The SL training loop: sub-sequences with carried state, then a second
    batch continuing the same sequences (is_sequential=True)."""
    x = _obs(8 * CHUNK)
    first, second = x[:, :4 * CHUNK], x[:, 4 * CHUNK:]
    cont = torch.ones(BATCH, dtype=torch.bool)
    with torch.no_grad():
        ref = torch.cat([y for y, _ in _wrapped(8 * CHUNK)(x, compute_loss=False)], 1)
        w = _wrapped(2 * CHUNK)  # chunk-aligned sub-sequences
        got = [y for y, _ in w(first, False, is_sequential=~cont)]
        got += [y for y, _ in w(second, False, is_sequential=cont)]
    diff = (torch.cat(got, 1) - ref).abs().max().item()
    assert diff < 1e-4, f"TBPTT with carried xLSTM state diverges: {diff}"

    # An unaligned sub_seq_len poisons the carried state and is refused.
    with torch.no_grad():
        w = _wrapped(CHUNK + 3)
        _assert_raises("multiple of", lambda: list(w(first, False, is_sequential=~cont)),
                       RuntimeError)


def test_config_validation():
    _assert_raises("exactly one", lambda: build_encoder(
        model_type="branched", input_size=INPUT_SIZE, hidden_size=16, num_layers=1,
        dropout=0.0, alpha_names=ALPHA_NAMES, branch_design=DESIGN,
        shared_rnn_type="xlstm", shared_rnn_hidden_size=[32, 16],
        shared_xlstm_cfg=XLSTM_CFG), ValueError)
    _assert_raises("unknown shared_xlstm_cfg", lambda: _branched(
        shared_xlstm_cfg={"num_layers": 3}), ValueError)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(tests)} passed")
