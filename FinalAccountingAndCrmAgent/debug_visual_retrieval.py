"""Debug script to test visual retrieval issue."""
from LngCntxt import LongTermContextManagerFactory

# Setup
f = LongTermContextManagerFactory(lambda x: [0.0]*1024, './long_term_data')
m = f.get_manager('test')

print("=" * 60)
print("DEBUG: Visual Retrieval Issue")
print("=" * 60)

# 1. Check total chunks
count = m._chroma_collection.count()
print(f"\n1. Total chunks in 'test' user collection: {count}")

# 2. Check metadata of stored chunks
print("\n2. Sample chunk metadata:")
results = m._chroma_collection.get(limit=5, include=['metadatas'])
for i, meta in enumerate(results.get('metadatas', [])):
    print(f"   [{i}] is_visual={meta.get('is_visual')}, source_type={meta.get('source_type')}")

# 3. Check embedding dimensions
print("\n3. Checking embedding dimensions:")
emb_results = m._chroma_collection.get(limit=2, include=['embeddings'])
for i, emb in enumerate(emb_results.get('embeddings', [])):
    print(f"   Chunk {i}: dim={len(emb)}")

# 4. Test query with is_visual filter using 128-dim
print("\n4. Testing query with is_visual=True filter (128-dim):")
try:
    results_128 = m._chroma_collection.query(
        query_embeddings=[[0.1]*128],
        n_results=5,
        where={"is_visual": True},
        include=['metadatas', 'distances']
    )
    found = len(results_128.get('ids', [[]])[0])
    print(f"   Found: {found} visual chunks")
    if results_128.get('distances', [[]])[0]:
        print(f"   Distances: {results_128['distances'][0][:3]}...")
except Exception as e:
    print(f"   FAILED: {e}")

# 5. Query WITHOUT filter
print("\n5. Query WITHOUT is_visual filter (128-dim):")
try:
    results_no_filter = m._chroma_collection.query(
        query_embeddings=[[0.1]*128],
        n_results=5,
        include=['metadatas', 'distances']
    )
    found = len(results_no_filter.get('ids', [[]])[0])
    print(f"   Found: {found} chunks")
    if results_no_filter.get('distances', [[]])[0]:
        print(f"   Distances: {results_no_filter['distances'][0][:3]}...")
except Exception as e:
    print(f"   FAILED: {e}")

print("\n" + "=" * 60)
print("DIAGNOSIS COMPLETE")
print("=" * 60)
