"""
Test Dual Model Loading - Embedder + Inference LLM

This script tests whether we can load both:
1. BGE-M3 Embedder (for embeddings)
2. Qwen2.5-VL-7B Instruct (for inference/chat)

...using the existing llama_cpp_python installation without any new dependencies.

Run: python test_dual_model_load.py
"""

import time
import sys

# Model paths
EMBEDDER_MODEL_PATH = r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf"
INFERENCE_MODEL_PATH = r"D:\models\Qwen2.5 VL 7B Instruct Q4_K_M\Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"

def print_header(text: str):
    print("\n" + "=" * 60)
    print(text)
    print("=" * 60)


def test_llama_cpp_import():
    """Test 1: Verify llama_cpp is installed and accessible."""
    print_header("TEST 1: Checking llama_cpp_python installation")
    try:
        from llama_cpp import Llama
        version = getattr(Llama, '__version__', 'unknown')
        print(f"✅ llama_cpp imported successfully")
        print(f"   Module: {Llama.__module__}")
        return True
    except ImportError as e:
        print(f"❌ Failed to import llama_cpp: {e}")
        return False


def test_embedder_load():
    """Test 2: Load the BGE-M3 embedder model."""
    print_header("TEST 2: Loading BGE-M3 Embedder Model")
    try:
        from llama_cpp import Llama
        
        print(f"Loading: {EMBEDDER_MODEL_PATH}")
        start = time.time()
        
        embedder = Llama(
            model_path=EMBEDDER_MODEL_PATH,
            embedding=True,
            n_ctx=1024,
            n_gpu_layers=40,  # Offload to GPU
            n_threads=1,
            verbose=False
        )
        
        elapsed = time.time() - start
        print(f"✅ Embedder loaded in {elapsed:.2f}s")
        
        # Test embedding generation
        print("   Testing embedding generation...")
        test_embedding = embedder.create_embedding("Hello, this is a test.")
        embedding_dim = len(test_embedding['data'][0]['embedding'])
        print(f"   ✅ Embedding generated: dimension = {embedding_dim}")
        
        return embedder
        
    except Exception as e:
        print(f"❌ Embedder load failed: {e}")
        return None


def test_inference_load(embedder_already_loaded: bool = False):
    """Test 3: Load the Qwen2.5-VL-7B inference model."""
    print_header("TEST 3: Loading Qwen2.5-VL-7B Inference Model")
    
    if embedder_already_loaded:
        print("   NOTE: Embedder is already loaded in memory")
    
    try:
        from llama_cpp import Llama
        
        print(f"Loading: {INFERENCE_MODEL_PATH}")
        start = time.time()
        
        # Load inference model with chat capabilities
        # n_gpu_layers: 35 (conservative) to leave room for embedder
        inference_llm = Llama(
            model_path=INFERENCE_MODEL_PATH,
            n_ctx=8192,          # Context window for chat
            n_gpu_layers=35,     # GPU acceleration (leave some for embedder)
            n_threads=4,         # More threads for inference
            chat_format="chatml", # Qwen uses ChatML format
            verbose=False
        )
        
        elapsed = time.time() - start
        print(f"✅ Inference model loaded in {elapsed:.2f}s")
        
        return inference_llm
        
    except Exception as e:
        print(f"❌ Inference model load failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_inference_generation(inference_llm):
    """Test 4: Generate text using the inference model."""
    print_header("TEST 4: Testing Text Generation")
    
    try:
        print("   Generating response to: 'What is the GDPR?'")
        start = time.time()
        
        # Use chat completion
        response = inference_llm.create_chat_completion(
            messages=[
                {"role": "system", "content": "You are a helpful legal assistant. Be concise."},
                {"role": "user", "content": "What is the GDPR? Answer in 2 sentences."}
            ],
            max_tokens=150,
            temperature=0.0
        )
        
        elapsed = time.time() - start
        answer = response['choices'][0]['message']['content']
        
        print(f"   ✅ Response generated in {elapsed:.2f}s")
        print(f"   Response: {answer[:200]}...")
        
        return True
        
    except Exception as e:
        print(f"❌ Generation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_dual_operation(embedder, inference_llm):
    """Test 5: Use both models in sequence (simulating RAG)."""
    print_header("TEST 5: Dual Model Operation (RAG Simulation)")
    
    try:
        query = "What are the main obligations under GDPR?"
        
        # Step 1: Generate embedding (for retrieval)
        print(f"   1. Generating embedding for query...")
        start = time.time()
        embedding = embedder.create_embedding(query)
        embed_time = time.time() - start
        print(f"      ✅ Embedding generated in {embed_time:.3f}s")
        
        # Step 2: Generate response (simulating post-retrieval)
        print(f"   2. Generating LLM response...")
        start = time.time()
        response = inference_llm.create_chat_completion(
            messages=[
                {"role": "system", "content": "You are a legal assistant."},
                {"role": "user", "content": f"Query: {query}\n\nProvide a brief answer in 3 bullet points."}
            ],
            max_tokens=200,
            temperature=0.0
        )
        gen_time = time.time() - start
        answer = response['choices'][0]['message']['content']
        print(f"      ✅ Response generated in {gen_time:.2f}s")
        
        print(f"\n   === COMBINED RESULT ===")
        print(f"   Embedding dim: {len(embedding['data'][0]['embedding'])}")
        print(f"   Response preview: {answer[:150]}...")
        print(f"   Total time: {embed_time + gen_time:.2f}s")
        
        return True
        
    except Exception as e:
        print(f"❌ Dual operation failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def get_gpu_memory_info():
    """Get NVIDIA GPU memory usage if available."""
    try:
        import subprocess
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            used, total = result.stdout.strip().split(', ')
            return int(used), int(total)
    except:
        pass
    return None, None


def main():
    print("\n" + "=" * 60)
    print("  DUAL MODEL LOADING TEST - Embedder + Qwen2.5-VL-7B")
    print("=" * 60)
    
    # Check initial GPU memory
    used_before, total = get_gpu_memory_info()
    if used_before is not None:
        print(f"\n📊 Initial GPU Memory: {used_before} MB / {total} MB")
    
    # Test 1: Import check
    if not test_llama_cpp_import():
        print("\n❌ FAILED: llama_cpp not available")
        sys.exit(1)
    
    # Test 2: Load embedder
    embedder = test_embedder_load()
    if embedder is None:
        print("\n❌ FAILED: Could not load embedder")
        sys.exit(1)
    
    # Check GPU memory after embedder
    used_after_embed, _ = get_gpu_memory_info()
    if used_after_embed is not None:
        print(f"\n📊 GPU Memory after embedder: {used_after_embed} MB (used {used_after_embed - used_before} MB)")
    
    # Test 3: Load inference model (with embedder already loaded)
    inference_llm = test_inference_load(embedder_already_loaded=True)
    if inference_llm is None:
        print("\n❌ FAILED: Could not load inference model")
        print("   This may be due to insufficient GPU memory.")
        print("   Try reducing n_gpu_layers for one of the models.")
        sys.exit(1)
    
    # Check GPU memory after both models
    used_after_both, _ = get_gpu_memory_info()
    if used_after_both is not None:
        print(f"\n📊 GPU Memory after both models: {used_after_both} MB (used {used_after_both - used_before} MB total)")
    
    # Test 4: Generation test
    if not test_inference_generation(inference_llm):
        print("\n❌ FAILED: Generation test failed")
        sys.exit(1)
    
    # Test 5: Dual operation (RAG simulation)
    if not test_dual_operation(embedder, inference_llm):
        print("\n❌ FAILED: Dual operation test failed")
        sys.exit(1)
    
    # Final summary
    print_header("✅ ALL TESTS PASSED!")
    print("""
Summary:
- llama_cpp_python is working correctly
- BGE-M3 embedder loads and generates embeddings
- Qwen2.5-VL-7B loads and generates text
- Both models can operate simultaneously (RAG simulation)

Next steps:
- Proceed with Option B: In-process model loading
- Modify SLSMAIN.py to use Qwen2.5-VL-7B for inference
""")
    
    if used_after_both is not None:
        available = total - used_after_both
        print(f"GPU Memory Usage: {used_after_both} MB / {total} MB ({available} MB available)")
        if available < 1000:
            print("⚠️  Warning: Low GPU memory remaining. Consider reducing n_gpu_layers.")


if __name__ == "__main__":
    main()
