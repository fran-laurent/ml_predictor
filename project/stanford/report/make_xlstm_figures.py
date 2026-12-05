"""Model figures of main.tex.

    model_design.pdf   : full design of the most complete model (Methods)

    xlstm_block.pdf    : design of an mLSTM residual block (projections, streams, cell)
    qkv_blocksize.pdf  : block-diagonal q/k/v projection matrix for several block sizes b
                         (qkv_proj_blocksize in the model config)

The block follows the xlstm library (blocks/mlstm/layer.py): up-projection to two streams,
causal convolution, block-diagonal q/k/v, mLSTM cell, per-head norm, learnable skip,
output gate SiLU(z), down-projection, residual addition.

Run from this folder with the repo venv:
    /root/code/ml_rl_runner/.venv/bin/python make_xlstm_figures.py
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
plt.rcParams.update({"font.size": 9, "figure.dpi": 150, "mathtext.fontset": "cm"})

BLUE, ORANGE, GREY, GREEN, PURPLE = "#2b6cb0", "#c46a1b", "#6b6b6b", "#2f855a", "#6b46c1"
FILL = {BLUE: "#e3eefa", ORANGE: "#fbeadb", GREY: "#efefef", GREEN: "#e2f2e9", PURPLE: "#ece6f8"}


# 1. mLSTM residual block ------------------------------------------------------------------
def box(ax, x, y, w, h, text, color=GREY, size=8.5):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=FILL[color], ec=color, lw=1.1))
    ax.text(x, y, text, ha="center", va="center", fontsize=size)


def node(ax, x, y, sym):
    ax.add_patch(Circle((x, y), 0.28, fc="white", ec="black", lw=1.0))
    ax.text(x, y - 0.02, sym, ha="center", va="center", fontsize=11)


def arrow(ax, pts, label=None, lpos=0.5, loff=(0.12, 0), color="black", ls="-"):
    """Polyline through pts with an arrow head at the end."""
    xs, ys = zip(*pts)
    ax.plot(xs[:-1], ys[:-1], color=color, lw=1.0, ls=ls)
    ax.annotate("", xy=pts[-1], xytext=pts[-2],
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.0, ls=ls, shrinkA=0, shrinkB=0))
    if label:
        i = min(int(lpos * (len(pts) - 1)), len(pts) - 2)
        mx, my = (pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2
        ax.text(mx + loff[0], my + loff[1], label, fontsize=7.5, color=GREY, va="center")


def fig_block():
    fig, ax = plt.subplots(figsize=(6.2, 7.4))
    ax.set_xlim(-0.6, 10.6)
    ax.set_ylim(0.4, 20.4)
    ax.axis("off")

    XR = 9.9  # identity path of the residual stream
    # input / output of the block (residual stream)
    box(ax, 5, 19.6, 5.6, 0.75, r"$x_t$  (residual stream, width $D$)", BLUE)
    box(ax, 5, 1.0, 5.6, 0.75, r"$x_t + \mathrm{block}(x_t)$  (width $D$, to the next block)", BLUE)

    box(ax, 5, 18.2, 2.6, 0.65, "LayerNorm")
    box(ax, 5, 16.8, 6.4, 0.75, r"up-projection  $W_{\uparrow}$:  $D \rightarrow 2\,pD$", ORANGE)
    arrow(ax, [(5, 19.22), (5, 18.53)])
    arrow(ax, [(5, 17.87), (5, 17.18)])

    # two streams after the split
    XL, XV, XZ = 2.0, 4.7, 7.8
    arrow(ax, [(3.4, 16.42), (3.4, 15.9), (XL, 15.9), (XL, 15.15)])
    arrow(ax, [(3.4, 15.9), (XV, 15.9), (XV, 13.48)], r"$\tilde x$, width $pD$", lpos=0.0, loff=(-0.5, 0.25))
    arrow(ax, [(XZ, 16.42), (XZ, 12.38)], r"$z$, width $pD$", lpos=0.3, loff=(0.15, 0))

    box(ax, XL, 14.7, 2.9, 0.9, "causal conv1d\n+ SiLU")
    box(ax, XL, 13.0, 2.9, 0.95, r"$W_q,\ W_k$" + "\nblock-diagonal", ORANGE)
    box(ax, XV, 13.0, 2.4, 0.95, r"$W_v$" + "\nblock-diagonal", ORANGE)
    arrow(ax, [(XL, 14.25), (XL, 13.48)])
    box(ax, XZ, 12.0, 1.6, 0.65, "SiLU")

    box(ax, 3.35, 11.0, 5.0, 0.95, "mLSTM cell, $H$ heads\n" + r"matrix memory $C_t$, gates $i_t, f_t$", GREEN)
    arrow(ax, [(XL, 12.52), (XL, 11.48)], r"$q_t, k_t$", loff=(0.12, 0))
    arrow(ax, [(XV, 12.52), (XV, 11.48)], r"$v_t$", loff=(0.12, 0))

    box(ax, 3.35, 9.5, 2.6, 0.65, "norm per head")
    arrow(ax, [(3.35, 10.52), (3.35, 9.83)])

    # learnable skip from the convolution output
    node(ax, 3.35, 8.2, "+")
    arrow(ax, [(3.35, 9.17), (3.35, 8.48)])
    arrow(ax, [(XL - 1.45, 14.7), (0.1, 14.7), (0.1, 8.2), (3.07, 8.2)], color=GREY, ls="--")
    ax.text(0.35, 8.45, "learnable skip", fontsize=7.5, color=GREY)

    # output gate
    node(ax, 5.2, 6.8, r"$\odot$")
    arrow(ax, [(3.35, 7.92), (3.35, 6.8), (4.92, 6.8)])
    arrow(ax, [(XZ, 11.67), (XZ, 6.8), (5.48, 6.8)], "output gate", lpos=0.0, loff=(0.15, 0))

    box(ax, 5.2, 5.4, 6.4, 0.75, r"down-projection  $W_{\downarrow}$:  $pD \rightarrow D$", ORANGE)
    arrow(ax, [(5.2, 6.52), (5.2, 5.78)])

    node(ax, 5.2, 3.9, "+")
    arrow(ax, [(5.2, 5.02), (5.2, 4.18)], r"$\mathrm{block}(x_t)$", loff=(0.15, 0))
    arrow(ax, [(5.0, 18.7), (XR, 18.7), (XR, 3.9), (5.48, 3.9)], color=BLUE)
    ax.text(XR + 0.2, 11.3, "identity (residual stream)", fontsize=7.5, color=BLUE, rotation=90, va="center")
    arrow(ax, [(5.2, 3.62), (5.2, 1.38)])

    # legend of colours
    for k, (c, t) in enumerate([(BLUE, "residual stream, width $D$"),
                                (ORANGE, "learned projections"),
                                (GREEN, "recurrent memory")]):
        y = 3.0 - 0.55 * k
        ax.add_patch(Rectangle((6.7, y - 0.15), 0.35, 0.3, fc=FILL[c], ec=c))
        ax.text(7.2, y, t, va="center", fontsize=7.5)
    ax.text(0.0, 2.4, "$p$: projection factor\n$H$: number of heads", fontsize=7.5, color=GREY, va="center")

    fig.savefig(os.path.join(HERE, "xlstm_block.pdf"), bbox_inches="tight")
    fig.savefig(os.path.join(HERE, "xlstm_block.png"), bbox_inches="tight")
    plt.close(fig)


# 2. Block-diagonal q/k/v projection ----------------------------------------------------------
def fig_blocksize():
    n = 24  # toy inner width, for the picture only
    rng = np.random.default_rng(0)
    w = rng.normal(size=(n, n))
    cases = [(2, "small $b$: many small blocks"),
             (6, "larger $b$: fewer, larger blocks"),
             (n, "$b = pD$: one block (dense)")]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.9))
    for ax, (b, title) in zip(axes, cases):
        mask = np.kron(np.eye(n // b), np.ones((b, b))).astype(bool)
        m = np.where(mask, np.abs(w), np.nan)
        ax.imshow(np.zeros((n, n)), cmap="Greys", vmin=0, vmax=1)  # white background for zeros
        ax.imshow(m, cmap="Oranges", vmin=-0.3, vmax=2.5, interpolation="nearest")
        for i in range(0, n, b):  # outline each block
            ax.add_patch(Rectangle((i - 0.5, i - 0.5), b, b, fill=False, ec=ORANGE, lw=0.9))
        ax.add_patch(Rectangle((-0.5, -0.5), n, n, fill=False, ec="black", lw=0.8))
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(title, fontsize=8.5)
        ax.set_xlabel("input feature", fontsize=8)
        if b == cases[0][0]:
            ax.set_ylabel("output feature", fontsize=8)
            ax.annotate("$b \\times b$", xy=(b - 0.5, b / 2 - 0.5), xytext=(b + 4, b + 1),
                        fontsize=8, arrowprops=dict(arrowstyle="-", lw=0.7))
        for s in ax.spines.values():
            s.set_visible(False)
    fig.text(0.5, 0.0, r"$pD/b$ blocks of size $b \times b$:  $pD \cdot b$ weights per projection, "
             r"against $(pD)^2$ for a dense matrix; white entries are fixed at zero.",
             ha="center", fontsize=8, color=GREY)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(os.path.join(HERE, "qkv_blocksize.pdf"), bbox_inches="tight")
    fig.savefig(os.path.join(HERE, "qkv_blocksize.png"), bbox_inches="tight")
    plt.close(fig)


# 3. Full model ---------------------------------------------------------------------------------
def fig_model():
    fig, ax = plt.subplots(figsize=(8.0, 4.6))
    ax.set_xlim(-0.3, 15.4)
    ax.set_ylim(0.2, 9.4)
    ax.axis("off")

    XI, XB, XC, XF, XX, XH = 1.25, 4.35, 6.35, 8.0, 11.0, 14.05
    BW = 2.6
    # inputs -> branches
    branches = [  # (y, text, colour, input group)
        (8.55, "CNN, paired", ORANGE, "tick"), (7.75, "CNN, interleave", ORANGE, "tick"),
        (6.55, "CNN, paired", ORANGE, "bps"), (5.75, "CNN, interleave", ORANGE, "bps"),
        (4.45, "MLP, execution", BLUE, "exec"), (3.55, "MLP, price", BLUE, "price"),
        (2.65, "MLP, time", BLUE, "time"),
    ]
    inputs = {"tick": (8.15, "order book\ntick levels"), "bps": (6.15, "order book\nbps levels"),
              "exec": (4.45, "execution\nfeatures"), "price": (3.55, "price\nfeatures"),
              "time": (2.65, "time of day\n" + r"$(\sin, \cos)$")}
    for key, (y, text) in inputs.items():
        h = 1.35 if key in ("tick", "bps") else 0.72
        box(ax, XI, y, 2.1, h, text, GREY, size=8)
    for y, text, c, key in branches:
        box(ax, XB, y, BW, 0.62, text, c, size=8)
        yi = inputs[key][0]
        arrow(ax, [(XI + 1.08, yi), (XI + 1.5, yi), (XI + 1.5, y), (XB - BW / 2 - 0.03, y)])
        arrow(ax, [(XB + BW / 2 + 0.03, y), (XC - 0.2, y)])
        ax.text(XB + BW / 2 + 0.08, y + 0.12, "LN", fontsize=6.5, color=GREY)

    # concatenation
    ax.add_patch(FancyBboxPatch((XC - 0.17, 2.2), 0.34, 6.8, boxstyle="round,pad=0.02,rounding_size=0.1",
                                fc=FILL[GREY], ec=GREY, lw=1.1))
    ax.text(XC, 5.6, "concatenate  $z_t$", rotation=90, ha="center", va="center", fontsize=8)

    # FiLM, driven by the regime features
    box(ax, XF, 5.6, 2.2, 1.5, "FiLM\n" + r"$\gamma(c_t) \odot \mathrm{LN}(z_t)$" + "\n" + r"$+\ \beta(c_t)$",
        PURPLE, size=8)
    arrow(ax, [(XC + 0.2, 5.6), (XF - 1.13, 5.6)])
    box(ax, XI, 1.0, 2.3, 1.3, "regime features\n(time of day,\nmessage rate,\nprice range)", GREY, size=7)
    box(ax, XB, 1.0, BW, 0.62, "MLP, regime", PURPLE, size=8)
    arrow(ax, [(XI + 1.08, 1.0), (XB - BW / 2 - 0.03, 1.0)])
    arrow(ax, [(XB + BW / 2 + 0.03, 1.0), (XF, 1.0), (XF, 4.82)], r"$c_t \rightarrow \gamma, \beta$",
          lpos=0.9, loff=(0.12, 0))

    # xLSTM stack: 5 residual blocks, sLSTM at index 2
    ax.add_patch(FancyBboxPatch((XX - 1.35, 2.95), 2.7, 5.55, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=FILL[GREEN], ec=GREEN, lw=1.1))
    ax.text(XX, 8.15, "xLSTM", ha="center", va="center", fontsize=9, weight="bold")
    kinds = ["mLSTM", "mLSTM", "sLSTM", "mLSTM", "mLSTM"]
    for k, kind in enumerate(kinds):
        y = 7.45 - 0.72 * k
        ax.add_patch(Rectangle((XX - 1.0, y - 0.26), 2.0, 0.52, fc="white",
                               ec=GREEN if kind == "mLSTM" else PURPLE, lw=1.0))
        ax.text(XX, y, f"{kind} block", ha="center", va="center", fontsize=7.5)
        if k:
            ax.annotate("", xy=(XX, y + 0.26), xytext=(XX, y + 0.46),
                        arrowprops=dict(arrowstyle="-|>", lw=0.8, shrinkA=0, shrinkB=0))
    ax.text(XX, 3.55, "5 residual blocks,\n3 heads per block,\nstate carried over the day", ha="center",
            va="center", fontsize=6.8, color=GREY)
    arrow(ax, [(XF + 1.13, 5.6), (XX - 1.38, 5.6)], "$z'_t$", loff=(-0.15, 0.25))

    # classification head
    box(ax, XH, 5.6, 2.1, 0.95, "classification\nhead (MLP)", GREY, size=8)
    arrow(ax, [(XX + 1.38, 5.6), (XH - 1.08, 5.6)], "$h_t$", loff=(-0.15, 0.25))
    box(ax, XH, 3.6, 2.1, 0.95, "softmax\ndown / flat / up", BLUE, size=7.5)
    arrow(ax, [(XH, 5.12), (XH, 4.08)])

    # stage labels
    for x, t in [(XI, "inputs"), (XB, "branches"), (XF, "modulation"), (XX, "sequence model"),
                 (XH, "prediction")]:
        ax.text(x, 9.3, t, ha="center", va="center", fontsize=8, color=GREY, style="italic")

    fig.savefig(os.path.join(HERE, "model_design.pdf"), bbox_inches="tight")
    fig.savefig(os.path.join(HERE, "model_design.png"), bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    fig_block()
    fig_blocksize()
    fig_model()
    print("written: xlstm_block.pdf, qkv_blocksize.pdf, model_design.pdf")
