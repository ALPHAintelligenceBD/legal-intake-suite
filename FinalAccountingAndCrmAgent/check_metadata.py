"""Check chunk metadata in test user collection."""
from LngCntxt import LongTermContextManagerFactory

f = LongTermContextManagerFactory(lambda x: [0.0]*1024, './long_term_data')
m = f.get_manager('test')

print("=" * 50)
print("CHUNK METADATA CHECK")
print("=" * 50)

count = m._chroma_collection.count()
print(f"\nTotal chunks: {count}")

r = m._chroma_collection.get(limit=10, include=['metadatas'])
print("\nChunk details:")
for i, meta in enumerate(r.get('metadatas', [])):
    is_visual = meta.get('is_visual')
    source_type = meta.get('source_type')
    source_name = meta.get('source_name')
    print(f"  [{i}] is_visual={is_visual}, type={source_type}, source={source_name}")

# Count visual vs non-visual
visual_count = sum(1 for meta in r.get('metadatas', []) if meta.get('is_visual'))
print(f"\nVisual chunks: {visual_count}")
print(f"Text chunks: {count - visual_count}")
