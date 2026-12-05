"""Figures for xlstm_parameters.tex.

Run from this folder with the project venv:
    ../../../../.venv/bin/python make_figures.py
Parameter counts are measured on the real model (CPU, vanilla sLSTM backend),
with the branched model's shared xLSTM settings as the reference.
"""

import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figures")
os.makedirs(FIG, exist_ok=True)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

plt.rcParams.update({
    "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titlesize": 9, "figure.dpi": 150,
})
BLUE, ORANGE, GREY, GREEN = "#2b6cb0", "#c46a1b", "#8a8a8a", "#2f855a"

REF = dict(input_size=177, hidden_size=128, num_blocks=2, num_heads=4, slstm_at=[1],
           slstm_backend="vanilla", chunk_size=64, conv1d_kernel_size=4,
           qkv_proj_blocksize=4, proj_factor=1.3)


def n_params(**kw):
    from ml_predictor.models.rnn.xlstm_model import xLSTMModel
    cfg = dict(REF)
    cfg.update(kw)
    return sum(p.numel() for p in xLSTMModel(**cfg).parameters())


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name), bbox_inches="tight")
    plt.close(fig)


# 1. Parameter counts for one change at a time --------------------------------
def fig_params():
    ref = n_params()
    sweeps = [
        ("num\\_blocks", "num_blocks", [2, 4, 7]),
        ("num\\_heads", "num_heads", [2, 4, 8]),
        ("qkv\\_proj\\_blocksize", "qkv_proj_blocksize", [4, 8, 16, 32]),
        ("conv1d\\_kernel\\_size", "conv1d_kernel_size", [2, 4, 8]),
        ("proj\\_factor", "proj_factor", [1.0, 1.3, 2.0]),
        ("width (hidden size)", "hidden_size", [64, 128, 256]),
        ("chunk\\_size", "chunk_size", [32, 64, 128]),
    ]
    fig, axes = plt.subplots(1, len(sweeps), figsize=(10, 2.3), sharey=True)
    for ax, (label, key, values) in zip(axes, sweeps):
        counts = [n_params(**{key: v}) / 1e3 for v in values]
        colors = [ORANGE if v == REF[key] else BLUE for v in values]
        ax.bar([str(v) for v in values], counts, color=colors)
        ax.set_title(label.replace("\\", ""))
        for i, c in enumerate(counts):
            ax.text(i, c, f"{c:.0f}", ha="center", va="bottom", fontsize=7)
    axes[0].set_ylabel("parameters (thousands)")
    fig.suptitle(f"Parameters of the shared xLSTM, one setting changed at a time "
                 f"(orange = current config, {ref/1e3:.0f}k)", fontsize=9)
    save(fig, "params_sweep.pdf")
    return ref


# 2. Gate bias initialization and memory time scales ---------------------------
def fig_bias():
    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 2.8))
    u = np.arange(32) / 31
    for ratio, ls, lab in [(0.0, "--", "sLSTM at block 0 of N"),
                           (0.5, ":", "sLSTM half-way in the stack"),
                           (1.0, "-", "sLSTM at the last block (current: block 1 of 2)")]:
        bias = -(-5.0 + 12.0 * u ** (0.3 + 1.3 * ratio))
        a.plot(np.arange(32), bias, ls, color=ORANGE if ratio == 1 else GREY, label=lab)
    a.axhline(0, color="k", lw=0.5)
    a.set_xlabel("unit index inside a head (head size 32)")
    a.set_ylabel("forget-gate bias")
    a.set_title("sLSTM forget-gate bias, power-law init")
    a.legend(fontsize=7, frameon=False)

    # time scale 1/(1 - sigmoid(bias)) at initialization
    bias = -(-5.0 + 12.0 * u ** 1.6)
    f = 1 / (1 + np.exp(-bias))
    b.semilogy(np.arange(32), 1 / (1 - f), color=ORANGE, label="sLSTM units (current)")
    mb = np.linspace(3, 6, 4)
    mf = 1 / (1 + np.exp(-mb))
    for h, t in enumerate(1 / (1 - mf)):
        b.axhline(t, color=BLUE, lw=1, ls="--")
        b.text(31, t * 1.08, f"mLSTM head {h}: {t:.0f} events", color=BLUE,
               fontsize=7, ha="right")
    b.set_xlabel("unit index inside a head")
    b.set_ylabel("memory time scale (events)")
    b.set_title(r"Initial time scale $1/(1-\sigma(b))$")
    save(fig, "bias_init.pdf")


# 3. Block-diagonal q/k/v projection --------------------------------------------
def fig_blockdiag():
    fig, axes = plt.subplots(1, 3, figsize=(8, 2.7))
    d = 32  # show the first 32 x 32 corner of the 256 x 256 matrix
    for ax, bs in zip(axes, [4, 8, 16]):
        ax.add_patch(plt.Rectangle((0, 0), d, d, fc="white", ec="k", lw=0.8))
        for i in range(0, d, bs):
            ax.add_patch(plt.Rectangle((i, d - i - bs), bs, bs, fc=BLUE, ec="white", lw=0.5))
        ax.set_xlim(-0.5, d + 0.5); ax.set_ylim(-0.5, d + 0.5); ax.set_aspect("equal")
        for side in ("left", "bottom"):
            ax.spines[side].set_visible(False)
        ax.set_xticks([]); ax.set_yticks([])
        n_w = 256 * bs
        ax.set_title(f"blocksize {bs}: {n_w:,} weights\n(each output mixes {bs} inputs)")
    fig.suptitle("q, k, v projection matrix (top-left 32 x 32 of 256 x 256); "
                 "white = weight fixed at zero", fontsize=9)
    save(fig, "blockdiag.pdf")


# 4. Chunkwise computation: decay matrix and what is computed where -------------
def fig_chunks():
    T, L = 24, 8
    rng = np.random.default_rng(0)
    logf = np.log(1 / (1 + np.exp(-rng.normal(3, 0.5, T))))
    D = np.full((T, T), np.nan)
    for t in range(T):
        for s in range(t + 1):
            D[t, s] = np.exp(logf[s + 1:t + 1].sum())
    fig, ax = plt.subplots(figsize=(4.2, 3.6))
    show = np.where(np.isnan(D), np.nan, D)
    ax.imshow(show, cmap="Blues", vmin=0, vmax=1.2)
    for c in range(0, T + 1, L):
        ax.axhline(c - 0.5, color="k", lw=0.8)
        ax.axvline(c - 0.5, color="k", lw=0.8)
    for c in range(0, T, L):
        ax.add_patch(plt.Rectangle((c - 0.5, c - 0.5), L, L, fill=False,
                                   ec=ORANGE, lw=2))
    ax.set_xlabel("past event $s$"); ax.set_ylabel("current event $t$")
    ax.set_title("Decay weights $D_{t,s}$, chunk size 8\n"
                 "orange: computed inside the chunk (parallel)\n"
                 "below the diagonal blocks: through the carried state $C$",
                 fontsize=8)
    ax.set_xticks([]); ax.set_yticks([])
    save(fig, "chunks.pdf")


# 5. Cost of chunk size ------------------------------------------------------------
def fig_chunk_cost():
    T, d = 1024, 64
    Ls = np.array([16, 32, 64, 128, 256, 512, 1024])
    intra = T * Ls * d          # L x L blocks, T/L of them, times d
    inter = T * d * d           # state update, independent of L
    steps = T / Ls
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 2.6))
    a.loglog(Ls, intra / 1e6, "o-", color=BLUE, label="inside chunks  $T L d$")
    a.loglog(Ls, np.full_like(Ls, inter / 1e6, dtype=float), "--", color=GREY,
             label="between chunks  $T d^2$")
    a.set_xlabel("chunk_size $L$"); a.set_ylabel("multiply-adds per head (M)")
    a.set_title("Work per head, sub-sequence of 1,024 events")
    a.legend(fontsize=7, frameon=False)
    b.semilogx(Ls, steps, "o-", color=ORANGE)
    b.set_xlabel("chunk_size $L$"); b.set_ylabel("sequential steps")
    b.set_title("Sequential steps per sub-sequence (LSTM: 1,024)")
    for x, y in zip(Ls, steps):
        b.text(x, y + 2, f"{y:.0f}", fontsize=7, ha="center")
    save(fig, "chunk_cost.pdf")


if __name__ == "__main__":
    ref = fig_params()
    fig_bias()
    fig_blockdiag()
    fig_chunks()
    fig_chunk_cost()
    print("reference parameters:", ref)
