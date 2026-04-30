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
from llama_cpp import Llama

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

# Environment variables with sensible defaults
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_qwen3")  # NEW collection for different embeddings
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RAG_API_KEY = os.getenv("RAG_API_KEY", "privacce-secret-key-123") # Default for dev, change in prod!
LLM_MODEL = "llama3.1:8b"
EMBEDDER_MODEL_PATH = r"C:\Users\User\Desktop\Qwen3 8B embedder q8\Qwen3-Embedding-8B-Q8_0.gguf"
RERANKER_MODEL_PATH = r"C:\Users\User\Desktop\Qwen3 8B reranker q8\Qwen3-Reranker-8B.Q8_0.gguf"
RERANK_TOP_K = int(os.getenv("RERANK_TOP_K", "10"))  # Top chunks to keep after reranking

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

from ingestion_qwen3 import (
    extract_text_from_file,
    ingest_csv,
    ingest_generic_file,
)
from ingestion_html import ingest_html_directory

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
    name="documents_qwen3",  # NEW collection name for different embedding dimensions
    metadata={"hnsw:space": "cosine"}
)

# Load Qwen3-Embedding model with GPU acceleration
logger.info("=" * 60)
logger.info("Loading Qwen3-Embedding-8B model with GPU acceleration...")
try:
    embedder = Llama(
        model_path=EMBEDDER_MODEL_PATH,
        embedding=True,  # CRITICAL: Enable embedding mode
        n_ctx=1024,  # Embedding models need smaller context
        n_gpu_layers=40,  # Offload all layers to GPU (RTX 4070 has 12GB VRAM)
        n_threads=1,  # Use 1 thread when GPU is active
        verbose=False
    )
    logger.info("✅ Embedder model loaded successfully!")
    logger.info(f"🎮 GPU Acceleration: {40} layers offloaded to NVIDIA RTX 4070")
except Exception as e:
    logger.error(f"❌ Failed to load embedder with GPU: {e}")
    logger.error("💡 Ensure CUDA-enabled llama-cpp-python is installed")
    raise RuntimeError(f"GPU-accelerated embedder is required for acceptable performance. Error: {e}")

# Load Qwen3-Reranker model with GPU acceleration
logger.info("Loading Qwen3-Reranker-8B model with GPU acceleration...")
try:
    reranker = Llama(
        model_path=RERANKER_MODEL_PATH,
        n_ctx=1024,  # Rerankers need smaller context (query + 1 chunk)
        n_gpu_layers=40,  # Offload all layers to GPU (RTX 4070 has 12GB VRAM)
        n_threads=1,  # Use 1 thread when GPU is active (GPU handles parallelism)
        verbose=False,
        logits_all=True  # Enable logit computation for reranking scores
    )
    logger.info("✅ Reranker model loaded successfully!")
    logger.info(f"🎮 GPU Acceleration: {40} layers offloaded to NVIDIA RTX 4070")
except Exception as e:
    logger.error(f"❌ Failed to load reranker with GPU: {e}")
    logger.error("💡 Run 'install_llama_cpp_cuda.bat' to install CUDA support")
    # System should fail here - we REQUIRE GPU for performance
    raise RuntimeError(f"GPU-accelerated reranker is required for acceptable performance. Error: {e}")
logger.info("=" * 60)

app = FastAPI(title="Llama 3.1 RAG Engine with Qwen3 Embeddings", version="2.0")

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

        return {
            "ollama_ok": True,
            "llm_available": llm_available,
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
    logger.info("Llama 3.1 RAG Engine with Qwen3 Embeddings Starting...")
    logger.info(f"Ollama Base URL: {OLLAMA_BASE_URL}")
    logger.info(f"ChromaDB Path: {CHROMA_PATH}")
    logger.info(f"LLM Model: {LLM_MODEL}")
    logger.info(f"Embedding Model: Qwen3-Embedding-8B (Local GGUF)")
    logger.info(f"Reranking Model: Qwen3-Reranker-8B (Local GGUF)")

    status = check_ollama_models()

    if not status.get("ollama_ok"):
        logger.warning("⚠️  Cannot connect to Ollama. Ensure it's running.")
        logger.warning("   Download from: https://ollama.com/download")
    else:
        if not status.get("llm_available"):
            logger.warning(f"⚠️  LLM model '{LLM_MODEL}' not found.")
            logger.warning(f"   Pull it with: ollama pull {LLM_MODEL}")
        else:
            logger.info("✅ LLM model is available!")

    count = collection.count()
    logger.info(f"📊 Current document chunks in ChromaDB: {count}")
    logger.info("=" * 60)


# ---------------------------------------------------------------------------
# Ollama API Helpers + Qwen3 Embedder
# ---------------------------------------------------------------------------


def embed_text(text: str) -> List[float]:
    """Get embedding vector from Qwen3-Embedding-8B model via llama-cpp-python."""
    try:
        # Use create_embedding method for embedding mode
        output = embedder.create_embedding(text)
        vector = output['data'][0]['embedding']
        return vector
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


def rerank_chunks(query: str, chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Rerank chunks using Qwen3-Reranker-8B model.
    
    Args:
        query: User's search query
        chunks: List of chunk dictionaries with 'text', 'metadata', 'distance'
    
    Returns:
        Reranked list of chunks, sorted by relevance score (best first)
    """
    if not reranker:
        logger.warning("⚠️  Reranker not available, returning chunks without reranking")
        return chunks
    
    if not chunks:
        return chunks
    
    logger.info(f"🔄 Reranking {len(chunks)} chunks with Qwen3-Reranker...")
    reranked = []
    
    for idx, chunk in enumerate(chunks):
        # Qwen3-Reranker expects format: "Query: {query}\nDocument: {text}"
        prompt = f"Query: {query}\nDocument: {chunk['text']}"
        
        try:
            # Get relevance score from reranker
            output = reranker(
                prompt,
                max_tokens=1,  # We only need a score, not text generation
                temperature=0.0,
                logprobs=True
            )
            
            # Extract logprob as relevance score (higher = more relevant)
            if output.get('choices') and output['choices'][0].get('logprobs'):
                score = output['choices'][0]['logprobs']['token_logprobs'][0]
            else:
                score = -999.0  # Penalty for failed scoring
            
            chunk['rerank_score'] = float(score)
            reranked.append(chunk)
            
        except Exception as e:
            logger.error(f"Reranking error for chunk {idx}: {e}")
            chunk['rerank_score'] = -999.0  # Penalty for failed reranking
            reranked.append(chunk)
    
    # Sort by rerank_score (descending - higher is better)
    reranked.sort(key=lambda x: x['rerank_score'], reverse=True)
    
    if reranked:
        logger.info(f"✅ Reranking complete. Top score: {reranked[0]['rerank_score']:.4f}, Lowest: {reranked[-1]['rerank_score']:.4f}")
    
    return reranked


# ---------------------------------------------------------------------------
# API Models
# ---------------------------------------------------------------------------


class SearchRequest(BaseModel):
    query: str
    k: int = 64
    rerank_top_k: int = RERANK_TOP_K


class IngestRequest(BaseModel):
    directory_path: str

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
            "embedder": "Qwen3-Embedding-8B (Local GGUF)",
            "reranker": "Qwen3-Reranker-8B (Local GGUF)",
            "llm_available": status.get("llm_available", False),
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


@app.post("/ingest-html-dir")
async def ingest_html_dir(
    request: IngestRequest,
    background_tasks: BackgroundTasks
) -> JSONResponse:
    """
    Ingest all HTML files from a directory tree (raw HTML with tags).
    
    Request body:
        {
            "directory_path": "path/to/eurlex sector 3 english"
        }
    
    Process:
        - Walks directory tree recursively
        - Finds all .html and .xhtml files
        - Reads raw HTML (preserves all tags)
        - Chunks at 1000 chars with 150 overlap
        - Embeds with Qwen3-Embedding-8B and stores in ChromaDB
        - Runs in background for large directories
    """
    directory_path = request.directory_path
    
    # Validate path exists
    if not Path(directory_path).exists():
        raise HTTPException(
            status_code=404, 
            detail=f"Directory not found: {directory_path}"
        )
    
    # Check if path is a directory
    if not Path(directory_path).is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"Path is not a directory: {directory_path}"
        )
    
    logger.info(f"📥 Starting HTML directory ingestion: {directory_path}")
    
    # Background task for large directories
    def process_directory():
        try:
            result = ingest_html_directory(
                html_root_path=directory_path,
                collection=collection,
                embed_text_func=embed_text,  # Uses Qwen3 embedder
                max_chunk_chars=MAX_CHUNK_CHARS,
                chunk_overlap=CHUNK_OVERLAP,
                logger_instance=logger
            )
            logger.info(f"✅ Background ingestion complete: {result}")
        except Exception as e:
            logger.error(f"❌ Background ingestion failed: {e}")
    
    background_tasks.add_task(process_directory)
    
    return JSONResponse({
        "status": "processing",
        "message": "HTML directory ingestion started in background",
        "directory": directory_path,
        "config": {
            "max_chunk_chars": MAX_CHUNK_CHARS,
            "chunk_overlap": CHUNK_OVERLAP,
            "file_types": [".html", ".xhtml"],
            "embedder": "Qwen3-Embedding-8B (Local GGUF)"
        },
        "note": "Check server logs for progress updates (every 100 files)"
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
    if not results['distances'] or not results['distances'][0] or results['distances'][0][0] > 0.35:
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
    
    # RERANKING STEP: Use Qwen3-Reranker to reorder chunks by relevance
    logger.info(f"📊 Initial retrieval: {len(contexts)} chunks (vector similarity)")
    contexts = rerank_chunks(request.query, contexts)
    
    # Keep only top-K after reranking
    top_k = request.rerank_top_k if hasattr(request, 'rerank_top_k') else RERANK_TOP_K
    contexts = contexts[:top_k]
    logger.info(f"🎯 After reranking: keeping top {len(contexts)} chunks for LLM")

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
        "message": "Llama 3.1 RAG Engine with Qwen3 Embeddings",
        "version": "2.0",
        "endpoints": {
            "health": "/health",
            "search": "/search", 
            "ingest": "/ingest",
            "ingest_html_dir": "/ingest-html-dir"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("newapp:app", host="0.0.0.0", port=8001, reload=True)
