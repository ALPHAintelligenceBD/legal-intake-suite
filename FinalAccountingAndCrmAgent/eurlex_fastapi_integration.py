"""
FastAPI Integration for EUR-Lex Ingestion

Integrates the ingestion pipeline with your existing RAG API.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException

from eurlex_html_processor import (
    EURLexHTMLParser,
    SemanticChunker,
    ProcessedDocument,
    EURLexConfig,
)

logger = logging.getLogger(__name__)


# =============================================================================
# FASTAPI INTEGRATION
# =============================================================================

def ingest_eurlex_html_directory(
    html_root_path: str,
    collection,
    embed_text_func: Callable[[str], List[float]],
    max_chunk_chars: int = 2000,
    min_chunk_chars: int = 200,
    batch_size: int = 5000,
    checkpoint_file: str = "eurlex_checkpoint.json",
    resume: bool = True,
    logger_instance=None,
) -> Dict[str, Any]:
    """
    Ingest EUR-Lex HTML directory with structure-aware processing.
    
    This is a drop-in replacement for the simple HTML ingestion function,
    but with structure-preserving chunking and resume capability.
    
    Args:
        html_root_path: Path to root directory (e.g., "eurlex sector 3 english")
        collection: ChromaDB collection object
        embed_text_func: Function to generate embeddings
        max_chunk_chars: Maximum characters per chunk (default 2000)
        min_chunk_chars: Minimum characters per chunk (default 200)
        batch_size: ChromaDB batch size (default 5000)
        checkpoint_file: Path to checkpoint file for resume (default "eurlex_checkpoint.json")
        resume: Whether to resume from checkpoint (default True)
        logger_instance: Logger instance (optional)
    
    Returns:
        Dict with statistics
    """
    import time
    import json
    import uuid
    
    log = logger_instance or logger
    
    html_root = Path(html_root_path)
    if not html_root.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Directory not found: {html_root_path}"
        )
    
    # Initialize processors
    parser = EURLexHTMLParser()
    chunker = SemanticChunker(
        max_chunk_chars=max_chunk_chars,
        min_chunk_chars=min_chunk_chars
    )
    
    # Load checkpoint if resuming
    processed_files = set()
    checkpoint_path = Path(checkpoint_file)
    
    if resume and checkpoint_path.exists():
        try:
            with open(checkpoint_path, 'r') as f:
                checkpoint_data = json.load(f)
            processed_files = set(checkpoint_data.get("processed_files", []))
            log.info(f"📂 Loaded checkpoint: {len(processed_files):,} files already processed")
        except Exception as e:
            log.warning(f"Could not load checkpoint: {e}")
    
    # =========================================================================
    # PHASE 1: FILE DISCOVERY
    # =========================================================================
    log.info("🔍 Phase 1: Discovering HTML files...")
    start_discovery = time.time()
    
    html_files = []
    total_folders = 0
    
    for root, dirs, files in os.walk(html_root):
        total_folders += 1
        for filename in files:
            if filename.endswith(('.html', '.xhtml')):
                filepath = Path(root) / filename
                # Skip already processed files
                if str(filepath) not in processed_files:
                    html_files.append(filepath)
    
    discovery_time = time.time() - start_discovery
    total_files = len(html_files)
    
    log.info(f"{'=' * 80}")
    log.info(f"📊 DISCOVERY COMPLETE")
    log.info(f"   Folders scanned: {total_folders:,}")
    log.info(f"   HTML files found: {len(html_files) + len(processed_files):,}")
    log.info(f"   Already processed: {len(processed_files):,}")
    log.info(f"   Remaining to process: {total_files:,}")
    log.info(f"   Time: {discovery_time:.2f}s")
    log.info(f"{'=' * 80}")
    
    if total_files == 0:
        log.info("✅ No new files to process (all files already ingested)")
        return {
            "files_processed": 0,
            "files_skipped": 0,
            "chunks_written": 0,
            "total_errors": 0,
            "errors": [],
            "resumed_from_checkpoint": len(processed_files) > 0
        }
    
    # =========================================================================
    # PHASE 2: PROCESSING & EMBEDDING
    # =========================================================================
    log.info("🚀 Phase 2: Processing and embedding...")
    start_processing = time.time()
    
    stats = {
        "files_processed": 0,
        "files_skipped": 0,
        "chunks_written": 0,
        "total_sections": 0,
        "errors": [],
    }
    
    # Batch accumulators
    ids_batch = []
    docs_batch = []
    metas_batch = []
    vecs_batch = []
    
    last_log_time = time.time()
    last_checkpoint_save = time.time()
    LOG_INTERVAL = 15  # seconds
    CHECKPOINT_INTERVAL = 300  # Save every 5 minutes
    
    def flush_batch():
        """Write batch to ChromaDB."""
        if ids_batch:
            try:
                collection.add(
                    ids=ids_batch,
                    documents=docs_batch,
                    embeddings=vecs_batch,
                    metadatas=metas_batch,
                )
                log.info(f"   💾 Wrote {len(ids_batch):,} chunks to ChromaDB")
                
                ids_batch.clear()
                docs_batch.clear()
                vecs_batch.clear()
                metas_batch.clear()
                
            except Exception as e:
                log.error(f"❌ ChromaDB write failed: {e}")
                raise HTTPException(
                    status_code=500,
                    detail=f"Database write failed: {e}"
                )
    
    def save_checkpoint():
        """Save checkpoint."""
        nonlocal last_checkpoint_save
        try:
            checkpoint_data = {
                "processed_files": list(processed_files),
                "stats": stats,
                "timestamp": datetime.utcnow().isoformat(),
            }
            with open(checkpoint_path, 'w') as f:
                json.dump(checkpoint_data, f)
            log.info(f"💾 Checkpoint saved: {len(processed_files):,} files")
            last_checkpoint_save = time.time()
        except Exception as e:
            log.error(f"Failed to save checkpoint: {e}")
    
    def log_progress(force=False):
        """Log progress with ETA."""
        nonlocal last_log_time
        current_time = time.time()
        
        if force or (current_time - last_log_time) >= LOG_INTERVAL:
            elapsed = current_time - start_processing
            processed = stats["files_processed"] + stats["files_skipped"]
            
            if processed > 0:
                rate = processed / elapsed
                remaining = total_files - processed
                eta_seconds = remaining / rate if rate > 0 else 0
                progress_pct = (processed / total_files) * 100
                
                eta_mins = int(eta_seconds // 60)
                eta_secs = int(eta_seconds % 60)
                
                log.info("")
                log.info(f"📊 PROGRESS: {processed:,}/{total_files:,} ({progress_pct:.1f}%)")
                log.info(f"   Processed: {stats['files_processed']:,} | Skipped: {stats['files_skipped']:,}")
                log.info(f"   Sections: {stats['total_sections']:,} | Chunks: {stats['chunks_written']:,}")
                log.info(f"   Rate: {rate:.1f} files/sec | ETA: {eta_mins}m {eta_secs}s")
                log.info("")
            
            last_log_time = current_time
    
    # Process each file
    for file_idx, filepath in enumerate(html_files, start=1):
        try:
            # Read HTML
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            
            if not html_content.strip():
                log.debug(f"Skipping empty file: {filepath.name}")
                stats["files_skipped"] += 1
                processed_files.add(str(filepath))
                continue
            
            # Parse HTML into structured document
            doc = parser.parse(html_content, filepath.name)
            stats["total_sections"] += len(doc.sections)
            
            if not doc.sections:
                log.debug(f"No sections found in: {filepath.name}")
                stats["files_skipped"] += 1
                processed_files.add(str(filepath))
                continue
            
            # Create semantic chunks
            chunks = chunker.chunk_document(doc)
            
            if not chunks:
                stats["files_skipped"] += 1
                processed_files.add(str(filepath))
                continue
            
            # Process each chunk
            for chunk in chunks:
                try:
                    # Generate embedding
                    vector = embed_text_func(chunk.content)
                    
                    # Build metadata (ChromaDB requires all values to be str, int, float, or bool - NOT None)
                    metadata = {
                        "doc_id": chunk.doc_id or "",
                        "celex_id": chunk.celex_id or "",
                        "section_id": chunk.section_id or "",
                        "section_type": chunk.section_type or "",
                        "section_title": chunk.section_title or "",
                        "parent_section": chunk.parent_section or "",
                        "sibling_sections": json.dumps(chunk.sibling_sections) if chunk.sibling_sections else "[]",
                        "chunk_index": chunk.chunk_index if chunk.chunk_index is not None else 0,
                        "total_chunks_in_section": chunk.total_chunks_in_section if chunk.total_chunks_in_section is not None else 1,
                        "document_order": chunk.document_order if chunk.document_order is not None else 0,
                        "source_filename": chunk.source_filename or "",
                        "document_title": chunk.document_title or "",
                        "document_type": chunk.document_type or "",
                        "document_date": chunk.document_date or "",
                        "oj_reference": chunk.oj_reference or "",
                        "content_type": chunk.content_type or "text",
                        "created_at": datetime.utcnow().isoformat(),
                    }
                    
                    # Add to batch
                    ids_batch.append(chunk.chunk_id)
                    docs_batch.append(chunk.content)
                    metas_batch.append(metadata)
                    vecs_batch.append(vector)
                    stats["chunks_written"] += 1
                    
                    # Flush if batch is full
                    if len(ids_batch) >= batch_size:
                        flush_batch()
                
                except Exception as e:
                    log.error(f"Embedding error for chunk {chunk.chunk_id}: {e}")
                    continue
            
            stats["files_processed"] += 1
            processed_files.add(str(filepath))
            
            # Progress logging
            if file_idx % 50 == 0:
                log_progress(force=True)
            else:
                log_progress()
            
            # Periodic checkpoint save
            if time.time() - last_checkpoint_save >= CHECKPOINT_INTERVAL:
                save_checkpoint()
        
        except Exception as e:
            log.error(f"❌ Error processing {filepath.name}: {e}")
            stats["errors"].append({
                "file": str(filepath.name),
                "error": str(e)
            })
            stats["files_skipped"] += 1
            processed_files.add(str(filepath))
    
    # Flush remaining
    flush_batch()
    
    # Final checkpoint save
    save_checkpoint()
    
    # Final summary
    total_time = time.time() - start_discovery
    processing_time = time.time() - start_processing
    
    log.info("")
    log.info(f"{'=' * 80}")
    log.info("✅ EUR-LEX INGESTION COMPLETE")
    log.info(f"{'=' * 80}")
    log.info("📊 STATISTICS")
    log.info(f"   Files found: {len(html_files) + len(processed_files):,}")
    log.info(f"   Files processed: {stats['files_processed']:,}")
    log.info(f"   Files skipped: {stats['files_skipped']:,}")
    log.info(f"   Sections extracted: {stats['total_sections']:,}")
    log.info(f"   Chunks written: {stats['chunks_written']:,}")
    log.info(f"   Errors: {len(stats['errors'])}")
    log.info("")
    log.info("⏱️ TIMING")
    log.info(f"   Discovery: {discovery_time:.2f}s")
    log.info(f"   Processing: {processing_time:.2f}s")
    log.info(f"   Total: {total_time:.2f}s ({total_time/60:.1f} minutes)")
    if stats['files_processed'] > 0 and processing_time > 0:
        log.info(f"   Rate: {stats['files_processed']/processing_time:.2f} files/sec")
    log.info(f"{'=' * 80}")
    
    return {
        "files_processed": stats["files_processed"],
        "files_skipped": stats["files_skipped"],
        "chunks_written": stats["chunks_written"],
        "total_sections": stats["total_sections"],
        "total_errors": len(stats["errors"]),
        "errors": stats["errors"][:10],
        "total_files_found": len(html_files) + len(processed_files),
        "discovery_time_seconds": discovery_time,
        "processing_time_seconds": processing_time,
        "total_time_seconds": total_time,
        "resumed_from_checkpoint": resume and len(processed_files) > 0,
        "checkpoint_file": str(checkpoint_path),
    }


# =============================================================================
# SINGLE FILE PROCESSING (for API uploads)
# =============================================================================

def process_single_eurlex_html(
    filename: str,
    html_content: str,
    collection,
    embed_text_func: Callable[[str], List[float]],
    max_chunk_chars: int = 2000,
    logger_instance=None,
) -> Dict[str, Any]:
    """
    Process a single uploaded EUR-Lex HTML file.
    
    Args:
        filename: Original filename
        html_content: HTML content as string
        collection: ChromaDB collection
        embed_text_func: Embedding function
        max_chunk_chars: Maximum chunk size
        logger_instance: Logger
    
    Returns:
        Dict with processing results
    """
    import json
    
    log = logger_instance or logger
    
    parser = EURLexHTMLParser()
    chunker = SemanticChunker(max_chunk_chars=max_chunk_chars)
    
    # Parse document
    doc = parser.parse(html_content, filename)
    
    if not doc.sections:
        raise HTTPException(
            status_code=400,
            detail="No content found in HTML document"
        )
    
    # Create chunks
    chunks = chunker.chunk_document(doc)
    
    if not chunks:
        raise HTTPException(
            status_code=400,
            detail="No chunks created from document"
        )
    
    # Embed and store
    ids = []
    for chunk in chunks:
        try:
            vector = embed_text_func(chunk.content)
            
            metadata = {
                "doc_id": chunk.doc_id or "",
                "celex_id": chunk.celex_id or "",
                "section_id": chunk.section_id or "",
                "section_type": chunk.section_type or "",
                "section_title": chunk.section_title or "",
                "chunk_index": chunk.chunk_index if chunk.chunk_index is not None else 0,
                "source_filename": chunk.source_filename or "",
                "document_title": chunk.document_title or "",
                "document_type": chunk.document_type or "",
                "created_at": datetime.utcnow().isoformat(),
            }
            
            collection.add(
                ids=[chunk.chunk_id],
                documents=[chunk.content],
                metadatas=[metadata],
                embeddings=[vector],
            )
            
            ids.append(chunk.chunk_id)
            
        except Exception as e:
            log.error(f"Failed to process chunk: {e}")
            continue
    
    return {
        "file": filename,
        "doc_id": doc.celex_id or filename,
        "celex_id": doc.celex_id,
        "title": doc.title,
        "document_type": doc.document_type,
        "sections": len(doc.sections),
        "chunks": len(ids),
        "chunk_ids": ids,
    }


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "ingest_eurlex_html_directory",
    "process_single_eurlex_html",
]
