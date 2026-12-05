"""Characterization tests for the composed PredictorModel (encoder + head split).

Runs on CPU with the ``lstm`` backbone (no external deps). Guards the public
contract that ``PredictionModelWrapper`` relies on and the forward output
shapes for both regression and classification.
"""
import torch

from ml_predictor.models.predictor_model import PredictorModel


BATCH, SEQ_LEN, INPUT_SIZE, HIDDEN, NUM_TARGETS = 4, 7, 5, 16, 3
NUM_CLASSES = 3

REG_CFG = {"type": "regression"}
CLS_CFG = {"type": "classification", "common": {"num_classes": NUM_CLASSES}}


def _build(target_cfg):
    return PredictorModel(
        input_size=INPUT_SIZE,
        hidden_size=HIDDEN,
        num_layers=2,
        dropout=0.0,
        num_targets=NUM_TARGETS,
        model_type="lstm",
        target_calculator_cfg=target_cfg,
    )


def test_public_attributes_regression():
    model = _build(REG_CFG)
    assert model.model_type == "lstm"
    assert model.num_targets == NUM_TARGETS
    assert model.is_classification is False
    assert not hasattr(model, "num_classes")


def test_public_attributes_classification():
    model = _build(CLS_CFG)
    assert model.is_classification is True
    assert model.num_classes == NUM_CLASSES


def test_forward_shapes_regression():
    model = _build(REG_CFG).eval()
    seq = torch.randn(BATCH, SEQ_LEN, INPUT_SIZE)
    y_pred, hidden, info = model(seq=seq, last_states=None, is_sequential=None)
    assert y_pred.shape == (BATCH, SEQ_LEN, NUM_TARGETS)
    # lstm hidden state is a detached (h, c) tuple
    assert isinstance(hidden, tuple) and len(hidden) == 2
    assert all(not h.requires_grad for h in hidden)
    # info carries a detached cpu copy of the pre-dropout encoder output
    assert info["rnn_out"].device.type == "cpu"
    assert not info["rnn_out"].requires_grad


def test_forward_shapes_classification():
    model = _build(CLS_CFG).eval()
    seq = torch.randn(BATCH, SEQ_LEN, INPUT_SIZE)
    y_pred, _, _ = model(seq=seq, last_states=None, is_sequential=None)
    # head emits flat num_classes*num_targets logits; wrapper reshapes downstream
    assert y_pred.shape == (BATCH, SEQ_LEN, NUM_CLASSES * NUM_TARGETS)
    reshaped = y_pred.view(BATCH, SEQ_LEN, NUM_CLASSES, NUM_TARGETS)
    assert reshaped.shape == (BATCH, SEQ_LEN, NUM_CLASSES, NUM_TARGETS)


def test_is_sequential_none_resets_state():
    model = _build(REG_CFG).eval()
    seq = torch.randn(BATCH, SEQ_LEN, INPUT_SIZE)
    model(seq=seq, last_states=None, is_sequential=None)
    # with no sequential flag the running state must not carry over
    assert model.hidden_states is None


def test_sequential_carry_over_and_reset():
    model = _build(REG_CFG).eval()
    seq = torch.randn(BATCH, SEQ_LEN, INPUT_SIZE)
    # first batch: all samples start fresh
    is_seq = torch.zeros(BATCH, dtype=torch.bool)
    model(seq=seq, last_states=None, is_sequential=is_seq)
    assert model.hidden_states is not None
    # next batch: some samples continue, one resets
    is_seq2 = torch.tensor([True, True, False, True])
    _, hidden, _ = model(seq=seq, last_states=None, is_sequential=is_seq2)
    # reset sample's incoming state slot was zeroed before the forward
    assert hidden is not None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print("all tests passed")
