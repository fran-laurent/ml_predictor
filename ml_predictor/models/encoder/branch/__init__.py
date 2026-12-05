"""Branch-specific parts of the encoder.

Alphas are routed by name-prefix into independent sub-networks (branches),
declared in ``../encoder_config/branch_design.yaml`` and compiled to index
buffers by ``BranchMapping``. Modules:

- ``branched``: ``BranchedEncoder``, the ``BaseEncoder`` adapter (``model_type: branched``)
- ``branch_mapping``: branch config dataclasses and column routing
- ``branch_stack``: the per-branch sub-networks
- ``second_layer``: second-layer branch groups
- ``pairwise_diff``: per-branch pairwise-difference preprocessing
- ``lob_layout``: per-branch LOB grid layout
- ``lob_spec``: the ``lob`` block of a branch design and the LOB encoder registry
- ``cnn_encoder``: the CNN LOB encoder

**Python 3.8 constraint.** This package is imported from Python 3.8, which
executes this file on the way in: keep it parseable under 3.8 and free of
module-level imports.
"""
