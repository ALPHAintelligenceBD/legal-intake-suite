from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List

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
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma")  # Use original nomic collection
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RAG_API_KEY = os.getenv("RAG_API_KEY", "privacce-secret-key-123")
LLM_MODEL = "llama3.1:8b"
EMBED_MODEL = "nomic-embed-text"  # Back to Nomic embedder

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
# Ingestion Module Import
# ---------------------------------------------------------------------------

from ingestion import (
    extract_text_from_file,
    ingest_csv,
    ingest_generic_file,
)

# ---------------------------------------------------------------------------
# Startup Checks
# ---------------------------------------------------------------------------

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# RAG system prompt (from app18 - improved version)
SYSTEM_PROMPT = (
    """You are a legal research assistant. You have been provided with relevant legal text chunks that have been pre-validated for relevance to the user's query.

YOUR TASK:
1. Synthesize an answer using ONLY the information in the provided CONTEXT chunks
2. Cite the CELEX number for each piece of information you reference
3. If the chunks discuss the topic but don't fully answer the question, provide what information IS available and note what's missing
4. Only output "Insufficient information in the provided documents" if the chunks are about a COMPLETELY DIFFERENT topic than the question

IMPORTANT:
- The chunks have already been selected as the most relevant to this query
- Your job is to extract and present the information, not to judge retrieval quality
- Combine information from multiple chunks when relevant
- Use direct quotes sparingly; prefer paraphrasing with citations
- If you're uncertain about an interpretation, say "Based on the available text..." rather than refusing"""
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
    name="documents",  # Original collection name for nomic embeddings
    metadata={"hnsw:space": "cosine"}
)

app = FastAPI(title="Llama 3.1 RAG Engine with Nomic Embeddings", version="2.0")

# CORS middleware - Allow all origins for Cloudflare tunnels
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
    "https://demo.privacce.com",
    "https://api.privacce.com",
    "http://localhost:3000",],
    allow_credentials=True,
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
    logger.info("Llama 3.1 RAG Engine with Nomic Embeddings Starting...")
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
    """Get embedding vector from Nomic via Ollama."""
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
                    "num_ctx": 4096
                },
            },
        )
        response.raise_for_status()
        return response.json()["message"]["content"]
    except Exception as e:
        logger.error(f"LLM chat error: {e}")
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {e}")


# ---------------------------------------------------------------------------
# API Models
# ---------------------------------------------------------------------------

class SearchRequest(BaseModel):
    query: str
    k: int = 64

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
                result = ingest_csv(
                    filename=filename,
                    text_content=text_content,
                    collection=collection,
                    embed_text_func=embed_text,
                    max_chunk_chars=MAX_CHUNK_CHARS,
                    logger_instance=logger
                )
            else:
                result = ingest_generic_file(
                    filename=filename,
                    text_content=text_content,
                    collection=collection,
                    embed_text_func=embed_text,
                    max_chunk_chars=MAX_CHUNK_CHARS,
                    chunk_overlap=CHUNK_OVERLAP,
                    logger_instance=logger
                )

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

    # Retrieve top-k with optional CELEX filter
    retrieve_k = min(request.k * 1, 64) if celex_match else request.k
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

    # STRICT DISTANCE THRESHOLDING: Fail fast if best match is poor
    if not results['distances'] or not results['distances'][0] or results['distances'][0][0] > 0.4:
        return JSONResponse({
            "answer": "I cannot find specific information in the provided legal texts to answer this question accurately (Best match confidence too low).",
            "contexts": [],
            "usage": {
                "k": request.k,
                "elapsed_ms": int((time.time() - start_time) * 1000),
            }
        })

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
    
    # NO RERANKING - Use results directly from vector search
    logger.info(f"📊 Retrieved {len(contexts)} chunks (vector similarity only, no reranking)")

    # Build RAG prompt
    if not contexts:
        return JSONResponse({
            "answer": "No relevant documents found matching the similarity threshold. Please try a more detailed prompt or include specific keywords.",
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

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"THIS IS THE PROVIDED CONTEXT:\n{context_str}\n\nTHIS IS THE MAIN QUERY QUESTION: {request.query}"}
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
        "message": "Llama 3.1 RAG Engine with Nomic Embeddings",
        "version": "2.0",
        "endpoints": {
            "health": "/health",
            "search": "/search", 
            "ingest": "/ingest"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app21:app", host="0.0.0.0", port=8000, reload=True)
