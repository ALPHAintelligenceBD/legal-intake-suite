"""Test the exact same flow as /search endpoint."""
import sys
sys.path.insert(0, '.')

# Mock the refined_query
refined_query = "machine learning presentation"
user_id = "test"

print("=" * 60)
print("TESTING ASSEMBLE_CONTEXT FLOW")
print("=" * 60)

try:
    print("\n1. Importing ColQwenService...")
    from colqwen_service import ColQwenService
    
    print("2. Getting ColQwen instance...")
    colqwen_service = ColQwenService.get_instance()
    print(f"   ColQwen loaded: {colqwen_service.is_loaded}")
    
    print("3. Testing embed_query...")
    test_emb = colqwen_service.embed_query("test query")
    print(f"   Query embedding dim: {len(test_emb)}")
    
    print("\n4. Getting user context manager...")
    from LngCntxt import LongTermContextManagerFactory
    
    def mock_embed(x):
        return [0.0] * 1024
    
    factory = LongTermContextManagerFactory(mock_embed, './long_term_data')
    manager = factory.get_manager(user_id)
    
    print(f\"   Text collection count: {manager._text_collection.count()}\")\n    print(f\"   Visual collection count: {manager._visual_collection.count()}\")
    
    print("\n5. Calling assemble_context with visual support...")
    lt_result = manager.assemble_context(
        query=refined_query,
        top_k=5,
        threshold=0.9,
        visual_query_embed_func=colqwen_service.embed_query,
        visual_top_k=5,
        visual_threshold=0.99
    )
    
    print("\n6. RESULTS:")
    print(f"   facts_count: {lt_result['metadata']['facts_count']}")
    print(f"   visual_facts_count: {lt_result['metadata']['visual_facts_count']}")
    print(f"   profile_exists: {lt_result['metadata']['profile_exists']}")
    
    if lt_result['visual_facts']:
        print("\n   Visual facts found:")
        for vf in lt_result['visual_facts']:
            print(f"     - {vf}")
    else:
        print("\n   ⚠️ NO VISUAL FACTS FOUND!")
        
    # Debug: manually check the search
    print("\n7. Manual visual search test...")
    visual_facts = manager.search_visual_facts(
        query=refined_query,
        visual_query_embed_func=colqwen_service.embed_query,
        top_k=5,
        threshold=0.99
    )
    print(f"   Manual search found: {len(visual_facts)} facts")
    
except Exception as e:
    print(f"\n❌ ERROR: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
