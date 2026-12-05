import argparse
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader
import wandb
import os
import tqdm
from pathlib import Path
import torchvision
import torchvision.transforms as transforms
from torch.utils.data import random_split

import sys
try:
    import jax
except ImportError:
    print("JAX not found. Some models may not be available.")

# Add the project root to sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.listops_dataset import ListOpsDataset, itos as listops_itos, PAD as listops_PAD
from src.synthetic_datasets import DelayedRecallDataset, MajorityDataset, DyckDataset
from ml_predictor.models.rnn.rtu.stacked_rtu import StackedRTU, build_compiled_stacked_rtu
from ml_predictor.models.rnn.xlstm_model import xLSTMModel, build_compiled_xlstm_model

def str2bool(v):
    if isinstance(v, bool):
        return v
    if v.lower() in ("yes", "true", "t", "y", "1"):
        return True
    elif v.lower() in ("no", "false", "f", "n", "0"):
        return False
    else:
        raise argparse.ArgumentTypeError("Boolean value expected.")

def train_pytorch(args):
    if args.use_wandb:
        wandb.init(
            project=args.wandb_project,
            job_type="model_training",
            config=vars(args),
            entity=args.wandb_entity,
        )
    else:
        wandb.init(mode="offline")

    device = torch.device(f"cuda:{args.gpu}" if torch.cuda.is_available() and args.gpu is not None else "cpu")
    print(f"Using device: {device}")

    # For some reason jax2torch only works with this set to True, we still don't know why.
    torch.autograd.set_detect_anomaly(True)

    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    pad_idx_for_embedding = None

    print(f"[*] Loading dataset: {args.dataset}")
    if args.dataset == "listops-classification":
        train_file = Path(args.listops_data_dir) / "basic_train.tsv"
        val_file = Path(args.listops_data_dir) / "basic_val.tsv"
        test_file = Path(args.listops_data_dir) / "basic_test.tsv"

        if not train_file.exists():
            raise FileNotFoundError(f"Training file not found: {train_file}")

        print(f"[*] Using ListOps train file: {train_file}")
        train_dataset = ListOpsDataset(tsv_path=str(train_file), max_len=args.listops_max_len)
        trainloader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True, num_workers=args.num_workers, pin_memory=True, drop_last=True)

        valloader = None
        if val_file.exists():
            print(f"[*] Using ListOps validation file: {val_file}")
            val_dataset = ListOpsDataset(tsv_path=str(val_file), max_len=args.listops_max_len)
            valloader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False, num_workers=args.num_workers, pin_memory=True, drop_last=True)
        else:
            print(f"[*] Validation file not found: {val_file}. Skipping validation during training loop.")

        testloader = None
        if test_file.exists():
            print(f"[*] Using ListOps test file: {test_file}")
            test_dataset = ListOpsDataset(tsv_path=str(test_file), max_len=args.listops_max_len)
            testloader = DataLoader(test_dataset, batch_size=args.batch_size, shuffle=False, num_workers=args.num_workers, pin_memory=True, drop_last=True)
        else:
            print(f"[*] Test file not found: {test_file}. Skipping final test.")

        in_dim = len(listops_itos) + 1
        n_classes = 10
        pad_idx_for_embedding = listops_PAD
    
    elif args.dataset == "delayed-recall":
        print(f"[*] Generating synthetic DelayedRecall dataset with delay={args.delay}")
        train_dataset, val_dataset, test_dataset = DelayedRecallDataset.splits(
            num_samples=args.num_samples, 
            delay=args.delay,
            train_frac=args.train_frac, 
            val_frac=args.val_frac,
            seed=args.seed
        )
        
        trainloader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True, 
                                num_workers=args.num_workers, pin_memory=True, drop_last=True)
        valloader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False, 
                              num_workers=args.num_workers, pin_memory=True, drop_last=True)
        testloader = DataLoader(test_dataset, batch_size=args.batch_size, shuffle=False, 
                               num_workers=args.num_workers, pin_memory=True, drop_last=True)
        
        # DelayedRecall has tokens {0,1,2} where 2 is PAD_TOKEN and labels are binary (0/1)
        in_dim = 3
        n_classes = 2
        pad_idx_for_embedding = 2
    
    elif args.dataset == "majority":
        print(f"[*] Generating synthetic Majority dataset with length={args.sequence_length}")
        train_dataset, val_dataset, test_dataset = MajorityDataset.splits(
            num_samples=args.num_samples, 
            length=args.sequence_length,
            nonzero_prob=args.nonzero_prob,
            train_frac=args.train_frac, 
            val_frac=args.val_frac,
            seed=args.seed
        )
        
        trainloader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True, 
                                num_workers=args.num_workers, pin_memory=True, drop_last=True)
        valloader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False, 
                              num_workers=args.num_workers, pin_memory=True, drop_last=True)
        testloader = DataLoader(test_dataset, batch_size=args.batch_size, shuffle=False, 
                               num_workers=args.num_workers, pin_memory=True, drop_last=True)
        
        # Majority has tokens {0(PAD),1(+1),2(-1)} and binary labels
        in_dim = 3
        n_classes = 2
        pad_idx_for_embedding = 0
    
    elif args.dataset == "dyck":
        print(f"[*] Generating synthetic Dyck dataset with n_pairs={args.n_pairs}")
        train_dataset, val_dataset, test_dataset = DyckDataset.splits(
            num_samples=args.num_samples, 
            n_pairs=args.n_pairs,
            neg_fraction=args.neg_fraction,
            train_frac=args.train_frac, 
            val_frac=args.val_frac,
            seed=args.seed
        )
        
        trainloader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True, 
                                num_workers=args.num_workers, pin_memory=True, drop_last=True)
        valloader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False, 
                              num_workers=args.num_workers, pin_memory=True, drop_last=True)
        testloader = DataLoader(test_dataset, batch_size=args.batch_size, shuffle=False, 
                               num_workers=args.num_workers, pin_memory=True, drop_last=True)
        
        # Dyck has tokens {0(OPEN),1(CLOSE)} and binary labels
        in_dim = 2
        n_classes = 2
        pad_idx_for_embedding = None
    
    elif args.dataset == "sequential-cifar10":
        print(f"[*] Loading sequential CIFAR-10 dataset")
        transform = transforms.Compose(
            [transforms.ToTensor(),
             transforms.Normalize((0.5, 0.5, 0.5), (0.5, 0.5, 0.5))])

        full_train_dataset = torchvision.datasets.CIFAR10(root=args.cifar10_data_dir, train=True,
                                                    download=True, transform=transform)
        test_dataset = torchvision.datasets.CIFAR10(root=args.cifar10_data_dir, train=False,
                                                   download=True, transform=transform)

        train_size = int(args.train_frac * len(full_train_dataset))
        val_size = len(full_train_dataset) - train_size
        train_dataset, val_dataset = random_split(full_train_dataset, [train_size, val_size],
                                                  generator=torch.Generator().manual_seed(args.seed))

        trainloader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True,
                                 num_workers=args.num_workers, pin_memory=True, drop_last=True)
        valloader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False,
                               num_workers=args.num_workers, pin_memory=True, drop_last=True)
        testloader = DataLoader(test_dataset, batch_size=args.batch_size, shuffle=False,
                                num_workers=args.num_workers, pin_memory=True, drop_last=True)

        # For sequential CIFAR-10, each image is flattened into a sequence of pixels.
        # The model will receive (B, C*H*W, 1) where each pixel intensity is a feature.
        in_dim = 1
        n_classes = 10
        pad_idx_for_embedding = None

    else:
        raise ValueError(f"Dataset {args.dataset} not supported. Choose from: 'listops-classification', 'delayed-recall', 'majority', 'dyck', 'sequential-cifar10'")

    print(f"[*] Initializing model: {args.model}")
    if args.model == "stacked_rtu":
        rtu_core_model = StackedRTU(
            input_size=args.d_model,
            d_model=args.d_model,
            hidden_state=args.rtu_hidden_state,
            depth=args.rtu_depth,
            ff_mult=args.rtu_ff_mult,
            glu=args.rtu_glu,
            dropout=args.p_dropout,
            scan_mode=args.rtu_scan_mode,
        )
        if args.compile_model:
            print("[*] Compiling the StackedRTU model with torch.compile...")
            rtu_core_model = torch.compile(rtu_core_model)  
        
        input_layer = None
        if args.dataset == "sequential-cifar10":
            input_layer = nn.Linear(in_dim, args.d_model).to(device)
        else:
            if pad_idx_for_embedding is not None:
                input_layer = nn.Embedding(in_dim, args.d_model, padding_idx=pad_idx_for_embedding).to(device)
            else:
                input_layer = nn.Embedding(in_dim, args.d_model).to(device)

        class RtuForClassification(nn.Module):
            def __init__(self, input_layer, rtu_model, num_classes, pooling_type, is_continuous_input=False):
                super().__init__()
                self.input_layer = input_layer
                self.rtu = rtu_model
                self.pooling_type = pooling_type
                self.is_continuous_input = is_continuous_input
                self.classifier = nn.Linear(args.d_model, num_classes)

            def forward(self, x, h0=None):
                if self.is_continuous_input:
                    projected_x = self.input_layer(x)
                else:
                    projected_x = self.input_layer(x)
                
                rtu_out, new_states = self.rtu(projected_x, h0)

                if self.pooling_type == "mean":
                    pooled_out = rtu_out.mean(dim=1)
                elif self.pooling_type == "last":
                    pooled_out = rtu_out[:, -1, :]
                elif self.pooling_type == "none":
                    pooled_out = rtu_out 
                else:
                    raise ValueError(f"Unsupported pooling type: {self.pooling_type}")
                
                if pooled_out.ndim == 3 and self.pooling_type == "none":
                    raise NotImplementedError("Pooling 'none' for classification needs specific handling for classifier.")

                logits = self.classifier(pooled_out)
                return logits, new_states

        model = RtuForClassification(input_layer, rtu_core_model, n_classes, args.pooling, 
                                     is_continuous_input=(args.dataset == "sequential-cifar10")).to(device)

    elif args.model in ["lstm", "gru"]:
        input_layer = None
        if args.dataset == "sequential-cifar10":
            input_layer = nn.Linear(in_dim, args.d_model).to(device)
        else:
            if pad_idx_for_embedding is not None:
                input_layer = nn.Embedding(in_dim, args.d_model, padding_idx=pad_idx_for_embedding).to(device)
            else:
                input_layer = nn.Embedding(in_dim, args.d_model).to(device)

        class RnnForClassification(nn.Module):
            def __init__(self, input_layer, rnn_type, input_size, hidden_size, num_layers, 
                         bidirectional, num_classes, pooling_type, dropout, is_continuous_input=False):
                super().__init__()
                self.input_layer = input_layer
                self.rnn_type = rnn_type
                self.pooling_type = pooling_type
                self.is_continuous_input = is_continuous_input
                
                if rnn_type == "lstm":
                    self.rnn = nn.LSTM(input_size, hidden_size, num_layers, 
                                       batch_first=True, bidirectional=bidirectional, dropout=dropout if num_layers > 1 else 0)
                elif rnn_type == "gru":
                    self.rnn = nn.GRU(input_size, hidden_size, num_layers, 
                                      batch_first=True, bidirectional=bidirectional, dropout=dropout if num_layers > 1 else 0)
                else:
                    raise ValueError(f"Unsupported RNN type: {rnn_type}")

                classifier_input_dim = hidden_size * 2 if bidirectional else hidden_size
                self.classifier = nn.Linear(classifier_input_dim, num_classes)

            def forward(self, x, h0=None):
                if self.is_continuous_input:
                    projected_x = self.input_layer(x)
                else:
                    projected_x = self.input_layer(x)
                
                if self.rnn_type == "lstm":
                    rnn_out, (hn, cn) = self.rnn(projected_x, h0)
                    new_states = (hn, cn)
                elif self.rnn_type == "gru":
                    rnn_out, hn = self.rnn(projected_x, h0)
                    new_states = hn
                else:
                    raise ValueError(f"Unsupported RNN type: {self.rnn_type}")

                if self.pooling_type == "mean":
                    pooled_out = rnn_out.mean(dim=1)
                elif self.pooling_type == "last":
                    # For bidirectional RNNs, concatenate last hidden states of forward and backward RNNs
                    if self.rnn.bidirectional:
                        pooled_out = torch.cat((hn[-2,:,:], hn[-1,:,:]), dim=1)
                    else:
                        pooled_out = hn[-1,:,:]
                elif self.pooling_type == "none": 
                    pooled_out = rnn_out
                else:
                    raise ValueError(f"Unsupported pooling type: {self.pooling_type}")

                if pooled_out.ndim == 3 and self.pooling_type == "none":
                    raise NotImplementedError("Pooling 'none' for classification needs specific handling for classifier with RNNs too.")

                logits = self.classifier(pooled_out)
                return logits, new_states

        model = RnnForClassification(
            input_layer=input_layer,
            rnn_type=args.model,
            input_size=args.d_model,
            hidden_size=args.rnn_hidden_size,
            num_layers=args.rnn_num_layers,
            bidirectional=args.rnn_bidirectional,
            num_classes=n_classes,
            pooling_type=args.pooling,
            dropout=args.p_dropout,
            is_continuous_input=(args.dataset == "sequential-cifar10")
        ).to(device)
        
        if args.compile_model:
            print(f"[*] Compiling the {args.model.upper()} model with torch.compile...")
            model = torch.compile(model)

    elif args.model == "xlstm":
        input_layer = None
        if args.dataset == "sequential-cifar10":
            input_layer = nn.Linear(in_dim, args.d_model).to(device)
        else:
            if pad_idx_for_embedding is not None:
                input_layer = nn.Embedding(in_dim, args.d_model, padding_idx=pad_idx_for_embedding).to(device)
            else:
                input_layer = nn.Embedding(in_dim, args.d_model).to(device)

        xlstm_core_model = xLSTMModel(
            input_size=args.d_model,
            hidden_size=args.xlstm_hidden_size,
            num_blocks=args.xlstm_num_blocks,
            num_heads=args.xlstm_num_heads,
            slstm_at=args.xlstm_slstm_at,
            slstm_backend=args.xlstm_slstm_backend,
            conv1d_kernel_size=args.xlstm_conv1d_kernel_size,
            qkv_proj_blocksize=args.xlstm_qkv_proj_blocksize,
            chunk_size=args.xlstm_chunk_size,
            proj_factor=args.xlstm_proj_factor,
            act_fn=args.xlstm_act_fn,
            bias_init=args.xlstm_bias_init,
            batch_first=True,
        )

        class XlstmForClassification(nn.Module):
            def __init__(self, input_layer, xlstm_model, num_classes, pooling_type, is_continuous_input=False):
                super().__init__()
                self.input_layer = input_layer
                self.xlstm = xlstm_model
                self.pooling_type = pooling_type
                self.is_continuous_input = is_continuous_input
                self.classifier = nn.Linear(args.xlstm_hidden_size, num_classes)

            def forward(self, x, h0=None):
                if self.is_continuous_input:
                    projected_x = self.input_layer(x)
                else:
                    projected_x = self.input_layer(x)
                
                xlstm_out, _ = self.xlstm(projected_x)

                if self.pooling_type == "mean":
                    pooled_out = xlstm_out.mean(dim=1)
                elif self.pooling_type == "last":
                    pooled_out = xlstm_out[:, -1, :]
                elif self.pooling_type == "none":
                    pooled_out = xlstm_out 
                else:
                    raise ValueError(f"Unsupported pooling type: {self.pooling_type}")
                
                if pooled_out.ndim == 3 and self.pooling_type == "none":
                    raise NotImplementedError("Pooling 'none' for classification needs specific handling for classifier.")

                logits = self.classifier(pooled_out)
                return logits, (None, None)

        model = XlstmForClassification(input_layer, xlstm_core_model, n_classes, args.pooling, 
                                      is_continuous_input=(args.dataset == "sequential-cifar10")).to(device)
        
        if args.compile_model:
            print("[*] Compiling the xLSTM model with torch.compile...")
            model = torch.compile(model)

    else:
        raise ValueError(f"Model {args.model} not supported. Choose 'stacked_rtu', 'lstm', 'gru', or 'xlstm'.")

    model.to(device)

    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"[*] Model Initialized: {args.model}")
    print(f"    Total Parameters: {total_params:,}")
    print(f"    Trainable Parameters: {trainable_params:,}")

    optimizer = optim.AdamW(
        model.parameters(), lr=args.lr_base, weight_decay=args.weight_decay
    )
    criterion = nn.CrossEntropyLoss()

    print("[*] Starting Training...")
    best_val_acc = 0.0
    epochs_no_improve = 0

    for epoch in range(args.epochs):
        model.train()
        total_loss = 0
        total_correct = 0
        total_samples = 0
        
        hidden_states = None

        for batch_idx, batch in tqdm.tqdm(enumerate(trainloader), total=len(trainloader), desc="Training"):
            inputs, targets = batch[0].to(device), batch[1].to(device)
            
            if args.dataset == "sequential-cifar10":
                B, C, H, W = inputs.shape
                inputs = inputs.view(B, C*H*W, 1).contiguous()

            if epoch == 0 and batch_idx == 0:
                print(f"Input batch shape to model: {inputs.shape}, Target batch shape: {targets.shape}")

            optimizer.zero_grad()
            logits, _ = model(inputs)

            if torch.isnan(logits).any() or torch.isinf(logits).any():
                print(f"[*] Detected NaN/Inf in logits at epoch {epoch+1}, batch {batch_idx}")
                print(logits)

            loss = criterion(logits, targets)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()

            total_loss += loss.item() * inputs.size(0)
            _, predicted = torch.max(logits.data, 1)
            total_samples += targets.size(0)
            total_correct += (predicted == targets).sum().item()

            if batch_idx % args.log_interval == 0:
                print(
                    f"Train Epoch: {epoch+1}/{args.epochs} "
                    f"[{batch_idx * len(inputs)}/{len(trainloader.dataset)} ({100. * batch_idx / len(trainloader):.0f}%)]"
                    f"\\tLoss: {loss.item():.6f}"
                )

        avg_train_loss = total_loss / total_samples
        train_accuracy = total_correct / total_samples
        print(
            f"===> Epoch {epoch+1}: Avg Train Loss: {avg_train_loss:.4f}, Train Accuracy: {train_accuracy:.4f}"
        )
        if args.use_wandb:
            wandb.log({"epoch": epoch + 1, "train_loss": avg_train_loss, "train_accuracy": train_accuracy})

        if valloader:
            model.eval()
            val_loss = 0
            val_correct = 0
            val_samples = 0
            with torch.no_grad():
                hidden_states_val = None
                for batch in valloader:
                    inputs, targets = batch[0].to(device), batch[1].to(device)
                    if args.dataset == "sequential-cifar10":
                        B, C, H, W = inputs.shape
                        inputs = inputs.view(B, C*H*W, 1).contiguous()
                    logits, _ = model(inputs)
                    loss = criterion(logits, targets)
                    val_loss += loss.item() * inputs.size(0)
                    _, predicted = torch.max(logits.data, 1)
                    val_samples += targets.size(0)
                    val_correct += (predicted == targets).sum().item()

            avg_val_loss = val_loss / val_samples
            val_accuracy = val_correct / val_samples
            print(
                f"===> Epoch {epoch+1}: Avg Val Loss: {avg_val_loss:.4f}, Val Accuracy: {val_accuracy:.4f}"
            )
            if args.use_wandb:
                wandb.log({"val_loss": avg_val_loss, "val_accuracy": val_accuracy})

            if val_accuracy > best_val_acc:
                best_val_acc = val_accuracy
                epochs_no_improve = 0
                print(f"New best validation accuracy: {best_val_acc:.4f}")
            else:
                epochs_no_improve += 1

            if epochs_no_improve >= args.early_stop_patience:
                print(f"Early stopping triggered after {args.early_stop_patience} epochs with no improvement.")
                break

    if testloader:
        model.eval()
        test_loss = 0
        test_correct = 0
        test_samples = 0
        with torch.no_grad():
            hidden_states_test = None
            for batch in testloader:
                inputs, targets = batch[0].to(device), batch[1].to(device)
                if args.dataset == "sequential-cifar10":
                    B, C, H, W = inputs.shape
                    inputs = inputs.view(B, C*H*W, 1).contiguous()
                logits, _ = model(inputs)
                loss = criterion(logits, targets)
                test_loss += loss.item() * inputs.size(0)
                _, predicted = torch.max(logits.data, 1)
                test_samples += targets.size(0)
                test_correct += (predicted == targets).sum().item()
        
        avg_test_loss = test_loss / test_samples
        test_accuracy = test_correct / test_samples
        print(f"===> Test Results: Avg Test Loss: {avg_test_loss:.6f}, Test Accuracy: {test_accuracy:.4f}")
        if args.use_wandb:
            wandb.log({"test_loss": avg_test_loss, "test_accuracy": test_accuracy})
            wandb.summary["best_val_accuracy"] = best_val_acc
            wandb.summary["final_test_accuracy"] = test_accuracy


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PyTorch LRA Training Script")

    # Wandb arguments
    parser.add_argument("--use_wandb", type=str2bool, default=False, help="Log with wandb?")
    parser.add_argument("--wandb_project", type=str, default="pytorch-lra", help="Wandb project name")
    parser.add_argument("--wandb_entity", type=str, help="Wandb entity name")

    # Data arguments
    parser.add_argument("--dir_name", type=str, default="./cache_dir", help="Directory for cached data (legacy, not used by new ListOps loader)")
    parser.add_argument("--dataset", type=str, 
                        choices=["listops-classification", "delayed-recall", "majority", "dyck", "sequential-cifar10"], 
                        default="listops-classification", 
                        help="Dataset to use")
    parser.add_argument("--listops_data_dir", type=str, default="./data/listops/listops-1000", help="Directory containing ListOps basic_train.tsv, basic_val.tsv, basic_test.tsv files")
    parser.add_argument("--listops_max_len", type=int, default=5000, help="Maximum sequence length for ListOps dataset padding")
    parser.add_argument("--cifar10_data_dir", type=str, default="./data/cifar10", help="Directory for CIFAR-10 dataset")
    parser.add_argument("--num_workers", type=int, default=2, help="Number of dataloader workers")
    
    # Synthetic dataset parameters
    parser.add_argument("--num_samples", type=int, default=1000, help="Number of samples for synthetic datasets")
    parser.add_argument("--train_frac", type=float, default=0.8, help="Fraction of data for training")
    parser.add_argument("--val_frac", type=float, default=0.1, help="Fraction of data for validation")
    
    # DelayedRecall dataset specific
    parser.add_argument("--delay", type=int, default=50, help="Delay steps for DelayedRecall dataset")
    
    # Majority dataset specific
    parser.add_argument("--sequence_length", type=int, default=100, help="Sequence length for Majority dataset")
    parser.add_argument("--nonzero_prob", type=float, default=0.3, help="Probability of non-zero elements in Majority dataset")
    
    # Dyck dataset specific
    parser.add_argument("--n_pairs", type=int, default=50, help="Number of bracket pairs for Dyck dataset")
    parser.add_argument("--neg_fraction", type=float, default=0.5, help="Fraction of negative examples in Dyck dataset")
    
    # Model arguments
    parser.add_argument("--model", type=str, default="stacked_rtu", choices=["stacked_rtu", "lstm", "gru", "xlstm"], help="Model architecture")
    parser.add_argument("--d_model", type=int, default=128, help="Embedding dimension and model feature dimension")
    # StackedRTU specific arguments
    parser.add_argument("--rtu_hidden_state", type=int, default=128, help="Hidden state size for RTU layers")
    parser.add_argument("--rtu_depth", type=int, default=6, help="Number of RTU blocks")
    parser.add_argument("--rtu_ff_mult", type=int, default=2, help="Expansion factor for FFN in RTU block")
    parser.add_argument("--rtu_glu", type=str2bool, default=True, help="Use GLU in RTU's FFN")
    parser.add_argument("--compile_model", type=str2bool, default=False, help="Compile model with torch.compile")
    parser.add_argument("--rtu_scan_mode", type=str, default="jax_associative_scan", 
                        choices=['sequential', 'jax_scan', 'jax_associative_scan'], 
                        help="Scan mode for RTU layers ('sequential', 'jax_scan', 'jax_associative_scan')")

    # xLSTM specific arguments
    parser.add_argument("--xlstm_hidden_size", type=int, default=128, help="Hidden size for xLSTM")
    parser.add_argument("--xlstm_chunk_size", type=int, default=256, help="Chunk size for xLSTM")
    parser.add_argument("--xlstm_num_blocks", type=int, default=7, help="Number of xLSTM blocks")
    parser.add_argument("--xlstm_num_heads", type=int, default=4, help="Number of attention heads for xLSTM")
    parser.add_argument("--xlstm_slstm_at", type=int, nargs='+', default=[1], help="Positions of sLSTM blocks (list of integers)")
    parser.add_argument("--xlstm_slstm_backend", type=str, default="cuda", help="Backend for sLSTM computation")
    parser.add_argument("--xlstm_conv1d_kernel_size", type=int, default=4, help="Kernel size for conv1d layers in xLSTM")
    parser.add_argument("--xlstm_qkv_proj_blocksize", type=int, default=4, help="Block size for QKV projection in xLSTM")
    parser.add_argument("--xlstm_proj_factor", type=float, default=1.3, help="Projection factor for feedforward in xLSTM")
    parser.add_argument("--xlstm_act_fn", type=str, default="gelu", help="Activation function for xLSTM")
    parser.add_argument("--xlstm_bias_init", type=str, default="powerlaw_blockdependent", help="Bias initialization method for xLSTM")

    # RNN specific arguments
    parser.add_argument("--rnn_hidden_size", type=int, default=128, help="Hidden size for RNN layers")
    parser.add_argument("--rnn_num_layers", type=int, default=2, help="Number of RNN layers")
    parser.add_argument("--rnn_bidirectional", type=str2bool, default=False, help="Use bidirectional RNNs")

    parser.add_argument(
        "--pooling",
        type=str,
        default="mean",
        choices=["mean", "last", "none"],
        help="Pooling strategy for classification tasks",
    )
    parser.add_argument("--p_dropout", type=float, default=0.1, help="Dropout probability")

    # Training arguments
    parser.add_argument("--batch_size", type=int, default=32, help="Batch size")
    parser.add_argument("--epochs", type=int, default=40, help="Number of training epochs")
    parser.add_argument("--lr_base", type=float, default=1e-3, help="Base learning rate")
    parser.add_argument("--lr_min", type=float, default=1e-7, help="Minimum learning rate (for schedulers)")
    parser.add_argument("--weight_decay", type=float, default=0.05, help="Weight decay")
    parser.add_argument("--early_stop_patience", type=int, default=1000, help="Patience for early stopping")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--gpu", type=int, default=0, help="GPU ID to use (if available, else CPU)")
    parser.add_argument("--log_interval", type=int, default=10, help="How many batches to wait before logging training status")

    args = parser.parse_args()

    train_pytorch(args) 