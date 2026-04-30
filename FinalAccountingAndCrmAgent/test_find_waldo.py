"""
Test: Find Waldo using Qwen3-VL vision model with specific local images.
"""
import base64
import sys
import os
sys.path.insert(0, '.')

# User provided paths
CROWD_IMAGE_PATH = r"C:\Users\User\Pictures\WheresWaldo12.jpg"
REF_IMAGE_PATH = r"C:\Users\User\Pictures\where-s-waldo-png-99-images-in-collection-page-2--comdlpng6970571.jpg"

def find_waldo():
    print("=" * 60)
    print("FINDING WALDO WITH QWEN3-VL")
    print("=" * 60)
    
    images_b64 = []
    
    # 1. Load Reference Image (How Waldo looks)
    if os.path.exists(REF_IMAGE_PATH):
        print(f"\n1. Loading Reference Image: {os.path.basename(REF_IMAGE_PATH)}")
        with open(REF_IMAGE_PATH, 'rb') as f:
            ref_bytes = f.read()
            images_b64.append(base64.b64encode(ref_bytes).decode('utf-8'))
    else:
        print(f"   WARNING: Reference image not found at {REF_IMAGE_PATH}")

    # 2. Load Crowd Image (The Puzzle)
    if os.path.exists(CROWD_IMAGE_PATH):
        print(f"\n2. Loading Crowd Image: {os.path.basename(CROWD_IMAGE_PATH)}")
        with open(CROWD_IMAGE_PATH, 'rb') as f:
            crowd_bytes = f.read()
            images_b64.append(base64.b64encode(crowd_bytes).decode('utf-8')) # Append second
    else:
        print(f"   ERROR: Crowd image not found at {CROWD_IMAGE_PATH}")
        return

    # Use our existing VLM reader
    print("\n3. Sending images to Qwen3-VL...")
    from colqwen_service import read_images_with_vlm
    
    # We send both images. Logic: "Here is what he looks like (img1). Find him in this image (img2)."
    query = "The first image shows who to look for (Waldo). Find him in the second crowded image. Describe his exact location."
    
    response = read_images_with_vlm(
        images_base64=images_b64,
        query=query,
        llama_server_url="http://localhost:8080/v1",
        max_images=2
    )
    
    print("\nVLM RESPONSE:")
    print("-" * 60)
    print(response)
    print("-" * 60)

if __name__ == "__main__":
    find_waldo()
