"""
Test Qwen2.5-VL GPU Compatibility

Debug why n_gpu_layers=-1 isn't offloading to GPU for Qwen2.5-VL.
This could be a model architecture issue with Vision-Language models.
"""

import subprocess
import sys

def get_model_info():
    """Print model architecture info."""
    print("\n" + "=" * 60)
    print("DIAGNOSING QWEN2.5-VL GPU OFFLOAD ISSUE")
    print("=" * 60)
    
    # Check llama-cpp-python build info
    print("\n1. Checking llama-cpp-python build...")
    try:
        from llama_cpp import Llama
        import llama_cpp
        
        # Check for CUDA support
        print(f"   Module location: {llama_cpp.__file__}")
        
        # Try to get build flags (may not always be available)
        if hasattr(llama_cpp, 'llama_supports_gpu_offload'):
            print(f"   GPU offload supported: {llama_cpp.llama_supports_gpu_offload()}")
    except Exception as e:
        print(f"   Error: {e}")
    
    print("\n2. Loading model with verbose=True to inspect architecture...")
    
    model_path = r"D:\models\Qwen2.5 VL 7B Instruct Q4_K_M\Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
    
    from llama_cpp import Llama
    
    print(f"\n   Model: {model_path}")
    print(f"   Requesting n_gpu_layers=-1 (all GPU)")
    print("\n" + "-" * 60)
    print("Model loading output (check for offload info):")
    print("-" * 60 + "\n")
    
    # Load with verbose to see layer allocation
    llm = Llama(
        model_path=model_path,
        n_ctx=512,  # Small context for test
        n_gpu_layers=-1,  # Request all layers on GPU
        verbose=True
    )
    
    print("\n" + "-" * 60)
    print("\n3. Checking GPU memory after load...")
    result = subprocess.run(
        ['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'],
        capture_output=True, text=True
    )
    if result.returncode == 0:
        used, total = result.stdout.strip().split(', ')
        print(f"   GPU Memory: {used} MB / {total} MB")
        
        if int(used) < 2000:
            print("\n   ⚠️  LOW GPU USAGE DETECTED!")
            print("   The model appears to be running on CPU despite n_gpu_layers=-1")
            print("\n   POSSIBLE CAUSES:")
            print("   1. Qwen2.5-VL architecture not fully supported for GPU offload")
            print("   2. llama-cpp-python not built with CUDA support")
            print("   3. Model has non-offloadable layers (vision encoder)")
            print("\n   RECOMMENDATIONS:")
            print("   a) Use a TEXT-ONLY Qwen2.5 model (not VL/vision)")
            print("   b) Or use llama-server with explicit GPU layers")
        else:
            print(f"\n   ✅ Model appears to be using GPU ({used} MB)")
    
    # Quick inference test
    print("\n4. Quick inference test...")
    import time
    start = time.time()
    response = llm("Hello", max_tokens=10)
    elapsed = time.time() - start
    print(f"   Generated in {elapsed:.2f}s")
    
    # Show approx speed
    tokens = len(response.split())
    print(f"   ~{tokens/elapsed:.1f} tokens/sec")
    
    if tokens/elapsed < 15:
        print("\n   ⚠️  SLOW INFERENCE - likely CPU-bound")
    else:
        print("\n   ✅ Reasonable inference speed")


def check_alternative_models():
    """Suggest alternative text-only models."""
    print("\n" + "=" * 60)
    print("ALTERNATIVE: TEXT-ONLY QWEN MODELS")
    print("=" * 60)
    print("""
If GPU offload doesn't work with Qwen2.5-VL (Vision-Language), consider:

1. Qwen2.5-7B-Instruct (TEXT ONLY) - No vision encoder, better GPU support
   Download: https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF

2. Qwen2.5-7B-Instruct-Q4_K_M.gguf 
   Size: ~4.5 GB
   Should fully offload to GPU

3. Or check if your current model's vision encoder is the issue:
   - VL models have extra vision transformer layers
   - These may not be GPU-accelerated in llama.cpp yet

Would you like me to test with your current llama3.1:8b via Ollama as baseline?
""")


if __name__ == "__main__":
    get_model_info()
    check_alternative_models()
