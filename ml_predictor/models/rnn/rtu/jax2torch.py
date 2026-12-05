# https://gist.github.com/mattjj/e8b51074fed081d765d2f3ff90edf0e9

import torch
from torch.utils import dlpack as torch_dlpack
import os
os.environ["XLA_PYTHON_CLIENT_PREALLOCATE"] = "false"
import jax
from jax import dlpack as jax_dlpack
import jax.numpy as jnp
from jax.tree_util import tree_map

from inspect import signature
from functools import wraps, partial

def j2t(x_jax):
    jax.block_until_ready(x_jax)
    x_torch = torch_dlpack.from_dlpack(jax_dlpack.to_dlpack(x_jax))
    return x_torch

def t2j(x_torch):
    x_torch = x_torch.contiguous() # https://github.com/google/jax/issues/8082
    x_jax = jax_dlpack.from_dlpack(torch_dlpack.to_dlpack(x_torch))
    return x_jax

def tree_t2j(x_torch):
    return tree_map(lambda t: t2j(t) if isinstance(t, torch.Tensor) else t, x_torch)

def tree_j2t(x_jax):
    return tree_map(lambda t: j2t(t) if isinstance(t, jnp.ndarray) else t, x_jax)

def jax2torch(fn):
    def _vjp_creator_jit(*args_jax_inner):
        return jax.vjp(fn, *args_jax_inner)

    @wraps(fn)
    def inner(*args, **kwargs):
        class JaxFun(torch.autograd.Function):
            @staticmethod
            def forward(ctx, *args_torch):
                args_jax = tree_t2j(args_torch)
                # Call the JIT-compiled helper that returns (primal_output, vjp_function)
                y_jax_primals_out, vjp_fn = _vjp_creator_jit(*args_jax)
                ctx.fun_vjp = vjp_fn
                return tree_j2t(y_jax_primals_out)

            @staticmethod
            def backward(ctx, *grad_args_torch):
                # Ensure grad_args_torch is a tuple for consistent processing
                if not isinstance(grad_args_torch, tuple):
                    grad_args_torch = (grad_args_torch,)

                grad_args_jax = tree_t2j(grad_args_torch)

                grads_jax = ctx.fun_vjp(grad_args_jax) # grad_args_jax is a tuple if multiple outputs to fn_jit, or single if single output
                                                       # and ctx.fun_vjp expects cotangents structured like primal's output.

                if not isinstance(grads_jax, tuple):
                    grads_jax = (grads_jax,)

                # Filter out non-differentiable outputs (e.g. None for non-JAX array types)
                processed_grads_jax = tuple(g if isinstance(g, jnp.ndarray) else None for g in grads_jax)
                return tree_j2t(processed_grads_jax)

        sig = signature(fn)
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
        return JaxFun.apply(*bound.arguments.values())
    return inner