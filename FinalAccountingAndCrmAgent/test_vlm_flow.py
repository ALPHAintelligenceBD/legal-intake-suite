"""
Test script to verify end-to-end visual document ingestion and VLM reading.
Uses the attached Hans Kelsen image.
"""
import sys
sys.path.insert(0, '.')

from pathlib import Path

# Test image path (user's uploaded image)
TEST_IMAGE_PATH = r"C:\Users\User\.gemini\antigravity\brain\77ff24bd-7a6a-4e0d-a8b2-bf8a243efa17\uploaded_image_1768375161770.png"

def test_full_flow():
    print("=" * 60)
    print("TESTING VISUAL INGESTION + VLM READING")
    print("=" * 60)
    
    # 1. Load the test image
    print("\n1. Loading test image...")
    with open(TEST_IMAGE_PATH, 'rb') as f:
        image_bytes = f.read()
    print(f"   Image size: {len(image_bytes)} bytes")
    
    # 2. Initialize ColQwen
    print("\n2. Initializing ColQwen...")
    from colqwen_service import ColQwenService, read_images_with_vlm
    colqwen = ColQwenService.get_instance()
    print(f"   ColQwen loaded: {colqwen._model is not None}")
    
    # 3. Create fresh test user manager
    print("\n3. Setting up LongTermContextManager...")
    from LngCntxt import LongTermContextManagerFactory
    
    # Use a dummy embed function for text (not used for visual)
    def dummy_embed(text):
        return [0.0] * 1024
    
    factory = LongTermContextManagerFactory(dummy_embed, './long_term_data')
    
    # Delete old visual collection for clean test
    test_user = "test_vlm"
    manager = factory.get_manager(test_user)
    
    # Check existing data
    print(f"   Existing visual chunks: {manager._visual_collection.count()}")
    
    # 4. Ingest the image
    print("\n4. Ingesting image with base64 storage...")
    result = manager.ingest_visual_document(
        file_bytes=image_bytes,
        filename="hans_kelsen_notes.png",
        visual_embed_func=colqwen.embed_image
    )
    print(f"   Pages processed: {result['pages_processed']}")
    print(f"   Chunk IDs: {result['chunk_ids']}")
    
    # 5. Verify base64 is stored
    print("\n5. Verifying base64 storage...")
    all_data = manager._visual_collection.get(include=["metadatas"])
    if all_data and all_data.get("metadatas"):
        meta = all_data["metadatas"][0]
        has_base64 = "image_base64" in meta and meta["image_base64"] is not None
        print(f"   Has image_base64: {has_base64}")
        if has_base64:
            print(f"   Base64 length: {len(meta['image_base64'])} chars")
    
    # 6. Search for Hans Kelsen
    print("\n6. Searching for 'Hans Kelsen constitution'...")
    visual_facts = manager.search_visual_facts(
        query="Hans Kelsen constitution grundnorm",
        visual_query_embed_func=colqwen.embed_query,
        top_k=5,
        threshold=0.9
    )
    print(f"   Visual facts found: {len(visual_facts)}")
    for fact in visual_facts:
        print(f"   - {fact.content} (distance: {fact.distance:.4f})")
        print(f"     Has image_base64: {fact.image_base64 is not None}")
    
    # 7. Send to VLM for reading
    if visual_facts and visual_facts[0].image_base64:
        print("\n7. Sending to Qwen3-VL for reading...")
        images_b64 = [f.image_base64 for f in visual_facts if f.image_base64]
        print(f"   Sending {len(images_b64)} images to VLM...")
        
        vlm_response = read_images_with_vlm(
            images_b64,
            "Quote what Hans Kelsen stated about constitution",
            llama_server_url="http://localhost:8080/v1"
        )
        print("\n   VLM RESPONSE:")
        print("   " + "-" * 50)
        print(f"   {vlm_response[:500]}...")
    else:
        print("\n7. FAILED: No base64 images to send to VLM!")
        if visual_facts:
            print(f"   First fact has image_base64: {visual_facts[0].image_base64 is not None}")
    
    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)

if __name__ == "__main__":
    test_full_flow()
