import torch, torch.nn as nn
from typing import Tuple, Optional, List, Literal
from ml_predictor.models.rnn.rtu.linear_rtu import LinearRTU

class FeedForward(nn.Module):
    def __init__(self, d_input: int, d_output: Optional[int] = None, 
                 mult: int = 2, glu: bool = True, dropout: float = 0.):
        super().__init__()
        if d_output is None:
            d_output = d_input
        
        ffn_hidden_dim = mult * d_input * (2 if glu else 1)
        self.proj_in  = nn.Linear(d_input, ffn_hidden_dim)
        self.act_glu  = nn.GLU(dim=-1) if glu else nn.SiLU()
        self.proj_out = nn.Linear(ffn_hidden_dim // (2 if glu else 1), d_output)
        self.dropout  = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.proj_in(x)
        y = self.act_glu(y)
        y = self.dropout(y)
        return self.proj_out(y)


class RTUBlock(nn.Module):
    """
    Norm → LinearRTU → GLU/MLP → residual.
    """
    def __init__(self, d_model: int, hidden_state: int,
                 ff_mult: int = 2, glu: bool = True,
                 dropout: float = 0., scan_mode: Literal['sequential', 'jax_scan', 'jax_associative_scan'] = 'sequential'):
        super().__init__()
        self.norm = nn.LayerNorm(d_model)
        self.rtu  = LinearRTU(d_model, hidden_state,
                              batch_first=True, activation=nn.SiLU(),
                              scan_mode=scan_mode)
        self.ffn  = FeedForward(d_input=2*hidden_state, d_output=d_model, 
                                mult=ff_mult, glu=glu, dropout=dropout)

    def forward(self, x: torch.Tensor,
                hx: Optional[Tuple[torch.Tensor, torch.Tensor]]=None
               ) -> Tuple[torch.Tensor,
                          Tuple[torch.Tensor, torch.Tensor]]:
        y = self.norm(x)
        y, h = self.rtu(y, hx)
        y = self.ffn(y)
        return x + y, h


class StackedRTU(nn.Module):
    def __init__(self,
                 input_size: int,
                 d_model: int,
                 hidden_state: int,
                 depth: int,
                 ff_mult: int = 2,
                 glu: bool = True,
                 dropout: float = 0.,
                 scan_mode: Literal['sequential', 'jax_scan', 'jax_associative_scan'] = 'sequential'):
        super().__init__()
        if input_size == d_model:
            self.input_proj = nn.Identity()
        else:
            self.input_proj = nn.Sequential(nn.Linear(input_size, d_model), nn.SiLU())

        self.blocks = nn.ModuleList([
            RTUBlock(d_model, hidden_state,
                     ff_mult=ff_mult, glu=glu, dropout=dropout, scan_mode=scan_mode)
            for _ in range(depth)
        ])

    def forward(self, x: torch.Tensor,
                h0: Optional[List[Tuple[torch.Tensor, torch.Tensor]]]=None
               ):
        """
        h0  – optional list with one (h,c) tuple per layer.
        """
        x = self.input_proj(x)

        if h0 is None:
            h0 = [None]*len(self.blocks)

        new_states = []
        for blk, h_i in zip(self.blocks, h0):
            x, h_i = blk(x, h_i)
            new_states.append(h_i)
        return x, new_states
    
def build_compiled_stacked_rtu(
    input_size: int,
    d_model: int,
    hidden_state: int,
    depth: int,
    *,
    ff_mult: int = 2,
    glu: bool = True,
    dropout: float = 0.,
    scan_mode: Literal['sequential', 'jax_scan', 'jax_associative_scan'] = 'sequential',
    **compile_kwargs,
) -> nn.Module:
    """
    Helper: returns a torch.compile-wrapped StackedRTU.

    Args
    ----
    input_size    : dimension of the input features to the StackedRTU (e.g., after an embedding layer)
    d_model       : embedding / feature dimension (internal model dimension)
    hidden_state  : # complex units per RTU layer
    depth         : number of RTU blocks in the stack
    ff_mult       : expansion factor inside the GLU / MLP branch
    glu           : use Gated Linear Unit if True, plain MLP if False
    dropout       : dropout applied inside the feed-forward branch
    scan_mode     : scan mode for LinearRTU ('sequential' or 'jax_scan')
    compile_kwargs: forwarded to torch.compile (e.g. dynamic=False,
                    mode="max-autotune", fullgraph=True, etc.)

    Returns
    -------
    model         : nn.Module wrapped by torch.compile
    """
    model = StackedRTU(
        input_size=input_size,
        d_model=d_model,
        hidden_state=hidden_state,
        depth=depth,
        ff_mult=ff_mult,
        glu=glu,
        dropout=dropout,
        scan_mode=scan_mode,
    )
    return torch.compile(model, **compile_kwargs)
