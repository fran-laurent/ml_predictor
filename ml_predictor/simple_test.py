import torch
from torch.utils.data import Dataset, DataLoader
import random
import torch.nn as nn
import numpy as np
import pandas as pd
import yaml
import os

class SumSignDataset(Dataset):
    def __init__(self, size=1000, seq_len=10):
        self.samples = []
        for _ in range(size):
            seq = [random.uniform(-1, 1) for _ in range(seq_len)]
            label = np.cumsum(seq).tolist()
            label = [1 if ss > 0 else 0 for ss in label]
            self.samples.append((seq, label))

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        seq, label = self.samples[idx]
        return torch.tensor(seq, dtype=torch.float32).unsqueeze(-1), torch.tensor(label, dtype=torch.long)

dataset = SumSignDataset()
loader = DataLoader(dataset, batch_size=1, shuffle=True)

class RNNClassifier(nn.Module):
    def __init__(self, input_size=1, hidden_size=16, num_classes=2):
        super().__init__()
        self.rnn = nn.RNN(input_size, hidden_size, batch_first=True)
        self.fc = nn.Linear(hidden_size, num_classes)

    def forward(self, x):
        out, h = self.rnn(x)
        out = self.fc(out[:, -1, :])  # use last hidden state
        return out

model = RNNClassifier()
criterion = nn.CrossEntropyLoss()
optimizer = torch.optim.Adam(model.parameters(), lr=0.01)

for epoch in range(10):
    total_loss, correct, total = 0, 0, 0
    for x, y in loader:
        optimizer.zero_grad()
        out = model(x)
        loss = criterion(out, y[:, -1])
        loss.backward()
        optimizer.step()
        total_loss += loss.item()
        correct += (out.argmax(1) == y[:, -1]).sum().item()
        total += y.size(0)
    print(f"Epoch {epoch+1}, Loss: {total_loss/len(loader):.4f}, Acc: {correct/total:.2f}")

test_seq = torch.tensor([[0.5, -0.2, 0.3, -0.1, 0.4, -0.7, -0.3, 0.1, -0.2, -0.6]]).unsqueeze(-1)
pred = model(test_seq)
print("Prediction:", pred.argmax(dim=1).item())  # 1 if sum > 0


















idx = 0
symbol = "simple_class_task"
num_validation = 99
for x, y in loader:
    x = x.tolist()[0]
    y = y.tolist()[0]
    x = pd.DataFrame(x, columns=['test_col'])
    x.index.name = 'index'
    y = pd.DataFrame(y, columns=['label'])
    y.index.name = 'index'
    base_path = "market_data/" + symbol + f"/{idx}/sub_sample_5/step_size_1/"
    os.makedirs(base_path + "/alphas", exist_ok=True)
    os.makedirs(base_path + "/targets", exist_ok=True)
    x.to_feather(base_path + "/alphas/0.feather")
    y.to_feather(base_path + "/targets/0.feather")
    idx += 1

test_rnn_train_config = yaml.load(open("config/test_rnn_train_config.yaml"), Loader=yaml.FullLoader)
test_rnn_train_config['data']['data_split']['train'] = [str(ii) for ii in range(idx-1-num_validation)]
test_rnn_train_config['data']['data_split']['validation'] = [str(ii) for ii in range(idx-1-num_validation, idx-1)]
test_rnn_train_config['data']['data_split']['test'] = [str(idx-1)]
yaml.dump(test_rnn_train_config, open("config/test_rnn_train_config.yaml", "w"))