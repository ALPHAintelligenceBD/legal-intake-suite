"""
Comprehensive GPU Usage Test
Monitors GPU during actual inference, not just after loading.
"""
import subprocess
import time
import threading
import sys

EMBEDDER_MODEL_PATH = r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf"
INFERENCE_MODEL_PATH = r"D:\models\Qwen2.5 VL 7B Instruct Q4_K_M\Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"

gpu_readings = []
monitoring = True

def monitor_gpu():
    """Background thread to monitor GPU usage."""
    global monitoring, gpu_readings
    while monitoring:
        try:
            result = subprocess.run(
                ['nvidia-smi', '--query-gpu=memory.used,utilization.gpu', '--format=csv,noheader,nounits'],
                capture_output=True, text=True, timeout=2
            )
            if result.returncode == 0:
                parts = result.stdout.strip().split(', ')
                mem = int(parts[0])
                util = int(parts[1]) if len(parts) > 1 else 0
                gpu_readings.append({'mem': mem, 'util': util, 'time': time.time()})
        except:
            pass
        time.sleep(0.5)

def print_gpu_stats():
    """Print GPU statistics from readings."""
    if not gpu_readings:
        print("   No GPU readings captured")
        return
    
    mems = [r['mem'] for r in gpu_readings]
    utils = [r['util'] for r in gpu_readings]
    
    print(f"   Memory: min={min(mems)} MB, max={max(mems)} MB, delta={max(mems)-min(mems)} MB")
    print(f"   GPU Util: min={min(utils)}%, max={max(utils)}%, avg={sum(utils)//len(utils)}%")


def test_embedder_with_monitoring():
    """Test embedder with GPU monitoring."""
    global monitoring, gpu_readings
    
    print("\n" + "=" * 60)
    print("TEST 1: BGE-M3 Embedder GPU Usage")
    print("=" * 60)
    
    from llama_cpp import Llama
    
    # Start monitoring
    gpu_readings = []
    monitoring = True
    monitor_thread = threading.Thread(target=monitor_gpu, daemon=True)
    monitor_thread.start()
    
    print(f"\nLoading embedder: {EMBEDDER_MODEL_PATH}")
    start = time.time()
    
    embedder = Llama(
        model_path=EMBEDDER_MODEL_PATH,
        embedding=True,
        n_ctx=1024,
        n_gpu_layers=-1,  # All layers
        verbose=False
    )
    
    print(f"Loaded in {time.time()-start:.2f}s")
    
    # Generate some embeddings
    print("\nGenerating 10 embeddings...")
    for i in range(10):
        emb = embedder.create_embedding(f"This is test sentence number {i} for GPU testing.")
    
    time.sleep(1)  # Let GPU readings settle
    monitoring = False
    time.sleep(0.5)
    
    print("\nGPU Stats during embedder test:")
    print_gpu_stats()
    
    return embedder


def test_inference_with_monitoring():
    """Test inference model with GPU monitoring."""
    global monitoring, gpu_readings
    
    print("\n" + "=" * 60)
    print("TEST 2: Qwen2.5-VL-7B GPU Usage During Inference")
    print("=" * 60)
    
    from llama_cpp import Llama
    
    # Start fresh monitoring
    gpu_readings = []
    monitoring = True
    monitor_thread = threading.Thread(target=monitor_gpu, daemon=True)
    monitor_thread.start()
    
    print(f"\nLoading inference model: {INFERENCE_MODEL_PATH}")
    start = time.time()
    
    llm = Llama(
        model_path=INFERENCE_MODEL_PATH,
        n_ctx=4096,
        n_gpu_layers=-1,  # Request all layers on GPU
        verbose=False,
        chat_format="chatml"
    )
    
    print(f"Loaded in {time.time()-start:.2f}s")
    
    # Generate text
    print("\nGenerating text (watch GPU util)...")
    start = time.time()
    
    response = llm.create_chat_completion(
        messages=[
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Count from 1 to 20."}
        ],
        max_tokens=100,
        temperature=0.0
    )
    
    gen_time = time.time() - start
    content = response['choices'][0]['message']['content']
    
    time.sleep(1)
    monitoring = False
    time.sleep(0.5)
    
    print(f"\nGeneration took {gen_time:.2f}s")
    print(f"Response: {content[:100]}...")
    
    print("\nGPU Stats during inference:")
    print_gpu_stats()
    
    # Analyze
    max_util = max([r['util'] for r in gpu_readings]) if gpu_readings else 0
    if max_util > 50:
        print(f"\n✅ GPU was actively used! Peak utilization: {max_util}%")
    elif max_util > 10:
        print(f"\n⚠️  GPU was partially used. Peak utilization: {max_util}%")
    else:
        print(f"\n❌ GPU barely used. Peak utilization: {max_util}%")
        print("   Model may be running on CPU")
    
    return llm


def main():
    print("=" * 60)
    print("  GPU USAGE MONITORING TEST")
    print("  Tracks GPU memory and utilization during actual work")
    print("=" * 60)
    
    # Initial state
    result = subprocess.run(
        ['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'],
        capture_output=True, text=True
    )
    if result.returncode == 0:
        used, total = result.stdout.strip().split(', ')
        print(f"\nInitial GPU State: {used} MB / {total} MB")
    
    # Test embedder
    embedder = test_embedder_with_monitoring()
    
    # Test inference
    llm = test_inference_with_monitoring()
    
    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
