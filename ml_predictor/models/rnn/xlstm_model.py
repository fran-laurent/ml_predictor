"""
xLSTM Model Implementation

Note: This module requires Python 3.11 or higher due to dependencies on the xlstm package.
"""

import sys
import logging

# Configure logger
logger = logging.getLogger(__name__)

# Check Python version requirement
if sys.version_info < (3, 11):
    raise RuntimeError(
        f"Python 3.11 or higher is required for xLSTM functionality. "
        f"Current version: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )

import torch
import tqdm
import torch.nn as nn
from typing import Optional, Tuple, List, Dict, Any

# Assuming 'xlstm' is a package accessible in the environment,
# containing the necessary xLSTM components.
# If this import fails, the path might need adjustment based on project structure.
try:
    from xlstm import (
        xLSTMBlockStack,
        xLSTMBlockStackConfig,
        mLSTMBlockConfig,
        mLSTMLayerConfig,
        sLSTMBlockConfig,
        sLSTMLayerConfig,
        FeedForwardConfig,
    )
except ImportError:
    raise ImportError("Failed to import xLSTM components. Please ensure the 'xlstm' package is correctly installed and accessible.")


class xLSTMModel(nn.Module):
    """
    xLSTMModel wraps the xLSTMBlockStack with configurable parameters.

    Note: Requires Python 3.11 or higher.

    Args:
        input_size (int): Dimensionality of the input features.
        hidden_size (int): Hidden state dimensionality. Default: 128.
        num_blocks (int): Number of xLSTM blocks. Default: 7.
        num_heads (int): Number of attention heads. Default: 4.
        slstm_at (List[int]): Positions of sLSTM blocks. Default: [1].
        slstm_backend (str): Backend for sLSTM. Default: "cuda".
        conv1d_kernel_size (int): Kernel size for conv1d layers. Default: 4.
        qkv_proj_blocksize (int): Block size for QKV projection. Default: 4.
        chunk_size (int): Size of chunks for processing. Default: 128.
        max_subseq_len (int): Maximum sequence length to process at once. Longer sequences will be processed in subsequences. Default: 10000.
        proj_factor (float): Projection factor for feedforward. Default: 1.3.
        act_fn (str): Activation function. Default: "gelu".
        bias_init (str): Bias initialization method. Default: "powerlaw_blockdependent".
        batch_first (bool): If True, input/output tensors are (batch, seq, feature). Default: False.
    """

    def __init__(
        self,
        input_size: int,
        hidden_size: int = 128,
        num_blocks: int = 7,
        num_heads: int = 4,
        slstm_at: List[int] = None,
        slstm_backend: str = "cuda",
        conv1d_kernel_size: int = 4,
        qkv_proj_blocksize: int = 4,
        chunk_size: int = 128,
        max_subseq_len: int = 10000,
        proj_factor: float = 1.3,
        act_fn: str = "gelu",
        bias_init: str = "powerlaw_blockdependent",
        batch_first: bool = False,
    ):
        super().__init__()
        self.input_size = input_size
        self.hidden_size = hidden_size
        self.num_blocks = num_blocks
        self.num_heads = num_heads
        self.slstm_at = slstm_at or [1]
        self.batch_first = batch_first
        self.chunk_size = chunk_size
        self.max_subseq_len = max_subseq_len
        
        # Ensure max_subseq_len is divisible by chunk_size
        if self.max_subseq_len % self.chunk_size != 0:
            self.max_subseq_len = ((self.max_subseq_len // self.chunk_size) + 1) * self.chunk_size
        
        self.input_projection: Optional[nn.Linear] = None
        if input_size != hidden_size:
            self.input_projection = nn.Linear(input_size, hidden_size)

        mlstm_config = mLSTMLayerConfig(
            conv1d_kernel_size=conv1d_kernel_size,
            qkv_proj_blocksize=qkv_proj_blocksize,
            num_heads=num_heads,
            chunk_size=chunk_size,
        )
        mlstm_block_config = mLSTMBlockConfig(mlstm=mlstm_config)

        slstm_config = sLSTMLayerConfig(
            backend=slstm_backend,
            num_heads=num_heads,
            conv1d_kernel_size=conv1d_kernel_size,
            bias_init=bias_init,
        )
        feedforward_config = FeedForwardConfig(
            proj_factor=proj_factor,
            act_fn=act_fn,
        )
        slstm_block_config = sLSTMBlockConfig(
            slstm=slstm_config,
            feedforward=feedforward_config,
        )

        config = xLSTMBlockStackConfig(
            mlstm_block=mlstm_block_config,
            slstm_block=slstm_block_config,
            num_blocks=num_blocks,
            embedding_dim=hidden_size,
            slstm_at=self.slstm_at,
        )
        self.xlstm_stack = xLSTMBlockStack(config)

    def _process_subsequence(
        self,
        x: torch.Tensor,
        state: Optional[Dict[str, Any]] = None,
        return_last_state: bool = True,
    ) -> Tuple[torch.Tensor, Optional[Dict[str, Any]]]:
        """
        Process a subsequence that fits within max_subseq_len.
        
        Args:
            x: Input tensor in (batch, seq, features) format
            state: Optional hidden state from previous call
            return_last_state: Whether to return the last state
            
        Returns:
            Tuple of (output, state)
        """
        batch_size, seq_len, input_dim = x.shape
        
        # Add padding if sequence length is not divisible by chunk_size
        pad_len = (self.chunk_size - (seq_len % self.chunk_size)) % self.chunk_size
        if pad_len > 0:
            padding = torch.zeros(batch_size, pad_len, input_dim, dtype=x.dtype, device=x.device)
            x = torch.cat([x, padding], dim=1)
            
        if self.input_projection is not None:
            x = self.input_projection(x)
            
        # Forward pass through xLSTM stack with state handling
        if return_last_state:
            y, new_state = self.xlstm_stack(x, state=state, return_last_state=True)
        else:
            y = self.xlstm_stack(x, state=state, return_last_state=False)
            new_state = None
            
        # Remove padding if it was added
        if pad_len > 0:
            y = y[:, :seq_len, :]
            
        return y, new_state

    def forward(
        self,
        x: torch.Tensor,
        state: Optional[Dict[str, Any]] = None,
        return_last_state: bool = True,
    ) -> Tuple[torch.Tensor, Optional[Dict[str, Any]]]:
        """
        Forward pass of the xLSTMModel.

        Args:
            x: Input tensor. Shape (seq_len, batch, input_size) if batch_first=False,
               or (batch, seq_len, input_size) if batch_first=True.
            state: Optional hidden state from a previous call. Default: None.
            return_last_state: Whether to return the last hidden state. Default: True.

        Returns:
            Tuple of (output, state) where:
              - output has the same batch dimension ordering as input
              - state is the hidden state that can be passed to subsequent calls
        """
        if not self.batch_first:
            x = x.transpose(0, 1)  # Convert to (batch, seq, features)
            
        batch_size, seq_len, input_dim = x.shape
        
        if input_dim != self.input_size:
            raise ValueError(f"Expected input feature dim {self.input_size}, got {input_dim}")

        if seq_len == 0:
            empty_output_shape = (batch_size, 0, self.hidden_size)
            output = torch.empty(empty_output_shape, dtype=x.dtype, device=x.device)
            return output if self.batch_first else output.transpose(0, 1), None
            
        # Process sequence in chunks if it's longer than max_subseq_len
        if seq_len > self.max_subseq_len:
            logger.warning(f"Sequence length {seq_len} is greater than max_subseq_len {self.max_subseq_len}, processing in chunks.")
            outputs = []
            current_state = state
            
            # Calculate number of chunks for progress bar
            num_chunks = (seq_len + self.max_subseq_len - 1) // self.max_subseq_len
            
            # Process subsequences of max_subseq_len with tqdm progress bar
            for start_idx in tqdm.tqdm(
                range(0, seq_len, self.max_subseq_len),
                total=num_chunks,
                desc="Processing sequence chunks",
                unit="chunk"
            ):
                end_idx = min(start_idx + self.max_subseq_len, seq_len)
                subsequence = x[:, start_idx:end_idx, :]
                
                # Process the subsequence
                subseq_output, current_state = self._process_subsequence(
                    subsequence,
                    state=current_state,
                    return_last_state=True  # Always get state for intermediate chunks
                )
                outputs.append(subseq_output)
            
            # Combine all outputs
            output = torch.cat(outputs, dim=1)
            final_state = current_state if return_last_state else None
        else:
            # Process the entire sequence at once if it's within max_subseq_len
            output, final_state = self._process_subsequence(
                x,
                state=state,
                return_last_state=return_last_state
            )
            
        if not self.batch_first:
            output = output.transpose(0, 1)
            
        return output, final_state


def build_compiled_xlstm_model(
    input_size: int,
    hidden_size: int = 128,
    num_blocks: int = 7,
    num_heads: int = 4,
    slstm_at: List[int] = None,
    slstm_backend: str = "cuda",
    conv1d_kernel_size: int = 4,
    qkv_proj_blocksize: int = 4,
    chunk_size: int = 128,
    max_subseq_len: int = 10000,
    proj_factor: float = 1.3,
    act_fn: str = "gelu",
    bias_init: str = "powerlaw_blockdependent",
    batch_first: bool = False,
    **compile_kwargs,
) -> nn.Module:
    """
    Helper function to build and compile a configurable xLSTMModel.

    Args:
        input_size: Dimensionality of input features.
        hidden_size: Hidden state dimensionality. Default: 128.
        num_blocks: Number of xLSTM blocks. Default: 7.
        num_heads: Number of attention heads. Default: 4.
        slstm_at: Positions of sLSTM blocks. Default: [1].
        slstm_backend: Backend for sLSTM. Default: "cuda".
        conv1d_kernel_size: Kernel size for conv1d layers. Default: 4.
        qkv_proj_blocksize: Block size for QKV projection. Default: 4.
        chunk_size: Size of chunks for processing. Default: 128.
        max_subseq_len: Maximum sequence length to process at once. Default: 10000.
        proj_factor: Projection factor for feedforward. Default: 1.3.
        act_fn: Activation function. Default: "gelu".
        bias_init: Bias initialization method. Default: "powerlaw_blockdependent".
        batch_first: Input/output tensor format. Default: False.
        **compile_kwargs: Keyword arguments for torch.compile.

    Returns:
        A torch.compile-wrapped xLSTMModel instance.
    """
    model = xLSTMModel(
        input_size=input_size,
        hidden_size=hidden_size,
        num_blocks=num_blocks,
        num_heads=num_heads,
        slstm_at=slstm_at,
        slstm_backend=slstm_backend,
        conv1d_kernel_size=conv1d_kernel_size,
        qkv_proj_blocksize=qkv_proj_blocksize,
        chunk_size=chunk_size,
        max_subseq_len=max_subseq_len,
        proj_factor=proj_factor,
        act_fn=act_fn,
        bias_init=bias_init,
        batch_first=batch_first,
    )
    
    if compile_kwargs:
         print(f"Compiling xLSTMModel with arguments: {compile_kwargs}")
    else:
        print("Compiling xLSTMModel with default torch.compile settings.")
        
    return torch.compile(model, **compile_kwargs) 