import math

import torch


class WarmupCosineSchedule:
    def __init__(self, optimizer, warmup_steps, total_steps, max_lr, min_lr=1e-6):
        self.optimizer = optimizer
        self.warmup_steps = warmup_steps
        self.total_steps = total_steps
        self.max_lr = max_lr
        self.min_lr = min_lr
        self.current_step = 0
    
    def step(self):
        self.current_step += 1
        lr = self._compute_lr()
        for param_group in self.optimizer.param_groups:
            param_group['lr'] = lr
    
    def _compute_lr(self):
        if self.current_step < self.warmup_steps:
            return self.min_lr + (self.max_lr - self.min_lr) * (self.current_step / self.warmup_steps)
        progress = (self.current_step - self.warmup_steps) / (self.total_steps - self.warmup_steps)
        return (
            self.min_lr + 0.5 * (self.max_lr - self.min_lr) * \
                (1 + math.cos(math.pi * progress))
        )
    
    #  warmup_steps: 1000
    # scheduler = WarmupCosineSchedule(
    #     optimizer=optimizer,
    #     warmup_steps=config['warmup_steps'],
    #     total_steps=config['total_steps'],
    #     max_lr=config['max_lr'],
    #     min_lr=config['min_lr']
    # )

def calculate_entropies(logits):
    """Calculate the entropy of a list of logits.
    
    Args:
        logits: List of logits
        
    Returns:
        float: The entropy value in bits (using log base 2)
    """
    probabilities = torch.nn.functional.softmax(logits, dim=-1)
    log_p = torch.log2(probabilities)
    entropies = -torch.sum(probabilities * log_p, dim=-1) / math.log2(probabilities.shape[-1])
    return entropies.cpu().numpy()
