"""Regression tests for the hidden-state reset helpers.

The bug these pin: ``detach()`` returns a tensor sharing storage with the
original, so the reset used to zero *through* the detached view. Every encoder
returns its detached state as ``_encode``'s third value, and
``PredictionModelWrapper`` threads that back in as ``last_states`` — so the
reset reached into the state the wrapper was carrying between sub-sequence
chunks.

What made it silent: on chunks 2+ the reset's return value is discarded one line
later (``predictor_model.py:73-74`` assigns ``last_states`` over it). A pure reset
would be a dead store; the in-place write gave a dead computation a destructive
side effect. And ``loss.backward()`` runs per chunk (``trainer.py:297``), so the
graph was already freed and autograd never complained.

Runs on CPU with no external deps (pytest is not installed in this repo):

    python models/encoder/tests/test_nested_state.py
"""
import os
import sys

import torch

sys.path.append(os.path.realpath(os.path.dirname(__file__) + "/../../.."))

from ml_predictor.models.encoder._nested_state import detach_nested_state, reset_nested_state
from ml_predictor.models.encoder.lstm_encoder import LSTMEncoder
from ml_predictor.models.predictor_model import PredictorModel

BATCH, SEQ_LEN, INPUT_SIZE, HIDDEN, NUM_LAYERS, NUM_TARGETS = 4, 6, 5, 8, 2, 3
REG_CFG = {"type": "regression"}
# slot 0 continues its sequence; slots 1..3 start fresh
IS_SEQ = torch.tensor([True, False, False, False])


def _batch_major_state():
    """RTU/xLSTM-shaped state: batch at dim 0, mixed nesting."""
    return {
        "block_0": {
            "h": torch.arange(BATCH * HIDDEN, dtype=torch.float32).reshape(BATCH, HIDDEN) + 1,
            "mlstm_state": (
                torch.ones(BATCH, NUM_LAYERS, HIDDEN),
                torch.ones(BATCH, NUM_LAYERS, HIDDEN) * 2,
            ),
        }
    }


def _lstm_state():
    """LSTM-shaped state: batch at dim 1."""
    return (
        torch.ones(NUM_LAYERS, BATCH, HIDDEN),
        torch.ones(NUM_LAYERS, BATCH, HIDDEN) * 2,
    )


# ── the core property ───────────────────────────────────────────────────────

def test_reset_nested_state_does_not_mutate_input():
    state = _batch_major_state()
    before = {k: v.clone() for k, v in
              [("h", state["block_0"]["h"]),
               ("m0", state["block_0"]["mlstm_state"][0])]}

    reset_nested_state(state, IS_SEQ)

    assert torch.equal(state["block_0"]["h"], before["h"]), \
        "reset_nested_state mutated its input"
    assert torch.equal(state["block_0"]["mlstm_state"][0], before["m0"]), \
        "reset_nested_state mutated a nested tuple leaf"


def test_reset_nested_state_does_not_mutate_a_detached_alias():
    """The exact aliasing path: the caller keeps a detached view, we reset the
    original, the caller's copy must survive."""
    state = _batch_major_state()
    alias = detach_nested_state(state)          # shares storage, as _encode does
    before = alias["block_0"]["h"].clone()

    reset_nested_state(state, IS_SEQ)

    assert torch.equal(alias["block_0"]["h"], before), \
        "reset wrote through the detached alias the wrapper holds as last_states"


def test_reset_nested_state_zeroes_exactly_the_fresh_rows():
    state = _batch_major_state()
    original_h = state["block_0"]["h"].clone()
    out = reset_nested_state(state, IS_SEQ)

    h = out["block_0"]["h"]
    assert torch.equal(h[0], original_h[0]), "continuing sample was zeroed"
    for i in range(1, BATCH):
        assert torch.all(h[i] == 0), f"fresh sample {i} was not zeroed"

    m0, m1 = out["block_0"]["mlstm_state"]
    assert torch.all(m0[0] == 1) and torch.all(m1[0] == 2)
    assert torch.all(m0[1:] == 0) and torch.all(m1[1:] == 0)


def test_reset_nested_state_detaches():
    leaf = torch.ones(BATCH, HIDDEN, requires_grad=True) * 3
    out = reset_nested_state({"h": leaf}, IS_SEQ)
    assert not out["h"].requires_grad, "reset must cut the graph"


def test_reset_nested_state_leaves_non_tensors_alone():
    out = reset_nested_state({"h": torch.ones(BATCH, HIDDEN), "n": None}, IS_SEQ)
    assert out["n"] is None


# ── LSTM: same property, batch at dim 1 ─────────────────────────────────────

def test_lstm_reset_does_not_mutate_input():
    enc = LSTMEncoder(input_size=INPUT_SIZE, hidden_size=HIDDEN,
                      num_layers=NUM_LAYERS, dropout=0.0)
    state = _lstm_state()
    alias = tuple(t.detach() for t in state)
    before = alias[0].clone()

    enc._reset_nonsequential(state, IS_SEQ)

    assert torch.equal(state[0], torch.ones(NUM_LAYERS, BATCH, HIDDEN)), \
        "LSTMEncoder._reset_nonsequential mutated its input"
    assert torch.equal(alias[0], before), \
        "LSTMEncoder._reset_nonsequential wrote through a detached alias"


def test_lstm_reset_zeroes_exactly_the_fresh_rows():
    enc = LSTMEncoder(input_size=INPUT_SIZE, hidden_size=HIDDEN,
                      num_layers=NUM_LAYERS, dropout=0.0)
    h, c = enc._reset_nonsequential(_lstm_state(), IS_SEQ)

    # batch is dim 1 here
    assert torch.all(h[:, 0, :] == 1) and torch.all(c[:, 0, :] == 2)
    assert torch.all(h[:, 1:, :] == 0) and torch.all(c[:, 1:, :] == 0)


# ── end to end: the behaviour the bug actually broke ────────────────────────

def test_chunk_carry_survives_a_nonsequential_flag():
    """Reproduces PredictionModelWrapper's chunk loop.

    ``is_sequential`` describes the boundary between *batches*, so within one
    window a sample must carry across chunk boundaries regardless of it. That is
    why ``predictor_model.py:73-74`` lets ``last_states`` override the reset. Before
    the fix the reset zeroed ``last_states`` in place first, so the override
    handed back an already-wiped state.
    """
    torch.manual_seed(0)
    model = PredictorModel(
        input_size=INPUT_SIZE, hidden_size=HIDDEN, num_layers=NUM_LAYERS,
        dropout=0.0, num_targets=NUM_TARGETS, model_type="lstm",
        target_calculator_cfg=REG_CFG,
    ).eval()

    seq = torch.randn(BATCH, SEQ_LEN * 2, INPUT_SIZE)
    all_fresh = torch.zeros(BATCH, dtype=torch.bool)  # every sample starts anew

    with torch.no_grad():
        # chunk 1 — reset applies (last_states is None)
        _, last_states, _ = model(seq=seq[:, :SEQ_LEN], last_states=None,
                                  is_sequential=all_fresh)
        carried = tuple(t.clone() for t in last_states)
        # chunk 2 — last_states must override the reset, not be erased by it
        model(seq=seq[:, SEQ_LEN:], last_states=last_states,
              is_sequential=all_fresh)

    assert not torch.all(carried[0] == 0), "test setup: chunk 1 produced zero state"
    for name, t in zip(("h", "c"), last_states):
        assert not torch.all(t == 0), (
            f"chunk-2 {name} state was wiped: the per-sample reset leaked into "
            "the within-window carry"
        )


def test_full_sequence_equals_two_chunks():
    """The consequence of the above, stated as a numeric identity."""
    torch.manual_seed(0)
    model = PredictorModel(
        input_size=INPUT_SIZE, hidden_size=HIDDEN, num_layers=NUM_LAYERS,
        dropout=0.0, num_targets=NUM_TARGETS, model_type="lstm",
        target_calculator_cfg=REG_CFG,
    ).eval()
    seq = torch.randn(BATCH, SEQ_LEN * 2, INPUT_SIZE)
    all_fresh = torch.zeros(BATCH, dtype=torch.bool)

    with torch.no_grad():
        model.hidden_states = None
        full, _, _ = model(seq=seq, last_states=None, is_sequential=all_fresh)

        model.hidden_states = None
        _, st, _ = model(seq=seq[:, :SEQ_LEN], last_states=None,
                         is_sequential=all_fresh)
        second, _, _ = model(seq=seq[:, SEQ_LEN:], last_states=st,
                             is_sequential=all_fresh)

    assert torch.allclose(full[:, SEQ_LEN:], second, atol=1e-6), \
        "chunked forward diverges from the full sequence"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("all tests passed")
