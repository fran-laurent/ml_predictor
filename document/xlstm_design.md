# xLSTM Backbone Design

## Overview

`model_type: xlstm` replaces the `nn.LSTM` backbone of the predictor with an
xLSTM stack (Beck et al., 2024, *xLSTM: Extended Long Short-Term Memory*).
Everything around the backbone is unchanged: the same `PredictorModel`, the same
prediction head, the same training loop and the same hidden-state carry-over
between sub-sequences.

This document explains what the xLSTM backbone is, how it differs from the LSTM,
what each config key controls, and the pitfalls specific to this codebase.

| Code | Role |
|---|---|
| `config/model/single_head_xlstm.yaml` | Model config (single head) |
| `config/model/multi_head_xlstm.yaml` | Model config (multi head) |
| `models/encoder/xlstm_encoder.py` | `XLSTMEncoder`: plugs xLSTM into the `BaseEncoder` interface |
| `models/rnn/xlstm_model.py` | `xLSTMModel`: builds the `xlstm` block stack, input projection, padding |
| `requirements.txt` | Pins the stateful `xlstm` fork (Python ≥ 3.11) |

> The block internals described in sections 3–5 follow the xLSTM paper and the
> upstream `xlstm` library. The repo pins a stateful fork
> (`subho406/xlstm_stateful`); its `chunk_size` option comes from that fork.

---

## 1. Where xLSTM sits in the model

```mermaid
flowchart LR
    X["alphas<br/>(B, T, F)"] --> ENC

    subgraph PM["PredictorModel"]
        direction LR
        ENC["Encoder backbone<br/>(selected by model_type)"] --> DO["Dropout"] --> HEAD["Head<br/>(classification / regression)"]
    end

    HEAD --> Y["predictions<br/>(B, T, targets)"]

    ENC -. "lstm" .- L["LSTMEncoder<br/>nn.LSTM"]
    ENC -. "xlstm" .- XL["XLSTMEncoder<br/>xLSTMModel"]
    ENC -. "branched / rtu" .- O["other encoders"]
```

`build_encoder()` in `models/encoder/__init__.py` picks the backbone from
`model_type`. All backbones return `(B, T, hidden_size)`, one vector per timestep,
so the head never knows which one it is fed by.

---

## 2. The xLSTM backbone as built with the default config

```mermaid
flowchart TB
    IN["alphas (B, T, F)"] --> PROJ["input_projection<br/>Linear(F → hidden_size=128)<br/><i>only when F ≠ hidden_size</i>"]
    PROJ --> PAD["pad T with zeros up to a<br/>multiple of chunk_size (128)"]
    PAD --> B0

    subgraph STACK["xLSTMBlockStack — num_blocks = 7"]
        direction TB
        B0["block 0 · mLSTM"] --> B1["block 1 · sLSTM<br/><i>slstm_at: [1]</i>"]
        B1 --> B2["block 2 · mLSTM"] --> B3["block 3 · mLSTM"] --> B4["block 4 · mLSTM"]
        B4 --> B5["block 5 · mLSTM"] --> B6["block 6 · mLSTM"]
        B6 --> PN["post-blocks LayerNorm"]
    end

    PN --> TRIM["trim padding → (B, T, 128)"]
    TRIM --> OUT["to dropout + head"]

    classDef s fill:#fde2c8,stroke:#c46a1b,color:#000
    classDef m fill:#d6e6fb,stroke:#2b6cb0,color:#000
    class B1 s
    class B0,B2,B3,B4,B5,B6 m
```

Key points:

- **Blocks, not layers.** Each block is a residual unit, structured like a
  transformer block, rather than a bare recurrent layer. `num_layers` is
  **ignored**; depth is `num_blocks`.
- **Two cell types.** `slstm_at` lists the indices of sLSTM blocks; every other
  block is mLSTM. The default is 6 mLSTM + 1 sLSTM (the paper's "xLSTM[7:1]").
- **Width.** Every block reads and writes a residual stream of size
  `hidden_size`.

---

## 3. From LSTM to sLSTM and mLSTM

### 3.1 The three cells side by side

```mermaid
flowchart LR
    subgraph LSTM["Classic LSTM"]
        direction TB
        l1["memory: vector c (d)"]
        l2["gates: sigmoid"]
        l3["recurrence: h(t-1) feeds the gates"]
        l4["compute: sequential"]
        l1 --- l2 --- l3 --- l4
    end

    subgraph SL["sLSTM (scalar memory)"]
        direction TB
        s1["memory: vector c (d) + normalizer n"]
        s2["gates: EXPONENTIAL input gate,<br/>stabilized"]
        s3["recurrence: h(t-1) feeds the gates,<br/>block-diagonal per head"]
        s4["compute: sequential<br/>(CUDA kernel or vanilla loop)"]
        s1 --- s2 --- s3 --- s4
    end

    subgraph ML["mLSTM (matrix memory)"]
        direction TB
        m1["memory: MATRIX C (d×d) per head<br/>+ normalizer n"]
        m2["gates: EXPONENTIAL input gate,<br/>stabilized"]
        m3["recurrence: NONE on h —<br/>gates depend on x(t) only"]
        m4["compute: parallel over time<br/>(chunkwise)"]
        m1 --- m2 --- m3 --- m4
    end

    LSTM -- "exponential gating<br/>+ normalizer" --> SL
    LSTM -- "matrix memory,<br/>drop h-recurrence" --> ML
```

| | LSTM | sLSTM | mLSTM |
|---|---|---|---|
| Memory per head | vector | vector | d×d matrix (key → value store) |
| Input gate | sigmoid (0–1) | exp (unbounded, stabilized) | exp (unbounded, stabilized) |
| Uses `h(t-1)` | yes | yes (memory mixing) | no |
| Parallel over time | no | no | yes |
| Good at | general sequence modeling | state tracking, "hold until revised" | storing and recalling many patterns |

### 3.2 Why exponential gating matters

A sigmoid input gate is bounded by 1, so a new observation can never weigh much
more than what is already stored, and the LSTM is slow to *revise* a memory.
An exponential input gate can be much larger than 1, so a strong new signal
can dominate the memory immediately. The normalizer `n` keeps the read-out on
scale, and a running max `m` (the stabilizer) keeps `exp` from overflowing.

### 3.3 Update equations

**sLSTM** (per head, `h(t-1)` enters every gate through recurrent weights `R`):

```
pre-activations:  z̃, ĩ, f̃, õ = W·x(t) + R·h(t-1) + b
stabilizer:       m(t) = max(f̃ + m(t-1), ĩ)
gates:            i = exp(ĩ - m(t))          f = exp(f̃ + m(t-1) - m(t))
                  o = σ(õ)                   z = tanh(z̃)
cell:             c(t) = f·c(t-1) + i·z
normalizer:       n(t) = f·n(t-1) + i
output:           h(t) = o · c(t) / n(t)
```

**mLSTM** (per head; `q`, `k`, `v` are projections of the input, like attention):

```
memory:      C(t) = f·C(t-1) + i · v(t) k(t)ᵀ        (d×d outer-product write)
normalizer:  n(t) = f·n(t-1) + i · k(t)
read-out:    h(t) = o ⊙ C(t) q(t) / max(|n(t)ᵀ q(t)|, 1)
gates:       i = exp(ĩ), f = σ(f̃) or exp(f̃), computed from x(t) only (stabilized)
```

Because the mLSTM gates do not depend on `h(t-1)`, the whole sequence can be
computed in parallel, chunk by chunk, which is what `chunk_size` controls.

### 3.4 How the mLSTM matrix memory works

```mermaid
flowchart LR
    X["x(t)"] --> K["key k(t)"]
    X --> V["value v(t)"]
    X --> Q["query q(t)"]
    K --> W["write:<br/>C += i · v kᵀ"]
    V --> W
    W --> C[("C (d×d)<br/>associative<br/>memory")]
    F["forget gate f"] -->|"decay C ×= f"| C
    C --> R["read:<br/>C · q"]
    Q --> R
    R --> H["h(t)"]
```

Each timestep *writes* a value under a key, and *reads* by querying with `q`.
Many different patterns can coexist in one matrix, which is why mLSTM has far
more memory capacity than a vector cell of the same width.

---

## 4. Inside an mLSTM block

The mLSTM block uses a *pre up-projection*: the stream is widened by ×2
**before** the cell.

```mermaid
flowchart TB
    IN["x (B, T, 128)"] --> LN["LayerNorm"]
    LN --> UP["Up-projection Linear(128 → 2 × 256)"]
    UP --> A["branch a (256)"]
    UP --> G["branch b (256) — output gate"]

    A --> CONV["causal Conv1d<br/>kernel = conv1d_kernel_size (4)"]
    CONV --> ACT["SiLU"]
    ACT --> QK["q, k projections<br/>block-diagonal, block = qkv_proj_blocksize (4)"]
    A --> VP["v projection<br/>block-diagonal"]
    QK --> CELL["mLSTM cell<br/>num_heads = 4<br/>chunkwise, chunk_size = 128"]
    VP --> CELL
    CELL --> GN["GroupNorm (per head)"]
    ACT --> SKIP["learnable skip"]
    GN --> SUM(("+"))
    SKIP --> SUM
    G --> GACT["SiLU"]
    SUM --> MUL(("×"))
    GACT --> MUL
    MUL --> DOWN["Down-projection Linear(256 → 128)"]
    DOWN --> RES(("+"))
    IN --> RES
    RES --> OUT["x' (B, T, 128)"]
```

---

## 5. Inside an sLSTM block

The sLSTM block uses a *post up-projection*: the cell runs at the stream width,
then a gated feed-forward network widens and narrows it.

```mermaid
flowchart TB
    IN["x (B, T, 128)"] --> LN1["LayerNorm"]
    LN1 --> CONV["causal Conv1d<br/>kernel = conv1d_kernel_size (4)"]
    CONV --> ACT["SiLU"]
    ACT -->|"i, f gates"| CELL
    LN1 -->|"z, o gates"| CELL["sLSTM cell<br/>num_heads = 4, recurrent<br/>backend = slstm_backend<br/>forget bias init = bias_init"]
    CELL --> GN["GroupNorm (per head)"]
    GN --> RES1(("+"))
    IN --> RES1

    RES1 --> LN2["LayerNorm"]
    LN2 --> FUP["Linear(128 → 2 × 166)<br/>proj_factor = 1.3"]
    FUP --> GATE["act_fn (gelu)(a) × b"]
    GATE --> FDOWN["Linear(166 → 128)"]
    FDOWN --> RES2(("+"))
    RES1 --> RES2
    RES2 --> OUT["x' (B, T, 128)"]
```

In this wrapper `proj_factor` and `act_fn` configure **only this FFN**. The
mLSTM ×2 up-projection keeps the library default.

---

## 6. Config reference

```mermaid
flowchart LR
    subgraph CFG["single_head_xlstm.yaml (+ rnn.yaml)"]
        direction TB
        hs["hidden_size: 128"]
        nb["num_blocks: 7"]
        sa["slstm_at: [1]"]
        nh["num_heads: 4"]
        ck["conv1d_kernel_size: 4"]
        qb["qkv_proj_blocksize: 4"]
        cs["chunk_size: 128"]
        sb["slstm_backend: cuda"]
        bi["bias_init: powerlaw_blockdependent"]
        pf["proj_factor: 1.3"]
        af["act_fn: gelu"]
        ssl["sub_seq_len: 500"]
    end

    hs --> STREAM["residual stream width"]
    nb --> DEPTH["number of blocks"]
    sa --> DEPTH
    nh --> MB["mLSTM block"]
    nh --> SBk["sLSTM block"]
    ck --> MB
    ck --> SBk
    qb --> MB
    cs --> MB
    sb --> SBk
    bi --> SBk
    pf --> FFN["sLSTM block FFN"]
    af --> FFN
    ssl --> LOOP["training loop<br/>(state carry-over)"]
    cs -. "must divide" .-> ssl
```

| Key | Default | What it controls | Constraint / advice |
|---|---|---|---|
| `hidden_size` | 128 | Width of the residual stream; output size of the backbone | Must be divisible by `num_heads` |
| `num_blocks` | 7 | Depth (number of residual blocks); replaces `num_layers` | 7 is large for this data; start with 2–4 |
| `slstm_at` | `[1]` | Indices (0-based) of sLSTM blocks; the rest are mLSTM | Each index < `num_blocks`. `[]` = all mLSTM, fully parallel |
| `num_heads` | 4 | Independent memory heads in every block | More heads = smaller, more independent memories |
| `conv1d_kernel_size` | 4 | Causal conv over the last *k* timesteps before the gates and q/k | Causal: never sees the future |
| `qkv_proj_blocksize` | 4 | Block size of the block-diagonal q/k/v projections (mLSTM) | Must divide 2 × `hidden_size`; larger = more mixing, more params |
| `chunk_size` | 128 | Chunk length of the parallel mLSTM computation | Affects speed and memory only; **must divide `sub_seq_len`** (section 7) |
| `slstm_backend` | `cuda` | `cuda`: fused GPU kernel. `vanilla`: pure-PyTorch time loop | Use `vanilla` on CPU-only machines |
| `bias_init` | `powerlaw_blockdependent` | Initial sLSTM forget-gate biases spread over heads, so heads start with a range of memory timescales | Initialization only |
| `proj_factor` | 1.3 | Expansion of the sLSTM block FFN | |
| `act_fn` | `gelu` | Activation of the sLSTM block FFN gate | |
| `dropout` | 0 | Applied **only** between the backbone and the head | Unlike LSTM, no dropout between blocks |
| `warm_start` | `null` | Checkpoint to load | Must be an xLSTM `state_dict`; LSTM checkpoints don't fit |

---

## 7. Hidden-state carry-over and the padding pitfall

### 7.1 State structure

| Backbone | State carried between sub-sequences |
|---|---|
| LSTM | `(h, c)`, each `(num_layers, B, hidden_size)` |
| xLSTM | nested dict, one entry per block: mLSTM → matrix memory `C`, normalizer `n`, stabilizer `m`, conv buffer; sLSTM → cell/normalizer/stabilizer states, conv buffer |

`XLSTMEncoder` detaches this dict after each sub-sequence and resets the entries
of samples that start a new sequence (`reset_nested_state`), exactly as the LSTM
path does with `(h, c)`.

### 7.2 The padding pitfall

`xLSTMModel` pads every sub-sequence with zeros up to a multiple of `chunk_size`,
runs the stack, then trims the **output**. The returned **state**, however, is
the state *after* the zero padding.

```mermaid
sequenceDiagram
    participant Loop as Training loop
    participant Enc as XLSTMEncoder
    participant Stack as xLSTM stack

    Loop->>Enc: sub-sequence 1 (500 steps), state = None
    Enc->>Stack: 500 real steps + 12 zero steps (pad to 512)
    Stack-->>Enc: output (512) and state after step 512
    Enc-->>Loop: output trimmed to 500, state includes 12 fake zero steps
    Loop->>Enc: sub-sequence 2 (500 steps), state from above
    Note over Enc,Stack: sub-sequence 2 starts from a state that has<br/>absorbed 12 non-existent zero inputs
```

With the defaults (`sub_seq_len: 500`, `chunk_size: 128`) this happens at every
sub-sequence boundary. The LSTM path is not affected.

**Fix in config:** make `sub_seq_len` a multiple of `chunk_size`, e.g.
`sub_seq_len: 512`, or pick a `chunk_size` that divides 500.

---

## 8. Switching from LSTM

```bash
# one run
python train.py model=single_head_xlstm model.sub_seq_len=512

# CPU-only machine
python train.py model=single_head_xlstm model.sub_seq_len=512 model.slstm_backend=vanilla

# check the built model first
python describe_model.py model=single_head_xlstm
```

Or permanently in `train_config.yaml`:

```yaml
defaults:
  - model: single_head_xlstm
```

Prerequisites:

- Python ≥ 3.11.
- The pinned fork installed:
  `pip install "xlstm @ git+https://github.com/subho406/xlstm_stateful.git@d112eeaa5d3e4be4afc69397d02fb49c2a30755f"`

---

## 9. Known limitations

| Limitation | Effect | Workaround |
|---|---|---|
| Padding corrupts the carried state | Wrong state at every sub-sequence boundary when `sub_seq_len % chunk_size ≠ 0` | Keep `sub_seq_len` a multiple of `chunk_size` |
| Saved as `state_dict`, not a pickled model | `saved_model_analysis` cannot load xLSTM checkpoints | Rebuild the model from config, then `load_state_dict` |
| `warm_start` expects a `state_dict` | LSTM/branched checkpoints (pickled) can't be used; LSTM weights don't fit anyway | Start from scratch or from an xLSTM checkpoint |
| `num_layers` and backbone `dropout` ignored | Config looks like LSTM but means something else | Use `num_blocks`; regularize via the head dropout |
| `describe_model.py` doesn't itemize xLSTM layers | Pipeline is shown, but not the per-block breakdown | Inspect with `--modules` |

---

## 10. Suggested starting points

| Goal | Config |
|---|---|
| Cheap, fully parallel baseline | `num_blocks: 2–4`, `slstm_at: []` |
| Default mix (state tracking + memory) | `num_blocks: 4`, `slstm_at: [1]` |
| Paper-scale | `num_blocks: 7`, `slstm_at: [1]` (expect several × the LSTM's parameters and compute) |

Always use `sub_seq_len` = multiple of `chunk_size`. Comparing the `slstm_at: []`
and `slstm_at: [1]` runs shows whether the sequential sLSTM block is worth its cost.

---

## 11. xLSTM as the branched model's shared RNN (`shared_rnn_type: xlstm`)

Separate from `model_type: xlstm`: here the branched model keeps its branches,
FiLM and symbol embedding, and only the shared RNN after the branches is an
xLSTM stack (`models/encoder/xlstm_rnn.py`, `XlstmRnnEncoder`).

```yaml
# config/model/single_head_branched.yaml
sub_seq_len: 1024              # must be a multiple of chunk_size
shared_rnn_type: xlstm
shared_rnn_hidden_size: [128]  # exactly one entry: the xLSTM width (divisible by num_heads)
shared_xlstm_cfg:
  num_blocks: 2
  num_heads: 4
  slstm_at: [1]
  chunk_size: 64
  slstm_backend: cuda
```

| Aspect | Behaviour |
|---|---|
| State | Flattened into the encoder's flat state dict as `xlstm.<block>.<name>[.<i>]`, every tensor batch-first (the sLSTM state is transposed), so `reset_nested_state` resets it correctly per sample |
| Padding | A sub-sequence whose length is not a multiple of `chunk_size` marks its state with `xlstm.unaligned`; continuing a sequence from that state raises instead of silently training on a wrong state. Starting a new sequence clears the mark, so a short final sub-sequence is fine |
| Checkpoints | Pickled whole with the branched model; the layer pickles as (config, `state_dict`) and is rebuilt on load (the `xlstm` sLSTM cell itself cannot be unpickled) |
| TorchScript / RL | Not supported: an `Encoder` holding this layer cannot be `torch.jit.script`-ed. `lstm`/`gru` are unaffected |
| Requirements | `xlstm` fork + `mlstm-kernels` fork, torch ≥ 2.4, and a CUDA GPU: the fork's mLSTM kernel is Triton-only, so `slstm_backend: vanilla` alone does not make it run on CPU |

Tests: `python models/encoder/branch/tests/test_shared_xlstm.py` (skips when `xlstm`
is not importable; on CPU hosts the tests swap in the native PyTorch mLSTM kernel).
