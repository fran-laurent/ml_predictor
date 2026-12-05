import torch
import torch.nn as nn
from typing import Optional, Tuple, Literal

# JAX imports
try:
    import jax
    import jax.numpy as jnp
    from jax.tree_util import tree_map # Already in jax2torch but good for clarity
    from .jax2torch import jax2torch, t2j, tree_t2j, tree_j2t
except ImportError:
    print("Failed to import JAX. Please ensure JAX is correctly installed and accessible.")


class LinearRTU(nn.Module):
    """
    Linear Recurrent Trace Unit with an interface matching torch.nn.LSTM
    (single layer, unidirectional).

    Args
    ----
    input_size   : int – dimensionality of each input time-step
    hidden_size  : int – # complex units (real+imag outputs = 2*hidden_size)
    batch_first  : bool – if True -> input is (B,T,D), else (T,B,D) like nn.LSTM
    activation   : nn.Module – applied to real & imag parts after recurrence.
                     For JAX modes ('jax_scan', 'jax_associative_scan'), 
                     the activation is applied in PyTorch after the JAX computation,
                     allowing any nn.Module.
    r_max        : float – max radius for initialization
    r_min        : float – min radius for initialization
    max_phase    : float – max phase for initialization
    scan_mode    : Literal['sequential', 'jax_scan', 'jax_associative_scan']
                     Specifies the implementation for the scan operation.
                     'sequential': PyTorch sequential loop.
                     'jax_scan': JAX lax.scan.
                     'jax_associative_scan': JAX lax.scan (currently not a true parallel associative_scan).
    """

    def __init__(
        self,
        input_size: int,
        hidden_size: int,
        *,
        batch_first: bool = False,
        activation: nn.Module = nn.SiLU(),
        r_max: float = 1.0,
        r_min: float = 0.0,
        max_phase: float = 6.28,
        scan_mode: Literal['sequential', 'jax_scan', 'jax_associative_scan'] = 'sequential',
    ):
        super().__init__()
        self.input_size = input_size
        self.hidden_size = hidden_size
        self.batch_first = batch_first
        self.activation = activation
        self.scan_mode = scan_mode
        

        u1 = torch.rand(hidden_size)
        inner = u1 * (r_max**2 - r_min**2) + r_min**2
        nu_log_init = torch.log(-0.5 * torch.log(inner.clamp(min=1e-12)))

        u2 = torch.rand(hidden_size)
        theta_log_init = torch.log(max_phase * u2.clamp(min=1e-12))

        self.nu_log    = nn.Parameter(nu_log_init)
        self.theta_log = nn.Parameter(theta_log_init)

        self.Wc1 = nn.Linear(input_size, hidden_size, bias=False)
        self.Wc2 = nn.Linear(input_size, hidden_size, bias=False)

        if self.scan_mode == 'jax_scan':
            self._jax_scan_impl = jax2torch(LinearRTU._static_core_jax_scan_computation)
        elif self.scan_mode == 'jax_associative_scan':
            self._jax_associative_scan_impl = jax2torch(LinearRTU._static_core_jax_associative_scan_computation)

    def _decode_params(self):
        r      = torch.exp(-torch.exp(self.nu_log))           # (0,1]
        theta  = torch.exp(self.theta_log)                    # (0,∞)
        g      = r * torch.cos(theta)
        phi    = r * torch.sin(theta)
        gamma  = torch.sqrt(torch.clamp(1.0 - r**2, min=1e-8)) # Clamp to small positive epsilon
        return g, phi, gamma

    def _step_function(self, hc1, hc2, u1_t, u2_t, g, phi, gamma):
        """Single step of the recurrent computation (PyTorch)"""
        hc1_new = g * hc1 - phi * hc2 + gamma * u1_t
        hc2_new = g * hc2 + phi * hc1 + gamma * u2_t
        
        y_t = torch.cat((self.activation(hc1_new),
                         self.activation(hc2_new)), dim=-1)
        
        return hc1_new, hc2_new, y_t
        
    @staticmethod
    def _static_core_jax_scan_computation(
        initial_hc1_b, initial_hc2_b,
        u1_bt, u2_bt,
        g_h, phi_h, gamma_h
    ):
        g_bh = g_h
        phi_bh = phi_h
        gamma_bh = gamma_h

        u1_tbh = jnp.transpose(u1_bt, (1, 0, 2))
        u2_tbh = jnp.transpose(u2_bt, (1, 0, 2))

        def scan_op_jax(carry, inputs_t):
            hc1_prev_b, hc2_prev_b = carry
            u1_t_b, u2_t_b = inputs_t

            hc1_new_b = g_bh * hc1_prev_b - phi_bh * hc2_prev_b + gamma_bh * u1_t_b
            hc2_new_b = g_bh * hc2_prev_b + phi_bh * hc1_prev_b + gamma_bh * u2_t_b
            
            return (hc1_new_b, hc2_new_b), (hc1_new_b, hc2_new_b)

        (final_hc1_b, final_hc2_b), (all_hc1_tb_h, all_hc2_tb_h) = jax.lax.scan(
            scan_op_jax,
            (initial_hc1_b, initial_hc2_b),
            (u1_tbh, u2_tbh)
        )
        
        all_hc1_bt_h = jnp.transpose(all_hc1_tb_h, (1, 0, 2))
        all_hc2_bt_h = jnp.transpose(all_hc2_tb_h, (1, 0, 2))
        
        return all_hc1_bt_h, all_hc2_bt_h, final_hc1_b, final_hc2_b

    @staticmethod
    def _static_core_jax_associative_scan_computation(
        initial_hc1_b, initial_hc2_b,
        u1_bt, u2_bt,
        g_h, phi_h, gamma_h
    ):
        B, T, H = u1_bt.shape

        # Prepare parameters for broadcasting
        g = g_h.reshape(1, 1, H)
        phi = phi_h.reshape(1, 1, H)
        gamma = gamma_h.reshape(1, 1, H)

        # Construct the per-timestep augmented transformation matrices M_t
        # M_t = [[g,   -phi,  gamma * u1_t],
        #        [phi,  g,    gamma * u2_t],
        #        [0,    0,    1           ]]
        
        zeros_bth = jnp.zeros((B, T, H))
        ones_bth = jnp.ones((B, T, H))

        row1_col1 = g * ones_bth
        row1_col2 = -phi * ones_bth
        row2_col1 = phi * ones_bth
        row2_col2 = g * ones_bth
        
        row1_col3 = gamma * u1_bt
        row2_col3 = gamma * u2_bt

        Mt_bth33 = jnp.stack([
            jnp.stack([row1_col1, row1_col2, row1_col3], axis=-1),
            jnp.stack([row2_col1, row2_col2, row2_col3], axis=-1),
            jnp.stack([zeros_bth, zeros_bth, ones_bth], axis=-1)
        ], axis=-2)

        # Transpose Mt to (T, B, H, 3, 3) for lax.associative_scan over axis=0
        Mt_tbh33 = jnp.transpose(Mt_bth33, (1, 0, 2, 3, 4))

        # Define the associative binary operator for the recurrence P_k = S_k @ S_{k-1} @ ... @ S_0
        # jax.lax.associative_scan computes y[k] = fn(y[k-1], elems[k]), with y[0]=elems[0].
        # If A = y[k-1] (cumulative S_{k-1} @ ... @ S_0) and B = elems[k] (current S_k),
        # we need fn(A,B) to be S_k @ A.
        def mat_mul_op(cumulative_transform_A, current_step_transform_B):
            # A is cumulative (e.g., S_{k-1} @ ... @ S_0)
            # B is current (e.g., S_k)
            # Result should be S_k @ (S_{k-1} @ ... @ S_0)
            return jnp.matmul(current_step_transform_B, cumulative_transform_A)

        # Perform the associative scan along the time axis (axis=0)
        # scanned_transforms_tbh33 will contain [S_0, S_1@S_0, S_2@S_1@S_0, ...]
        scanned_transforms_tbh33 = jax.lax.associative_scan(mat_mul_op, Mt_tbh33, axis=0)

        # Prepare initial augmented state h_aug_0 = [initial_hc1, initial_hc2, 1]^T
        h_aug_0_b_h_3_1 = jnp.stack([initial_hc1_b, initial_hc2_b, jnp.ones_like(initial_hc1_b)], axis=-1)[..., None]
        
        # Apply the scanned transforms P_t to the initial state h_aug_0
        # all_h_aug_tbh31 will be [P_0@h_aug_0, P_1@h_aug_0, ...]
        # P_t @ h_aug_0 = (S_t @ ... @ S_0) @ h_aug_0
        all_h_aug_tbh31 = jnp.matmul(scanned_transforms_tbh33, h_aug_0_b_h_3_1[jnp.newaxis, ...])
        
        # Extract hc1 and hc2 sequences
        all_hc1_tb_h = all_h_aug_tbh31[..., 0, 0]
        all_hc2_tb_h = all_h_aug_tbh31[..., 1, 0]

        # Transpose back to (B, T, H) for PyTorch convention
        all_hc1_bt_h = jnp.transpose(all_hc1_tb_h, (1, 0, 2))
        all_hc2_bt_h = jnp.transpose(all_hc2_tb_h, (1, 0, 2))
        
        # Final hidden states
        # If T=0, this part of the code won't be reached due to checks in the main forward pass,
        # or u1_bt will have T=0, leading to Mt_tbh33 being empty.
        # associative_scan on empty `elems` returns empty. Indexing `[:, -1, :]` would fail.
        # The T > 0 check here is a safeguard for direct calls or unexpected empty scans.
        final_hc1_b = all_hc1_bt_h[:, -1, :] if T > 0 else initial_hc1_b
        final_hc2_b = all_hc2_bt_h[:, -1, :] if T > 0 else initial_hc2_b
        
        return all_hc1_bt_h, all_hc2_bt_h, final_hc1_b, final_hc2_b

    def forward_sequential(
        self,
        x: torch.Tensor,
        hx: Optional[Tuple[torch.Tensor, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor]]:
        if self.batch_first:
            B, T, D = x.shape
            x_btd = x
        else:
            T, B, D = x.shape
            x_btd   = x.transpose(0, 1)

        g, phi, gamma = self._decode_params()

        if hx is None:
            hc1 = x_btd.new_zeros(B, self.hidden_size)
            hc2 = x_btd.new_zeros(B, self.hidden_size)
        else:
            h0, c0 = hx
            hc1 = h0.contiguous()
            hc2 = c0.contiguous()
            
        if T == 0:
            empty_y_shape = (B, 0, 2 * self.hidden_size) if self.batch_first else (0, B, 2 * self.hidden_size)
            empty_y = torch.empty(empty_y_shape, dtype=x.dtype, device=x.device)
            return empty_y, (hc1, hc2)

        u1 = self.Wc1(x_btd)
        u2 = self.Wc2(x_btd)

        y = torch.empty(B, T, 2 * self.hidden_size,
                        dtype=x.dtype, device=x.device)

        for t in range(T):
            hc1, hc2, y_t = self._step_function(hc1, hc2, u1[:, t], u2[:, t], g, phi, gamma)
            y[:, t] = y_t

        if self.batch_first:
            output = y
        else:
            output = y.transpose(0, 1)

        h_n = hc1
        c_n = hc2
        return output, (h_n, c_n)

    def forward_jax_scan(
        self,
        x: torch.Tensor,
        hx: Optional[Tuple[torch.Tensor, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor]]:

        if self.batch_first:
            B, T, D = x.shape
            x_btd = x
        else:
            T, B, D = x.shape
            x_btd = x.transpose(0, 1)

        if hx is None:
            hc1_initial_b = x_btd.new_zeros(B, self.hidden_size)
            hc2_initial_b = x_btd.new_zeros(B, self.hidden_size)
        else:
            hc1_initial_b, hc2_initial_b = hx[0].contiguous(), hx[1].contiguous()

        if T == 0:
            empty_y_shape = (B, 0, 2 * self.hidden_size) if self.batch_first else (0, B, 2 * self.hidden_size)
            empty_y = torch.empty(empty_y_shape, dtype=x.dtype, device=x.device)
            return empty_y, (hc1_initial_b, hc2_initial_b)

        g, phi, gamma = self._decode_params()
        
        u1_btd = self.Wc1(x_btd)
        u2_btd = self.Wc2(x_btd)

        all_hc1_bt_h, all_hc2_bt_h, final_hc1_b, final_hc2_b = self._jax_scan_impl(
            hc1_initial_b, hc2_initial_b, u1_btd, u2_btd, g, phi, gamma
        )
        
        y1_btd_h = self.activation(all_hc1_bt_h)
        y2_btd_h = self.activation(all_hc2_bt_h)

        y_btd_2h = torch.cat((y1_btd_h, y2_btd_h), dim=-1)
        
        if self.batch_first:
            output = y_btd_2h
        else:
            output = y_btd_2h.transpose(0, 1)
            
        return output, (final_hc1_b, final_hc2_b)

    def forward_jax_associative_scan(
        self,
        x: torch.Tensor,
        hx: Optional[Tuple[torch.Tensor, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor]]:
        # Note: The underlying JAX computation here uses lax.scan and is not a 
        # true parallel associative scan. This mode primarily serves as a placeholder
        # or for direct comparison with the jax_scan path if its specific JAX op 
        # (lax.associative_scan) were to be correctly implemented for this recurrence.

        if self.batch_first:
            B, T, D = x.shape
            x_btd = x
        else:
            T, B, D = x.shape
            x_btd = x.transpose(0, 1)

        if hx is None:
            hc1_initial_b = x_btd.new_zeros(B, self.hidden_size)
            hc2_initial_b = x_btd.new_zeros(B, self.hidden_size)
        else:
            hc1_initial_b, hc2_initial_b = hx[0].contiguous(), hx[1].contiguous()

        if T == 0:
            empty_y_shape = (B, 0, 2 * self.hidden_size) if self.batch_first else (0, B, 2 * self.hidden_size)
            empty_y = torch.empty(empty_y_shape, dtype=x.dtype, device=x.device)
            return empty_y, (hc1_initial_b, hc2_initial_b)

        g, phi, gamma = self._decode_params() 
        
        u1_btd = self.Wc1(x_btd)
        u2_btd = self.Wc2(x_btd)

        all_hc1_bt_h, all_hc2_bt_h, final_hc1_b, final_hc2_b = self._jax_associative_scan_impl(
            hc1_initial_b, hc2_initial_b, u1_btd, u2_btd, g, phi, gamma
        )
        
        y1_btd_h = self.activation(all_hc1_bt_h)
        y2_btd_h = self.activation(all_hc2_bt_h)

        y_btd_2h = torch.cat((y1_btd_h, y2_btd_h), dim=-1)
        
        if self.batch_first:
            output = y_btd_2h
        else:
            output = y_btd_2h.transpose(0, 1)
            
        return output, (final_hc1_b, final_hc2_b)

    def forward(
        self,
        x: torch.Tensor,
        hx: Optional[Tuple[torch.Tensor, torch.Tensor]] = None,
    ) -> Tuple[torch.Tensor, Tuple[torch.Tensor, torch.Tensor]]:
        """
        Main forward pass. Dispatches based on `self.scan_mode`.
        """
        if self.scan_mode == 'sequential':
            return self.forward_sequential(x, hx)
        elif self.scan_mode == 'jax_scan':
            return self.forward_jax_scan(x, hx)
        elif self.scan_mode == 'jax_associative_scan':
            return self.forward_jax_associative_scan(x, hx)
        else:
            raise ValueError(f"Unknown scan_mode: {self.scan_mode}")


def build_compiled_rtu(
    input_size: int,
    hidden_size: int,
    *,
    batch_first: bool = False,
    activation: nn.Module = nn.SiLU(),
    scan_mode: Literal['sequential', 'jax_scan', 'jax_associative_scan'] = 'sequential',
    **compile_kwargs,
) -> nn.Module:
    """
    Helper: returns a torch.compile-wrapped LinearRTU 
    """
    model = LinearRTU(input_size, hidden_size,
                      batch_first=batch_first,
                      activation=activation,
                      scan_mode=scan_mode)
    
    # JAX modes are already JIT-compiled internally via jax2torch.
    # Compiling them again with torch.compile might be redundant or have interactions.
    # For now, let's compile regardless, but this might need revisiting if issues arise.
    if 'jax' in scan_mode and compile_kwargs:
        print(f"Warning: Compiling LinearRTU with scan_mode='{scan_mode}' using torch.compile. "
              "The JAX core is already JIT-compiled. Interactions are possible.")
              
    return torch.compile(model, **compile_kwargs)
