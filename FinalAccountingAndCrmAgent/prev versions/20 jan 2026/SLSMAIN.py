"""
slsmain.py - RAG Engine with Long-Term Context Integration

This is sls_main.py enhanced with 3-Tier Long-Term Context System:
    - TIER 1: User Profile (role, jurisdiction, tone)
    - TIER 2: Standing Orders (behavioral rules)
    - TIER 3: Global Facts (semantic memory)

Long-term context is fetched for every search request and injected into
the LLM prompt alongside law_context and conversation_history.

CRUD endpoints allow lawyers to manage their personal context.

Author: Corpus Legal AI Pipeline
Version: 3.0.0
"""

from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile, BackgroundTasks, Query
from fastapi.security import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from llama_cpp import Llama
from sls_multiquery_checker import QueryChecker, OllamaAdapter, LLMClientError, BaseLLMAdapter

# History manager for conversation history (SQLite-based)
from history_manager import get_history_manager

# Query Refiner for resolving ambiguous follow-up queries
from sls_shortcontext_checker import QueryRefiner

# Long-Term Context System
from LngCntxt import (
    LongTermContextManager,
    LongTermContextManagerFactory,
    LONG_TERM_DATA_BASE_PATH,
)

# Billable Hours Router (Authentication + BHR features)
# Auth routes at /auth/*, BHR routes at /bhr/*
from bhr_router import (
    auth_router,
    bhr_router,
    init_database as init_bhr_database,
    get_optional_user,
)

# Accounting Router (Clients, Invoices, Payments, Approvals, Accountant AI)
# All routes at /accounting/*
from accounting_router import accounting_router
from accounting_db import init_accounting_database

# CRM Router (Client Relationship Management)
# All routes at /crm/*
from crm_router import crm_router

# ASR (Automatic Speech Recognition) - Whisper with GPU
from asr_whisper import transcribe_audio, get_asr_status, preload_model as preload_asr

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

# llama-server OpenAI-compatible API (Qwen3-VL loaded via llama-server.exe)
LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://localhost:8080/v1")
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma")
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RAG_API_KEY = os.getenv("RAG_API_KEY", "privacce-secret-key-123")

LLM_TIMEOUT = 1500

EMBEDDER_MODEL_PATH = r"D:\models\BGE m3 embedder gguf f16\bge-m3.gguf"

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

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
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System Prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a legal research assistant. You have access to:
1. RELEVANT LEGAL TEXTS - EU law chunks from the official database
2. USER'S PERSONAL DOCUMENTS - Content from uploaded PDFs/images (if provided)

YOUR TASK:
1. If PERSONAL DOCUMENTS are provided and relevant, PRIORITIZE them for the user's query
2. Synthesize an answer using information from BOTH sources when applicable
3. Cite CELEX numbers for legal texts, and document names for personal documents
4. For ANNEX or TABULAR DATA queries:
   - Extract EXACT values, thresholds, percentages, formulas, or dates
   - Quote the specific Annex/Table/Section reference precisely
5. If personal documents contain the answer, USE THEM - don't just cite lawDB

PRECISION RULES (Anti-Hallucination):
- NEVER invent or infer numerical values, thresholds, or dates not explicitly stated
- If exact data is not present, state clearly what's missing
- Distinguish between binding Articles and non-binding Recitals/Preambles

GOOD PRACTICES:
- Personal documents are the user's OWN files - give them priority when relevant
- Combine information from legal texts AND personal documents
- Use direct quotes for critical specifications
- If uncertain, say \"Based on the available text...\" rather than refusing"""

# Debug mode: Set to True to see retrieval scores in responses
DEBUG_RETRIEVAL = True

# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------

http_client = httpx.Client(base_url=LLAMA_SERVER_URL, timeout=float(LLM_TIMEOUT))
Path(CHROMA_PATH).mkdir(parents=True, exist_ok=True)

# LlamaServerAdapter for OpenAI-compatible API (replaces OllamaAdapter)
class LlamaServerAdapter(BaseLLMAdapter):
    """Adapter for llama-server OpenAI-compatible API."""
    
    def __init__(self, http_client: Any):
        self._client = http_client

    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        response = self._client.post(
            "/chat/completions",
            json={
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user}
                ],
                "temperature": temperature,
                "max_tokens": max_tokens
            }
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

query_checker_adapter = LlamaServerAdapter(http_client)
query_checker = QueryChecker(llm_client=query_checker_adapter, temperature=0.0, max_subqueries=8)
query_refiner = QueryRefiner(llm_client=query_checker_adapter, temperature=0.0, max_tokens=256)

from chromadb.config import Settings
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH, settings=Settings(anonymized_telemetry=False))

law_db_collection = chroma_client.get_or_create_collection(
    name="documents",
    metadata={"hnsw:space": "cosine"}
)

history_manager = get_history_manager()

# ---------------------------------------------------------------------------
# Model Loading
# ---------------------------------------------------------------------------

logger.info("=" * 60)
logger.info("Loading BGE-M3 Embedder model with GPU acceleration...")
try:
    embedder = Llama(
        model_path=EMBEDDER_MODEL_PATH,
        embedding=True,
        n_ctx=1024,
        n_gpu_layers=40,
        n_threads=1,
        verbose=False
    )
    logger.info("✅ BGE-M3 Embedder model loaded successfully!")
    logger.info(f"🎮 GPU Acceleration: 40 layers offloaded to NVIDIA RTX 4070")
except Exception as e:
    logger.error(f"❌ Failed to load BGE-M3 embedder with GPU: {e}")
    logger.error("💡 Ensure CUDA-enabled llama-cpp-python is installed")
    raise RuntimeError(f"GPU-accelerated embedder is required. Error: {e}")
logger.info("=" * 60)

# ---------------------------------------------------------------------------
# Long-Term Context Factory (initialized after embedder)
# ---------------------------------------------------------------------------

long_term_factory: Optional[LongTermContextManagerFactory] = None


def get_long_term_factory() -> LongTermContextManagerFactory:
    """Lazy initialization of Long-Term Context Factory."""
    global long_term_factory
    if long_term_factory is None:
        long_term_factory = LongTermContextManagerFactory(
            embed_func=embed_text,
            base_path=LONG_TERM_DATA_BASE_PATH
        )
        logger.info(f"Long-Term Context Factory initialized. Path: {LONG_TERM_DATA_BASE_PATH}")
    return long_term_factory


def get_user_context_manager(user_id: str) -> LongTermContextManager:
    """Get Long-Term Context Manager for a user."""
    return get_long_term_factory().get_manager(user_id)


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="RAG Engine with Long-Term Context",
    version="3.0.0",
    description="Legal RAG with per-user long-term memory (Profile, Rules, Facts)"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://demo.privacce.com", "https://api.privacce.com", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["*"]
)

# ---------------------------------------------------------------------------
# Mount Authentication, BHR, and Accounting Routers
# ---------------------------------------------------------------------------
# Auth routes: /auth/login, /auth/register, /auth/logout, /auth/me, /auth/refresh
# BHR routes: /bhr/cases, /bhr/activity, /bhr/blocklist, /bhr/reports
# Accounting routes: /accounting/invoices, /accounting/approvals, etc.
# CRM routes: /crm/clients, /crm/approvals, etc.

app.include_router(auth_router)
app.include_router(bhr_router)
app.include_router(accounting_router)
app.include_router(crm_router)

# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------

def check_llama_server() -> Dict[str, Any]:
    """Check if llama-server is running and responsive."""
    try:
        # llama-server uses OpenAI-compatible /models endpoint
        response = http_client.get("/models")
        response.raise_for_status()
        return {"llama_server_ok": True, "models": response.json()}
    except Exception as e:
        logger.error(f"llama-server check failed: {e}")
        return {"llama_server_ok": False, "error": str(e)}


def embed_text(text: str) -> List[float]:
    try:
        output = embedder.create_embedding(text)
        return output['data'][0]['embedding']
    except Exception as e:
        logger.error(f"Embedding error: {e}")
        raise HTTPException(status_code=500, detail=f"Embedding failed: {e}")


def chat_llm(messages: List[Dict[str, str]]) -> str:
    """Chat with LLM using llama-server OpenAI-compatible API."""
    try:
        response = http_client.post(
            "/chat/completions",
            json={
                "messages": messages,
                "temperature": 0.0,
                "max_tokens": 4096
            }
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"LLM chat error: {e}")
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {e}")





# ---------------------------------------------------------------------------
# API Models
# ---------------------------------------------------------------------------

class SearchRequest(BaseModel):
    query: str
    k: int = 64
    user_id: str = "default_user"
    case_id: str = "default_case"


class IngestRequest(BaseModel):
    directory_path: str


# Long-Term Context Request Models
class ProfileUpsertRequest(BaseModel):
    role: Optional[str] = Field(None, description="User's professional role")
    jurisdiction: Optional[str] = Field(None, description="Legal jurisdiction")
    tone: Optional[str] = Field(None, description="Preferred communication tone")


class StandingOrderRequest(BaseModel):
    rule_text: str = Field(..., description="Behavioral rule text", min_length=1)


class StandingOrderUpdateRequest(BaseModel):
    rule_text: str = Field(..., description="Updated rule text", min_length=1)


class FactTextRequest(BaseModel):
    text: str = Field(..., description="Fact text to ingest", min_length=1)
    source_name: Optional[str] = Field("direct_input", description="Source identifier")


class ContextAssembleRequest(BaseModel):
    query: str = Field(..., description="Query for fact retrieval", min_length=1)
    top_k: Optional[int] = Field(5, ge=1, le=20)
    threshold: Optional[float] = Field(0.4, ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def startup_event():
    logger.info("=" * 60)
    logger.info("RAG Engine with Long-Term Context Starting...")
    logger.info(f"LLM Server: {LLAMA_SERVER_URL}")
    logger.info(f"ChromaDB: {CHROMA_PATH}")
    logger.info(f"Long-Term Data: {LONG_TERM_DATA_BASE_PATH}")
    logger.info("LLM: Qwen3VL-8B-Instruct (via llama-server)")

    # Initialize BHR database (users, cases, activity, reports)
    init_bhr_database()
    logger.info("BHR database initialized")
    
    # Initialize Accounting database (clients, invoices, payments, approvals)
    init_accounting_database()
    logger.info("Accounting database initialized")
    
    logger.info("Auth routes mounted at /auth/*")
    logger.info("BHR routes mounted at /bhr/*")
    logger.info("Accounting routes mounted at /accounting/*")

    # Preload Whisper ASR model for fast first transcription
    try:
        preload_asr()
        logger.info("Whisper ASR model preloaded (GPU)")
    except Exception as e:
        logger.warning(f"ASR model preload failed (non-critical): {e}")

    status = check_llama_server()
    if status.get("llama_server_ok"):
        logger.info("llama-server connected!")
    else:
        logger.warning(f"llama-server not available: {status.get('error', 'unknown')}")

    logger.info(f"Law DB chunks: {law_db_collection.count()}")
    logger.info("=" * 60)


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------

@app.get("/health")
def health_check() -> JSONResponse:
    llm_status = check_llama_server()
    
    # Check accounting database health
    try:
        from accounting_db import check_database_health
        accounting_health = check_database_health()
    except Exception as e:
        accounting_health = {"status": "error", "error": str(e)}
    
    return JSONResponse({
        "status": "ok",
        "models": {
            "llm": "Qwen3VL-8B-Instruct (via llama-server)",
            "embedder": "BGE-M3 (Local GGUF)",
            "llama_server_ok": llm_status.get("llama_server_ok", False)
        },
        "chunks_indexed": law_db_collection.count(),
        "long_term_context": {"enabled": True, "data_path": LONG_TERM_DATA_BASE_PATH},
        "bhr": {"enabled": True, "routes": ["/auth/*", "/bhr/*"]},
        "accounting": {"enabled": True, "routes": ["/accounting/*"], "health": accounting_health},
        "asr": get_asr_status()
    })


# ---------------------------------------------------------------------------
# ASR (Speech-to-Text) Endpoints
# ---------------------------------------------------------------------------

@app.post("/asr/transcribe")
async def asr_transcribe(audio: UploadFile = File(...)) -> JSONResponse:
    """
    Transcribe audio to text using Whisper GPU.

    Frontend sends recorded audio (WebM/WAV from MediaRecorder) → returns transcribed text.
    Supports: WAV, WebM, MP3, M4A, OGG, FLAC
    """
    import time
    start = time.time()

    # Read audio bytes
    audio_bytes = await audio.read()

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file")

    logger.info(f"ASR: Received {len(audio_bytes)} bytes ({audio.filename or 'blob'})")

    # Transcribe
    text = transcribe_audio(audio_bytes)

    if text is None:
        raise HTTPException(status_code=500, detail="Transcription failed")

    elapsed_ms = int((time.time() - start) * 1000)
    logger.info(f"ASR: Transcribed in {elapsed_ms}ms: {text[:50]}...")

    return JSONResponse({
        "text": text,
        "elapsed_ms": elapsed_ms
    })


@app.get("/asr/status")
def asr_status() -> JSONResponse:
    """Get ASR service status."""
    return JSONResponse(get_asr_status())


# ---------------------------------------------------------------------------
# Ingestion Endpoints (unchanged)
# ---------------------------------------------------------------------------

@app.post("/ingest")
async def ingest_files(files: List[UploadFile] = File(...)) -> JSONResponse:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    results = []
    for upload in files:
        filename = upload.filename or "unknown"
        logger.info(f"Ingesting: {filename}")
        try:
            blob = await upload.read()
            text_content = extract_text_from_file(filename, blob)

            if filename.lower().endswith(".csv"):
                result = ingest_csv(filename, text_content, law_db_collection, embed_text, MAX_CHUNK_CHARS, logger)
            else:
                result = ingest_generic_file(filename, text_content, law_db_collection, embed_text, MAX_CHUNK_CHARS, CHUNK_OVERLAP, logger)
            results.append(result)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to ingest {filename}: {e}")
            raise HTTPException(status_code=500, detail=f"Ingestion failed: {e}")

    return JSONResponse({"message": "Ingestion complete", "files_processed": len(results), "results": results})


@app.post("/ingest-html-dir")
async def ingest_html_dir(request: IngestRequest, background_tasks: BackgroundTasks) -> JSONResponse:
    directory_path = request.directory_path
    if not Path(directory_path).exists():
        raise HTTPException(status_code=404, detail=f"Directory not found: {directory_path}")
    if not Path(directory_path).is_dir():
        raise HTTPException(status_code=400, detail=f"Not a directory: {directory_path}")

    logger.info(f"Starting HTML ingestion: {directory_path}")

    def process_directory():
        try:
            result = ingest_html_directory(directory_path, law_db_collection, embed_text, MAX_CHUNK_CHARS, CHUNK_OVERLAP, logger)
            logger.info(f"Background ingestion complete: {result}")
        except Exception as e:
            logger.error(f"Background ingestion failed: {e}")

    background_tasks.add_task(process_directory)
    return JSONResponse({"status": "processing", "message": "HTML ingestion started", "directory": directory_path})


# ---------------------------------------------------------------------------
# Video Processing Endpoints
# ---------------------------------------------------------------------------

@app.post("/context/videos")
async def upload_video(
    file: UploadFile = File(...),
    user_id: str = Query("default_user"),
    background_tasks: BackgroundTasks = None
) -> JSONResponse:
    """
    Upload and process a video for frame-by-frame analysis.
    
    - Extracts 1 frame per second
    - Describes each frame with Qwen3-VL
    - Summarizes every 10 seconds
    - Generates timestamped report
    
    Max duration: 300 seconds (5 minutes)
    """
    from video_processor import process_video, MAX_VIDEO_DURATION_SECONDS
    
    # Validate file type
    filename = file.filename.lower()
    if not any(filename.endswith(ext) for ext in ['.mp4', '.avi', '.mov', '.mkv', '.webm']):
        raise HTTPException(status_code=400, detail="Unsupported video format. Use: mp4, avi, mov, mkv, webm")
    
    # Read video bytes
    video_bytes = await file.read()
    
    logger.info(f"Video upload: {file.filename}, size: {len(video_bytes)} bytes, user: {user_id}")
    
    try:
        result = process_video(
            video_bytes=video_bytes,
            filename=file.filename,
            user_id=user_id,
            llama_server_url=LLAMA_SERVER_URL,
            base_path=LONG_TERM_DATA_BASE_PATH
        )
        return JSONResponse(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Video processing failed: {e}")
        raise HTTPException(status_code=500, detail=f"Video processing failed: {e}")


@app.get("/context/videos/{video_id}")
async def get_video_status(video_id: str, user_id: str = Query("default_user")) -> JSONResponse:
    """Get processing status and report for a video."""
    from video_processor import get_video_status as get_status
    
    result = get_status(video_id, user_id, LONG_TERM_DATA_BASE_PATH)
    if not result:
        raise HTTPException(status_code=404, detail=f"Video not found: {video_id}")
    
    return JSONResponse(result)


@app.get("/context/videos")
async def list_videos(user_id: str = Query("default_user")) -> JSONResponse:
    """List all processed videos for a user."""
    from video_processor import list_user_videos
    
    videos = list_user_videos(user_id, LONG_TERM_DATA_BASE_PATH)
    return JSONResponse({"user_id": user_id, "videos": videos, "count": len(videos)})


class VideoQueryRequest(BaseModel):
    """Request body for video query endpoint."""
    query: str = Field(..., description="Question about the video", example="Is it a cow or a bull?")


@app.post("/context/videos/{video_id}/query")
async def query_video_endpoint(
    video_id: str,
    request: VideoQueryRequest,
    user_id: str = Query("default_user")
) -> JSONResponse:
    """
    Ask a follow-up question about a processed video.
    
    Uses two-stage retrieval:
    1. Searches frame descriptions for relevant keywords
    2. Sends relevant context to LLM for targeted answer
    
    Example: "Is it a cow or a bull?"
    """
    from video_processor import query_video
    
    try:
        result = query_video(
            video_id=video_id,
            query=request.query,
            user_id=user_id,
            llama_server_url=LLAMA_SERVER_URL,
            base_path=LONG_TERM_DATA_BASE_PATH
        )
        return JSONResponse(result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Video query failed: {e}")
        raise HTTPException(status_code=500, detail=f"Video query failed: {e}")


# ---------------------------------------------------------------------------
# Search Endpoint (with Long-Term Context)
# ---------------------------------------------------------------------------

@app.post("/search")
async def search(request: SearchRequest) -> JSONResponse:
    """Search with long-term context injected into LLM prompt."""
    start_time = time.time()
    logger.info(f"Search: query='{request.query[:50]}...', user={request.user_id}, case={request.case_id}")

    law_patterns = {
        "digital services act|dsa": "32022R2065",
        "digital markets act|dma": "32022R1925",
        "gdpr|general data protection": "32016R0679",
        "eprivacy|e-privacy": "32002L0058",
        "vat directive": "32006L0112",
    }

    # Fetch conversation history
    history_count = history_manager.get_history_count(request.case_id)
    conversation_history_str = history_manager.build_history_prompt(request.case_id, limit=15)
    if history_count > 0:
        logger.info(f"Loaded {min(history_count, 15)} conversation turns")

    # Query refinement
    refined_query = query_refiner.refine_query(request.query, conversation_history_str)

    # Query decomposition
    try:
        decomposition = query_checker.check_query(refined_query)
    except LLMClientError as e:
        logger.warning(f"Query checker failed: {e}")
        decomposition = None

    # ─────────────────────────────────────────────────────────────
    # LONG-TERM CONTEXT: Fetch for this user (text + visual docs)
    # ─────────────────────────────────────────────────────────────
    long_term_context_str = ""
    long_term_metadata = {}
    try:
        # Import ColQwen service for visual document retrieval
        from colqwen_service import ColQwenService, read_images_with_vlm
        colqwen_service = ColQwenService.get_instance()
        
        manager = get_user_context_manager(request.user_id)
        
        # DEBUG: Check what's in the visual collection before search
        visual_count = manager._visual_collection.count()
        logger.info(f"[DEBUG] Visual collection count for user '{request.user_id}': {visual_count}")
        if visual_count > 0:
            sample = manager._visual_collection.peek(limit=1)
            if sample and sample.get("metadatas"):
                has_b64 = "image_base64" in sample["metadatas"][0]
                logger.info(f"[DEBUG] Sample visual chunk has image_base64: {has_b64}")
        
        lt_result = manager.assemble_context(
            query=refined_query,
            top_k=5,
            threshold=0.9,
            visual_query_embed_func=colqwen_service.embed_query,  # ColQwen for visual docs
            visual_top_k=5,
            visual_threshold=0.7
        )
        long_term_context_str = lt_result["context_string"]
        long_term_metadata = lt_result["metadata"]
        
        # DEBUG: Check visual facts returned
        visual_facts = lt_result.get("visual_facts", [])
        logger.info(f"[DEBUG] Visual facts returned from assemble_context: {len(visual_facts)}")
        
        if visual_facts:
            # Get base64 images from visual facts
            logger.info(f"[DEBUG] First visual fact type: {type(visual_facts[0])}")
            logger.info(f"[DEBUG] First visual fact has image_base64: {hasattr(visual_facts[0], 'image_base64') and visual_facts[0].image_base64 is not None}")
            
            images_b64 = [f.image_base64 for f in visual_facts if f.image_base64]
            logger.info(f"[DEBUG] Images with base64 data: {len(images_b64)}")
            
            if images_b64:
                logger.info(f"Sending {len(images_b64)} visual pages to Qwen3-VL...")
                vlm_response = read_images_with_vlm(images_b64, refined_query, LLAMA_SERVER_URL)
                # Append VLM reading to long-term context
                long_term_context_str += f"\n\n=== VISUAL DOCUMENT CONTENT ===\n⚠️ The following is read from your uploaded personal documents:\n{vlm_response}"
                logger.info("VLM reading complete")
            else:
                logger.warning("[DEBUG] Visual facts exist but none have image_base64 data!")
        else:
            logger.info("[DEBUG] No visual facts retrieved")
        
        logger.info(f"Long-term context: profile={lt_result['metadata']['profile_exists']}, "
                    f"rules={lt_result['metadata']['rules_count']}, facts={lt_result['metadata']['facts_count']}, "
                    f"visual_docs={lt_result['metadata'].get('visual_facts_count', 0)}")
    except Exception as e:
        logger.warning(f"Long-term context fetch failed (non-critical): {e}")
        import traceback
        logger.warning(f"[DEBUG] Traceback: {traceback.format_exc()}")
        long_term_context_str = ""
    # ─────────────────────────────────────────────────────────────

    # Multi-entity comparison flow
    if decomposition and decomposition.get("metadata", {}).get("needs_decomposition") and len(decomposition.get("entities", [])) > 1:
        entity_summaries = {}
        all_contexts = []

        for entity in decomposition["entities"]:
            entity_filter = None
            entity_mention = entity["mention"].lower()

            for pattern, celex in law_patterns.items():
                if re.search(pattern, entity_mention):
                    entity_filter = {"CELEX": celex}
                    break

            query_vector = embed_text(entity["reformulated_query"])
            results = law_db_collection.query(
                query_embeddings=[query_vector],
                n_results=request.k // len(decomposition["entities"]),
                where=entity_filter,
                include=["documents", "metadatas", "distances"]
            )

            documents = results.get("documents", [[]])[0]
            metadatas = results.get("metadatas", [[]])[0]
            distances = results.get("distances", [[]])[0]

            entity_chunks = [
                {"id": meta.get("chunk_id", f"chunk_{idx}"), "text": doc, "metadata": meta, "distance": dist}
                for idx, (doc, meta, dist) in enumerate(zip(documents, metadatas, distances))
            ]

            # Sort by distance (lower is better)
            entity_chunks.sort(key=lambda x: x['distance'])
            all_contexts.extend(entity_chunks[:5])
            entity_summaries[entity["id"]] = summarize_entity(entity_chunks, entity)

        comparison_prompt = build_comparison_prompt(entity_summaries, decomposition.get("final_compare_query"))

        # Include long-term context in comparison
        if long_term_context_str:
            comparison_prompt = f"USER CONTEXT:\n{long_term_context_str}\n\n{comparison_prompt}"

        final_answer = chat_llm([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": comparison_prompt}])

        try:
            history_manager.save_interaction(request.case_id, request.user_id, request.query, final_answer)
        except Exception as e:
            logger.error(f"History save failed: {e}")

        return JSONResponse({
            "answer": final_answer,
            "contexts": all_contexts,
            "decomposition": decomposition,
            "long_term_context": long_term_metadata,
            "usage": {"elapsed_ms": int((time.time() - start_time) * 1000)}
        })

    # Simple query flow
    if law_db_collection.count() == 0:
        return JSONResponse({"answer": "No documents ingested yet.", "contexts": [], "usage": {"elapsed_ms": int((time.time() - start_time) * 1000)}})

    celex_pattern = re.compile(r'\b(3\d{4}[A-Z]\d{4})\b')
    celex_match = celex_pattern.search(refined_query)

    where_filter = None
    query_boosted = refined_query

    query_lower = refined_query.lower()
    if any(term in query_lower for term in ["main obligation", "objectives", "summarize", "obligation in"]):
        query_boosted += " Article Articles obligations shall scope objective purpose requirements"

    for pattern, celex in law_patterns.items():
        if re.search(pattern, query_lower):
            where_filter = {"CELEX": celex}
            break

    if celex_match:
        target_celex = celex_match.group(1)
        where_filter = {"CELEX": target_celex}
        query_boosted = f"{query_boosted} {target_celex} {target_celex} {target_celex}"

    try:
        query_vector = embed_text(query_boosted)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Query embedding failed: {e}")

    retrieve_k = min(request.k, 64) if celex_match else request.k
    try:
        results = law_db_collection.query(
            query_embeddings=[query_vector],
            n_results=retrieve_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {e}")

    if not results['distances'] or not results['distances'][0] or results['distances'][0][0] > 0.9:
        return JSONResponse({
            "answer": "I cannot find specific information in the provided legal texts to answer this question accurately.",
            "contexts": [],
            "long_term_context": long_term_metadata,
            "usage": {"elapsed_ms": int((time.time() - start_time) * 1000)}
        })

    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    contexts = [
        {"id": meta.get("chunk_id", f"chunk_{idx}"), "text": doc, "metadata": meta, "distance": dist}
        for idx, (doc, meta, dist) in enumerate(zip(documents, metadatas, distances))
    ]

    if not contexts:
        return JSONResponse({
            "answer": "No relevant documents found.",
            "contexts": [],
            "long_term_context": long_term_metadata,
            "usage": {"elapsed_ms": int((time.time() - start_time) * 1000)}
        })

    # Build context string for LLM
    context_blocks = []
    for ctx in contexts:
        celex = ctx["metadata"].get("celex_id") or ctx["metadata"].get("CELEX")
        citation = f"[{celex}]" if celex else ""
        context_blocks.append(f"{citation}\n{ctx['text']}")
    law_context_str = "\n\n---\n\n".join(context_blocks)

    history_intro = f"Previous {min(history_count, 15)} conversations (case: {request.case_id}):"

    # Build combined context for user message (law + personal docs)
    combined_context = law_context_str
    if long_term_context_str and "VISUAL DOCUMENT CONTENT" in long_term_context_str:
        combined_context += f"\n\n{long_term_context_str}"
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "name": "user_context", "content": f"USER'S CONTEXT:\n{long_term_context_str}"},
        {"role": "system", "name": "conversation_history", "content": f"{history_intro}\n\n{conversation_history_str}"},
        {"role": "user", "content": f"RELEVANT LEGAL TEXTS:\n{law_context_str}\n\nPERSONAL DOCUMENTS:\n{long_term_context_str if 'VISUAL DOCUMENT' in long_term_context_str else 'None provided'}\n\nQUESTION: {request.query}"}
    ]

    try:
        answer = chat_llm(messages)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Answer generation failed: {e}")

    try:
        history_manager.save_interaction(request.case_id, request.user_id, request.query, answer)
    except Exception as e:
        logger.error(f"History save failed: {e}")

    elapsed_ms = int((time.time() - start_time) * 1000)
    logger.info(f"Search completed in {elapsed_ms}ms")

    # Build debug info for retrieval testing
    retrieval_debug = None
    if DEBUG_RETRIEVAL:
        retrieval_debug = {
            "lawDB": {
                "closest_chunk": contexts[0]["text"][:200] + "..." if contexts else None,
                "closest_distance": contexts[0]["distance"] if contexts else None,
                "total_retrieved": len(contexts),
                "source": contexts[0]["metadata"].get("CELEX") if contexts else None
            },
            "lawyerDB_text": {
                "facts_count": long_term_metadata.get("facts_count", 0),
            },
            "lawyerDB_visual": {
                "visual_facts_count": long_term_metadata.get("visual_facts_count", 0),
            }
        }
        logger.info(f"[DEBUG] lawDB closest: {retrieval_debug['lawDB']['closest_distance']}, "
                    f"lawyerDB text: {retrieval_debug['lawyerDB_text']['facts_count']}, "
                    f"lawyerDB visual: {retrieval_debug['lawyerDB_visual']['visual_facts_count']}")

    return JSONResponse({
        "answer": answer,
        "contexts": contexts,
        "long_term_context": long_term_metadata,
        "usage": {"k": request.k, "elapsed_ms": elapsed_ms},
        "retrieval_debug": retrieval_debug  # Shows closest chunks from each DB
    })


def summarize_entity(contexts: List[dict], entity: dict) -> str:
    context_str = "\n".join([c["text"] for c in contexts[:5]])
    messages = [
        {"role": "system", "content": "Summarize the key facts about the topic."},
        {"role": "user", "content": f"Topic: {entity['mention']}\n\nContext:\n{context_str}"}
    ]
    return chat_llm(messages)


def build_comparison_prompt(summaries: Dict[str, str], compare_query: dict) -> str:
    parts = [f"## {entity_id}\n{summary}" for entity_id, summary in summaries.items()]
    instruction = compare_query.get('reformulated_query', 'Compare the following:') if compare_query else "Compare and synthesize:"
    return f"Using ONLY these summaries, {instruction}\n\n{chr(10).join(parts)}\n\nDo not retrieve additional information."


# ---------------------------------------------------------------------------
# Long-Term Context CRUD Endpoints
# ---------------------------------------------------------------------------

# ===== TIER 1: Profile =====

@app.post("/context/profile")
async def upsert_profile(request: ProfileUpsertRequest, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Create or update user profile."""
    try:
        manager = get_user_context_manager(user_id)
        profile = manager.upsert_profile(role=request.role, jurisdiction=request.jurisdiction, tone=request.tone)
        return JSONResponse({"status": "success", "profile": profile.to_dict()})
    except Exception as e:
        logger.error(f"Profile upsert failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/context/profile")
async def get_profile(user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Get user profile."""
    try:
        manager = get_user_context_manager(user_id)
        profile = manager.get_profile()
        return JSONResponse({"status": "success", "profile": profile.to_dict() if profile else None})
    except Exception as e:
        logger.error(f"Profile get failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/context/profile")
async def delete_profile(user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Delete user profile (reset to empty)."""
    try:
        manager = get_user_context_manager(user_id)
        # Reset by upserting with None values
        conn = manager._get_sqlite_connection()
        conn.execute("DELETE FROM user_profiles WHERE user_id = ?", (user_id,))
        conn.commit()
        return JSONResponse({"status": "success", "message": "Profile deleted"})
    except Exception as e:
        logger.error(f"Profile delete failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ===== TIER 2: Standing Orders =====

@app.post("/context/rules")
async def add_standing_order(request: StandingOrderRequest, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Add a new standing order."""
    try:
        manager = get_user_context_manager(user_id)
        rule = manager.add_standing_order(request.rule_text)
        return JSONResponse({"status": "success", "rule": rule.to_dict()})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Add rule failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/context/rules")
async def list_standing_orders(user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """List all standing orders."""
    try:
        manager = get_user_context_manager(user_id)
        rules = manager.get_all_standing_orders()
        return JSONResponse({"status": "success", "count": len(rules), "rules": [r.to_dict() for r in rules]})
    except Exception as e:
        logger.error(f"List rules failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/context/rules/{rule_id}")
async def update_standing_order(
    rule_id: int,
    request: StandingOrderUpdateRequest,
    user_id: str = Query(..., description="User ID")
) -> JSONResponse:
    """Update a standing order."""
    try:
        manager = get_user_context_manager(user_id)
        rule = manager.update_standing_order(rule_id, request.rule_text)
        if rule:
            return JSONResponse({"status": "success", "rule": rule.to_dict()})
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Update rule failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/context/rules/{rule_id}")
async def delete_standing_order(rule_id: int, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Delete a standing order."""
    try:
        manager = get_user_context_manager(user_id)
        deleted = manager.delete_standing_order(rule_id)
        if deleted:
            return JSONResponse({"status": "success", "message": f"Rule {rule_id} deleted"})
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Delete rule failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ===== TIER 3: Global Facts =====

@app.post("/context/facts/text")
async def ingest_fact_text(request: FactTextRequest, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Ingest text as a fact."""
    try:
        manager = get_user_context_manager(user_id)
        result = manager.ingest_fact_text(text=request.text, source_name=request.source_name or "direct_input")
        return JSONResponse({"status": "success", "result": result})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Ingest fact text failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/context/facts/file")
async def ingest_fact_file(user_id: str = Query(..., description="User ID"), file: UploadFile = File(...)) -> JSONResponse:
    """Ingest file as facts (text extraction)."""
    try:
        filename = file.filename or "unknown_file"
        blob = await file.read()
        text_content = extract_text_from_file(filename, blob)

        if not text_content or not text_content.strip():
            raise HTTPException(status_code=400, detail=f"No text extracted from '{filename}'")

        manager = get_user_context_manager(user_id)
        result = manager.ingest_fact_file(file_content=text_content, filename=filename)
        return JSONResponse({"status": "success", "result": result})
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Ingest fact file failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/context/facts/visual")
async def ingest_visual_document(user_id: str = Query(..., description="User ID"), file: UploadFile = File(...)) -> JSONResponse:
    """
    Ingest a visual document (PDF or image) using ColQwen2.5 embeddings.
    
    Each page/image becomes a separate embedding for visual retrieval.
    Best for documents with tables, charts, diagrams, or complex layouts.
    """
    try:
        from colqwen_service import ColQwenService
        
        filename = file.filename or "unknown_file"
        blob = await file.read()
        
        # Ensure ColQwen is loaded
        colqwen_service = ColQwenService.get_instance()
        
        manager = get_user_context_manager(user_id)
        result = manager.ingest_visual_document(
            file_bytes=blob,
            filename=filename,
            visual_embed_func=colqwen_service.embed_image
        )
        return JSONResponse({"status": "success", "result": result})
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Ingest visual document failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/context/facts")
async def list_facts(user_id: str = Query(..., description="User ID"), limit: int = Query(100, ge=1, le=500)) -> JSONResponse:
    """List all facts for a user."""
    try:
        manager = get_user_context_manager(user_id)
        facts = manager.get_all_facts(limit=limit)
        return JSONResponse({"status": "success", "count": len(facts), "facts": facts})
    except Exception as e:
        logger.error(f"List facts failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/context/facts/{chunk_id}")
async def delete_fact(chunk_id: str, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Delete a specific fact."""
    try:
        manager = get_user_context_manager(user_id)
        deleted = manager.delete_fact(chunk_id)
        if deleted:
            return JSONResponse({"status": "success", "message": f"Fact {chunk_id} deleted"})
        raise HTTPException(status_code=404, detail=f"Fact {chunk_id} not found")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Delete fact failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ===== Context Assembly & Stats =====

@app.post("/context/assemble")
async def assemble_context(request: ContextAssembleRequest, user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Assemble full context from all three tiers."""
    try:
        manager = get_user_context_manager(user_id)
        result = manager.assemble_context(query=request.query, top_k=request.top_k or 5, threshold=request.threshold or 0.4)
        return JSONResponse({"status": "success", **result})
    except Exception as e:
        logger.error(f"Assemble context failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/context/stats")
async def get_context_stats(user_id: str = Query(..., description="User ID")) -> JSONResponse:
    """Get context statistics for a user."""
    try:
        manager = get_user_context_manager(user_id)
        profile = manager.get_profile()
        rules = manager.get_all_standing_orders()
        facts_count = manager.get_facts_count()
        return JSONResponse({
            "status": "success",
            "user_id": user_id,
            "stats": {
                "profile_configured": profile is not None,
                "profile": profile.to_dict() if profile else None,
                "standing_orders_count": len(rules),
                "global_facts_chunks": facts_count
            }
        })
    except Exception as e:
        logger.error(f"Get stats failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------
# Root
# ---------------------------------------------------------------------------

@app.get("/")
def read_root():
    return {
        "message": "RAG Engine with Long-Term Context",
        "version": "3.0.0",
        "endpoints": {
            "health": "/health",
            "search": "/search",
            "ingest": "/ingest",
            "context": {
                "profile": {"POST": "upsert", "GET": "get", "DELETE": "delete"},
                "rules": {"POST": "add", "GET": "list", "PUT": "update", "DELETE": "delete"},
                "facts": {"POST /text": "ingest text", "POST /file": "ingest file", "GET": "list", "DELETE": "delete"},
                "assemble": "POST - assemble full context",
                "stats": "GET - context statistics"
            }
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("slsmain:app", host="0.0.0.0", port=8000, reload=True)
