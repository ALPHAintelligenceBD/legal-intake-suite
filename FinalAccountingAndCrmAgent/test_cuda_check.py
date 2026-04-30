"""Quick check: Is llama-cpp-python built with CUDA?"""
from llama_cpp import Llama
import subprocess

print("=" * 50)
print("LLAMA.CPP CUDA/GPU BUILD CHECK")
print("=" * 50)

# Check GPU memory before
result = subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'], capture_output=True, text=True)
before = int(result.stdout.strip()) if result.returncode == 0 else 0
print(f"\nGPU Memory BEFORE loading: {before} MB")

# Load BGE-M3 with GPU layers
print("\nLoading BGE-M3 with n_gpu_layers=40...")
embedder = Llama(
    model_path=r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf",
    embedding=True,
    n_gpu_layers=40,
    n_ctx=512,
    verbose=False
)

# Check GPU memory after
result = subprocess.run(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'], capture_output=True, text=True)
after = int(result.stdout.strip()) if result.returncode == 0 else 0
print(f"GPU Memory AFTER loading:  {after} MB")
print(f"GPU Memory USED by model:  {after - before} MB")

if after - before > 100:
    print("\n✅ CUDA GPU SUPPORT IS WORKING!")
    print("   BGE-M3 embedder successfully offloaded to GPU.")
else:
    print("\n❌ GPU offload NOT working for this model")
    print("   Check if llama-cpp-python was built with CUBLAS")
