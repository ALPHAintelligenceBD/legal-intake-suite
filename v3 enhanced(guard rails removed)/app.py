"""FastAPI RAG Engine with Llama 3.1 8B + ChromaDB + Ollama (Windows-compatible)

Minimal, reliable semantic search service that:
- Uses llama3.1:8b for generation
- Uses nomic-embed-text for embeddings
- Works with empty index (no crashes)
- Supports PDF, TXT, CSV ingestion
- CELEX-aware metadata storage
"""

from __future__ import annotations

import csv
import io
import logging
import os
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Increase CSV field size limit to handle large text fields (Windows compatible)
csv.field_size_limit(min(sys.maxsize, 2147483647))

import chromadb
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile, BackgroundTasks, Depends, Security
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

# Environment variables with sensible defaults
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma")
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RAG_API_KEY = os.getenv("RAG_API_KEY", "privacce-secret-key-123") # Default for dev, change in prod!
LLM_MODEL = "llama3.1:8b"
EMBED_MODEL = "nomic-embed-text"

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(api_key: str = Security(api_key_header)):
    """Verify API key for protected endpoints."""
    if not api_key or api_key != RAG_API_KEY:
        raise HTTPException(
            status_code=403,
            detail="Could not validate credentials. Please provide a valid X-API-Key header."
        )
    return api_key

# ---------------------------------------------------------------------------
# Startup Checks
# ---------------------------------------------------------------------------


# try:
#     import fitz  # PyMuPDF
#     PYMUPDF_AVAILABLE = True
# except ImportError:
#     PYMUPDF_AVAILABLE = False

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# CELEX regex pattern (lightweight detection)
CELEX_PATTERN = re.compile(r"(\d{5}[A-Z]\d{4}(?:\([0-9]{2}\))?)")

# RAG system prompt
SYSTEM_PROMPT = (
    "Answer strictly from the provided CONTEXT. "
    "If the answer isn't in context, say you don't have enough information. "
    "Include CELEX identifiers when present."
)

# ---------------------------------------------------------------------------
# Clients (Ollama HTTP + ChromaDB)
# ---------------------------------------------------------------------------

http_client = httpx.Client(base_url=OLLAMA_BASE_URL, timeout=120.0)
Path(CHROMA_PATH).mkdir(parents=True, exist_ok=True)

# Disable ChromaDB telemetry to prevent errors
from chromadb.config import Settings
chroma_client = chromadb.PersistentClient(
    path=CHROMA_PATH,
    settings=Settings(anonymized_telemetry=False)
)

collection = chroma_client.get_or_create_collection(
    name="documents",
    metadata={"hnsw:space": "cosine"}
)

app = FastAPI(title="Llama 3.1 RAG Engine", version="1.0")

# CORS middleware - Allow all origins for Cloudflare tunnels
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
    "https://demo.privacce.com",
    "https://api.privacce.com",
    "http://localhost:3000",],
    allow_credentials=True,  # Must be False when allow_origins=["*"]
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["*"]
)

# ---------------------------------------------------------------------------
# Startup Checks
# ---------------------------------------------------------------------------


def check_ollama_models() -> Dict[str, Any]:
    """Check if required Ollama models are available."""
    try:
        response = http_client.get("/api/tags")
        response.raise_for_status()
        data = response.json()

        available_models = [m["name"] for m in data.get("models", [])]
        llm_available = any(LLM_MODEL in name for name in available_models)
        embed_available = any(EMBED_MODEL in name for name in available_models)

        return {
            "ollama_ok": True,
            "llm_available": llm_available,
            "embed_available": embed_available,
            "available_models": available_models,
        }
    except Exception as e:
        logger.error(f"Ollama check failed: {e}")
        return {
            "ollama_ok": False,
            "error": str(e),
        }


@app.on_event("startup")
async def startup_event():
    """Startup checks and logging."""
    logger.info("=" * 60)
    logger.info("Llama 3.1 RAG Engine Starting...")
    logger.info(f"Ollama Base URL: {OLLAMA_BASE_URL}")
    logger.info(f"ChromaDB Path: {CHROMA_PATH}")
    logger.info(f"LLM Model: {LLM_MODEL}")
    logger.info(f"Embedding Model: {EMBED_MODEL}")

    status = check_ollama_models()

    if not status.get("ollama_ok"):
        logger.warning("⚠️  Cannot connect to Ollama. Ensure it's running.")
        logger.warning("   Download from: https://ollama.com/download")
    else:
        if not status.get("llm_available"):
            logger.warning(f"⚠️  LLM model '{LLM_MODEL}' not found.")
            logger.warning(f"   Pull it with: ollama pull {LLM_MODEL}")

        if not status.get("embed_available"):
            logger.warning(f"⚠️  Embedding model '{EMBED_MODEL}' not found.")
            logger.warning(f"   Pull it with: ollama pull {EMBED_MODEL}")

        if status.get("llm_available") and status.get("embed_available"):
            logger.info("✅ All required models are available!")

    count = collection.count()
    logger.info(f"📊 Current document chunks in ChromaDB: {count}")
    logger.info("=" * 60)


# ---------------------------------------------------------------------------
# Ollama API Helpers
# ---------------------------------------------------------------------------


def embed_text(text: str) -> List[float]:
    """Get embedding vector from Ollama."""
    try:
        response = http_client.post(
            "/api/embeddings",
            json={"model": EMBED_MODEL, "prompt": text},
        )
        response.raise_for_status()
        return response.json()["embedding"]
    except Exception as e:
        logger.error(f"Embedding error: {e}")
        raise HTTPException(status_code=500, detail=f"Embedding failed: {e}")


def chat_llm(messages: List[Dict[str, str]]) -> str:
    """Call Ollama chat API."""
    try:
        response = http_client.post(
            "/api/chat",
            json={
                "model": LLM_MODEL,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": 0.0,
                    "num_ctx": 4096  # Explicitly set context window to prevent OOM/500 errors
                },
            },
        )
        response.raise_for_status()
        return response.json()["message"]["content"]
    except Exception as e:
        logger.error(f"LLM chat error: {e}")
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {e}")


# ---------------------------------------------------------------------------
# Chunking & CELEX Detection
# ---------------------------------------------------------------------------


def detect_celex(text: str) -> Optional[str]:
    """Extract first CELEX-like identifier from text."""
    match = CELEX_PATTERN.search(text)
    return match.group(1) if match else None


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> List[str]:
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


def chunk_at_celex_boundary(act_text: str, celex_id: str, max_chars: int = MAX_CHUNK_CHARS) -> List[str]:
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


def ingest_csv(filename: str, text_content: str) -> Dict[str, Any]:
    """Process eurlex_clean.csv with CELEX-boundary-aware chunking.

    CRITICAL RULE: Start at CELEX ID, never cross it.
    Chunks named: CELEX#001, CELEX#002, etc.
    """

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
                logger.info(f"✅ Wrote batch of {len(ids_batch)} chunks")
                
                # Clear memory
                ids_batch.clear()
                docs_batch.clear()
                vecs_batch.clear()
                metas_batch.clear()
            except Exception as e:
                logger.error(f"ChromaDB batch write failed: {e}")
                raise HTTPException(status_code=500, detail=f"Database write failed: {e}")

    for row_num, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
        celex = row.get("CELEX", "").strip()
        act_text = row.get("act_raw_text", "").strip()

        if not act_text:
            logger.warning(f"Row {row_num}: Empty act_raw_text, skipping")
            rows_skipped += 1
            continue

        if not celex:
            # Fallback for missing CELEX
            celex = f"UNKNOWN_{uuid.uuid4().hex[:8]}"

        # CELEX-boundary chunking (never cross CELEX)
        chunks = chunk_at_celex_boundary(act_text, celex, MAX_CHUNK_CHARS)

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
                vector = embed_text(searchable_chunk)
                ids_batch.append(chunk_id)
                docs_batch.append(searchable_chunk)
                metas_batch.append(metadata)
                vecs_batch.append(vector)
                chunks_written += 1

                # Flush when batch is full
                if len(ids_batch) >= CHROMA_BATCH_SIZE:
                    flush_batch()

            except Exception as e:
                logger.error(f"Failed to embed chunk {chunk_id}: {e}")
                continue
        
        # Progress logging
        if rows_ok % 100 == 0:
            logger.info(f"Progress: {rows_ok} rows processed, {chunks_written} chunks written")

    # Delete old chunks for these CELEXs, then add new (upsert behavior)
    # Note: With batch processing, we should ideally delete before processing or handle differently
    # For now, we'll keep the deletion logic but it might be less efficient if done per CELEX
    # A better approach for large datasets is to clear the collection or use a different strategy
    # But to keep it simple and safe, we'll just flush the final batch.
    
    flush_batch()
    
    logger.info(f"✅ CSV ingestion complete: {chunks_written} chunks written from {rows_ok} rows")

    return {
        "file": filename,
        "rows_ok": rows_ok,
        "rows_skipped": rows_skipped,
        "chunks_written": chunks_written,
    }


# ---------------------------------------------------------------------------
# Generic File Ingestion
# ---------------------------------------------------------------------------


def ingest_generic_file(filename: str, text_content: str) -> Dict[str, Any]:
    """Ingest non-CSV files (TXT, PDF, MD)."""

    chunks = chunk_text(text_content)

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
            vector = embed_text(chunk_text)
            ids_batch.append(chunk_id)
            docs_batch.append(chunk_text)
            metas_batch.append(metadata)
            vecs_batch.append(vector)
        except Exception as e:
            logger.error(f"Failed to embed chunk {chunk_id}: {e}")
            continue

    if ids_batch:
        try:
            collection.add(
                ids=ids_batch,
                documents=docs_batch,
                embeddings=vecs_batch,
                metadatas=metas_batch,
            )
            logger.info(f"✅ Ingested {len(ids_batch)} chunks from {filename}")
        except Exception as e:
            logger.error(f"ChromaDB add failed: {e}")
            raise HTTPException(status_code=500, detail=f"Database write failed: {e}")

    return {
        "file": filename,
        "chunks": len(ids_batch),
        "ids": ids_batch,
        "doc_id": doc_id,
        "celex_id": celex_id,
    }


# ---------------------------------------------------------------------------
# API Models
# ---------------------------------------------------------------------------


class SearchRequest(BaseModel):
    query: str
    k: int = 5


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------


@app.get("/health")
def health_check() -> JSONResponse:
    """Health check with model availability status."""
    status = check_ollama_models()

    payload = {
        "status": "ok",
        "models": {
            "llm": LLM_MODEL,
            "embed": EMBED_MODEL,
            "llm_available": status.get("llm_available", False),
            "embed_available": status.get("embed_available", False),
        },
        "ollama": status,
        "chunks_indexed": collection.count(),
        "chroma_path": CHROMA_PATH,
    }

    return JSONResponse(payload)


@app.post("/ingest")
async def ingest_files(files: List[UploadFile] = File(...)) -> JSONResponse:
    """Ingest PDF, TXT, MD, or CSV files."""

    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    results = []

    for upload in files:
        filename = upload.filename or "unknown"
        logger.info(f"📥 Ingesting: {filename}")

        try:
            blob = await upload.read()
            text_content = extract_text_from_file(filename, blob)

            # Route to CSV or generic handler
            if filename.lower().endswith(".csv"):
                result = ingest_csv(filename, text_content)
            else:
                result = ingest_generic_file(filename, text_content)

            results.append(result)

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to ingest {filename}: {e}")
            raise HTTPException(status_code=500, detail=f"Ingestion failed for {filename}: {e}")

    return JSONResponse({
        "message": "Ingestion complete",
        "files_processed": len(results),
        "results": results,
    })


@app.post("/search")
async def search(request: SearchRequest) -> JSONResponse:
    """Semantic search with RAG-powered answer generation + Hybrid CELEX filtering."""

    start_time = time.time()

    # Check if collection is empty
    if collection.count() == 0:
        return JSONResponse({
            "answer": "No documents ingested yet.",
            "contexts": [],
            "usage": {
                "k": request.k,
                "elapsed_ms": int((time.time() - start_time) * 1000),
            }
        })

    # HYBRID SEARCH: Detect CELEX in query for exact matching
    celex_pattern = re.compile(r'\b(3\d{4}[A-Z]\d{4})\b')
    celex_match = celex_pattern.search(request.query)

    where_filter = None
    query_boosted = request.query

    # QUERY EXPANSION: Boost obligation/objective queries with legal terms
    query_lower = request.query.lower()
    if any(term in query_lower for term in ["main obligation", "objectives", "summarize", "obligation in"]):
        query_boosted += " Article Articles obligations shall scope objective purpose requirements"
        logger.info("🔍 Query expansion: added legal terms for obligation query")

    if celex_match:
        # Exact CELEX found → apply metadata filter
        target_celex = celex_match.group(1)
        where_filter = {"CELEX": target_celex}
        logger.info(f"🔍 Hybrid search: filtering by CELEX={target_celex}")

        # Also boost query with repeated CELEX for better semantic matching
        query_boosted = f"{query_boosted} {target_celex} {target_celex} {target_celex}"

    # Embed query (boosted if CELEX detected)
    try:
        query_vector = embed_text(query_boosted)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Query embedding failed: {e}")

    # Retrieve top-k with optional CELEX filter (retrieve more for pooling)
    retrieve_k = min(request.k * 2, 20) if celex_match else request.k
    try:
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=retrieve_k,
            where=where_filter,  # Apply CELEX filter if detected
            include=["documents", "metadatas", "distances"],
        )
    except Exception as e:
        logger.error(f"ChromaDB query failed: {e}")
        raise HTTPException(status_code=500, detail=f"Search failed: {e}")

    # Parse results
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    contexts = []
    for idx, (doc, meta, dist) in enumerate(zip(documents, metadatas, distances)):
        contexts.append({
            "id": meta.get("chunk_id", f"chunk_{idx}"),
            "text": doc,
            "metadata": meta,
            "distance": dist,
        })

    # CELEX-LEVEL POOLING: Keep best 2-3 diverse chunks from top CELEX
    # if celex_match and len(contexts) > request.k:
    #     # Group by CELEX
    #     from collections import defaultdict
    #     celex_groups = defaultdict(list)
    #     for ctx in contexts:
    #         ctx_celex = ctx["metadata"].get("CELEX") or ctx["metadata"].get("celex_id")
    #         celex_groups[ctx_celex].append(ctx)

    #     # Take top CELEX group, select best 2-3 chunks with diverse indices
    #     top_celex = list(celex_groups.keys())[0] if celex_groups else None
    #     if top_celex and len(celex_groups[top_celex]) > 1:
    #         top_chunks = celex_groups[top_celex]
    #         # Sort by distance
    #         top_chunks.sort(key=lambda x: x["distance"])
    #         # Select chunks with diverse chunk_index to avoid consecutive chunks
    #         selected = [top_chunks[0]]  # Always take best
    #         for chunk in top_chunks[1:]:
    #             if len(selected) >= min(3, request.k):
    #                 break
    #             # Check if chunk_index is diverse (not adjacent)
    #             if all(abs(chunk["metadata"].get("chunk_index", 0) - s["metadata"].get("chunk_index", 0)) > 3
    #                    for s in selected):
    #                 selected.append(chunk)
    #             elif len(selected) < 2:  # Always take at least 2
    #                 selected.append(chunk)
    #         contexts = selected
    #         logger.info(f"🔍 CELEX pooling: selected {len(selected)} diverse chunks from {top_celex}")
    #     else:
    #         contexts = contexts[:request.k]
    # else:
    #     contexts = contexts[:request.k]

    # Build RAG prompt
    if not contexts:
        return JSONResponse({
            "answer": "No relevant documents found for your query.",
            "contexts": [],
            "usage": {
                "k": request.k,
                "elapsed_ms": int((time.time() - start_time) * 1000),
            }
        })

    context_blocks = []
    for ctx in contexts:
        celex = ctx["metadata"].get("celex_id") or ctx["metadata"].get("CELEX")
        citation = f"[{celex}]" if celex else ""
        context_blocks.append(f"{citation}\n{ctx['text']}")

    context_str = "\n\n---\n\n".join(context_blocks)

    # ANSWER GUARDRAIL: Check if contexts contain substantive legal text
    # query_lower = request.query.lower()
    # if any(term in query_lower for term in ["main obligation", "objectives", "summarize"]):
    #     # Check if at least one context has legal obligation keywords
    #     has_legal_content = any(
    #         any(keyword in ctx["text"].lower() for keyword in ["shall", "obligation", "objective", "prohibit", "require", "must"])
    #         for ctx in contexts
    #     )
    #     if not has_legal_content:
    #         # Return safe response instead of hallucinating
    #         celex_ids = list(set(ctx["metadata"].get("CELEX") or ctx["metadata"].get("celex_id") for ctx in contexts if ctx["metadata"].get("CELEX") or ctx["metadata"].get("celex_id")))
    #         celex_str = ", ".join(celex_ids) if celex_ids else "the queried document"
    #         return JSONResponse({
    #             "answer": f"Not enough substantive information in the retrieved sections of {celex_str}. The matched chunks appear to be technical annexes or tables. Please try rephrasing your query to include specific article numbers (e.g., 'Article 3 objectives').",
    #             "contexts": contexts,
    #             "usage": {
    #                 "k": request.k,
    #                 "elapsed_ms": int((time.time() - start_time) * 1000),
    #             }
    #         })

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"CONTEXT:\n{context_str}\n\nQUESTION: {request.query}"}
    ]

    # Generate answer
    try:
        answer = chat_llm(messages)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Answer generation failed: {e}")

    elapsed_ms = int((time.time() - start_time) * 1000)
    logger.info(f"🔍 Search completed in {elapsed_ms}ms, retrieved {len(contexts)} contexts")

    return JSONResponse({
        "answer": answer,
        "contexts": contexts,
        "usage": {
            "k": request.k,
            "elapsed_ms": elapsed_ms,
        }
    })


# ---------------------------------------------------------------------------
# Main (for direct execution)
# ---------------------------------------------------------------------------

@app.get("/")
def read_root():
    """Root endpoint"""
    return {
        "message": "Llama 3.1 RAG Engine",
        "version": "2.0",
        "endpoints": {
            "health": "/health",
            "search": "/search", 
            "ingest": "/ingest"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
