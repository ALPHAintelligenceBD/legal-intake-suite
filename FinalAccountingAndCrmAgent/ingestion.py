"""Ingestion and Text Extraction Module for RAG System

Handles:
- Text extraction from PDF, TXT, MD, CSV files
- CELEX-boundary-aware chunking
- CSV ingestion with metadata
- Generic file ingestion
"""

from __future__ import annotations

import csv
import io
import logging
import re
import sys
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

# Increase CSV field size limit to handle large text fields (Windows compatible)
csv.field_size_limit(min(sys.maxsize, 2147483647))

# PyMuPDF availability check
try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False

logger = logging.getLogger(__name__)

# CELEX regex pattern (lightweight detection)
CELEX_PATTERN = re.compile(r"(\d{5}[A-Z]\d{4}(?:\([0-9]{2}\))?)")


# ---------------------------------------------------------------------------
# CELEX Detection
# ---------------------------------------------------------------------------


def detect_celex(text: str) -> Optional[str]:
    """Extract first CELEX-like identifier from text."""
    match = CELEX_PATTERN.search(text)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# Chunking Functions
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


def chunk_at_celex_boundary(act_text: str, celex_id: str, max_chars: int) -> List[str]:
    """
    Chunk act_raw_text following the CELEX-boundary rule:
    - Start at CELEX, never cross to another CELEX
    - Cut at ~1000 chars OR next CELEX boundary, whichever comes FIRST

    Since each CSV row is ONE act with ONE CELEX, we split on max_chars without crossing.
    """
    if not act_text or not act_text.strip():
        return []

    chunks = []
    start = 0
    text_len = len(act_text)

    while start < text_len:
        end = min(start + max_chars, text_len)
        chunk_text = act_text[start:end].strip()

        if chunk_text:
            chunks.append(chunk_text)

        start = end

    return chunks


# ---------------------------------------------------------------------------
# Text Extraction
# ---------------------------------------------------------------------------


def extract_text_from_pdf(blob: bytes) -> str:
    """Extract text from PDF bytes using PyMuPDF."""
    if not PYMUPDF_AVAILABLE:
        raise HTTPException(status_code=500, detail="PyMuPDF not installed, cannot process PDFs")

    try:
        pages = []
        with fitz.open(stream=io.BytesIO(blob), filetype="pdf") as doc:
            for page in doc:
                text = page.get_text("text")
                if text and text.strip():
                    pages.append(text)
        return "\n\n".join(pages)
    except Exception as e:
        logger.error(f"PDF extraction error: {e}")
        raise HTTPException(status_code=500, detail=f"PDF extraction failed: {e}")


def extract_text_from_file(filename: str, blob: bytes) -> str:
    """Extract text from uploaded file based on extension."""
    lower_name = filename.lower()

    if lower_name.endswith(".pdf"):
        return extract_text_from_pdf(blob)
    elif lower_name.endswith((".txt", ".md", ".csv")):
        try:
            return blob.decode("utf-8")
        except UnicodeDecodeError:
            return blob.decode("latin-1", errors="ignore")
    else:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type: {filename}. Supported: .pdf, .txt, .md, .csv"
        )


# ---------------------------------------------------------------------------
# CSV Ingestion (EUR-Lex)
# ---------------------------------------------------------------------------


def ingest_csv(
    filename: str,
    text_content: str,
    collection,
    embed_text_func,
    max_chunk_chars: int,
    logger_instance=None
) -> Dict[str, Any]:
    """Process eurlex_clean.csv with CELEX-boundary-aware chunking.

    CRITICAL RULE: Start at CELEX ID, never cross it.
    Chunks named: CELEX#001, CELEX#002, etc.

    Args:
        filename: Name of the CSV file
        text_content: CSV file content as string
        collection: ChromaDB collection object
        embed_text_func: Function to generate embeddings
        max_chunk_chars: Maximum characters per chunk
        logger_instance: Logger instance (optional)
    """
    log = logger_instance or logger

    reader = csv.DictReader(io.StringIO(text_content))

    # Validate required columns
    fieldnames = reader.fieldnames or []
    if "CELEX" not in fieldnames or "act_raw_text" not in fieldnames:
        raise HTTPException(
            status_code=400,
            detail="CSV must contain 'CELEX' and 'act_raw_text' columns"
        )

    rows_ok = 0
    rows_skipped = 0
    chunks_written = 0

    ids_batch = []
    docs_batch = []
    metas_batch = []
    vecs_batch = []

    # Batch size for ChromaDB writes (max is ~5461, so 5000 is safe)
    CHROMA_BATCH_SIZE = 5000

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
                log.info(f"✅ Wrote batch of {len(ids_batch)} chunks")
                
                # Clear memory
                ids_batch.clear()
                docs_batch.clear()
                vecs_batch.clear()
                metas_batch.clear()
            except Exception as e:
                log.error(f"ChromaDB batch write failed: {e}")
                raise HTTPException(status_code=500, detail=f"Database write failed: {e}")

    for row_num, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
        celex = row.get("CELEX", "").strip()
        act_text = row.get("act_raw_text", "").strip()

        if not act_text:
            log.warning(f"Row {row_num}: Empty act_raw_text, skipping")
            rows_skipped += 1
            continue

        if not celex:
            # Fallback for missing CELEX
            celex = f"UNKNOWN_{uuid.uuid4().hex[:8]}"

        # CELEX-boundary chunking (never cross CELEX)
        chunks = chunk_at_celex_boundary(act_text, celex, max_chunk_chars)

        if not chunks:
            rows_skipped += 1
            continue

        rows_ok += 1

        # Process each chunk with unique UUID-based IDs (not CELEX-based)
        for chunk_idx, chunk_text in enumerate(chunks, start=1):
            # Generate unique chunk ID (UUID-based, decoupled from CELEX)
            chunk_id = uuid.uuid4().hex[:16]  # 16-char unique ID

            # Build metadata from all available columns
            metadata = {
                "doc_id": celex,                        # Grouping by CELEX
                "chunk_id": chunk_id,                   # Unique identifier
                "chunk_index": chunk_idx - 1,           # 0-indexed position
                "source_filename": filename,
                "CELEX": celex,                         # For hybrid search filtering
                "celex_id": celex,                      # Backward compatibility
                "celex_raw": celex,                     # Backward compatibility
                "created_at": datetime.utcnow().isoformat(),
            }

            # Add all CSV columns as metadata (skip act_raw_text to save space)
            for key, value in row.items():
                if value and value.strip() and key not in ["act_raw_text"]:
                    metadata[key] = value.strip()

            # Prepend CELEX to chunk text for semantic + exact retrieval
            # This ensures CELEX queries can match even when act_raw_text is split
            searchable_chunk = f"[CELEX: {celex}]\n{chunk_text}"

            # Embed and batch
            try:
                vector = embed_text_func(searchable_chunk)
                ids_batch.append(chunk_id)
                docs_batch.append(searchable_chunk)
                metas_batch.append(metadata)
                vecs_batch.append(vector)
                chunks_written += 1

                # Flush when batch is full
                if len(ids_batch) >= CHROMA_BATCH_SIZE:
                    flush_batch()

            except Exception as e:
                log.error(f"Failed to embed chunk {chunk_id}: {e}")
                continue
        
        # Progress logging
        if rows_ok % 100 == 0:
            log.info(f"Progress: {rows_ok} rows processed, {chunks_written} chunks written")

    # Flush final batch
    flush_batch()
    
    log.info(f"✅ CSV ingestion complete: {chunks_written} chunks written from {rows_ok} rows")

    return {
        "file": filename,
        "rows_ok": rows_ok,
        "rows_skipped": rows_skipped,
        "chunks_written": chunks_written,
    }


# ---------------------------------------------------------------------------
# Generic File Ingestion
# ---------------------------------------------------------------------------


def ingest_generic_file(
    filename: str,
    text_content: str,
    collection,
    embed_text_func,
    max_chunk_chars: int,
    chunk_overlap: int,
    logger_instance=None
) -> Dict[str, Any]:
    """Ingest non-CSV files (TXT, PDF, MD).

    Args:
        filename: Name of the file
        text_content: File content as string
        collection: ChromaDB collection object
        embed_text_func: Function to generate embeddings
        max_chunk_chars: Maximum characters per chunk
        chunk_overlap: Overlap between chunks
        logger_instance: Logger instance (optional)
    """
    log = logger_instance or logger

    chunks = chunk_text(text_content, max_chunk_chars, chunk_overlap)

    if not chunks:
        raise HTTPException(status_code=400, detail="No content to index after chunking")

    doc_id = str(uuid.uuid4())
    celex_id = detect_celex(text_content)

    ids_batch = []
    docs_batch = []
    metas_batch = []
    vecs_batch = []

    for chunk_idx, chunk_text in enumerate(chunks):
        chunk_id = f"{doc_id}_chunk_{chunk_idx}"

        metadata = {
            "doc_id": doc_id,
            "chunk_id": chunk_id,
            "chunk_index": chunk_idx,
            "source_filename": filename,
            "celex_id": celex_id,
            "created_at": datetime.utcnow().isoformat(),
        }

        try:
            vector = embed_text_func(chunk_text)
            ids_batch.append(chunk_id)
            docs_batch.append(chunk_text)
            metas_batch.append(metadata)
            vecs_batch.append(vector)
        except Exception as e:
            log.error(f"Failed to embed chunk {chunk_id}: {e}")
            continue

    if ids_batch:
        try:
            collection.add(
                ids=ids_batch,
                documents=docs_batch,
                embeddings=vecs_batch,
                metadatas=metas_batch,
            )
            log.info(f"✅ Ingested {len(ids_batch)} chunks from {filename}")
        except Exception as e:
            log.error(f"ChromaDB add failed: {e}")
            raise HTTPException(status_code=500, detail=f"Database write failed: {e}")

    return {
        "file": filename,
        "chunks": len(ids_batch),
        "ids": ids_batch,
        "doc_id": doc_id,
        "celex_id": celex_id,
    }
