import torch, json
from torch.utils.data import Dataset

OPS = ['MAX', 'MIN', 'MED', 'SM']
DIGITS = list('0123456789')
SPECIAL = ['[', ']', '(', ')']
itos = OPS + DIGITS + SPECIAL     # length = 4 + 10 + 4 = 18
stoi = {tok: i for i, tok in enumerate(itos)}
PAD = len(itos)                   # id = 18

class ListOpsDataset(Dataset):
    def __init__(self, tsv_path, max_len=2048):
        self.max_len = max_len
        self.seqs, self.labels = [], []
        with open(tsv_path) as f:
            next(f) # Skip the header line
            max_tokens = 0
            total_samples = 0
            filtered_samples = 0
            for line in f:
                total_samples += 1
                expr, tgt = line.rstrip().split('\t')
                # Add spaces around special characters to ensure they are tokenized separately
                processed_expr = expr.replace('[', ' [ ') \
                                     .replace(']', ' ] ') \
                                     .replace('(', ' ( ') \
                                     .replace(')', ' ) ')
                tokens = processed_expr.split() # Split by whitespace
                
                # Filter out tokens not in vocab
                valid_tokens = [t for t in tokens if t in stoi]
                
                # Only keep samples where valid_tokens length <= max_len
                if len(valid_tokens) <= max_len:
                    filtered_samples += 1
                    max_tokens = max(max_tokens, len(valid_tokens))
                    
                    # Pad with PAD token ID
                    padding_length = max_len - len(valid_tokens)
                    ids = [stoi[t] for t in valid_tokens] + [PAD]*padding_length

                    self.seqs.append(torch.tensor(ids))
                    self.labels.append(int(tgt))
            
            print(f"Total samples: {total_samples}")
            print(f"Filtered samples (valid_tokens <= {max_len}): {filtered_samples}")
            print(f"Max tokens in filtered dataset: {max_tokens}")
    def __len__(self):  return len(self.seqs)
    def __getitem__(self, idx):
        return self.seqs[idx], self.labels[idx]

# usage
# train_ds = ListOpsDataset("$LRA_ROOT/listops-1000/basic_train.tsv")
# train_dl = torch.utils.data.DataLoader(train_ds, batch_size=32, shuffle=True) 