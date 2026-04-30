# run_ocr.py
import os
from transformers import AutoModel, AutoTokenizer
import torch

# ======= EDIT THESE PATHS =======
MODEL_DIR = r"D:\deepseek-ocr 3B\DeepSeek-OCR\weights"   # path to the folder you cloned / where weights live
IMAGE_PATH = r"D:\deepseek-ocr 3B\test3.jpeg"       # path to an image you want to OCR
OUTPUT_DIR = r"D:\deepseek-ocr 3B"          # where results will be written
# ================================

os.makedirs(OUTPUT_DIR, exist_ok=True)

# Select device
device = "cuda" if torch.cuda.is_available() else "cpu"
print("Using device:", device)

# load tokenizer and model from local folder
print("Loading tokenizer...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)

print("Loading model (this may take a while)...")
# Optionally pass flash attention implementation flag; if you didn't build flash-attn, remove _attn_implementation param
model_kwargs = {"trust_remote_code": True, "use_safetensors": True}
try:
    model = AutoModel.from_pretrained(MODEL_DIR, _attn_implementation='flash_attention_2', **model_kwargs)
except Exception as e:
    print("Warning: could not load with flash_attention_2:", e)
    print("Retrying without special _attn_implementation...")
    model = AutoModel.from_pretrained(MODEL_DIR, **model_kwargs)

model = model.eval()
model = model.to(device)

# If GPU available, cast to bfloat16 as recommended; otherwise use float32
if device == "cuda":
    try:
        model = model.to(torch.bfloat16)
    except Exception as e:
        print("Warning: could not convert model to bfloat16:", e)
        print("Using float32 instead.")
else:
    print("GPU not available — model will run on CPU (very slow).")

# Build prompt
prompt = "<image>\n<|grounding|>Convert the document to markdown. "

print("Running inference...")
# call the model's infer method implemented in the repo (the HF code object exposes an infer method per README)
res = model.infer(
    tokenizer,
    prompt=prompt,
    image_file=IMAGE_PATH,
    output_path=OUTPUT_DIR,
    base_size=1024,
    image_size=640,
    crop_mode=True,
    save_results=True,
    test_compress=True
)

print("Inference finished. Check output directory:", OUTPUT_DIR)
# often infer returns something; print a summary if available
try:
    print(res)
except:
    pass
