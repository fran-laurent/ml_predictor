"""Order-book branch spec: the ``lob`` block of a branch design.

Every encoder builder registered in ``LOB_ENCODERS`` must return a module that:
  1. has ``output_dim: int``;
  2. has ``forward(obs, state=None) -> (Tensor, Optional[Dict[str, Tensor]])``;
  3. maps a flat grid-ordered ``(..., S*L*K)`` input to ``(..., output_dim)``,
     keeping the leading dims;
  4. compiles with ``torch.jit.script``.

"""
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple, Union

import torch
from torch import nn

from .cnn_encoder import LobCnnParams, build_lob_cnn
from .lob_layout import LobLayout

# Encoder type -> (params class with ``from_config(dict)``, builder).
# Builder signature: (layout, params, hidden_activation, device) -> nn.Module.
LOB_ENCODERS: Dict[str, Tuple[Any, Callable[..., nn.Module]]] = {
    "cnn": (LobCnnParams, build_lob_cnn),
}

_LOB_KEYS = ("lob_layout", "encoder")


def _as_dict(cfg: Any, what: str) -> Dict[str, Any]:
    """Plain dict from a mapping (dict or OmegaConf DictConfig)."""
    if not hasattr(cfg, "items"):
        raise ValueError(f"{what} must be a mapping, got {type(cfg).__name__}")
    return dict(cfg.items())


@dataclass
class LobEncoderSpec:
    """The ``lob.encoder`` block: an encoder type and its validated params."""
    type: str
    params: Any  # instance of LOB_ENCODERS[type][0]

    @classmethod
    def from_config(cls, cfg: Any) -> Optional["LobEncoderSpec"]:
        """Build from the ``encoder`` mapping; ``None`` passes through."""
        if cfg is None or isinstance(cfg, LobEncoderSpec):
            return cfg
        cfg = _as_dict(cfg, "lob.encoder")
        if "type" not in cfg:
            raise ValueError(
                f"lob.encoder is missing required key 'type'; "
                f"available: {sorted(LOB_ENCODERS)}"
            )
        enc_type = str(cfg.pop("type"))
        if enc_type not in LOB_ENCODERS:
            raise ValueError(
                f"lob.encoder.type {enc_type!r} is unknown; "
                f"available: {sorted(LOB_ENCODERS)}"
            )
        params_cls, _ = LOB_ENCODERS[enc_type]
        return cls(type=enc_type, params=params_cls.from_config(cfg))

    def build(
        self,
        layout: LobLayout,
        hidden_activation: str,
        device: Union[str, int, torch.device],
    ) -> nn.Module:
        """Instantiate the encoder module for ``layout``."""
        _, builder = LOB_ENCODERS[self.type]
        return builder(layout, self.params, hidden_activation, device)


@dataclass
class LobBranchSpec:
    """The ``lob`` block: the grid layout and, optionally, its encoder."""
    layout: LobLayout
    encoder: Optional[LobEncoderSpec] = None

    @classmethod
    def from_config(cls, cfg: Any) -> Optional["LobBranchSpec"]:
        """Build from the branch's ``lob`` mapping; ``None`` passes through."""
        if cfg is None or isinstance(cfg, LobBranchSpec):
            return cfg
        cfg = _as_dict(cfg, "lob")
        unknown = sorted(set(cfg) - set(_LOB_KEYS))
        if unknown:
            raise ValueError(
                f"lob has unknown key(s) {unknown}; allowed: {list(_LOB_KEYS)}"
            )
        if cfg.get("lob_layout") is None:
            raise ValueError("lob is missing required key 'lob_layout'")
        return cls(
            layout=LobLayout.from_config(cfg["lob_layout"]),
            encoder=LobEncoderSpec.from_config(cfg.get("encoder")),
        )