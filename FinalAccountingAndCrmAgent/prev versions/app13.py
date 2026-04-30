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

# RAG system prompt
SYSTEM_PROMPT = (
    "You are a strict legal assistant. You are forbidden from using your own knowledge. "
    "You have been provided with specific legal text chunks in the CONTEXT. "
    "Your task is to EXTRACT the answer solely from these chunks. "
    "1. If the CONTEXT does not contain the exact answer, you must output: 'Insufficient information in the provided documents.' "
    "2. Do not summarize general legal principles unless they are explicitly written in the CONTEXT. "
    "3. Always cite the CELEX number for every statement you make. Especially if it about anything related to the legal field."
)

# Sandwiching prompt instructions (configurable for testing)
INSTRUCTION_BEFORE_CONTEXT = (
    "Pay close attention to the following legal documents to answer the user's question."
)

INSTRUCTION_AFTER_CONTEXT = (
    "Based strictly on the above context, provide a precise answer to the user's question. "
    "Do not use any external knowledge.The user query is re-added at the end for better understanding of tasks"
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
                    "num_ctx": 20000  # Explicitly set context window to prevent OOM/500 errors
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
    # similarity_threshold: float = 0.6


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

    # Retrieve top-k with optional CELEX filter (retrieve more for pooling)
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
    # Distance > 0.27 implies Similarity < 0.73
    if not results['distances'] or not results['distances'][0] or results['distances'][0][0] > 0.30:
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
        # # Calculate cosine similarity (1 - cosine distance)
        # similarity_score = 1.0 - dist
        
        # # Guardrail: Reject chunks below threshold
        # if similarity_score < request.similarity_threshold:
        #     continue

        contexts.append({
            "id": meta.get("chunk_id", f"chunk_{idx}"),
            "text": doc,
            "metadata": meta,
            "distance": dist,
            # "score": similarity_score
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

    # Sandwiching prompt: QUERY -> INSTRUCTION1 -> CONTEXT -> INSTRUCTION2 -> QUERY (repeated)
    user_prompt = (
        f"QUESTION: {request.query}\n\n"
        f"{INSTRUCTION_BEFORE_CONTEXT}\n\n"
        f"CONTEXT:\n{context_str}\n\n"
        f"{INSTRUCTION_AFTER_CONTEXT}\n\n"
        f"QUESTION (REMINDER): {request.query}"
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt}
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