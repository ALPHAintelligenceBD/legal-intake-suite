"""
Clean Embedder GPU Test
Tests BGE-M3 embedder GPU offloading with verbose output.
"""
import subprocess
import time
import sys

EMBEDDER_MODEL_PATH = r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf"

def get_gpu_memory():
    """Get current GPU memory usage."""
    try:
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            used, total = result.stdout.strip().split(', ')
            return int(used), int(total)
    except:
        pass
    return None, None

print("=" * 60)
print("BGE-M3 EMBEDDER GPU TEST")
print("=" * 60)

# Check initial GPU state
used_before, total = get_gpu_memory()
print(f"\nGPU Memory BEFORE: {used_before} MB / {total} MB")

# Import and load
from llama_cpp import Llama

print(f"\nLoading embedder with n_gpu_layers=-1 (all on GPU)...")
print(f"Model: {EMBEDDER_MODEL_PATH}")
print("-" * 60)

start = time.time()
embedder = Llama(
    model_path=EMBEDDER_MODEL_PATH,
    embedding=True,
    n_ctx=1024,
    n_gpu_layers=-1,  # All layers to GPU
    n_threads=1,
    verbose=True  # Show layer allocation
)
load_time = time.time() - start

print("-" * 60)
print(f"Loaded in {load_time:.2f}s")

# Check GPU after load
used_after, _ = get_gpu_memory()
print(f"\nGPU Memory AFTER LOAD: {used_after} MB")
print(f"GPU Memory DELTA: {used_after - used_before} MB")

# Test embedding generation with timing
print("\n" + "-" * 60)
print("Testing embedding speed (10 iterations)...")

times = []
for i in range(10):
    start = time.time()
    emb = embedder.create_embedding(f"This is test sentence {i} for measuring embedding speed on GPU vs CPU.")
    elapsed = time.time() - start
    times.append(elapsed)

avg_time = sum(times) / len(times)
print(f"Average embedding time: {avg_time*1000:.1f}ms per embedding")

# Check GPU during embedding
used_during, _ = get_gpu_memory()
print(f"GPU Memory during embedding: {used_during} MB")

# Analyze
print("\n" + "=" * 60)
print("ANALYSIS")
print("=" * 60)

delta = used_after - used_before
if delta > 500:
    print(f"✅ Model appears to be on GPU (+{delta} MB VRAM)")
elif delta > 100:
    print(f"⚠️  Partial GPU usage (+{delta} MB VRAM)")
else:
    print(f"❌ Model appears to be on CPU (+{delta} MB VRAM)")
    print("   Check verbose output above for 'dev = CUDA' vs 'dev = CPU'")

if avg_time < 0.05:  # 50ms
    print(f"✅ Embedding speed is fast ({avg_time*1000:.1f}ms) - likely GPU")
elif avg_time < 0.2:  # 200ms
    print(f"⚠️  Embedding speed is moderate ({avg_time*1000:.1f}ms)")
else:
    print(f"❌ Embedding speed is slow ({avg_time*1000:.1f}ms) - likely CPU")
