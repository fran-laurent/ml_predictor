"""Generate the Market Prediction PowerPoint presentation."""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)

# ── Color palette ──
BG_DARK = RGBColor(0x1B, 0x1B, 0x2F)
BG_MEDIUM = RGBColor(0x22, 0x22, 0x3A)
BG_CODE = RGBColor(0x16, 0x16, 0x26)
ACCENT_BLUE = RGBColor(0x4F, 0xC3, 0xF7)
ACCENT_TEAL = RGBColor(0x26, 0xC6, 0xDA)
ACCENT_ORANGE = RGBColor(0xFF, 0xA7, 0x26)
ACCENT_GREEN = RGBColor(0x66, 0xBB, 0x6A)
ACCENT_RED = RGBColor(0xEF, 0x53, 0x50)
ACCENT_PURPLE = RGBColor(0xCE, 0x93, 0xD8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_GRAY = RGBColor(0xBD, 0xBD, 0xBD)
CODE_GREEN = RGBColor(0xA5, 0xD6, 0xA7)
CODE_YELLOW = RGBColor(0xFF, 0xF1, 0x76)


def set_slide_bg(slide, color):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_textbox(slide, left, top, width, height, text, font_size=18,
                color=WHITE, bold=False, alignment=PP_ALIGN.LEFT, font_name="Calibri"):
    txBox = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(font_size)
    p.font.color.rgb = color
    p.font.bold = bold
    p.font.name = font_name
    p.alignment = alignment
    return tf


def add_bullet_list(slide, left, top, width, height, items, font_size=16,
                    color=WHITE, bullet_color=ACCENT_BLUE, spacing=Pt(8)):
    txBox = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = txBox.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.space_after = spacing
        run_bullet = p.add_run()
        run_bullet.text = "\u25B8 "
        run_bullet.font.size = Pt(font_size)
        run_bullet.font.color.rgb = bullet_color
        run_bullet.font.name = "Calibri"
        run_text = p.add_run()
        run_text.text = item
        run_text.font.size = Pt(font_size)
        run_text.font.color.rgb = color
        run_text.font.name = "Calibri"
    return tf


def add_accent_bar(slide, left, top, width, height, color=ACCENT_BLUE):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    return shape


def add_card(slide, left, top, width, height, title, body_items,
             accent_color=ACCENT_BLUE, font_size=14):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = BG_MEDIUM
    shape.line.color.rgb = accent_color
    shape.line.width = Pt(1.5)
    add_accent_bar(slide, left + 0.15, top + 0.15, 0.06, height - 0.3, accent_color)
    add_textbox(slide, left + 0.4, top + 0.15, width - 0.6, 0.4,
                title, font_size=font_size + 2, color=accent_color, bold=True)
    add_bullet_list(slide, left + 0.4, top + 0.55, width - 0.6, height - 0.7,
                    body_items, font_size=font_size, color=LIGHT_GRAY,
                    bullet_color=accent_color, spacing=Pt(4))


def add_code_block(slide, left, top, width, height, code_text, font_size=12):
    """Add a code block with dark background and monospace font."""
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = BG_CODE
    shape.line.color.rgb = RGBColor(0x40, 0x40, 0x60)
    shape.line.width = Pt(1)

    txBox = slide.shapes.add_textbox(
        Inches(left + 0.2), Inches(top + 0.15),
        Inches(width - 0.4), Inches(height - 0.3)
    )
    tf = txBox.text_frame
    tf.word_wrap = True
    for i, line in enumerate(code_text.split("\n")):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.space_after = Pt(2)
        run = p.add_run()
        run.text = line
        run.font.size = Pt(font_size)
        run.font.name = "Consolas"
        # Color comments differently
        if line.strip().startswith("#"):
            run.font.color.rgb = CODE_GREEN
        elif "=" in line and not line.strip().startswith("if") and not line.strip().startswith("for"):
            run.font.color.rgb = CODE_YELLOW
        else:
            run.font.color.rgb = LIGHT_GRAY


# ═══════════════════════════════════════════════════════════════
# SLIDE 1 — Title
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 1.0, 2.0, 0.12, 2.5, ACCENT_BLUE)

add_textbox(slide, 1.4, 2.0, 10, 1.0,
            "Multi-Horizon Market Prediction", font_size=40, color=WHITE, bold=True)
add_textbox(slide, 1.4, 3.0, 10, 0.6,
            "LSTM-Based Classification of Discounted Log-Returns",
            font_size=22, color=ACCENT_BLUE)
add_textbox(slide, 1.4, 3.8, 10, 0.5,
            "A self-contained training pipeline for intraday price-move forecasting",
            font_size=16, color=LIGHT_GRAY)

add_accent_bar(slide, 1.4, 4.6, 4.0, 0.02, ACCENT_TEAL)

# ═══════════════════════════════════════════════════════════════
# SLIDE 2 — Intent / Overview
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_BLUE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Project Intent", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_TEAL)

add_textbox(slide, 0.8, 1.3, 11.5, 1.0,
            "The notebook builds an end-to-end pipeline that trains an LSTM neural network "
            "to classify future price movements at multiple time horizons. Rather than "
            "predicting a single return, the model simultaneously predicts across three "
            "discount horizons, capturing both short-term and longer-term directional signals.",
            font_size=17, color=LIGHT_GRAY)

add_textbox(slide, 0.8, 2.5, 11.5, 0.5,
            "Multi-Horizon Prediction", font_size=22, color=ACCENT_BLUE, bold=True)

add_bullet_list(slide, 0.8, 3.0, 11.5, 3.5, [
    "Three discount factors (gamma) derived from different half-lives",
    "Short gamma: captures fast, immediate price reactions",
    "Medium gamma: captures medium-term momentum or mean-reversion",
    "Long gamma: captures slow, persistent trends",
    "Each horizon is discretized into classification bins via symmetric thresholds",
    "The model outputs class probabilities for each horizon at every timestep",
], font_size=16, color=LIGHT_GRAY)

# ═══════════════════════════════════════════════════════════════
# SLIDE 3 — Data
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_ORANGE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "The Data", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_ORANGE)

add_card(slide, 0.8, 1.3, 5.5, 2.8,
         "Source", [
             "Intraday data from a liquid US stock",
             "Collected on different trading days",
             "Each day covers 9:31 AM to 10:01 AM (30 min window)",
             "Prices: bid, ask, and midprice",
         ], accent_color=ACCENT_ORANGE)

add_card(slide, 6.8, 1.3, 5.5, 2.8,
         "Alphas (Input Features)", [
             "Pre-computed predictive indicators serve as inputs",
             "Derived from order book, trades, and price dynamics",
             "These alphas encode market microstructure information",
             "Stored as feather files, one per date",
         ], accent_color=ACCENT_BLUE)

add_card(slide, 0.8, 4.4, 11.5, 2.6,
         "Irregular Sampling", [
             "Data is NOT sampled at fixed time intervals",
             "Instead, observations are subsampled based on changes in price in basis points",
             "This means: more samples during volatile periods, fewer during calm periods",
             "Sequence lengths vary significantly across days",
             "This irregularity is natural for financial data and preserves information content",
         ], accent_color=ACCENT_TEAL)

# ═══════════════════════════════════════════════════════════════
# SLIDE 4 — Noise & Overfitting
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_RED)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Signal vs. Noise in Financial Data", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_RED)

add_textbox(slide, 0.8, 1.3, 11.5, 1.2,
            "Financial data is dominated by noise. Price movements are largely random, and "
            "any predictive signal is extremely small. We try to capture a bit of information "
            "from this noise. Because of this noisiness, we want to avoid overfitting and "
            "introduce bootstrapping mechanisms to improve generalization.",
            font_size=17, color=LIGHT_GRAY)

add_card(slide, 0.8, 2.8, 5.5, 4.0,
         "The Challenge", [
             "Signal-to-noise ratio is very low",
             "Price movements are close to a random walk",
             "We try to capture a small edge, not predict perfectly",
             "Limited data makes overfitting risk very high",
             "Standard ML approaches memorize noise quickly",
         ], accent_color=ACCENT_RED)

add_card(slide, 6.8, 2.8, 5.5, 4.0,
         "Bootstrapping for Generalization", [
             "Random window offsets: same day yields different slices",
             "Scroll/Jump mechanics: randomized sequence composition",
             "Warm-up masking: prevent training on uninformed predictions",
             "Limited batches per epoch: control data exposure",
             "These inject controlled randomness to prevent memorization",
         ], accent_color=ACCENT_GREEN)

# ═══════════════════════════════════════════════════════════════
# SLIDE 5 — Data Split & Leakage
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_PURPLE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Data Split & Avoiding Leakage", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_PURPLE)

add_textbox(slide, 0.8, 1.3, 11.5, 1.0,
            "In the target computation, we must avoid data leakage: the model should never "
            "see future information during training. Additionally, standard cross-validation "
            "cannot be used because in finance, the most recent data is typically more "
            "informative than older data. We use a strict temporal split instead.",
            font_size=17, color=LIGHT_GRAY)

add_card(slide, 0.8, 2.6, 5.5, 2.5,
         "Why No Cross-Validation?", [
             "Financial data has temporal structure",
             "Recent data reflects current market regime",
             "Older data may no longer be relevant",
             "Cross-validation would mix past and future",
             "This creates unrealistic performance estimates",
         ], accent_color=ACCENT_RED, font_size=14)

add_card(slide, 6.8, 2.6, 5.5, 2.5,
         "Temporal Split Strategy", [
             "Train: older dates for learning patterns",
             "Validation: recent dates for model selection",
             "Test: most recent dates, held out entirely",
             "The model is always evaluated on data it has",
             "never seen, from the most recent period",
         ], accent_color=ACCENT_GREEN, font_size=14)

add_card(slide, 0.8, 5.4, 11.5, 1.6,
         "Leakage Prevention in Targets", [
             "Targets use forward-looking discounted returns \u2014 computed from future prices",
             "An end-time filter discards targets near end of day to avoid edge effects",
             "The temporal split ensures no future date's data leaks into the training set",
         ], accent_color=ACCENT_PURPLE, font_size=14)

# ═══════════════════════════════════════════════════════════════
# SLIDE 6 — Target Computation
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_TEAL)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Target Computation", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_TEAL)

add_textbox(slide, 0.8, 1.3, 11.5, 0.8,
            "Instead of predicting a simple one-step price return, we use discounted "
            "cumulative returns \u2014 an approach borrowed from reinforcement learning where "
            "future rewards are discounted by a factor gamma at each step.",
            font_size=17, color=LIGHT_GRAY)

add_card(slide, 0.8, 2.3, 3.6, 2.5,
         "Step 1: Log-Returns", [
             "Compute forward log-returns",
             "from midprice",
             "r(t) = log(P(t+1)/P(t))",
             "Scaled to basis point units",
         ], accent_color=ACCENT_BLUE, font_size=13)

add_card(slide, 4.7, 2.3, 4.2, 2.5,
         "Step 2: Discounted Sum", [
             "Like RL value functions:",
             "V(t) = r(t) + \u03B3\u00B7r(t+1) + \u03B3\u00B2\u00B7r(t+2) + ...",
             "Gamma controls the horizon",
             "Longer horizon = more forward-looking",
         ], accent_color=ACCENT_TEAL, font_size=13)

add_card(slide, 9.2, 2.3, 3.6, 2.5,
         "Step 3: Classification", [
             "Symmetric thresholds in bps",
             "Creates bins: down, neutral, up",
             "Model predicts class probabilities",
             "Evaluated via directional hit ratio",
         ], accent_color=ACCENT_ORANGE, font_size=13)

add_card(slide, 0.8, 5.1, 11.5, 1.9,
         "Why Discounted Returns?", [
             "A simple one-step return is extremely noisy and hard to predict",
             "Discounting aggregates future returns, smoothing out noise while preserving direction",
             "Different gammas let the model learn at multiple timescales simultaneously",
             "The classification bins convert a regression problem into a more robust classification task",
         ], accent_color=ACCENT_GREEN, font_size=14)

# ═══════════════════════════════════════════════════════════════
# SLIDE 7 — DataLoader & Bootstrapping
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_GREEN)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "DataLoader & Bootstrapping", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_GREEN)

add_textbox(slide, 0.8, 1.3, 11.5, 0.8,
            "The RandomOffsetSampler introduces controlled randomness to create diverse training "
            "batches from limited data. Three probability parameters govern how the sampler "
            "transitions between batches, acting as a bootstrapping mechanism.",
            font_size=17, color=LIGHT_GRAY)

add_card(slide, 0.8, 2.4, 3.6, 2.8,
         "P_SCROLL", [
             "Probability of advancing the window",
             "to the next contiguous segment",
             "LSTM hidden state is KEPT",
             "Enables learning long-range",
             "temporal dependencies",
         ], accent_color=ACCENT_BLUE, font_size=13)

add_card(slide, 4.7, 2.4, 3.9, 2.8,
         "P_JUMP_SAME", [
             "Probability of jumping to a random",
             "position in the SAME date",
             "LSTM hidden state is RESET",
             "Same day, different context \u2014",
             "like resampling within a day",
         ], accent_color=ACCENT_ORANGE, font_size=13)

add_card(slide, 9.0, 2.4, 3.8, 2.8,
         "P_JUMP_NEW", [
             "Probability of jumping to a random",
             "position on a DIFFERENT date",
             "LSTM hidden state is RESET",
             "Cross-day mixing \u2014 prevents",
             "overfitting to any single day",
         ], accent_color=ACCENT_RED, font_size=13)

add_card(slide, 0.8, 5.5, 5.5, 1.5,
         "BATCHES_PER_EPOCH", [
             "Limits batches drawn per epoch (not exhaustive passes)",
             "Controls data exposure per epoch, acting as regularization",
             "Combined with random offsets, each epoch sees different slices",
         ], accent_color=ACCENT_TEAL, font_size=13)

add_card(slide, 6.8, 5.5, 5.5, 1.5,
         "WINDOW_LEN", [
             "Number of timesteps in each training window",
             "Random starting offsets = data augmentation from same day",
             "Shorter than full sequences, enables uniform batching",
         ], accent_color=ACCENT_GREEN, font_size=13)

# ═══════════════════════════════════════════════════════════════
# SLIDE 8 — Padding & Mask (with code)
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_BLUE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Padding & Masking", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_BLUE)

add_textbox(slide, 0.8, 1.2, 11.5, 0.8,
            "Sequences in a batch may have different lengths. Shorter ones are padded with zeros "
            "to match the longest. A binary mask ensures padded positions don't affect the loss.",
            font_size=17, color=LIGHT_GRAY)

add_textbox(slide, 0.8, 2.1, 5.0, 0.4,
            "Padding logic:", font_size=16, color=ACCENT_BLUE, bold=True)

add_code_block(slide, 0.8, 2.5, 5.5, 3.2,
    "# Find longest sequence in batch\n"
    "max_length = max(s[\"seq\"].shape[0]\n"
    "                 for s in samples)\n"
    "\n"
    "for sample in samples:\n"
    "    seq_len = sample[\"seq\"].shape[0]\n"
    "    # Binary mask: 1=real, 0=padded\n"
    "    sample[\"mask\"] = np.array(\n"
    "        [1]*seq_len + [0]*(max_length-seq_len)\n"
    "    )\n"
    "    # Zero-pad shorter sequences\n"
    "    if seq_len < max_length:\n"
    "        pad = np.zeros((pad_size, n_feat))\n"
    "        sample[\"seq\"] = np.concatenate(\n"
    "            [sample[\"seq\"], pad]\n"
    "        )",
    font_size=11)

add_textbox(slide, 6.8, 2.1, 5.5, 0.4,
            "How the mask is applied in the loss:", font_size=16, color=ACCENT_ORANGE, bold=True)

add_code_block(slide, 6.8, 2.5, 5.5, 3.2,
    "# Cross-entropy per timestep (unreduced)\n"
    "per_sample_loss = loss_fn(\n"
    "    y_pred_flat, y_true_flat\n"
    ").sum(dim=-1)\n"
    "\n"
    "# Mask out padded positions:\n"
    "# mask_flat[i] = 1.0 for real data\n"
    "# mask_flat[i] = 0.0 for padding\n"
    "#\n"
    "# Padded positions contribute ZERO\n"
    "# to the total loss\n"
    "masked_loss = (\n"
    "    per_sample_loss * mask_flat\n"
    ").sum() / mask_flat.sum()",
    font_size=11)

add_textbox(slide, 0.8, 5.9, 11.5, 0.4,
            "Example:", font_size=16, color=ACCENT_TEAL, bold=True)

add_code_block(slide, 0.8, 6.3, 11.5, 0.9,
    "# Sample A (len=1800) + Sample B (len=2000)  -->  batch padded to 2000\n"
    "# mask_A = [1,1,1,...,1, 0,0,...,0]    (1800 ones, 200 zeros)     mask_B = [1,1,1,...,1]  (all ones)",
    font_size=12)

# ═══════════════════════════════════════════════════════════════
# SLIDE 9 — Warm-Up & Sub-Sequence (with code)
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_ORANGE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Warm-Up & Sub-Sequence Processing", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_ORANGE)

# Warm-up explanation
add_card(slide, 0.8, 1.3, 5.5, 2.0,
         "Warm-Up Masking", [
             "The LSTM hidden state starts at zero",
             "Early predictions are uninformed guesses",
             "WARM_UP_STEPS masks the first N timesteps from",
             "the loss \u2014 a grace period to build context",
         ], accent_color=ACCENT_ORANGE, font_size=14)

add_code_block(slide, 6.8, 1.3, 5.5, 2.0,
    "# Warm-up: zero out loss for\n"
    "# the first N timesteps\n"
    "if apply_warm_up:\n"
    "    mask = mask.clone()\n"
    "    mask[:, :WARM_UP_STEPS] = 0\n"
    "\n"
    "# Only on the FIRST sub-sequence chunk\n"
    "# Subsequent chunks have context already",
    font_size=12)

# Sub-sequence explanation
add_card(slide, 0.8, 3.6, 5.5, 2.0,
         "Sub-Sequence Processing (SUB_SEQ_LEN)", [
             "Long windows are split into smaller chunks",
             "Each chunk: own forward/backward pass (TBPTT)",
             "LSTM hidden state carried forward via detach()",
             "Gradients only flow within each chunk",
         ], accent_color=ACCENT_TEAL, font_size=14)

add_code_block(slide, 6.8, 3.6, 5.5, 2.0,
    "# Split window into chunks for memory\n"
    "while start < seq.shape[1]:\n"
    "    sub_seq = seq[:, start:start+SUB_SEQ_LEN]\n"
    "    y_pred, states = model(\n"
    "        sub_seq, last_states=states)\n"
    "    loss.backward()  # grads within chunk\n"
    "    start += SUB_SEQ_LEN",
    font_size=12)

# Hidden state management
add_textbox(slide, 0.8, 5.9, 5.5, 0.4,
            "Hidden state continuity across chunks:", font_size=16, color=ACCENT_BLUE, bold=True)

add_code_block(slide, 0.8, 6.3, 11.5, 0.9,
    "# After first chunk, force is_sequential=True (same window, just split for memory)\n"
    "# detach() prevents gradients from flowing back but preserves the hidden state values",
    font_size=12)

# ═══════════════════════════════════════════════════════════════
# SLIDE 10 — Results: Training Curves
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_GREEN)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Results: Training Curves", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_GREEN)

# Embed the training curves plot
slide.shapes.add_picture(
    "capstone/plot_cell_32.png",
    Inches(0.8), Inches(1.3),
    Inches(11.5), Inches(5.0)
)

add_textbox(slide, 0.8, 6.5, 11.5, 0.7,
            "Left: Cross-entropy loss (train vs. validation). "
            "Center: Validation directional hit ratio vs. random baseline (1/3). "
            "Right: Validation classification accuracy vs. random baseline.",
            font_size=14, color=LIGHT_GRAY)

# ═══════════════════════════════════════════════════════════════
# SLIDE 11 — Results: Classification Quality
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_BLUE)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Results: Classification Quality", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_BLUE)

# Embed the bar chart plot
slide.shapes.add_picture(
    "capstone/plot_cell_36.png",
    Inches(0.8), Inches(1.3),
    Inches(11.5), Inches(4.8)
)

add_textbox(slide, 0.8, 6.3, 11.5, 0.9,
            "Left: Directional hit ratio per target across train/validation/test splits. "
            "Right: Exact classification accuracy per target. "
            "The red dashed line indicates random baseline performance.",
            font_size=14, color=LIGHT_GRAY)

# ═══════════════════════════════════════════════════════════════
# SLIDE 12 — Conclusion
# ═══════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
set_slide_bg(slide, BG_DARK)

add_accent_bar(slide, 0.5, 0.4, 0.08, 0.45, ACCENT_RED)
add_textbox(slide, 0.8, 0.4, 10, 0.5,
            "Conclusion & Next Steps", font_size=32, color=WHITE, bold=True)
add_accent_bar(slide, 0.8, 0.95, 3.0, 0.02, ACCENT_RED)

add_card(slide, 0.8, 1.3, 11.5, 2.5,
         "Observations", [
             "Despite extensive hyperparameter tuning, the model did not achieve strong predictive performance",
             "Hit ratios remain close to the random baseline across all three horizons",
             "The validation loss shows signs of divergence from train loss, typical of low-signal settings",
             "The pipeline itself is sound \u2014 the limiting factor is the information content of the inputs",
         ], accent_color=ACCENT_ORANGE, font_size=15)

add_card(slide, 0.8, 4.1, 5.5, 3.0,
         "Why Results Are Limited", [
             "The current alpha features may not contain",
             "enough predictive signal for this task",
             "Financial markets are highly efficient \u2014 most",
             "publicly available signals are already priced in",
             "Additional or higher-quality input features",
             "are needed to improve prediction accuracy",
         ], accent_color=ACCENT_RED, font_size=14)

add_card(slide, 6.8, 4.1, 5.5, 3.0,
         "Potential Improvements", [
             "Engineer richer input features (e.g., cross-asset",
             "signals, higher-frequency microstructure data)",
             "Increase the number of training days",
             "Explore alternative model architectures",
             "Consider a regression target instead of",
             "classification for finer-grained predictions",
         ], accent_color=ACCENT_GREEN, font_size=14)

# ═══════════════════════════════════════════════════════════════
# Save
# ═══════════════════════════════════════════════════════════════
output_path = "capstone/market_prediction.pptx"
prs.save(output_path)
print(f"Presentation saved to {output_path}")
