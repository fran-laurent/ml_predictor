import sys
import os
import time

# Add the project root to the Python path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import torch
import torch.nn as nn
from ml_predictor.models.rnn.rtu.linear_rtu import LinearRTU

def run_rtu_comparison_test(scan_mode_to_test, base_scan_mode='sequential'):
    # --- Configuration ---
    input_size = 64
    hidden_size = 128
    T = 100
    B = 4
    batch_first = True

    # Latency measurement config
    num_warmup_runs = 5
    num_timing_runs = 20

    # Tolerances for comparison
    atol = 1e-4
    rtol = 1e-3

    print(f"\n--- Testing RTU Equivalence: '{scan_mode_to_test}' vs '{base_scan_mode}' ---")
    print(f"Config: B={B}, T={T}, D_in={input_size}, H={hidden_size}, batch_first={batch_first}")
    print(f"Tolerances: atol={atol}, rtol={rtol}\n")

    # --- Create model instances ---
    activation_fn = nn.SiLU()

    # Base model
    model_base = LinearRTU(input_size, hidden_size, batch_first=batch_first,
                            activation=activation_fn, scan_mode=base_scan_mode)
    model_base.train()

    # Model to test
    model_test = LinearRTU(input_size, hidden_size, batch_first=batch_first,
                           activation=activation_fn, scan_mode=scan_mode_to_test)
    model_test.load_state_dict(model_base.state_dict())
    model_test.train()

    # --- Create dummy input data ---
    if batch_first:
        dummy_x = torch.randn(B, T, input_size, dtype=torch.float32)
    else:
        dummy_x = torch.randn(T, B, input_size, dtype=torch.float32)

    device = dummy_x.device

    hx_initial = None
    if T > 0:
        h_initial = torch.randn(B, hidden_size, dtype=dummy_x.dtype, device=dummy_x.device)
        c_initial = torch.randn(B, hidden_size, dtype=dummy_x.dtype, device=dummy_x.device)
        hx_initial = (h_initial, c_initial)
    elif T == 0:
        h_initial = torch.zeros(B, hidden_size, dtype=dummy_x.dtype, device=dummy_x.device)
        c_initial = torch.zeros(B, hidden_size, dtype=dummy_x.dtype, device=dummy_x.device)
        hx_initial = (h_initial, c_initial)

    # --- Warmup and Latency Measurement for Base Model ---
    print(f"Warming up base model ('{base_scan_mode}')...")
    for _ in range(num_warmup_runs):
        with torch.no_grad():
            _ = model_base(dummy_x.clone(), hx=hx_initial)
    if device.type == 'cuda':
        torch.cuda.synchronize()

    print(f"Measuring latency for base model ('{base_scan_mode}')...")
    base_latencies = []
    for _ in range(num_timing_runs):
        with torch.no_grad():
            start_time = time.perf_counter()
            output_base, (h_n_base, c_n_base) = model_base(dummy_x.clone(), hx=hx_initial)
            if device.type == 'cuda':
                torch.cuda.synchronize()
            end_time = time.perf_counter()
            base_latencies.append(end_time - start_time)

    avg_base_latency_ms = (sum(base_latencies) / num_timing_runs) * 1000
    print(f"Average latency for base model ('{base_scan_mode}'): {avg_base_latency_ms:.3f} ms")


    # --- Warmup and Latency Measurement for Test Model ---
    print(f"Warming up test model ('{scan_mode_to_test}')...")
    for _ in range(num_warmup_runs):
        with torch.no_grad():
            _ = model_test(dummy_x.clone(), hx=hx_initial)
    if device.type == 'cuda':
        torch.cuda.synchronize()

    print(f"Measuring latency for test model ('{scan_mode_to_test}')...")
    test_latencies = []
    for _ in range(num_timing_runs):
        with torch.no_grad():
            start_time = time.perf_counter()
            output_test, (h_n_test, c_n_test) = model_test(dummy_x.clone(), hx=hx_initial)
            if device.type == 'cuda':
                torch.cuda.synchronize()
            end_time = time.perf_counter()
            test_latencies.append(end_time - start_time)

    avg_test_latency_ms = (sum(test_latencies) / num_timing_runs) * 1000
    print(f"Average latency for test model ('{scan_mode_to_test}'): {avg_test_latency_ms:.3f} ms")

    # --- Run base version ---
    output_base, (h_n_base, c_n_base) = (None, (None,None))
    try:
        # Enable gradients for gradient testing
        dummy_x_base = dummy_x.clone().requires_grad_(True)
        output_base, (h_n_base, c_n_base) = model_base(dummy_x_base, hx=hx_initial)
    except Exception as e:
        print(f"ERROR in base ('{base_scan_mode}') forward pass (post-timing): {e}")
        return False

    # --- Run test version ---
    output_test, (h_n_test, c_n_test) = (None, (None,None))
    try:
        # Enable gradients for gradient testing
        dummy_x_test = dummy_x.clone().requires_grad_(True)
        output_test, (h_n_test, c_n_test) = model_test(dummy_x_test, hx=hx_initial)
    except Exception as e:
        print(f"ERROR in test ('{scan_mode_to_test}') forward pass (post-timing): {e}")
        return False

    # --- Compare outputs ---
    all_tests_passed = True
    print(f"Comparing main outputs ('{base_scan_mode}' vs '{scan_mode_to_test}'):")
    if output_base.shape != output_test.shape:
        print(f"  Shape MISMATCH: Base={output_base.shape}, Test={output_test.shape}")
        all_tests_passed = False
    else:
        print(f"  Shape match: {output_base.shape}")
        output_test_cmp = output_test.to(output_base.dtype)
        all_close_output = torch.allclose(output_base, output_test_cmp, atol=atol, rtol=rtol)
        print(f"  All close (atol={atol}, rtol={rtol}): {all_close_output}")
        if not all_close_output:
            all_tests_passed = False
            abs_diff = torch.abs(output_base - output_test_cmp)
            max_abs_diff = torch.max(abs_diff)
            mean_abs_diff = torch.mean(abs_diff)
            print(f"  Max absolute difference: {max_abs_diff}")
            print(f"  Mean absolute difference: {mean_abs_diff}")

    if T > 0:
        print(f"\nComparing final hidden states h_n ('{base_scan_mode}' vs '{scan_mode_to_test}'):")
        if h_n_base.shape != h_n_test.shape:
            print(f"  Shape MISMATCH: Base={h_n_base.shape}, Test={h_n_test.shape}")
            all_tests_passed = False
        else:
            print(f"  Shape match: {h_n_base.shape}")
            h_n_test_cmp = h_n_test.to(h_n_base.dtype)
            all_close_hn = torch.allclose(h_n_base, h_n_test_cmp, atol=atol, rtol=rtol)
            print(f"  All close (atol={atol}, rtol={rtol}): {all_close_hn}")
            if not all_close_hn:
                all_tests_passed = False
                print(f"  Max absolute difference H_N: {torch.max(torch.abs(h_n_base - h_n_test_cmp))}")

        print(f"\nComparing final cell states c_n ('{base_scan_mode}' vs '{scan_mode_to_test}'):")
        if c_n_base.shape != c_n_test.shape:
            print(f"  Shape MISMATCH: Base={c_n_base.shape}, Test={c_n_test.shape}")
            all_tests_passed = False
        else:
            print(f"  Shape match: {c_n_base.shape}")
            c_n_test_cmp = c_n_test.to(c_n_base.dtype)
            all_close_cn = torch.allclose(c_n_base, c_n_test_cmp, atol=atol, rtol=rtol)
            print(f"  All close (atol={atol}, rtol={rtol}): {all_close_cn}")
            if not all_close_cn:
                all_tests_passed = False
                print(f"  Max absolute difference C_N: {torch.max(torch.abs(c_n_base - c_n_test_cmp))}")
    else: # T == 0
        print("\nSkipping h_n, c_n comparison for T=0 (they are initial/derived states).")
        if h_n_base.shape != h_n_test.shape or c_n_base.shape != c_n_test.shape:
            print(f"  State shape MISMATCH at T=0: h_base={h_n_base.shape},h_test={h_n_test.shape} | c_base={c_n_base.shape},c_test={c_n_test.shape}")
            all_tests_passed = False
        else:
            print(f"  State shapes match at T=0: h={h_n_base.shape}, c={c_n_base.shape}")

    # --- Test Gradients ---
    print(f"\nTesting gradients ('{base_scan_mode}' vs '{scan_mode_to_test}'):")
    try:
        # Create a simple loss function (sum of outputs)
        loss_base = output_base.sum()
        loss_test = output_test.sum()
        
        # Compute gradients
        loss_base.backward(retain_graph=True)
        loss_test.backward(retain_graph=True)
        
        # Compare input gradients
        if dummy_x_base.grad is not None and dummy_x_test.grad is not None:
            grad_input_close = torch.allclose(dummy_x_base.grad, dummy_x_test.grad, atol=atol, rtol=rtol)
            print(f"  Input gradients all close (atol={atol}, rtol={rtol}): {grad_input_close}")
            if not grad_input_close:
                all_tests_passed = False
                grad_diff = torch.abs(dummy_x_base.grad - dummy_x_test.grad)
                print(f"  Max input gradient difference: {torch.max(grad_diff)}")
                print(f"  Mean input gradient difference: {torch.mean(grad_diff)}")
        else:
            print("  WARNING: Input gradients not available for comparison")
        
        # Compare model parameter gradients
        base_params = dict(model_base.named_parameters())
        test_params = dict(model_test.named_parameters())
        
        param_grad_matches = 0
        param_grad_total = 0
        
        for name, base_param in base_params.items():
            if name in test_params:
                test_param = test_params[name]
                if base_param.grad is not None and test_param.grad is not None:
                    param_grad_total += 1
                    param_grad_close = torch.allclose(base_param.grad, test_param.grad, atol=atol, rtol=rtol)
                    if param_grad_close:
                        param_grad_matches += 1
                    else:
                        print(f"  Parameter gradient mismatch for '{name}': max_diff={torch.max(torch.abs(base_param.grad - test_param.grad))}")
                        all_tests_passed = False
        
        print(f"  Parameter gradients matching: {param_grad_matches}/{param_grad_total}")
        
    except Exception as e:
        print(f"  ERROR during gradient computation: {e}")
        all_tests_passed = False

    if all_tests_passed:
        print(f"\nSUCCESS: '{scan_mode_to_test}' matches '{base_scan_mode}' within tolerance (forward + gradients).")
    else:
        print(f"\nFAILURE: '{scan_mode_to_test}' does NOT match '{base_scan_mode}' within tolerance.")
    print(f"Avg Latency: Base ('{base_scan_mode}')={avg_base_latency_ms:.3f}ms, Test ('{scan_mode_to_test}')={avg_test_latency_ms:.3f}ms")
    return all_tests_passed

if __name__ == '__main__':
    print("\nRunning all equivalence tests...")
    results = []
    results.append(run_rtu_comparison_test(scan_mode_to_test='jax_scan', base_scan_mode='sequential'))
    results.append(run_rtu_comparison_test(scan_mode_to_test='jax_associative_scan', base_scan_mode='sequential'))
    results.append(run_rtu_comparison_test(scan_mode_to_test='jax_associative_scan', base_scan_mode='jax_scan'))

    print("\n--- Equivalence Test Summary ---")
    if all(results):
        print("All RTU scan mode comparisons PASSED!")
    else:
        print("Some RTU scan mode comparisons FAILED.") 