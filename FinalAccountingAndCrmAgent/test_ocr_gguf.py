"""
Test DeepSeek OCR GGUF with current llama_cpp_python
=====================================================
This script attempts to load and run DeepSeek OCR GGUF using your existing
llama_cpp_python installation. No new dependencies required.

Steps to run:
1. Download the GGUF files from: https://huggingface.co/sabafallah/DeepSeek-OCR-GGUF
   - deepseek-ocr-f16.gguf (or quantized version)
   - mmproj-deepseek-ocr-f16.gguf
2. Update the paths below
3. Run: python test_ocr_gguf.py
"""

import os
import base64
from pathlib import Path

# ============================================================================
# CONFIGURATION - UPDATE THESE PATHS
# ============================================================================

# Path to the main GGUF model file
MODEL_PATH = r"D:\models\Deepseek 3B ocr q8\deepseek-ocr-q8_0.gguf"

# Path to the multimodal projector file
MMPROJ_PATH = r"D:\models\Deepseek 3B ocr q8\mmproj-deepseek-ocr-q8_0.gguf"

# Test image path - UPDATE THIS to an actual image you want to OCR
TEST_IMAGE = r"D:\deepseek-ocr 3B\test3.jpeg"

# ============================================================================
# TEST 1: Basic Load Test
# ============================================================================

print("=" * 60)
print("TEST 1: Checking llama_cpp_python installation")
print("=" * 60)

try:
    import llama_cpp
    print(f"✅ llama_cpp_python version: {llama_cpp.__version__ if hasattr(llama_cpp, '__version__') else 'unknown'}")
    print(f"   Module location: {llama_cpp.__file__}")
except ImportError as e:
    print(f"❌ llama_cpp not found: {e}")
    exit(1)

# Check for multimodal support
print("\nChecking for multimodal/chat handlers...")
try:
    from llama_cpp.llama_chat_format import (
        Llava15ChatHandler, 
        Llava16ChatHandler,
        MoondreamChatHandler
    )
    print("✅ LLaVA chat handlers available")
    LLAVA_AVAILABLE = True
except ImportError as e:
    print(f"⚠️  LLaVA handlers not available: {e}")
    LLAVA_AVAILABLE = False

# ============================================================================
# TEST 2: Try Loading the Model
# ============================================================================

print("\n" + "=" * 60)
print("TEST 2: Attempting to load DeepSeek OCR GGUF")
print("=" * 60)

if not os.path.exists(MODEL_PATH):
    print(f"❌ Model file not found: {MODEL_PATH}")
    print("   Please download from: https://huggingface.co/sabafallah/DeepSeek-OCR-GGUF")
    exit(1)

print(f"Model path: {MODEL_PATH}")
print(f"MMPROJ path: {MMPROJ_PATH}")

from llama_cpp import Llama

# Method 1: Try with LLaVA handler
if LLAVA_AVAILABLE and os.path.exists(MMPROJ_PATH):
    print("\nMethod 1: Trying with Llava15ChatHandler...")
    try:
        chat_handler = Llava15ChatHandler(clip_model_path=MMPROJ_PATH)
        llm = Llama(
            model_path=MODEL_PATH,
            chat_handler=chat_handler,
            n_ctx=4096,
            n_gpu_layers=0,  # CPU only first
            verbose=True
        )
        print("✅ Model loaded with LLaVA handler!")
        MODEL_LOADED = True
        METHOD = "llava15"
    except Exception as e:
        print(f"❌ Failed with Llava15: {e}")
        MODEL_LOADED = False

# Method 2: Try direct load (no handler)
if not MODEL_LOADED:
    print("\nMethod 2: Trying direct load without handler...")
    try:
        llm = Llama(
            model_path=MODEL_PATH,
            n_ctx=4096,
            n_gpu_layers=0,
            verbose=True
        )
        print("✅ Model loaded (basic mode)!")
        MODEL_LOADED = True
        METHOD = "basic"
    except Exception as e:
        print(f"❌ Failed basic load: {e}")
        MODEL_LOADED = False

if not MODEL_LOADED:
    print("\n" + "=" * 60)
    print("RESULT: Model cannot be loaded with current llama_cpp_python")
    print("=" * 60)
    print("\nPossible reasons:")
    print("1. Model requires llama.cpp PR #17400 (not yet in stable release)")
    print("2. Missing multimodal support in your llama_cpp build")
    print("3. Model architecture not yet supported")
    print("\nRecommendation: Use HTTP microservice with your safetensor OCR setup")
    exit(1)

# ============================================================================
# TEST 3: Try Inference (if model loaded)
# ============================================================================

if MODEL_LOADED and os.path.exists(TEST_IMAGE):
    print("\n" + "=" * 60)
    print("TEST 3: Attempting inference on test image")
    print("=" * 60)
    
    # Read and encode image
    with open(TEST_IMAGE, "rb") as f:
        image_data = base64.b64encode(f.read()).decode("utf-8")
    
    # Determine image type
    ext = Path(TEST_IMAGE).suffix.lower()
    mime_type = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}.get(ext[1:], "image/jpeg")
    image_url = f"data:{mime_type};base64,{image_data}"
    
    try:
        if METHOD == "llava15":
            # Multimodal chat completion
            response = llm.create_chat_completion(
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."}
                    ]
                }],
                max_tokens=1024,
                temperature=0
            )
            print("✅ Inference successful!")
            print("\nExtracted text:")
            print("-" * 40)
            print(response["choices"][0]["message"]["content"])
        else:
            print("⚠️  Basic load mode - cannot process images without multimodal handler")
    except Exception as e:
        print(f"❌ Inference failed: {e}")

print("\n" + "=" * 60)
print("TEST COMPLETE")
print("=" * 60)
