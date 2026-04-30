# EUR-Lex Ingestion Guide

## Overview
This guide explains how to use the EUR-Lex HTML ingestion system integrated into `app22.py`.

## Features
- ✅ Structure-preserving HTML parsing (preserves Articles, Recitals, Tables)
- ✅ Smart table classification (Layout vs Data tables)
- ✅ Parallel processing for 40k+ files
- ✅ Detailed progress tracking with ETA
- ✅ **Resume capability** (continues from where it stopped)
- ✅ BGE-M3 embeddings + Qwen3 reranking

---

## How to Start Ingestion

### **Method 1: Via FastAPI Endpoint (Recommended)**

```bash
# Start app22 server
cd "D:\rag (from other pc)\RAG V3"
python app22.py
```

Then send POST request:
```bash
curl -X POST "http://localhost:8000/ingest-eurlex-html-dir" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: privacce-secret-key-123" \
  -d '{
    "directory_path": "D:/path/to/eurlex_html",
    "checkpoint_file": "eurlex_checkpoint.json",
    "resume": true
  }'
```

### **Method 2: Direct Script Execution**

```bash
python eurlex_ingestion_pipeline.py \
  --input "D:/path/to/eurlex_html" \
  --checkpoint eurlex_checkpoint.json \
  --batch-size 100 \
  --workers 7
```

---

## Progress Monitoring

### **Real-time Console Output:**

```
================================================================================
PHASE 1: FILE DISCOVERY
================================================================================
Scanned 150 directories
Found 42,384 HTML files
Files to process: 42,384

================================================================================
PHASE 2: PROCESSING & EMBEDDING
================================================================================
Processing files 1 to 100...
✅ Wrote batch of 5000 chunks

📊 PROGRESS UPDATE
   Completed: 1,250 / 42,384 (2.9%)
   Processed: 1,245
   Skipped: 3
   Failed: 2
   Chunks created: 15,678
   Chunks written: 15,000
   Rate: 3.2 files/sec
   ETA: 3h 35m 12s

💾 Checkpoint saved: 1,250 files
```

### **What gets logged:**
- ✅ Files processed / Total files (%)
- ✅ Processing rate (files/second)
- ✅ Estimated Time of Arrival (ETA)
- ✅ Chunks created and written
- ✅ Errors (with file paths)

---

## Resume Capability

### **How Resume Works:**

1. **Checkpoint File** (`eurlex_checkpoint.json`) saves:
   - List of all processed files (paths)
   - Statistics (processed, failed, chunks written)
   - Timestamp of last save

2. **Auto-saves every**:
   - 500 files processed
   - End of each batch
   - On completion or interruption

3. **Resume Process**:
   ```
   Start → Load checkpoint → Filter processed files → Continue from next file
   ```

### **To Resume After Stop:**

#### **If stopped during API call:**
Just call the same endpoint again with `"resume": true`:

```json
{
  "directory_path": "D:/path/to/eurlex_html",
  "checkpoint_file": "eurlex_checkpoint.json",
  "resume": true  // ← CRITICAL!
}
```

The system will:
- ✅ Load `eurlex_checkpoint.json`
- ✅ Skip files already processed
- ✅ Continue from where it left off

#### **If stopped during direct script:**
Just run the same command again:

```bash
python eurlex_ingestion_pipeline.py \
  --input "D:/path/to/eurlex_html" \
  --checkpoint eurlex_checkpoint.json
  # NO --no-resume flag! (resume is default)
```

---

## Checkpoint File Format

```json
{
  "processed_files": [
    "D:/path/file1.html",
    "D:/path/file2.html",
    ...
  ],
  "stats": {
    "files_found": 42384,
    "files_processed": 1245,
    "files_skipped": 3,
    "files_failed": 2,
    "chunks_created": 15678,
    "chunks_written": 15000,
    "errors": [
      {"file": "path/bad.html", "error": "Encoding issue"}
    ]
  },
  "timestamp": "2025-12-17T12:15:30.123Z"
}
```

---

## Important Notes

### **⚠️ DO NOT:**
- Delete the checkpoint file mid-ingestion
- Process the same directory twice without resume
- Change `directory_path` between resume calls

### **✅ DO:**
- Use absolute paths for `directory_path`
- Keep checkpoint file in safe location
- Monitor logs for errors
- Let it run overnight for 40k+ files

### **Performance:**
- **Expected rate**: 2-4 files/sec (depends on file size, GPU)
- **40k files**: ~3-6 hours total
- **BGE-M3 embedding**: ~200ms per chunk
- **Qwen3 reranking**: Used during search, NOT ingestion

---

## Troubleshooting

### **"Checkpoint file corrupted"**
```bash
# Start fresh (backup old checkpoint first!)
rm eurlex_checkpoint.json
# Re-run ingestion
```

### **"Out of memory"**
```bash
# Reduce workers and batch size
python eurlex_ingestion_pipeline.py \
  --workers 4 \
  --batch-size 50 \
  ...
```

### **"Too many files skipped"**
Check logs for encoding errors. Add error handling or pre-process HTML files.

---

## Configuration

### **Chunking Parameters** (in `IngestionConfig`):
```python
MAX_CHUNK_CHARS = 2000    # Max chunk size
MIN_CHUNK_CHARS = 200     # Min chunk size
CHUNK_OVERLAP = 200       # Overlap between chunks
CHROMA_BATCH_SIZE = 5000  # Chunks per write
```

### **Parallel Processing**:
```python
NUM_WORKERS = 7           # CPU cores - 1
FILES_PER_BATCH = 100     # Files before writing to DB
```

---

## Verification

### **Check ingestion success:**
```bash
# Count chunks in ChromaDB
curl http://localhost:8000/health
# Look for "chunks_indexed" field
```

### **Test search:**
```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: privacce-secret-key-123" \
  -d '{"query": "What are the main obligations in Regulation 2016/679?"}'
```

---

## Summary

| Feature | Status |
|---------|--------|
| Structure-preserving parsing | ✅ |
| Table classification | ✅ |
| Progress tracking | ✅ |
| ETA calculation | ✅ |
| Resume capability | ✅ |
| BGE-M3 embeddings | ✅ |
| Qwen3 reranking | ✅ (Search only) |
| Parallel processing | ✅ |
| Error handling | ✅ |

**Ready to process 40k+ EUR-Lex HTML files!** 🚀
