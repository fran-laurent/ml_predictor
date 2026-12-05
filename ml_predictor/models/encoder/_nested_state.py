"""Helpers for the nested (dict/list/tuple) hidden-state structures used by
the RTU and xLSTM encoders. Both backbones carry per-layer/per-block state
as arbitrarily nested containers of tensors, so we lean on ``optree`` to walk
them generically instead of hard-coding each shape.

**Invariant: nothing here may mutate its input in place.** ``detach()`` returns
a tensor that shares storage with the original, and every encoder hands its
detached state to the caller as ``_encode``'s third return value, which
``PredictionModelWrapper`` threads back in as ``last_states``. An in-place write
through the detached view therefore reaches the state the wrapper is carrying
across sub-sequence chunks. See ``models/encoder/tests/test_nested_state.py``.
"""
import torch
import optree


def _detach(x):
    return x.detach() if isinstance(x, torch.Tensor) else x


def detach_nested_state(state):
    """Return a copy of ``state`` with every tensor detached from the graph.

    The tensors share storage with the originals — that is fine as long as no
    one writes through them in place (see the module docstring).
    """
    return optree.tree_map(_detach, state)


def reset_nested_state(hidden_states, is_sequential):
    """Detach ``hidden_states`` and zero the batch slots of samples that start
    a fresh sequence (``is_sequential[i] == False``).

    Assumes batch is dim 0 of every tensor leaf, which holds for the RTU and
    xLSTM state layouts. ``LSTMEncoder`` carries batch at dim 1 and has its own
    implementation.

    Returns fresh tensors; ``hidden_states`` is left untouched.
    """
    keep = (is_sequential != 0).detach()

    def reset_batch_samples(x):
        if not isinstance(x, torch.Tensor) or x.dim() < 1:
            return x
        x = x.detach()
        # Build the mask on a freshly allocated tensor, so the multiply below is
        # the only thing that touches `x` — and it is out-of-place.
        n = min(x.shape[0], keep.shape[0]) # How many rows we actually have a decision for. Normally these are both the batch size and n is just the batch size. The min is defensive: if the state and the flag vector disagree on length, only decide for the overlap rather than crashing or reading past the end.
        mask = x.new_ones(x.shape[0])
        mask[:n] = keep[:n].to(device=x.device, dtype=x.dtype)
        return x * mask.view(-1, *([1] * (x.dim() - 1))) # view reshapes mask from (4,) to (4, 1, 1) for example

    return optree.tree_map(reset_batch_samples, hidden_states)
