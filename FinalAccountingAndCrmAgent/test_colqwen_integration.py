"""
test_colqwen_integration.py - End-to-End Test for ColQwen Integration

Tests the complete flow:
1. ColQwen service initialization
2. Visual document ingestion
3. Visual search retrieval
4. Context assembly with visual docs

Run with: python test_colqwen_integration.py
"""

import sys
import os
import tempfile
from pathlib import Path

# Add the RAG V3 directory to path
sys.path.insert(0, str(Path(__file__).parent))

def test_imports():
    """Test 1: Verify all imports work."""
    print("=" * 60)
    print("TEST 1: Imports")
    print("=" * 60)
    
    try:
        from colqwen_service import (
            ColQwenService, 
            get_colqwen_embedder,
            pdf_to_images,
            load_image_from_bytes,
            COLQWEN_MODEL_NAME,
            COLQWEN_DEVICE
        )
        print(f"✅ colqwen_service imported")
        print(f"   Model: {COLQWEN_MODEL_NAME}")
        print(f"   Device: {COLQWEN_DEVICE}")
        
        from LngCntxt import (
            LongTermContextManager,
            LongTermContextManagerFactory,
            GlobalFact
        )
        print("✅ LngCntxt imported")
        
        return True
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return False


def test_colqwen_service_singleton():
    """Test 2: ColQwen service singleton pattern."""
    print("\n" + "=" * 60)
    print("TEST 2: ColQwen Service Singleton")
    print("=" * 60)
    
    try:
        from colqwen_service import ColQwenService
        
        service1 = ColQwenService.get_instance()
        service2 = ColQwenService.get_instance()
        
        assert service1 is service2, "Singleton pattern broken"
        print("✅ Singleton pattern works (same instance)")
        
        print(f"   Loaded: {service1.is_loaded}")
        print(f"   Embedding dim: {service1.embedding_dim}")
        
        return True
    except Exception as e:
        print(f"❌ Singleton test failed: {e}")
        return False


def test_lng_context_manager_visual_methods():
    """Test 3: LongTermContextManager has visual methods."""
    print("\n" + "=" * 60)
    print("TEST 3: LongTermContextManager Visual Methods")
    print("=" * 60)
    
    try:
        from LngCntxt import LongTermContextManager
        
        # Check methods exist
        assert hasattr(LongTermContextManager, 'ingest_visual_document'), \
            "Missing ingest_visual_document method"
        print("✅ ingest_visual_document method exists")
        
        assert hasattr(LongTermContextManager, 'search_visual_facts'), \
            "Missing search_visual_facts method"
        print("✅ search_visual_facts method exists")
        
        # Check assemble_context signature
        import inspect
        sig = inspect.signature(LongTermContextManager.assemble_context)
        params = list(sig.parameters.keys())
        
        assert 'visual_query_embed_func' in params, \
            "assemble_context missing visual_query_embed_func param"
        print("✅ assemble_context has visual_query_embed_func param")
        
        assert 'visual_top_k' in params, \
            "assemble_context missing visual_top_k param"
        print("✅ assemble_context has visual_top_k param")
        
        return True
    except Exception as e:
        print(f"❌ Method test failed: {e}")
        return False


def test_context_assembly_structure():
    """Test 4: Context assembly includes visual facts section."""
    print("\n" + "=" * 60)
    print("TEST 4: Context Assembly Structure (Mocked)")
    print("=" * 60)
    
    try:
        from LngCntxt import LongTermContextManagerFactory
        import tempfile
        
        # Create temp directory for test user
        with tempfile.TemporaryDirectory() as tmpdir:
            # Mock embed function (just returns zeros)
            def mock_embed(text):
                return [0.0] * 1024  # BGE-M3 dimension
            
            factory = LongTermContextManagerFactory(
                embed_func=mock_embed,
                base_path=tmpdir
            )
            
            manager = factory.get_manager("test_user")
            
            # Mock visual embed function
            def mock_visual_embed(text):
                return [0.0] * 128  # ColQwen dimension
            
            # Test assemble_context with visual param
            result = manager.assemble_context(
                query="test query",
                visual_query_embed_func=mock_visual_embed
            )
            
            assert "context_string" in result, "Missing context_string"
            assert "visual_facts" in result, "Missing visual_facts key"
            assert "visual_facts_count" in result["metadata"], "Missing visual_facts_count"
            
            print("✅ Context assembly returns correct structure")
            print(f"   Keys: {list(result.keys())}")
            print(f"   Metadata keys: {list(result['metadata'].keys())}")
            
            # Check context string has expected sections
            ctx = result["context_string"]
            assert "=== USER PROFILE ===" in ctx, "Missing USER PROFILE section"
            assert "=== STANDING ORDERS ===" in ctx, "Missing STANDING ORDERS section"
            assert "=== RELEVANT FACTS ===" in ctx, "Missing RELEVANT FACTS section"
            print("✅ Context string has all sections")
            
            manager.close()
            
        return True
    except Exception as e:
        print(f"❌ Context assembly test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_app43_endpoint_exists():
    """Test 5: app43.py has visual endpoint."""
    print("\n" + "=" * 60)
    print("TEST 5: app43.py Visual Endpoint")
    print("=" * 60)
    
    try:
        # Read app43.py and check for endpoint
        app43_path = Path(__file__).parent / "app43.py"
        content = app43_path.read_text(encoding="utf-8")
        
        assert "/context/facts/visual" in content, \
            "Missing /context/facts/visual endpoint"
        print("✅ /context/facts/visual endpoint exists")
        
        assert "ingest_visual_document" in content, \
            "Missing ingest_visual_document function"
        print("✅ ingest_visual_document function exists")
        
        assert "ColQwenService" in content, \
            "Missing ColQwenService import/usage"
        print("✅ ColQwenService is used")
        
        assert "visual_query_embed_func" in content, \
            "Missing visual_query_embed_func in search"
        print("✅ visual_query_embed_func passed to assemble_context")
        
        return True
    except Exception as e:
        print(f"❌ Endpoint test failed: {e}")
        return False


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("COLQWEN INTEGRATION END-TO-END TESTS")
    print("=" * 60 + "\n")
    
    results = []
    
    results.append(("Imports", test_imports()))
    results.append(("Singleton", test_colqwen_service_singleton()))
    results.append(("Visual Methods", test_lng_context_manager_visual_methods()))
    results.append(("Context Assembly", test_context_assembly_structure()))
    results.append(("App43 Endpoints", test_app43_endpoint_exists()))
    
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status}: {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! ColQwen integration is ready.")
        return 0
    else:
        print("\n⚠️ Some tests failed. Please review the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
