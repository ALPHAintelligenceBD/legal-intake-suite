"""
Test Dual Model Loading - FULL GPU OFFLOAD VERSION

This script tests loading both models with MAXIMUM GPU utilization:
1. BGE-M3 Embedder - all layers on GPU
2. Qwen2.5-VL-7B Instruct - all layers on GPU

To offload all layers, use n_gpu_layers=-1 (auto-detect) or a high number like 100.
"""

import time
import sys

# Model paths
EMBEDDER_MODEL_PATH = r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf"
INFERENCE_MODEL_PATH = r"D:\models\Qwen2.5 VL 7B Instruct Q4_K_M\Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"

# GPU Configuration - FULL OFFLOAD
# -1 means offload ALL layers to GPU automatically
# Alternatively use high number (100+) to ensure all layers go to GPU
EMBEDDER_GPU_LAYERS = -1   # All layers on GPU
INFERENCE_GPU_LAYERS = -1  # All layers on GPU


def print_header(text: str):
    print("\n" + "=" * 60)
    print(text)
    print("=" * 60)


def get_gpu_info():
    """Get detailed NVIDIA GPU info."""
    try:
        import subprocess
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=name,memory.used,memory.total,memory.free,utilization.gpu', 
             '--format=csv,noheader,nounits'],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            parts = result.stdout.strip().split(', ')
            return {
                'name': parts[0],
                'used_mb': int(parts[1]),
                'total_mb': int(parts[2]),
                'free_mb': int(parts[3]),
                'gpu_util': int(parts[4]) if len(parts) > 4 else 0
            }
    except:
        pass
    return None


def print_gpu_status(label: str):
    """Print current GPU memory status."""
    info = get_gpu_info()
    if info:
        print(f"📊 {label}:")
        print(f"   GPU: {info['name']}")
        print(f"   Memory: {info['used_mb']} MB / {info['total_mb']} MB ({info['free_mb']} MB free)")
        print(f"   GPU Utilization: {info['gpu_util']}%")
        return info
    return None


def test_embedder_full_gpu():
    """Load embedder with FULL GPU offload."""
    print_header("TEST 1: Loading BGE-M3 Embedder (FULL GPU)")
    
    from llama_cpp import Llama
    
    print(f"Loading: {EMBEDDER_MODEL_PATH}")
    print(f"GPU Layers: {EMBEDDER_GPU_LAYERS} (all)")
    
    start = time.time()
    embedder = Llama(
        model_path=EMBEDDER_MODEL_PATH,
        embedding=True,
        n_ctx=1024,
        n_gpu_layers=EMBEDDER_GPU_LAYERS,  # ALL LAYERS ON GPU
        n_threads=1,
        verbose=True  # Show what layers are loaded
    )
    elapsed = time.time() - start
    
    print(f"\n✅ Embedder loaded in {elapsed:.2f}s")
    
    # Quick test
    emb = embedder.create_embedding("Test embedding")
    print(f"   Embedding dimension: {len(emb['data'][0]['embedding'])}")
    
    return embedder


def test_inference_full_gpu():
    """Load inference model with FULL GPU offload."""
    print_header("TEST 2: Loading Qwen2.5-VL-7B (FULL GPU)")
    
    from llama_cpp import Llama
    
    print(f"Loading: {INFERENCE_MODEL_PATH}")
    print(f"GPU Layers: {INFERENCE_GPU_LAYERS} (all)")
    print(f"Context: 8192 tokens")
    
    start = time.time()
    inference_llm = Llama(
        model_path=INFERENCE_MODEL_PATH,
        n_ctx=8192,
        n_gpu_layers=INFERENCE_GPU_LAYERS,  # ALL LAYERS ON GPU
        n_threads=4,
        chat_format="chatml",
        verbose=True  # Show what layers are loaded
    )
    elapsed = time.time() - start
    
    print(f"\n✅ Inference model loaded in {elapsed:.2f}s")
    
    return inference_llm


def benchmark_generation(inference_llm, prompt: str, max_tokens: int = 100):
    """Benchmark generation speed with timing."""
    print(f"\n   Prompt: '{prompt[:50]}...'")
    print(f"   Max tokens: {max_tokens}")
    
    start = time.time()
    response = inference_llm.create_chat_completion(
        messages=[
            {"role": "system", "content": "You are a helpful assistant. Be concise."},
            {"role": "user", "content": prompt}
        ],
        max_tokens=max_tokens,
        temperature=0.0
    )
    elapsed = time.time() - start
    
    # Calculate tokens per second
    content = response['choices'][0]['message']['content']
    # Approximate token count (rough estimate: 4 chars per token for English)
    approx_tokens = len(content) // 4
    tokens_per_sec = approx_tokens / elapsed if elapsed > 0 else 0
    
    print(f"\n   ✅ Generated ~{approx_tokens} tokens in {elapsed:.2f}s")
    print(f"   Speed: ~{tokens_per_sec:.1f} tokens/sec")
    print(f"   Response: {content[:150]}...")
    
    return elapsed, approx_tokens


def main():
    print("\n" + "=" * 60)
    print("  DUAL MODEL TEST - FULL GPU OFFLOAD")
    print("  Testing maximum GPU utilization for fastest inference")
    print("=" * 60)
    
    # Initial GPU state
    print_gpu_status("Initial GPU State")
    
    # Load embedder
    try:
        embedder = test_embedder_full_gpu()
    except Exception as e:
        print(f"❌ Embedder load failed: {e}")
        sys.exit(1)
    
    print_gpu_status("After Embedder Load")
    
    # Load inference model
    try:
        inference_llm = test_inference_full_gpu()
    except Exception as e:
        print(f"❌ Inference model load failed: {e}")
        print("\n   If OOM error, try reducing n_gpu_layers for one model.")
        sys.exit(1)
    
    print_gpu_status("After Both Models Loaded")
    
    # Benchmark generation
    print_header("TEST 3: Generation Speed Benchmark")
    
    prompts = [
        ("What is the GDPR in one sentence?", 50),
        ("List 3 key obligations under the Digital Services Act.", 150),
        ("Explain Article 6 of GDPR on lawful basis for processing.", 200),
    ]
    
    total_tokens = 0
    total_time = 0
    
    for prompt, max_tok in prompts:
        elapsed, tokens = benchmark_generation(inference_llm, prompt, max_tok)
        total_tokens += tokens
        total_time += elapsed
    
    # Final summary
    print_header("✅ BENCHMARK COMPLETE")
    avg_speed = total_tokens / total_time if total_time > 0 else 0
    
    gpu_final = get_gpu_info()
    
    print(f"""
Summary:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Models Loaded:
  • BGE-M3 Embedder (all layers on GPU)
  • Qwen2.5-VL-7B Instruct Q4_K_M (all layers on GPU)

Performance:
  • Total tokens generated: ~{total_tokens}
  • Total time: {total_time:.2f}s
  • Average speed: ~{avg_speed:.1f} tokens/sec

GPU Memory:
  • Used: {gpu_final['used_mb'] if gpu_final else 'N/A'} MB
  • Total: {gpu_final['total_mb'] if gpu_final else 'N/A'} MB
  • Free: {gpu_final['free_mb'] if gpu_final else 'N/A'} MB
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Next: If speed is acceptable, proceed with SLSMAIN.py integration.
""")


if __name__ == "__main__":
    main()
