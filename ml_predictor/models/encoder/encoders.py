from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import torch
from torch import nn

from .rnn import _BaseRnnEncoder, make_rnn_encoder
from .normalization import make_normalization
from .ffn import FFNEncoder
from .branch.branch_stack import BranchStack
from .feature_modulation import FiLM
from .branch.second_layer import HiddenLayerBranches


def _assert_sequence_safe_normalization(
    sequence_output: bool, nn_normalization: str, branch_mapping,
) -> None:
    """Reject batch normalization in sequence mode.

    ``BatchNorm1d`` is not rank-safe over ``(B, T, F)`` — it reads dim 1 as
    channels. The obvious workaround, folding time into the batch, is worse
    than broken: batch statistics would then pool over all timesteps, so
    information from ``t+1..T`` reaches the prediction at ``t``. For
    per-timestep supervised targets that is label leakage, so this is refused
    rather than warned about.
    """
    if not sequence_output:
        return
    offenders: List[str] = []
    if nn_normalization.startswith("batch"):
        offenders.append(f"nn_normalization={nn_normalization!r}")
    names = list(getattr(branch_mapping, "branch_names", []))
    norms = list(getattr(branch_mapping, "branch_normalizations", []))
    for name, norm in zip(names, norms):
        if str(norm).startswith("batch"):
            offenders.append(f"branch {name!r} normalization={norm!r}")
    if offenders:
        raise ValueError(
            "batch normalization is not supported with sequence_output=True "
            "(it pools statistics across timesteps, leaking future into past): "
            + "; ".join(offenders)
            + ". Use 'layer_norm', 'center' or 'none'."
        )


class Encoder(nn.Module):
    """Branched feature encoder composed of independent building blocks.

    Pipeline (branched-only): optional layer-1 FiLM on the raw obs ->
    :class:`BranchStack` -> optional :class:`HiddenLayerBranches` grouping ->
    optional layer-2 FiLM on the branch outputs -> optional shared RNN ->
    optional shared FFN, this output is purely market-side(no dynamic state)

    The whole module is TorchScript-scripted at checkpoint-save time; each block
    is an independently-scriptable ``nn.Module``.
    """

    def __init__(
        self,
        rnn_cfgs: Optional[Dict[str, Any]] = None,
        ffn_hidden_sizes: Optional[Sequence[int]] = None,
        dropout: Optional[Sequence[float]] = None,
        nn_normalization: str = "none",
        hidden_activation: str = "relu",
        device: Union[str, int, torch.device] = "cpu",
        branch_mapping: Optional[Any] = None,
        branch_size_factor: float = 2.0,
        branch_type: str = "ffn",
        feature_modulation: bool = False,
        feature_modulation_layer: int = 2,
        feature_modulation_hidden_size: int = 16,
        feature_modulation_use_beta: bool = True,
        symbol_encoding: str = "onehot",
        symbol_embedding_dim: int = 0,
        sequence_output: bool = False,
    ):
        super().__init__()
        assert branch_mapping is not None, \
            "Encoder is branched-only; a branch_mapping is required."
        _assert_sequence_safe_normalization(
            sequence_output, nn_normalization, branch_mapping)

        self._feature_modulation = feature_modulation
        self._feature_modulation_layer = feature_modulation_layer
        # False: the encoder reduces a window to one vector per observation.
        # True (supervised): (B, T, F) -> (B, T, output_dim), one row per timestep.
        self._sequence_output = sequence_output

        # First layer: per-branch encoders (owns pairwise diff + symbol embedding).
        self.branches = BranchStack(
            branch_mapping, branch_type, branch_size_factor, dropout,
            hidden_activation, device,
            symbol_encoding, symbol_embedding_dim,
            sequence_output,
        )
        concat_dim = self.branches.output_dim

        # LayerNorm applied before layer-2 FiLM (no learnable params).
        self._pre_film_norm = make_normalization(
            name="layer_norm", num_features=concat_dim, has_parameters=False)

        # Optional FiLM feature modulation (layer 1 on obs, or layer 2 on outputs).
        self.film: Optional[FiLM] = None
        if feature_modulation:
            self.film = FiLM(
                branch_mapping, feature_modulation_layer,
                feature_modulation_hidden_size, self.branches.indicator_dim,
                self.branches.branch_output_dims, self.branches.branch_name_to_slice,
                use_beta=feature_modulation_use_beta,
            )

        # Optional second-layer branch grouping.
        self.second_layer: Optional[HiddenLayerBranches] = None
        hl_configs = branch_mapping._branch_config.second_layer_branches
        if len(hl_configs) > 0:
            self.second_layer = HiddenLayerBranches(
                hl_configs, self.branches.branch_names,
                self.branches.branch_name_to_slice, branch_size_factor, dropout,
                nn_normalization, hidden_activation, device,
            )
            after_hl_dim = self.second_layer.output_dim
        else:
            after_hl_dim = concat_dim

        # Optional shared RNN over the concatenated branch outputs. The
        # annotation is the scripted (lstm/gru) type; 'xlstm' also lands here
        # but makes the Encoder non-scriptable (supervised-only, see xlstm_rnn.py).
        self.rnn: Optional[_BaseRnnEncoder] = None
        if rnn_cfgs and rnn_cfgs.get('rnn_type'):
            self.rnn = make_rnn_encoder(
                rnn_cfgs['rnn_type'], after_hl_dim, rnn_cfgs['hidden_size'], device,
                xlstm_cfg=rnn_cfgs.get('xlstm_cfg'),
            )
            ffn_input = self.rnn.output_dim
        else:
            ffn_input = after_hl_dim

        # Optional shared FFN.
        self.ffn: Optional[FFNEncoder] = None
        if ffn_hidden_sizes:
            self.ffn = FFNEncoder(
                input_dim=ffn_input, hidden_sizes=ffn_hidden_sizes, dropout=dropout,
                nn_normalization=nn_normalization, hidden_activation=hidden_activation,
                device=device,
                normalize_input=False,
            )
            self._output_dim = self.ffn.output_dim
        else:
            self._output_dim = ffn_input

    @property
    def output_dim(self) -> int:
        return self._output_dim

    def forward(
        self,
        obs: torch.Tensor,
        state: Optional[Dict[str, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Optional[Dict[str, torch.Tensor]]]:
        if not isinstance(obs, torch.Tensor):
            obs = torch.tensor(obs, dtype=torch.float)

        # Layer-1 FiLM: modulate the alpha portion of the raw obs.
        film = self.film
        if film is not None and self._feature_modulation_layer == 1:
            obs = film.modulate_input(obs)

        encoded, state = self.branches(obs, state)

        second_layer = self.second_layer
        if second_layer is not None:
            encoded = second_layer(encoded)

        # Layer-2 FiLM: modulate the (normalized) branch outputs.
        if film is not None and self._feature_modulation_layer == 2:
            encoded = self._pre_film_norm(encoded)
            encoded = film.modulate_encoded(encoded)

        # Shared RNN over concatenated branch outputs (optional).
        rnn = self.rnn
        if rnn is not None:
            encoded, rnn_state = rnn(encoded, state)
            # Merge, do not replace: the RNN returns only its own hidden_i /
            # cell_i keys, so assigning it to `state` would drop the
            # branch_{i}_* entries BranchStack produced for recurrent branches.
            merged: Dict[str, torch.Tensor] = {}
            if state is not None:
                for k, v in state.items():
                    merged[k] = v
            for k, v in rnn_state.items():
                merged[k] = v
            state = merged
            if not self._sequence_output:
                encoded = encoded[:, -1, :]  # take last timestep

        # Shared FFN layers (optional).
        ffn = self.ffn
        if ffn is not None:
            encoded, _ = ffn(encoded)

        return encoded, state

    # ---- external-only API (not part of the scripted forward) ----

    @torch.jit.ignore
    def branch_l2_param_groups(self) -> List[Dict[str, Any]]:
        """Optimizer param groups for branches with a per-branch L2 override."""
        return self.branches.branch_l2_param_groups()

    @torch.jit.ignore
    def freeze_film(self) -> None:
        """Disable FiLM modulation and freeze its parameters (no-op without FiLM)."""
        if self.film is not None:
            self.film.freeze()

    @torch.jit.ignore
    def unfreeze_film(self) -> None:
        """Enable FiLM modulation and unfreeze its parameters (no-op without FiLM)."""
        if self.film is not None:
            self.film.unfreeze()

    @torch.jit.ignore
    def is_film_active(self) -> bool:
        # No FiLM -> report active so warm-up unfreeze logic no-ops.
        if self.film is not None:
            return self.film.is_active()
        return True
