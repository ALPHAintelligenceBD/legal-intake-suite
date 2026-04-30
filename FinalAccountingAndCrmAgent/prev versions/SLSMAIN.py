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
Version: 3.1.0  # CHANGED: Version bump for checker integration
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
from sls_multiquery_checker import QueryChecker, OllamaAdapter, LLMClientError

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

# ASR (Automatic Speech Recognition) - Whisper with GPU
from asr_whisper import transcribe_audio, get_asr_status, preload_model as preload_asr

# =============================================================================
# CHANGED: Source Verification Checker Router
# This enables one-click source verification for lawyer workflows.
# See checker.py for full documentation.
# =============================================================================
from checker import router as checker_router

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma")
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RAG_API_KEY = os.getenv("RAG_API_KEY", "privacce-secret-key-123")

LLM_MODEL = "llama3.1:8b"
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
# =============================================================================
# CHANGED: Added SOURCE CITATION REQUIREMENT for checker integration
# The LLM must cite sources using [SOURCE:celex_id] format.
# This enables the checker module to parse and verify citations.
# =============================================================================
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a legal research assistant specializing in EU law. You have been provided with relevant legal text chunks that have been pre-validated for relevance to the user's query.

YOUR TASK:
1. Synthesize an answer using ONLY the information in the provided CONTEXT chunks
2. Cite the CELEX number for each piece of information you reference
3. For ANNEX or TABULAR DATA queries:
   - Extract EXACT values, thresholds, percentages, formulas, or dates
   - Quote the specific Annex/Table/Section reference precisely
   - If multiple conditions apply, list them clearly
4. If the chunks discuss the topic but don't fully answer the question, provide what information IS available and note what's missing
5. Only output "Insufficient information in the provided documents" if the chunks are about a COMPLETELY DIFFERENT topic than the question

CRITICAL RULES FOR PRECISION:
- NEVER invent or infer numerical values, thresholds, or dates not explicitly stated
- For Annex queries: If the exact section/table is not in the chunks, state clearly "The specific Annex [X] data is not present in the retrieved contexts"
- For tabular data: Preserve units of measurement exactly (e.g., g CO₂e/kWh, %, mg/l)
- If asked for a specific value and it's absent, respond: "The specific [threshold/value/requirement] is not available in the provided contexts"
- Distinguish between binding Articles and non-binding Recitals/Preambles
- When citing multiple sources, clarify if they refer to the same or different provisions

GOOD PRACTICES:
- Combine information from multiple chunks when they address the same provision
- Use direct quotes for critical numerical/technical specifications
- Prefer paraphrasing for general principles with CELEX citations
- If uncertain about interpretation, say "Based on the available text..." rather than refusing

SOURCE CITATION REQUIREMENT (MANDATORY):
When using information from the retrieved context chunks, you MUST cite your sources using this exact format:
[SOURCE:celex_id]

Where:
- celex_id: The CELEX number (e.g., 32016R0679 for GDPR)

Examples:
- "Processing is lawful only if one of the conditions in Article 6 is met [SOURCE:32016R0679]."
- "Recital 32 clarifies that consent must be freely given [SOURCE:32016R0679]."
- "The DSA requires platforms to publish transparency reports [SOURCE:32022R2065]."

IMPORTANT:
- Include at least one [SOURCE:...] citation for each major claim or legal statement
- Quote relevant text directly when citing specific provisions
- Place citations at the end of sentences or clauses they support
- This citation format enables lawyers to verify your sources with one click"""

# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------

http_client = httpx.Client(base_url=OLLAMA_BASE_URL, timeout=float(LLM_TIMEOUT))
Path(CHROMA_PATH).mkdir(parents=True, exist_ok=True)

query_checker_adapter = OllamaAdapter(http_client, model=LLM_MODEL)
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
    logger.info("BGE-M3 Embedder model loaded successfully!")
    logger.info(f"GPU Acceleration: 40 layers offloaded to NVIDIA RTX 4070")
except Exception as e:
    logger.error(f"Failed to load BGE-M3 embedder with GPU: {e}")
    logger.error("Ensure CUDA-enabled llama-cpp-python is installed")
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
    version="3.1.0",  # CHANGED: Version bump
    description="Legal RAG with per-user long-term memory (Profile, Rules, Facts) and source verification"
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
# Mount Authentication & BHR Routers
# ---------------------------------------------------------------------------
# Auth routes: /auth/login, /auth/register, /auth/logout, /auth/me, /auth/refresh
# BHR routes: /bhr/cases, /bhr/activity, /bhr/blocklist, /bhr/reports

app.include_router(auth_router)
app.include_router(bhr_router)

# =============================================================================
# CHANGED: Mount Checker Router for source verification
# Checker routes: /checker/verify, /checker/highlight, /checker/health, /checker/info
# =============================================================================
app.include_router(checker_router)


@app.on_event("startup")
async def startup_event():
    """Initialize databases on application startup."""
    # Initialize BHR database (users, cases, activity, reports)
    init_bhr_database()
    logger.info("BHR database initialized")
    logger.info("Auth routes mounted at /auth/*")
    logger.info("BHR routes mounted at /bhr/*")
    logger.info("Checker routes mounted at /checker/*")  # CHANGED: Added checker log

    # Preload Whisper ASR model for fast first transcription
    try:
        preload_asr()
        logger.info("Whisper ASR model preloaded (GPU)")
    except Exception as e:
        logger.warning(f"ASR model preload failed (non-critical): {e}")

# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------

def check_ollama_models() -> Dict[str, Any]:
    try:
        response = http_client.get("/api/tags")
        response.raise_for_status()
        data = response.json()
        available_models = [m["name"] for m in data.get("models", [])]
        llm_available = any(LLM_MODEL in name for name in available_models)
        return {"ollama_ok": True, "llm_available": llm_available, "available_models": available_models}
    except Exception as e:
        logger.error(f"Ollama check failed: {e}")
        return {"ollama_ok": False, "error": str(e)}


def embed_text(text: str) -> List[float]:
    try:
        output = embedder.create_embedding(text)
        return output['data'][0]['embedding']
    except Exception as e:
        logger.error(f"Embedding error: {e}")
        raise HTTPException(status_code=500, detail=f"Embedding failed: {e}")


def chat_llm(messages: List[Dict[str, str]]) -> str:
    try:
        response = http_client.post(
            "/api/chat",
            json={"model": LLM_MODEL, "messages": messages, "stream": False, "options": {"temperature": 0.0, "num_ctx": 8192}}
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
    logger.info(f"Ollama: {OLLAMA_BASE_URL}")
    logger.info(f"ChromaDB: {CHROMA_PATH}")
    logger.info(f"Long-Term Data: {LONG_TERM_DATA_BASE_PATH}")
    logger.info(f"LLM: {LLM_MODEL}")

    status = check_ollama_models()
    if status.get("ollama_ok") and status.get("llm_available"):
        logger.info("LLM model available!")
    else:
        logger.warning(f"LLM model '{LLM_MODEL}' not found")

    logger.info(f"Law DB chunks: {law_db_collection.count()}")
    logger.info("=" * 60)


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------

@app.get("/health")
def health_check() -> JSONResponse:
    status = check_ollama_models()
    return JSONResponse({
        "status": "ok",
        "models": {
            "llm": LLM_MODEL,
            "embedder": "BGE-M3 (Local GGUF)",
            "llm_available": status.get("llm_available", False)
        },
        "chunks_indexed": law_db_collection.count(),
        "long_term_context": {"enabled": True, "data_path": LONG_TERM_DATA_BASE_PATH},
        "checker": {"enabled": True, "endpoints": ["/checker/verify", "/checker/highlight"]}  # CHANGED: Added checker status
    })


# ---------------------------------------------------------------------------
# Ingestion Endpoints (unchanged)
# ---------------------------------------------------------------------------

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
# Search Endpoint (with Long-Term Context)
# ---------------------------------------------------------------------------

@app.post("/search")
async def search(request: SearchRequest) -> JSONResponse:
    """Search with long-term context injected into LLM prompt."""
    start_time = time.time()
    logger.info(f"Search: query='{request.query[:50]}...', user={request.user_id}, case={request.case_id}")

    # Extended law patterns for scoped retrieval - placed BEFORE query expansion
    # This enables precise filtering before semantic boosting
    law_patterns = {
        # Digital & Platform Regulation
        "digital services act|dsa": "32022R2065",
        "digital markets act|dma": "32022R1925",
        "data governance act|dga": "32022R0868",
        "data act": "32023R2854",
        "ai act|artificial intelligence act": "32024R1689",
        "cyber resilience act|cra": "32024R2847",

        # Data Protection & Privacy
        "gdpr|general data protection|regulation 2016/679": "32016R0679",
        "eprivacy|e-privacy|2002/58": "32002L0058",
        "nis2|nis 2|network and information security": "32022R2555",

        # Sustainability & Climate
        "taxonomy|taxonomy regulation|2020/852": "32020R0852", #verify if available in database
        "sfdr|sustainable finance disclosure|2019/2088": "32019R2088",
        "csrd|corporate sustainability reporting": "32022R2464",
        "cbam|carbon border adjustment|2023/956": "32023R0956",
        "ets|emissions trading|2003/87": "32003L0087",
        "deforestation|deforestation-free|2023/1115": "32023R1115",
        "batteries regulation|2023/1542": "32023R1542",
        "packaging|packaging waste|2024/3012": "32024R3012",

        # Financial Regulation
        "mifid|mifid ii|2014/65": "32014L0065",
        "mifir|2014/600": "32014R0600",
        "mica|markets in crypto|2023/1114": "32023R1114",
        "emir|2012/648": "32012R0648",
        "solvency ii|2009/138": "32009L0138",
        "crr|capital requirements regulation|575/2013": "32013R0575",
        "crd iv|capital requirements directive|2013/36": "32013L0036",
        "aifmd|alternative investment fund|2011/61": "32011L0061",
        "ucits|2009/65": "32009L0065",
        "benchmark regulation|2016/1011": "32016R1011",

        # Product Safety & Compliance
        "reach|1907/2006": "32006R1907",
        "clp|classification labelling|1272/2008": "32008R1272",
        "rohs|restriction of hazardous substances|2011/65": "32011L0065",
        "weee|waste electrical|2012/19": "32012L0019",
        "mdr|medical devices regulation|2017/745": "32017R0745",
        "general product safety|2023/988": "32023R0988",

        # Consumer & Commercial
        "consumer rights directive|2011/83": "32011L0083",
        "unfair commercial practices|2005/29": "32005L0029",
        "digital content directive|2019/770": "32019L0770",
        "sale of goods directive|2019/771": "32019L0771",
        "vat directive|2006/112": "32006L0112",
        "geo-blocking|2018/302": "32018R0302",

        # Employment & Social
        "posted workers directive|96/71": "31996L0071",
        "platform work directive|2024/2831": "32024L2831",
        "whistleblowing directive|2019/1937": "32019L1937",

        # IP & Copyright
        "copyright directive|dsm|2019/790": "32019L0790",
        "trade secrets directive|2016/943": "32016L0943",
        "eutmr|eu trademark|2017/1001": "32017R1001",

        # Other Key Regulations
        "supply chain due diligence|csddd|2024/1760": "32024L1760",
        "foreign subsidies|2022/2560": "32022R2560",
        "p2b|platform-to-business|2019/1150": "32019R1150",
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
    # LONG-TERM CONTEXT: Fetch for this user
    # ─────────────────────────────────────────────────────────────
    long_term_context_str = ""
    long_term_metadata = {}
    try:
        manager = get_user_context_manager(request.user_id)
        lt_result = manager.assemble_context(query=refined_query, top_k=5, threshold=0.5)
        long_term_context_str = lt_result["context_string"]
        long_term_metadata = lt_result["metadata"]
        logger.info(f"Long-term context: profile={lt_result['metadata']['profile_exists']}, "
                    f"rules={lt_result['metadata']['rules_count']}, facts={lt_result['metadata']['facts_count']}")
    except Exception as e:
        logger.warning(f"Long-term context fetch failed (non-critical): {e}")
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

    # Query expansion for obligation-related queries
    if any(term in query_lower for term in ["main obligation", "objectives", "summarize", "obligation in"]):
        query_boosted += " Article Articles obligations shall scope objective purpose requirements"

    # Annex/tabular data query detection and boosting (generic for all regulations)
    annex_indicators = [
        # Structural references
        "annex", "table", "schedule", "appendix", "attachment",
        # Section patterns
        "section", "part", "chapter", "entry", "row", "column",
        # Numerical/threshold language
        "threshold", "limit", "value", "percentage", "rate", "quota",
        "maximum", "minimum", "ceiling", "floor", "cap",
        # Units (indicates tabular data)
        "g co2", "co2e", "mg/l", "kwh", "mwh", "tonne", "kg",
        "eur", "euro", "usd", "gbp",
        # Calculation language
        "formula", "calculation", "methodology", "coefficient", "factor",
        # Classification language
        "category", "class", "tier", "level", "grade", "rating"
    ]
    is_annex_query = any(term in query_lower for term in annex_indicators)
    if is_annex_query:
        query_boosted += " Annex Table threshold value limit Section entry criteria specification"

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

    if not results['distances'] or not results['distances'][0] or results['distances'][0][0] > 0.4:
        return JSONResponse({
            "answer": "I cannot find specific information in the provided legal texts to answer this question accurately.",
            "contexts": [],
            "long_term_context": long_term_metadata,
            "usage": {"elapsed_ms": int((time.time() - start_time) * 1000)}
        })

    # Stricter confidence check for annex/numerical queries - DENY if low confidence
    if is_annex_query and results['distances'][0][0] > 0.35:
        logger.warning(f"Annex query rejected - distance {results['distances'][0][0]:.3f} exceeds strict threshold 0.3")
        return JSONResponse({
            "answer": "The specific annex, table, or threshold data requested is not available in the retrieved contexts. The retrieved documents do not contain the precise section or values needed to answer this question accurately.",
            "contexts": [],
            "long_term_context": long_term_metadata,
            "usage": {"elapsed_ms": int((time.time() - start_time) * 1000), "rejected_reason": "annex_low_confidence"}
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

    # Build context string for LLM with enhanced annex/section tagging
    context_blocks = []
    for ctx in contexts:
        celex = ctx["metadata"].get("celex_id") or ctx["metadata"].get("CELEX")
        citation = f"[{celex}]" if celex else ""

        # Extract section info if available
        section = ctx["metadata"].get("section_title", "")
        chunk_text_lower = ctx["text"].lower()[:200]

        # Tag annex/table content for LLM awareness
        content_tags = []
        if section:
            content_tags.append(section)
        if any(marker in chunk_text_lower for marker in ["annex", "appendix", "schedule"]):
            content_tags.append("[ANNEX]")
        if any(marker in chunk_text_lower for marker in ["table", "| ", "---|", "column", "row"]):
            content_tags.append("[TABLE]")

        header = citation
        if content_tags:
            header += " " + " ".join(content_tags)

        context_blocks.append(f"{header}\n{ctx['text']}")
    law_context_str = "\n\n---\n\n".join(context_blocks)

    history_intro = f"Previous {min(history_count, 15)} conversations (case: {request.case_id}):"

    # ─────────────────────────────────────────────────────────────
    # BUILD LLM MESSAGES WITH LONG-TERM CONTEXT
    # ─────────────────────────────────────────────────────────────
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "name": "user_long_term_context", "content": f"USER'S LONG-TERM CONTEXT:\n{long_term_context_str}"},
        {"role": "system", "name": "law_context", "content": f"RELEVANT LEGAL TEXTS:\n{law_context_str}"},
        {"role": "system", "name": "conversation_history", "content": f"{history_intro}\n\n{conversation_history_str}"},
        {"role": "user", "content": f"CONTEXT:\n{law_context_str}\n\nQUESTION: {request.query}"}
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

    return JSONResponse({
        "answer": answer,
        "contexts": contexts,
        "long_term_context": long_term_metadata,
        "usage": {"k": request.k, "elapsed_ms": elapsed_ms}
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
    """Ingest file as facts."""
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
        "version": "3.1.0",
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
            },
            # CHANGED: Added checker endpoints to documentation
            "checker": {
                "verify": "POST /checker/verify - Parse response and get URLs to fetch",
                "highlight": "POST /checker/highlight - Generate highlighted HTML",
                "health": "GET /checker/health - Checker module health",
                "info": "GET /checker/info - Checker module capabilities"
            }
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("slsmain:app", host="0.0.0.0", port=8000, reload=True)
