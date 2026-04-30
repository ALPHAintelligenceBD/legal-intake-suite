"""HTML Ingestion Module for RAG System

Handles:
- Raw HTML ingestion from directory tree (preserves all tags)
- Simple character-based chunking (no CELEX processing)
- Batch writing to ChromaDB
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import HTTPException

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Simple Chunking (Character-based with overlap)
# ---------------------------------------------------------------------------


def chunk_text(text: str, max_chars: int, overlap: int) -> List[str]:
    """Split text into overlapping chunks."""
    if not text or not text.strip():
        return []

    chunks = []
    start = 0
    text_len = len(text)

    while start < text_len:
        end = start + max_chars
        chunk = text[start:end]

        if chunk.strip():
            chunks.append(chunk)

        start += max_chars - overlap

    return chunks


# ---------------------------------------------------------------------------
# HTML Directory Ingestion
# ---------------------------------------------------------------------------


def ingest_html_directory(
    html_root_path: str,
    collection,
    embed_text_func,
    max_chunk_chars: int = 1000,
    chunk_overlap: int = 150,
    logger_instance=None
) -> Dict[str, Any]:
    """
    Walk HTML directory tree and ingest raw HTML files with all tags.
    
    Enhanced with detailed progress tracking for large datasets.
    
    Processes both .html and .xhtml formats from EUR-Lex directory structure:
    - Reads raw HTML (keeps all tags, no text extraction)
    - Chunks at specified character boundaries with overlap
    - Stores metadata: UUID folder, filename, path, file type
    - Batch writes to ChromaDB for efficiency
    - Detailed progress logging every 50 files with ETA
    
    Args:
        html_root_path: Path to root directory (e.g., "eurlex sector 3 english")
        collection: ChromaDB collection object
        embed_text_func: Function to generate embeddings
        max_chunk_chars: Maximum characters per chunk (default 1000)
        chunk_overlap: Overlap between chunks (default 150)
        logger_instance: Logger instance (optional)
    
    Returns:
        Dict with statistics: files_processed, files_skipped, chunks_written, errors
    """
    import time
    log = logger_instance or logger
    
    html_root = Path(html_root_path)
    if not html_root.exists():
        raise HTTPException(
            status_code=404, 
            detail=f"Directory not found: {html_root_path}"
        )
    
    # ============================================================================
    # PHASE 1: FILE DISCOVERY (Pre-scan for accurate progress)
    # ============================================================================
    log.info(f"🔍 Phase 1: Discovering HTML files in directory tree...")
    start_discovery = time.time()
    
    html_files = []
    total_folders = 0
    
    for root, dirs, files in os.walk(html_root):
        total_folders += 1
        for filename in files:
            if filename.endswith('.html') or filename.endswith('.xhtml'):
                html_files.append((Path(root), filename))
    
    discovery_time = time.time() - start_discovery
    total_files = len(html_files)
    
    log.info(f"=" * 80)
    log.info(f"📊 DISCOVERY COMPLETE")
    log.info(f"   Total folders scanned: {total_folders:,}")
    log.info(f"   Total HTML files found: {total_files:,}")
    log.info(f"   Discovery time: {discovery_time:.2f}s")
    log.info(f"=" * 80)
    
    if total_files == 0:
        log.warning("⚠️  No HTML files found in directory")
        return {
            "files_processed": 0,
            "files_skipped": 0,
            "chunks_written": 0,
            "total_errors": 0,
            "errors": []
        }
    
    # ============================================================================
    # PHASE 2: PROCESSING & EMBEDDING
    # ============================================================================
    log.info(f"🚀 Phase 2: Starting processing and embedding...")
    start_processing = time.time()
    
    files_processed = 0
    files_skipped = 0
    chunks_written = 0
    errors = []
    
    # Batch storage
    ids_batch = []
    docs_batch = []
    metas_batch = []
    vecs_batch = []
    
    # ChromaDB safe batch size (max ~5461, use 5000 for safety)
    BATCH_SIZE = 5000
    
    # Progress tracking
    last_log_time = time.time()
    LOG_INTERVAL = 10  # Log every 10 seconds minimum
    
    def flush_batch():
        """Write current batch to ChromaDB."""
        if ids_batch:
            try:
                collection.add(
                    ids=ids_batch,
                    documents=docs_batch,
                    embeddings=vecs_batch,
                    metadatas=metas_batch,
                )
                log.info(f"   💾 Wrote batch of {len(ids_batch):,} chunks to ChromaDB")
                
                # Clear memory
                ids_batch.clear()
                docs_batch.clear()
                vecs_batch.clear()
                metas_batch.clear()
            except Exception as e:
                log.error(f"❌ ChromaDB batch write failed: {e}")
                raise HTTPException(status_code=500, detail=f"Database write failed: {e}")
    
    def log_progress(force=False):
        """Log detailed progress with ETA."""
        nonlocal last_log_time
        current_time = time.time()
        
        # Log every LOG_INTERVAL seconds or when forced
        if force or (current_time - last_log_time) >= LOG_INTERVAL:
            elapsed = current_time - start_processing
            processed = files_processed + files_skipped
            
            if processed > 0:
                rate = processed / elapsed  # files per second
                remaining = total_files - processed
                eta_seconds = remaining / rate if rate > 0 else 0
                
                # Format ETA
                eta_mins = int(eta_seconds // 60)
                eta_secs = int(eta_seconds % 60)
                eta_str = f"{eta_mins}m {eta_secs}s" if eta_mins > 0 else f"{eta_secs}s"
                
                # Calculate percentage
                progress_pct = (processed / total_files) * 100
                
                log.info(f"")
                log.info(f"📊 PROGRESS UPDATE")
                log.info(f"   Completed: {processed:,} / {total_files:,} files ({progress_pct:.1f}%)")
                log.info(f"   Processed: {files_processed:,} | Skipped: {files_skipped:,}")
                log.info(f"   Chunks written: {chunks_written:,}")
                log.info(f"   Processing rate: {rate:.1f} files/sec")
                log.info(f"   Elapsed: {int(elapsed)}s | ETA: {eta_str}")
                log.info(f"   Errors: {len(errors)}")
                log.info(f"")
            
            last_log_time = current_time
    
    # Process files from pre-scanned list
    for file_idx, (root, filename) in enumerate(html_files, start=1):
        filepath = root / filename
        uuid_folder = root.name  # Extract UUID folder name
        
        try:
            # Read raw HTML (keep all tags, no processing)
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                raw_html = f.read()
            
            # Skip empty files
            if not raw_html.strip():
                log.warning(f"⚠️  Empty file: {filepath.relative_to(html_root)}")
                files_skipped += 1
                continue
            
            # Chunk raw HTML (simple character-based chunking)
            chunks = chunk_text(raw_html, max_chunk_chars, chunk_overlap)
            
            if not chunks:
                files_skipped += 1
                continue
            
            # Determine file format
            file_format = 'xhtml' if filename.endswith('.xhtml') else 'html'
            
            # Process each chunk
            for chunk_idx, chunk_content in enumerate(chunks):
                chunk_id = uuid.uuid4().hex[:16]  # Unique 16-char ID
                
                # Build metadata
                metadata = {
                    "doc_id": uuid_folder,              # UUID folder grouping
                    "chunk_id": chunk_id,               # Unique identifier
                    "chunk_index": chunk_idx,           # Position in document
                    "source_filename": filename,        # File name
                    "source_path": str(filepath.relative_to(html_root)),  # Relative path
                    "uuid_folder": uuid_folder,         # UUID for tracking
                    "file_type": "raw_html",            # Type marker
                    "file_format": file_format,         # html or xhtml
                    "created_at": datetime.utcnow().isoformat(),
                }
                
                # Embed raw HTML chunk
                try:
                    vector = embed_text_func(chunk_content)
                    ids_batch.append(chunk_id)
                    docs_batch.append(chunk_content)
                    metas_batch.append(metadata)
                    vecs_batch.append(vector)
                    chunks_written += 1
                    
                    # Flush when batch is full
                    if len(ids_batch) >= BATCH_SIZE:
                        flush_batch()
                
                except Exception as e:
                    log.error(f"❌ Failed to embed chunk {chunk_id}: {e}")
                    continue
            
            files_processed += 1
            
            # Progress logging (time-based OR every 50 files)
            if files_processed % 50 == 0:
                log_progress(force=True)
            else:
                log_progress(force=False)
        
        except Exception as e:
            log.error(f"❌ Failed to process {filepath.relative_to(html_root)}: {e}")
            errors.append({
                "file": str(filepath.relative_to(html_root)),
                "error": str(e)
            })
            files_skipped += 1
    
    # Flush remaining chunks
    flush_batch()
    
    # Final summary
    total_time = time.time() - start_discovery
    processing_time = time.time() - start_processing
    
    log.info(f"")
    log.info(f"=" * 80)
    log.info(f"✅ HTML INGESTION COMPLETE!")
    log.info(f"=" * 80)
    log.info(f"📊 STATISTICS")
    log.info(f"   Total folders scanned: {total_folders:,}")
    log.info(f"   Total files found: {total_files:,}")
    log.info(f"   Files processed successfully: {files_processed:,}")
    log.info(f"   Files skipped (empty/errors): {files_skipped:,}")
    log.info(f"   Total chunks created: {chunks_written:,}")
    log.info(f"   Errors encountered: {len(errors)}")
    log.info(f"")
    log.info(f"⏱️  TIMING")
    log.info(f"   Discovery phase: {discovery_time:.2f}s")
    log.info(f"   Processing phase: {processing_time:.2f}s")
    log.info(f"   Total time: {total_time:.2f}s ({total_time/60:.1f} minutes)")
    log.info(f"   Average: {files_processed/processing_time:.2f} files/sec" if processing_time > 0 else "   Average: N/A")
    log.info(f"=" * 80)
    log.info(f"")
    
    return {
        "files_processed": files_processed,
        "files_skipped": files_skipped,
        "chunks_written": chunks_written,
        "total_errors": len(errors),
        "errors": errors[:10],  # Return first 10 errors only
        "total_folders": total_folders,
        "total_files_found": total_files,
        "discovery_time_seconds": discovery_time,
        "processing_time_seconds": processing_time,
        "total_time_seconds": total_time,
    }

