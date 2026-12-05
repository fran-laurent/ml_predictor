# RNN Evaluation Framework

This framework provides training and evaluation capabilities for RNN models on various synthetic and real datasets, with support for StackedRTU, LSTM, GRU, and xLSTM architectures.

## Supported Models

1. StackedRTU
2. LSTM 
3. GRU 
4. xLSTM (Extended Long Short-Term Memory)

## Supported Datasets

### 1. Synthetic Datasets
- **DelayedRecall (T-Maze)**: Binary classification task requiring memory of an initial cue after a delay
- **Majority**: Binary classification based on counting positive vs negative tokens in a sequence
- **Dyck**: Binary classification for balanced parentheses (well-formed bracket sequences)

### 2. Real Datasets
- **ListOps**: Hierarchical classification task from the Long Range Arena benchmark
- **Sequential CIFAR-10**: Image classification task where CIFAR-10 images (32×32×3) are flattened into sequences of 3072 pixel values, treating image classification as a sequence modeling problem

## Quick Start

### Installation
Ensure you have PyTorch installed and the project dependencies:
```bash
pip install torch wandb tqdm
```

### Basic Usage
```bash
cd rnn_evaluation
python run_train.py --model <model_name> --dataset <dataset_name> [options]
```

## Sample Commands

### DelayedRecall Dataset

**Quick Test (Small Model)**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset delayed-recall \
  --num_samples 500 \
  --delay 20 \
  --d_model 32 \
  --rtu_hidden_state 32 \
  --rtu_depth 2 \
  --batch_size 64 \
  --epochs 10

# LSTM
python run_train.py \
  --model lstm \
  --dataset delayed-recall \
  --num_samples 500 \
  --delay 20 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# GRU
python run_train.py \
  --model gru \
  --dataset delayed-recall \
  --num_samples 500 \
  --delay 20 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset delayed-recall \
  --num_samples 500 \
  --delay 20 \
  --d_model 32 \
  --xlstm_hidden_size 32 \
  --xlstm_num_blocks 2 \
  --xlstm_num_heads 2 \
  --batch_size 64 \
  --epochs 10
```

**Standard Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset delayed-recall \
  --num_samples 5000 \
  --delay 100 \
  --d_model 128 \
  --rtu_hidden_state 128 \
  --rtu_depth 6 \
  --batch_size 32 \
  --epochs 40

# LSTM
python run_train.py \
  --model lstm \
  --dataset delayed-recall \
  --num_samples 5000 \
  --delay 100 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# GRU
python run_train.py \
  --model gru \
  --dataset delayed-recall \
  --num_samples 5000 \
  --delay 100 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset delayed-recall \
  --num_samples 5000 \
  --delay 100 \
  --d_model 128 \
  --xlstm_hidden_size 128 \
  --xlstm_num_blocks 7 \
  --xlstm_num_heads 4 \
  --batch_size 32 \
  --epochs 40
```

**Long Delay Challenge**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset delayed-recall \
  --num_samples 10000 \
  --delay 500 \
  --d_model 256 \
  --rtu_hidden_state 256 \
  --rtu_depth 8 \
  --batch_size 16 \
  --epochs 50

# LSTM (Bidirectional)
python run_train.py \
  --model lstm \
  --dataset delayed-recall \
  --num_samples 10000 \
  --delay 500 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 50

# GRU (Bidirectional)
python run_train.py \
  --model gru \
  --dataset delayed-recall \
  --num_samples 10000 \
  --delay 500 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 50

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset delayed-recall \
  --num_samples 10000 \
  --delay 500 \
  --d_model 256 \
  --xlstm_hidden_size 256 \
  --xlstm_num_blocks 10 \
  --xlstm_num_heads 8 \
  --batch_size 16 \
  --epochs 50
```

### Majority Dataset

**Quick Test**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset majority \
  --num_samples 500 \
  --sequence_length 30 \
  --nonzero_prob 0.3 \
  --d_model 32 \
  --rtu_hidden_state 32 \
  --rtu_depth 2 \
  --batch_size 64 \
  --epochs 10

# LSTM
python run_train.py \
  --model lstm \
  --dataset majority \
  --num_samples 500 \
  --sequence_length 30 \
  --nonzero_prob 0.3 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# GRU
python run_train.py \
  --model gru \
  --dataset majority \
  --num_samples 500 \
  --sequence_length 30 \
  --nonzero_prob 0.3 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset majority \
  --num_samples 500 \
  --sequence_length 30 \
  --nonzero_prob 0.3 \
  --d_model 32 \
  --xlstm_hidden_size 32 \
  --xlstm_num_blocks 2 \
  --xlstm_num_heads 2 \
  --batch_size 64 \
  --epochs 10
```

**Standard Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset majority \
  --num_samples 5000 \
  --sequence_length 100 \
  --nonzero_prob 0.3 \
  --d_model 128 \
  --rtu_hidden_state 128 \
  --rtu_depth 6 \
  --batch_size 32 \
  --epochs 40

# LSTM
python run_train.py \
  --model lstm \
  --dataset majority \
  --num_samples 5000 \
  --sequence_length 100 \
  --nonzero_prob 0.3 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# GRU
python run_train.py \
  --model gru \
  --dataset majority \
  --num_samples 5000 \
  --sequence_length 100 \
  --nonzero_prob 0.3 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset majority \
  --num_samples 5000 \
  --sequence_length 100 \
  --nonzero_prob 0.3 \
  --d_model 128 \
  --xlstm_hidden_size 128 \
  --xlstm_num_blocks 7 \
  --xlstm_num_heads 4 \
  --batch_size 32 \
  --epochs 40
```

**Long Sequence Challenge**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset majority \
  --num_samples 10000 \
  --sequence_length 500 \
  --nonzero_prob 0.2 \
  --d_model 256 \
  --rtu_hidden_state 256 \
  --rtu_depth 8 \
  --batch_size 16 \
  --epochs 50

# LSTM (Bidirectional)
python run_train.py \
  --model lstm \
  --dataset majority \
  --num_samples 10000 \
  --sequence_length 500 \
  --nonzero_prob 0.2 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 50

# GRU (Bidirectional)
python run_train.py \
  --model gru \
  --dataset majority \
  --num_samples 10000 \
  --sequence_length 500 \
  --nonzero_prob 0.2 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 50

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset majority \
  --num_samples 10000 \
  --sequence_length 500 \
  --nonzero_prob 0.2 \
  --d_model 256 \
  --xlstm_hidden_size 256 \
  --xlstm_num_blocks 10 \
  --xlstm_num_heads 8 \
  --batch_size 16 \
  --epochs 50
```

### Dyck Dataset

**Quick Test**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset dyck \
  --num_samples 500 \
  --n_pairs 10 \
  --neg_fraction 0.5 \
  --d_model 32 \
  --rtu_hidden_state 32 \
  --rtu_depth 2 \
  --batch_size 64 \
  --epochs 10

# LSTM
python run_train.py \
  --model lstm \
  --dataset dyck \
  --num_samples 500 \
  --n_pairs 10 \
  --neg_fraction 0.5 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# GRU
python run_train.py \
  --model gru \
  --dataset dyck \
  --num_samples 500 \
  --n_pairs 10 \
  --neg_fraction 0.5 \
  --d_model 32 \
  --rnn_hidden_size 32 \
  --rnn_num_layers 2 \
  --batch_size 64 \
  --epochs 10

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset dyck \
  --num_samples 500 \
  --n_pairs 10 \
  --neg_fraction 0.5 \
  --d_model 32 \
  --xlstm_hidden_size 32 \
  --xlstm_num_blocks 2 \
  --xlstm_num_heads 2 \
  --batch_size 64 \
  --epochs 10
```

**Standard Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset dyck \
  --num_samples 5000 \
  --n_pairs 50 \
  --neg_fraction 0.5 \
  --d_model 128 \
  --rtu_hidden_state 128 \
  --rtu_depth 6 \
  --batch_size 32 \
  --epochs 100

# LSTM
python run_train.py \
  --model lstm \
  --dataset dyck \
  --num_samples 5000 \
  --n_pairs 50 \
  --neg_fraction 0.5 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 100

# GRU
python run_train.py \
  --model gru \
  --dataset dyck \
  --num_samples 5000 \
  --n_pairs 50 \
  --neg_fraction 0.5 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 100

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset dyck \
  --num_samples 5000 \
  --n_pairs 50 \
  --neg_fraction 0.5 \
  --d_model 128 \
  --xlstm_hidden_size 128 \
  --xlstm_num_blocks 7 \
  --xlstm_num_heads 4 \
  --batch_size 32 \
  --epochs 100
```

**Deep Nesting Challenge**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset dyck \
  --num_samples 10000 \
  --n_pairs 100 \
  --neg_fraction 0.4 \
  --d_model 256 \
  --rtu_hidden_state 256 \
  --rtu_depth 8 \
  --batch_size 16 \
  --epochs 500

# LSTM (Bidirectional)
python run_train.py \
  --model lstm \
  --dataset dyck \
  --num_samples 10000 \
  --n_pairs 100 \
  --neg_fraction 0.4 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 500

# GRU (Bidirectional)
python run_train.py \
  --model gru \
  --dataset dyck \
  --num_samples 10000 \
  --n_pairs 100 \
  --neg_fraction 0.4 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 16 \
  --epochs 500

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset dyck \
  --num_samples 10000 \
  --n_pairs 100 \
  --neg_fraction 0.4 \
  --d_model 256 \
  --xlstm_hidden_size 256 \
  --xlstm_num_blocks 10 \
  --xlstm_num_heads 8 \
  --batch_size 16 \
  --epochs 500
```

### ListOps Dataset

**Prerequisites**: Download and extract ListOps data

```bash
cd rnn_evaluation
# Download the LRA release (contains ListOps and other datasets)
wget https://storage.googleapis.com/long-range-arena/lra_release.gz
tar -xzf lra_release.gz

# The ListOps data will be in: lra_release/lra_release/listops-1000/
# You can also use the direct path: lra_release/listops-1000/
```

**Standard Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset listops-classification \
  --listops_data_dir ./lra_release/listops-1000 \
  --listops_max_len 2048 \
  --d_model 256 \
  --rtu_hidden_state 256 \
  --rtu_depth 2 \
  --batch_size 32 \
  --epochs 40

# LSTM
python run_train.py \
  --model lstm \
  --dataset listops-classification \
  --listops_data_dir ./lra_release/listops-1000 \
  --listops_max_len 2048 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# GRU
python run_train.py \
  --model gru \
  --dataset listops-classification \
  --listops_data_dir ./lra_release/listops-1000 \
  --listops_max_len 2048 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 32 \
  --epochs 40

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset listops-classification \
  --listops_data_dir ./lra_release/listops-1000 \
  --listops_max_len 2048 \
  --d_model 128 \
  --xlstm_hidden_size 128 \
  --xlstm_num_blocks 7 \
  --xlstm_num_heads 4 \
  --batch_size 16 \
  --epochs 40
```

### Sequential CIFAR-10 Dataset

**Quick Test (Small Model)**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 64 \
  --rtu_hidden_state 64 \
  --rtu_depth 2 \
  --batch_size 32 \
  --epochs 10

# LSTM
python run_train.py \
  --model lstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 64 \
  --rnn_hidden_size 64 \
  --rnn_num_layers 2 \
  --batch_size 32 \
  --epochs 10

# GRU
python run_train.py \
  --model gru \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 64 \
  --rnn_hidden_size 64 \
  --rnn_num_layers 2 \
  --batch_size 32 \
  --epochs 10

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 64 \
  --xlstm_hidden_size 64 \
  --xlstm_num_blocks 2 \
  --xlstm_num_heads 2 \
  --batch_size 32 \
  --epochs 10
```

**Standard Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 128 \
  --rtu_hidden_state 128 \
  --rtu_depth 4 \
  --batch_size 16 \
  --epochs 50 --pooling last

# LSTM
python run_train.py \
  --model lstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 16 \
  --epochs 50

# GRU
python run_train.py \
  --model gru \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 128 \
  --rnn_hidden_size 128 \
  --rnn_num_layers 3 \
  --batch_size 16 \
  --epochs 50

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 128 \
  --xlstm_hidden_size 128 \
  --xlstm_num_blocks 3 \
  --xlstm_num_heads 4 \
  --batch_size 16 \
  --epochs 50 \
  --pooling last
```

**Large Model Configuration**
```bash
# StackedRTU
python run_train.py \
  --model stacked_rtu \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 256 \
  --rtu_hidden_state 256 \
  --rtu_depth 6 \
  --batch_size 8 \
  --epochs 100

# LSTM (Bidirectional)
python run_train.py \
  --model lstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 8 \
  --epochs 100

# GRU (Bidirectional)
python run_train.py \
  --model gru \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 256 \
  --rnn_hidden_size 256 \
  --rnn_num_layers 4 \
  --rnn_bidirectional true \
  --batch_size 8 \
  --epochs 100

# xLSTM
python run_train.py \
  --model xlstm \
  --dataset sequential-cifar10 \
  --cifar10_data_dir ./data/cifar10 \
  --d_model 256 \
  --xlstm_hidden_size 256 \
  --xlstm_num_blocks 10 \
  --xlstm_num_heads 8 \
  --batch_size 8 \
  --epochs 100
```

## Model Configuration Options

### StackedRTU Parameters
- `--d_model`: Embedding and model feature dimension (default: 128)
- `--rtu_hidden_state`: Hidden state size for RTU layers (default: 128)
- `--rtu_depth`: Number of RTU blocks (default: 6)
- `--rtu_ff_mult`: FFN expansion factor (default: 2)
- `--rtu_glu`: Use GLU in FFN (default: True)
- `--compile_model`: Use torch.compile for optimization (default: False)

### xLSTM Parameters
- `--d_model`: Embedding dimension (default: 128)
- `--xlstm_hidden_size`: Hidden size for xLSTM (default: 128)
- `--xlstm_context_length`: Context length (max sequence length) for xLSTM (default: 256)
- `--xlstm_num_blocks`: Number of xLSTM blocks (default: 7)
- `--xlstm_num_heads`: Number of attention heads (default: 4)
- `--xlstm_slstm_at`: Positions of sLSTM blocks (default: [1])
- `--xlstm_slstm_backend`: Backend for sLSTM computation (default: "cuda")
- `--xlstm_conv1d_kernel_size`: Kernel size for conv1d layers (default: 4)
- `--xlstm_qkv_proj_blocksize`: Block size for QKV projection (default: 4)
- `--xlstm_proj_factor`: Projection factor for feedforward (default: 1.3)
- `--xlstm_act_fn`: Activation function (default: "gelu")
- `--xlstm_bias_init`: Bias initialization method (default: "powerlaw_blockdependent")
- `--compile_model`: Use torch.compile for optimization (default: False)

### LSTM/GRU Parameters
- `--d_model`: Embedding dimension (default: 128)
- `--rnn_hidden_size`: Hidden size for LSTM/GRU layers (default: 128)
- `--rnn_num_layers`: Number of LSTM/GRU layers (default: 2)
- `--rnn_bidirectional`: Use bidirectional LSTM/GRU (default: False)
- `--compile_model`: Use torch.compile for optimization (default: False)

### Training Parameters
- `--batch_size`: Training batch size (default: 32)
- `--epochs`: Number of training epochs (default: 40)
- `--lr_base`: Base learning rate (default: 1e-3)
- `--weight_decay`: Weight decay for optimizer (default: 0.05)
- `--p_dropout`: Dropout probability (default: 0.1)
- `--pooling`: Pooling strategy - mean/last/none (default: mean)

### Dataset-Specific Parameters

**DelayedRecall**
- `--delay`: Number of filler steps between cue and prediction (default: 50)

**Majority**
- `--sequence_length`: Total sequence length (default: 100)
- `--nonzero_prob`: Probability of non-zero tokens (default: 0.3)

**Dyck**
- `--n_pairs`: Number of bracket pairs (sequence length = 2 * n_pairs) (default: 50)
- `--neg_fraction`: Fraction of corrupted (negative) examples (default: 0.5)

**Sequential CIFAR-10**
- `--cifar10_data_dir`: Directory for CIFAR-10 dataset (default: ./data/cifar10)

**All Synthetic Datasets**
- `--num_samples`: Total number of samples to generate (default: 1000)
- `--train_frac`: Fraction for training split (default: 0.8)
- `--val_frac`: Fraction for validation split (default: 0.1)
