"""First-layer branch bank.

Splits the flattened observation into per-branch feature groups and runs each
group through its own encoder (FFN, or GRU/LSTM when ``branch_type`` is
recurrent), concatenating the outputs. A branch whose design sets
``lob.encoder`` runs that encoder instead, whatever ``branch_type`` is (see
``lob_spec.py``).

Branch indices are stored as a padded 2D buffer (``_branch_indices``) plus a
length vector (``_branch_sizes``) — the TorchScript-friendly ragged encoding.

"""

from typing import Any, Dict, List, Optional, Tuple, Union

import logging

import numpy as np
import torch
from torch import nn

from ..symbol_embedding import SymbolOneHotEmbedder
from ..ffn import FFNEncoder
from ..rnn import make_rnn_encoder
from ..normalization import make_normalization
from .lob_spec import LobBranchSpec
from .pairwise_diff import PairwiseDiff


class RecurrentBranch(nn.Module):
    """A GRU/LSTM branch unit that honours the branch's ``normalization``.

    ``make_rnn_encoder`` takes no normalization argument, so a ``gru``/``lstm``
    branch silently dropped whatever ``normalization`` its design specified —
    only the FFN path ever received it. Wrapping keeps ``rnn.py`` untouched and
    matches ``FFNEncoder``'s calling contract, so the branch loop stays uniform.

    ``FFNEncoder`` normalizes after each Linear and before the activation; the
    closest analogue for a recurrent unit is post-recurrence, which is also the
    conventional placement.
    """

    def __init__(
        self,
        rnn_type: str,
        input_dim: int,
        hidden_sizes: List[int],
        nn_normalization: str,
        normalize_input: bool,
        device: Union[str, int, torch.device],
    ):
        super().__init__()
        self.input_norm = (
            make_normalization(nn_normalization, input_dim, has_parameters=False)
            if normalize_input else nn.Identity()
        )
        self.rnn = make_rnn_encoder(rnn_type, input_dim, hidden_sizes, device)
        self.output_norm = make_normalization(nn_normalization, self.rnn.output_dim)
        self.output_dim: int = self.rnn.output_dim

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
        out, new_state = self.rnn(self.input_norm(obs), state)
        return self.output_norm(out), new_state


class BranchStack(nn.Module):
    def __init__(
        self,
        branch_mapping,
        branch_type: str,
        branch_size_factor: float,
        dropout: Optional[Any],
        hidden_activation: str,
        device: Union[str, int, torch.device],
        symbol_encoding: str,
        symbol_embedding_dim: int,
        sequence_output: bool = False,
    ):
        super().__init__()
        self._branch_type = branch_type
        # False: collapse time, one vector per observation.
        # True (supervised): preserve (B, T, .) end to end.
        self._sequence_output = sequence_output
        self.indicator_dim = branch_mapping.static_states_dim

        # Padded branch-index table (ragged -> rectangular + sizes vector).
        num_branches = branch_mapping.num_branches
        all_indices = branch_mapping.branch_indices
        max_branch_size = max(len(idx) for idx in all_indices)
        padded = torch.zeros(num_branches, max_branch_size, dtype=torch.long)
        sizes = torch.zeros(num_branches, dtype=torch.long)
        for i, indices in enumerate(all_indices):
            padded[i, :len(indices)] = torch.tensor(indices, dtype=torch.long)
            sizes[i] = len(indices)
        self.register_buffer('_branch_indices', padded, persistent=True)
        self.register_buffer('_branch_sizes', sizes, persistent=True)

        # Pairwise-diff preprocessing (per branch); returns effective input dims.
        self.pairwise = PairwiseDiff(branch_mapping, num_branches)
        effective_input_dims = list(self.pairwise.effective_input_dims)

        # Optional symbol embedding on the branch owning the symbol one-hot.
        # Mutates effective_input_dims[symbol_branch] so the encoder is sized right.
        self.symbol_embedder: Optional[SymbolOneHotEmbedder] = None
        self._symbol_branch_index: int = -1
        if (
            symbol_encoding == "embedding"
            and int(symbol_embedding_dim) > 0
        ):
            self._build_symbol_embedder( # detect where symbol is and instantiate the embedder 
                branch_mapping, effective_input_dims, int(symbol_embedding_dim), device
            )

        # Per-branch hidden sizes from per-branch factor (fallback to global).
        min_branch_out = 2
        per_branch_factors = branch_mapping.branch_size_factors
        branch_hidden_sizes = [
            [max(min_branch_out, int(np.ceil(
                (per_branch_factors[i] or branch_size_factor) * d
            ))) if d > 1 else 1]
            for i, d in enumerate(effective_input_dims)
        ]

        self.branch_layers, branch_output_dims = self._build_branch_layers(
            branch_type=branch_type,
            branch_input_dims=effective_input_dims,
            branch_hidden_sizes=branch_hidden_sizes,
            normalize_input_flags=branch_mapping.normalize_input_flags,
            branch_normalizations=branch_mapping.branch_normalizations,
            dropout=dropout,
            hidden_activation=hidden_activation,
            device=device,
            branch_names=branch_mapping.branch_names,
            lob_specs=branch_mapping.branch_lob_specs,
        )

        # Per-branch L2 overrides + names, parallel to branch_layers.
        self._branch_l2_factors: List[Optional[float]] = list(
            branch_mapping.branch_l2_factors)
        self._branch_names_list: List[str] = list(branch_mapping.branch_names)

        self.branch_output_dims = branch_output_dims
        self.output_dim = sum(branch_output_dims)

        self.branch_name_to_slice = self._build_branch_name_to_slice(
            branch_names=branch_mapping.branch_names,
            branch_output_dims=branch_output_dims,
        )
        self.branch_names: List[str] = list(branch_mapping.branch_names)

        logging.info(
            f"Branched encoder: {sum(branch_mapping.branch_input_dims)} inputs, "
            f"{num_branches} branches, type={branch_type}, "
            f"branch_output_dims={dict(zip(self.branch_names, branch_output_dims))}, "
            f"branch_normalizations="
            f"{dict(zip(self.branch_names, branch_mapping.branch_normalizations))}, "
            f"output_dim={self.output_dim}"
        )

    @torch.jit.ignore
    def _build_branch_name_to_slice(
        self,
        branch_names: List[str],
        branch_output_dims: List[int],
    ) -> Dict[str, Tuple[int, int]]:
        """Map each branch name to its (start, end) slice in the concatenated outputs."""
        name_to_slice: Dict[str, Tuple[int, int]] = {}
        offset = 0
        for name, dim in zip(branch_names, branch_output_dims):
            name_to_slice[name] = (offset, offset + dim)
            offset += dim
        return name_to_slice

    @torch.jit.ignore
    def _build_branch_layers(
        self,
        branch_type: str,
        branch_input_dims: List[int],
        branch_hidden_sizes: List[List[int]],
        normalize_input_flags: List[bool],
        branch_normalizations: List[str],
        dropout: Optional[Any],
        hidden_activation: str,
        device: Union[str, int, torch.device],
        branch_names: List[str],
        lob_specs: List[Optional[LobBranchSpec]],
    ) -> Tuple[nn.ModuleList, List[int]]:
        """Build one encoder per branch: the branch's lob encoder when its design
        sets ``lob.encoder``, otherwise FFN or GRU/LSTM per ``branch_type``.

        The in-network normalization (applied after each Linear, before the
        activation) is per branch: ``branch_normalizations[i]`` comes from the
        branch design and is ``"none"`` when the branch does not set one.

        Returns the ``ModuleList`` of branch encoders and their output dims
        (parallel to ``branch_input_dims``).
        """
        layers = nn.ModuleList()
        output_dims: List[int] = []
        for i, branch_dim in enumerate(branch_input_dims):
            spec = lob_specs[i]
            if spec is not None and spec.encoder is not None:
                # Replaces the FFN/RNN whatever branch_type is; its size comes
                # from its own params, so branch_hidden_sizes[i] is unused.
                encoder = spec.encoder.build(spec.layout, hidden_activation, device)
                logging.info(
                    f"Branch [{branch_names[i]}]: lob encoder '{spec.encoder.type}' "
                    f"{spec.layout.shape} -> {encoder.output_dim} "
                    "(branch_size_factor ignored)"
                )
            elif branch_type == 'ffn':
                encoder = FFNEncoder(
                    input_dim=branch_dim,
                    hidden_sizes=branch_hidden_sizes[i],
                    dropout=dropout[:1] if dropout else None,
                    nn_normalization=branch_normalizations[i],
                    hidden_activation=hidden_activation,
                    device=device,
                    normalize_input=normalize_input_flags[i],
                )
            elif branch_type in ('gru', 'lstm'):
                encoder = RecurrentBranch(
                    rnn_type=branch_type,
                    input_dim=branch_dim,
                    hidden_sizes=branch_hidden_sizes[i],
                    nn_normalization=branch_normalizations[i],
                    normalize_input=normalize_input_flags[i],
                    device=device,
                )
            else:
                raise ValueError(f"Invalid branch_type: {branch_type}")
            output_dims.append(encoder.output_dim)
            layers.append(encoder)
        return layers, output_dims

    @torch.jit.ignore
    def _build_symbol_embedder(
        self,
        branch_mapping,
        effective_input_dims: List[int],
        symbol_embedding_dim: int,
        device: Union[str, int, torch.device],
    ) -> None:
        """Locate the branch owning the symbol one-hot and build its embedder."""
        symbol_branch, symbol_positions = branch_mapping.symbol_branch()
        if symbol_branch < 0:
            # No symbol columns in any branch (legacy mode handles it in the
            # AgentStateEncoder instead). Leave branches untouched.
            return

        num_symbols = len(symbol_positions)
        branch_size = len(branch_mapping.branch_base_names[symbol_branch])
        nonsymbol_positions = [
            k for k in range(branch_size) if k not in symbol_positions
        ]
        self.symbol_embedder = SymbolOneHotEmbedder(
            num_classes=num_symbols,
            embedding_dim=symbol_embedding_dim,
            symbol_positions=symbol_positions,
            nonsymbol_positions=nonsymbol_positions,
            device=device,
        )
        self._symbol_branch_index = int(symbol_branch)
        effective_input_dims[symbol_branch] = (
            branch_size - num_symbols + symbol_embedding_dim
        )
        logging.info(
            f"Symbol embedding: branch "
            f"'{branch_mapping.branch_names[symbol_branch]}', "
            f"{num_symbols} classes -> dim {symbol_embedding_dim}"
        )

    @torch.jit.ignore
    def branch_l2_param_groups(self) -> List[Dict[str, Any]]:
        """Optimizer param groups for branches that set a per-branch L2 override."""
        groups: List[Dict[str, Any]] = []
        # Iterate with zip (not integer indexing): TorchScript only allows
        # ModuleList indexing with integer literals.
        for layer, wd, name in zip(
            self.branch_layers, self._branch_l2_factors, self._branch_names_list,
        ):
            if wd is None:
                continue
            params = list(layer.parameters())
            if not params:
                continue
            groups.append({
                "branch_name": name,
                "params": params,
                "weight_decay": float(wd),
            })
        return groups

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]],
    ) -> Tuple[torch.Tensor, Optional[Dict[str, torch.Tensor]]]:
        if self._branch_type == 'ffn':
            return self._forward_ffn(obs), state
        return self._forward_rnn(obs, state)

    def _forward_ffn(self, obs: torch.Tensor) -> torch.Tensor:
        # Non-sequence mode keeps the historical flatten (any leading dims fold into features).
        # Sequence mode keeps (B, T, F) and gathers on the feature axis instead.
        if self._sequence_output:
            obs_flat = obs
        else:
            obs_flat = obs.view(obs.shape[0], -1)

        branch_outs: List[torch.Tensor] = []
        for i, layer in enumerate(self.branch_layers):
            sz = int(self._branch_sizes[i].item())
            idx = self._branch_indices[i, :sz]
            
            # index_select(-1) == obs_flat[:, idx] for 2-D, and is rank-generic.
            branch_input = obs_flat.index_select(-1, idx)
            branch_input = self.pairwise(branch_input, i)
            # Symbol embedding: swap the one-hot block for a learned lookup.
            if i == self._symbol_branch_index and self.symbol_embedder is not None:
                branch_input = self.symbol_embedder(branch_input)
            out, _ = layer(branch_input)
            branch_outs.append(out)
        return torch.cat(branch_outs, dim=-1)

    def _forward_rnn(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]],
    ) -> Tuple[torch.Tensor, Optional[Dict[str, torch.Tensor]]]:
        if len(obs.shape) == 2:
            obs_3d = obs.unsqueeze(1)  # (batch, 1, features)
        else:
            obs_3d = obs  # (batch, seq_len, features)
        branch_outs: List[torch.Tensor] = []
        new_state: Dict[str, torch.Tensor] = {} if state is None else dict(state)
        for i, layer in enumerate(self.branch_layers):
            sz = int(self._branch_sizes[i].item())
            idx = self._branch_indices[i, :sz]
            branch_input = obs_3d[:, :, idx]
            branch_input = self.pairwise(branch_input, i)
            # Symbol embedding: swap the one-hot block for a learned lookup.
            if i == self._symbol_branch_index and self.symbol_embedder is not None:
                branch_input = self.symbol_embedder(branch_input)
            # Extract per-branch state (prefixed keys)
            prefix = "branch_" + str(i) + "_"
            branch_state: Dict[str, torch.Tensor] = {}
            if state is not None:
                for k, v in state.items():
                    if k[:len(prefix)] == prefix:
                        branch_state[k[len(prefix):]] = v
            # A lob encoder (e.g. the CNN) has no memory: it gets None and gives
            # None back, so it adds no state and has no recurrence of its own.
            out, b_state = layer(
                branch_input,
                branch_state if len(branch_state) > 0 else None,
            )
            if b_state is not None:
                for k, v in b_state.items():
                    new_state["branch_" + str(i) + "_" + k] = v
            if self._sequence_output:
                branch_outs.append(out)              # (B, T, H_i)
            else:
                branch_outs.append(out[:, -1, :])    # last timestep
        encoded = torch.cat(branch_outs, dim=-1)
        return encoded, new_state
