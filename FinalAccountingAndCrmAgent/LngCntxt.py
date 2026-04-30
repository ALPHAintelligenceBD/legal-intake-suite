"""
LngCntxt.py - 3-Tier Long-Term Context System

Provides per-user long-term memory with three tiers:
    TIER 1: Profile (role, jurisdiction, tone)
    TIER 2: Standing Orders (behavioral rules)
    TIER 3: Global Facts (semantic memory via ChromaDB)

Storage Architecture:
    - Per-user SQLite database: ./long_term_data/{user_id}/long_term_context.db
    - Per-user ChromaDB path: ./long_term_data/{user_id}/chroma/

Usage:
    from LngCntxt import LongTermContextManager, LongTermContextManagerFactory

    # Get manager for a user
    factory = LongTermContextManagerFactory(embed_func=embed_text)
    manager = factory.get_manager(user_id="lawyer123")

    # Set profile
    manager.upsert_profile(role="Lawyer", jurisdiction="EU")

    # Add rules
    manager.add_standing_order("Always cite CELEX numbers")

    # Ingest facts
    manager.ingest_fact_text("Client prefers concise summaries")

    # Assemble context for LLM
    result = manager.assemble_context(query="GDPR requirements")
    context_string = result["context_string"]

Author: Corpus Legal AI Pipeline
Version: 1.0.0
"""

from __future__ import annotations

import base64
import gc
import io
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

import chromadb
from chromadb.config import Settings
from PIL import Image

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

LONG_TERM_DATA_BASE_PATH = os.getenv("LONG_TERM_DATA_PATH", "./long_term_data")
MAX_CHUNK_CHARS = int(os.getenv("LONG_TERM_MAX_CHUNK_CHARS", "1000"))
CHUNK_OVERLAP = int(os.getenv("LONG_TERM_CHUNK_OVERLAP", "150"))
SIMILARITY_THRESHOLD = float(os.getenv("LONG_TERM_SIMILARITY_THRESHOLD", "0.4"))
DEFAULT_TOP_K = int(os.getenv("LONG_TERM_TOP_K", "5"))
GLOBAL_FACTS_COLLECTION_NAME = "global_facts"
GLOBAL_FACTS_TEXT_COLLECTION = "global_facts_text"      # For BGE-M3 (1024-dim)
GLOBAL_FACTS_VISUAL_COLLECTION = "global_facts_visual"  # For ColQwen (128-dim)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Classes
# ---------------------------------------------------------------------------

class UserProfile:
    """User identity profile (Tier 1)."""

    def __init__(
        self,
        user_id: str,
        role: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        tone: Optional[str] = None,
        updated_at: Optional[str] = None
    ):
        self.user_id = user_id
        self.role = role
        self.jurisdiction = jurisdiction
        self.tone = tone
        self.updated_at = updated_at or datetime.utcnow().isoformat() + "Z"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self.user_id,
            "role": self.role,
            "jurisdiction": self.jurisdiction,
            "tone": self.tone,
            "updated_at": self.updated_at
        }

    def to_context_string(self) -> str:
        """Format for LLM prompt. Modify per country/jurisdiction as needed."""
        parts = []
        if self.role:
            parts.append(f"Role: {self.role}")
        if self.jurisdiction:
            parts.append(f"Jurisdiction: {self.jurisdiction}")
        if self.tone:
            parts.append(f"Tone: {self.tone}")
        return " | ".join(parts) if parts else "No profile set"


class StandingOrder:
    """Behavioral rule (Tier 2)."""

    def __init__(self, id: int, user_id: str, rule_text: str, created_at: Optional[str] = None):
        self.id = id
        self.user_id = user_id
        self.rule_text = rule_text
        self.created_at = created_at or datetime.utcnow().isoformat() + "Z"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "rule_text": self.rule_text,
            "created_at": self.created_at
        }


class GlobalFact:
    """Retrieved fact from ChromaDB (Tier 3)."""

    def __init__(
        self,
        chunk_id: str,
        content: str,
        source_type: str,
        source_name: str,
        timestamp: str,
        distance: float,
        image_base64: Optional[str] = None  # For visual documents
    ):
        self.chunk_id = chunk_id
        self.content = content
        self.source_type = source_type
        self.source_name = source_name
        self.timestamp = timestamp
        self.distance = distance
        self.image_base64 = image_base64

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "chunk_id": self.chunk_id,
            "content": self.content,
            "source_type": self.source_type,
            "source_name": self.source_name,
            "timestamp": self.timestamp,
            "distance": self.distance
        }
        if self.image_base64:
            d["has_image"] = True  # Don't include full base64 in dict (too large)
        return d


# ---------------------------------------------------------------------------
# Utility Functions
# ---------------------------------------------------------------------------

def preprocess_fact_input(data: str, source_type: str = "text_input") -> str:
    """
    Preprocess fact input before embedding.

    TODO: Integration point for external preprocessors (OCR, PDF extraction, etc.)
    Add conditional logic here based on source_type to call external scripts.
    """
    if not data:
        return ""
    cleaned = re.sub(r'\s+', ' ', data)
    cleaned = cleaned.strip()
    cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', cleaned)
    return cleaned


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Split text into overlapping chunks."""
    if not text or len(text) <= max_chars:
        return [text] if text else []

    chunks = []
    start = 0
    min_chunk_size = 200

    while start < len(text):
        end = start + max_chars
        if end < len(text):
            para_break = text.rfind("\n\n", start, end)
            if para_break > start + min_chunk_size:
                end = para_break
            else:
                sent_break = max(text.rfind(". ", start, end), text.rfind(".\n", start, end))
                if sent_break > start + min_chunk_size:
                    end = sent_break + 1

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = max(start + 1, end - overlap)

    return chunks


# ---------------------------------------------------------------------------
# Long-Term Context Manager
# ---------------------------------------------------------------------------

class LongTermContextManager:
    """
    Manages 3-tier context for a specific user.

    Each user gets isolated storage (SQLite + ChromaDB).
    """

    def __init__(
        self,
        user_id: str,
        embed_func: Callable[[str], List[float]],
        base_path: str = LONG_TERM_DATA_BASE_PATH
    ):
        if not user_id or not user_id.strip():
            raise ValueError("user_id cannot be empty")

        self.user_id = user_id.strip()
        self.embed_func = embed_func
        self.base_path = base_path

        # Per-user paths
        self.user_data_path = Path(base_path) / self.user_id
        self.sqlite_db_path = self.user_data_path / "long_term_context.db"
        self.chroma_path = self.user_data_path / "chroma"

        # Create directories
        self.user_data_path.mkdir(parents=True, exist_ok=True)
        self.chroma_path.mkdir(parents=True, exist_ok=True)

        # Initialize storage
        self._sqlite_conn: Optional[sqlite3.Connection] = None
        self._ensure_sqlite_tables()

        self._chroma_client: Optional[chromadb.PersistentClient] = None
        self._text_collection = None     # For text facts (BGE-M3, 1024-dim)
        self._visual_collection = None   # For visual facts (ColQwen, 128-dim)
        self._init_chromadb()

        logger.info(f"LongTermContextManager initialized for user '{self.user_id}'")

    # -------------------------------------------------------------------------
    # SQLite
    # -------------------------------------------------------------------------

    def _get_sqlite_connection(self) -> sqlite3.Connection:
        if self._sqlite_conn is None:
            self._sqlite_conn = sqlite3.connect(str(self.sqlite_db_path), check_same_thread=False)
            self._sqlite_conn.execute("PRAGMA foreign_keys = ON")
        return self._sqlite_conn

    def _ensure_sqlite_tables(self) -> None:
        conn = self._get_sqlite_connection()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id TEXT PRIMARY KEY,
                role TEXT,
                jurisdiction TEXT,
                tone TEXT,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS standing_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                rule_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_standing_orders_user_id ON standing_orders(user_id)")
        conn.commit()

    def close_sqlite(self) -> None:
        if self._sqlite_conn is not None:
            self._sqlite_conn.close()
            self._sqlite_conn = None

    # -------------------------------------------------------------------------
    # ChromaDB
    # -------------------------------------------------------------------------

    def _init_chromadb(self) -> None:
        self._chroma_client = chromadb.PersistentClient(
            path=str(self.chroma_path),
            settings=Settings(anonymized_telemetry=False)
        )
        # Separate collections for different embedding dimensions
        self._text_collection = self._chroma_client.get_or_create_collection(
            name=GLOBAL_FACTS_TEXT_COLLECTION,
            metadata={"hnsw:space": "cosine"}
        )
        self._visual_collection = self._chroma_client.get_or_create_collection(
            name=GLOBAL_FACTS_VISUAL_COLLECTION,
            metadata={"hnsw:space": "cosine"}
        )

    # -------------------------------------------------------------------------
    # TIER 1: Profile
    # -------------------------------------------------------------------------

    def upsert_profile(
        self,
        role: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        tone: Optional[str] = None
    ) -> UserProfile:
        conn = self._get_sqlite_connection()
        timestamp = datetime.utcnow().isoformat() + "Z"

        existing = self.get_profile()
        final_role = role if role is not None else (existing.role if existing else None)
        final_jurisdiction = jurisdiction if jurisdiction is not None else (existing.jurisdiction if existing else None)
        final_tone = tone if tone is not None else (existing.tone if existing else None)

        conn.execute("""
            INSERT OR REPLACE INTO user_profiles (user_id, role, jurisdiction, tone, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (self.user_id, final_role, final_jurisdiction, final_tone, timestamp))
        conn.commit()

        logger.info(f"Profile upserted for user '{self.user_id}'")
        return UserProfile(self.user_id, final_role, final_jurisdiction, final_tone, timestamp)

    def get_profile(self) -> Optional[UserProfile]:
        conn = self._get_sqlite_connection()
        cursor = conn.execute(
            "SELECT user_id, role, jurisdiction, tone, updated_at FROM user_profiles WHERE user_id = ?",
            (self.user_id,)
        )
        row = cursor.fetchone()
        if row:
            return UserProfile(row[0], row[1], row[2], row[3], row[4])
        return None

    # -------------------------------------------------------------------------
    # TIER 2: Standing Orders
    # -------------------------------------------------------------------------

    def add_standing_order(self, rule_text: str) -> StandingOrder:
        if not rule_text or not rule_text.strip():
            raise ValueError("rule_text cannot be empty")

        conn = self._get_sqlite_connection()
        timestamp = datetime.utcnow().isoformat() + "Z"

        cursor = conn.execute(
            "INSERT INTO standing_orders (user_id, rule_text, created_at) VALUES (?, ?, ?)",
            (self.user_id, rule_text.strip(), timestamp)
        )
        conn.commit()

        logger.info(f"Standing order added for user '{self.user_id}': id={cursor.lastrowid}")
        return StandingOrder(cursor.lastrowid, self.user_id, rule_text.strip(), timestamp)

    def delete_standing_order(self, rule_id: int) -> bool:
        conn = self._get_sqlite_connection()
        cursor = conn.execute(
            "DELETE FROM standing_orders WHERE id = ? AND user_id = ?",
            (rule_id, self.user_id)
        )
        conn.commit()
        deleted = cursor.rowcount > 0
        if deleted:
            logger.info(f"Standing order deleted: id={rule_id}")
        return deleted

    def get_all_standing_orders(self) -> List[StandingOrder]:
        conn = self._get_sqlite_connection()
        cursor = conn.execute(
            "SELECT id, user_id, rule_text, created_at FROM standing_orders WHERE user_id = ? ORDER BY created_at ASC",
            (self.user_id,)
        )
        return [StandingOrder(row[0], row[1], row[2], row[3]) for row in cursor.fetchall()]

    def update_standing_order(self, rule_id: int, rule_text: str) -> Optional[StandingOrder]:
        """Update an existing standing order's text."""
        if not rule_text or not rule_text.strip():
            raise ValueError("rule_text cannot be empty")

        conn = self._get_sqlite_connection()
        cursor = conn.execute(
            "UPDATE standing_orders SET rule_text = ? WHERE id = ? AND user_id = ?",
            (rule_text.strip(), rule_id, self.user_id)
        )
        conn.commit()

        if cursor.rowcount > 0:
            # Fetch updated record
            cursor = conn.execute(
                "SELECT id, user_id, rule_text, created_at FROM standing_orders WHERE id = ?",
                (rule_id,)
            )
            row = cursor.fetchone()
            if row:
                return StandingOrder(row[0], row[1], row[2], row[3])
        return None

    # -------------------------------------------------------------------------
    # TIER 3: Global Facts
    # -------------------------------------------------------------------------

    def ingest_fact_text(self, text: str, source_name: str = "direct_input") -> Dict[str, Any]:
        cleaned_text = preprocess_fact_input(text, source_type="text_input")
        if not cleaned_text:
            raise ValueError("Text is empty after preprocessing")

        chunks = chunk_text(cleaned_text)
        if not chunks:
            raise ValueError("No chunks generated from text")

        timestamp = datetime.utcnow().isoformat() + "Z"
        chunk_ids, documents, embeddings, metadatas = [], [], [], []

        for i, chunk in enumerate(chunks):
            chunk_id = f"{self.user_id}_{uuid.uuid4().hex[:12]}"
            chunk_ids.append(chunk_id)
            documents.append(chunk)
            embeddings.append(self.embed_func(chunk))
            metadatas.append({
                "user_id": self.user_id,
                "source_type": "text_input",
                "source_name": source_name,
                "chunk_index": i,
                "total_chunks": len(chunks),
                "timestamp": timestamp
            })

        self._text_collection.add(ids=chunk_ids, documents=documents, embeddings=embeddings, metadatas=metadatas)
        logger.info(f"Ingested {len(chunks)} chunks for user '{self.user_id}' from text")
        return {"chunks_created": len(chunks), "chunk_ids": chunk_ids, "source_name": source_name, "source_type": "text_input"}

    def ingest_fact_file(self, file_content: str, filename: str) -> Dict[str, Any]:
        cleaned_content = preprocess_fact_input(file_content, source_type="file")
        if not cleaned_content:
            raise ValueError(f"File '{filename}' produced no content")

        chunks = chunk_text(cleaned_content)
        if not chunks:
            raise ValueError(f"No chunks from file '{filename}'")

        timestamp = datetime.utcnow().isoformat() + "Z"
        chunk_ids, documents, embeddings, metadatas = [], [], [], []

        for i, chunk in enumerate(chunks):
            chunk_id = f"{self.user_id}_{uuid.uuid4().hex[:12]}"
            chunk_ids.append(chunk_id)
            documents.append(chunk)
            embeddings.append(self.embed_func(chunk))
            metadatas.append({
                "user_id": self.user_id,
                "source_type": "file",
                "source_name": filename,
                "chunk_index": i,
                "total_chunks": len(chunks),
                "timestamp": timestamp
            })

        self._text_collection.add(ids=chunk_ids, documents=documents, embeddings=embeddings, metadatas=metadatas)
        logger.info(f"Ingested {len(chunks)} chunks for user '{self.user_id}' from file '{filename}'")
        return {"chunks_created": len(chunks), "chunk_ids": chunk_ids, "source_name": filename, "source_type": "file"}

    def ingest_visual_document(
        self,
        file_bytes: bytes,
        filename: str,
        visual_embed_func: Callable[[Image.Image], List[float]]
    ) -> Dict[str, Any]:
        """
        Ingest a visual document (PDF or image) using ColQwen embeddings.
        
        Each page/image becomes a separate embedding in ChromaDB.
        This enables visual retrieval for documents with tables, charts, etc.
        
        Args:
            file_bytes: Raw file bytes (PDF or image)
            filename: Original filename for metadata
            visual_embed_func: Function that embeds a PIL Image -> List[float]
        
        Returns:
            Dict with ingestion results (pages_processed, chunk_ids, etc.)
        """
        from colqwen_service import pdf_to_images, load_image_from_bytes
        
        # Determine file type and convert to images
        filename_lower = filename.lower()
        if filename_lower.endswith(".pdf"):
            images = pdf_to_images(file_bytes)
            source_type = "pdf_visual"
        elif filename_lower.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff")):
            images = [load_image_from_bytes(file_bytes)]
            source_type = "image_visual"
        else:
            raise ValueError(f"Unsupported file type for visual ingestion: {filename}")
        
        if not images:
            raise ValueError(f"No pages extracted from '{filename}'")
        
        timestamp = datetime.utcnow().isoformat() + "Z"
        chunk_ids, documents, embeddings, metadatas = [], [], [], []
        
        for page_num, image in enumerate(images):
            chunk_id = f"{self.user_id}_visual_{uuid.uuid4().hex[:12]}"
            chunk_ids.append(chunk_id)
            
            # Convert image to base64 for storage and VLM retrieval
            img_buffer = io.BytesIO()
            image.save(img_buffer, format="PNG")
            img_base64 = base64.b64encode(img_buffer.getvalue()).decode('utf-8')
            
            # Store page description as document (for ChromaDB text search fallback)
            doc_text = f"[Visual Document: {filename}, Page {page_num + 1} of {len(images)}]"
            documents.append(doc_text)
            
            # Generate visual embedding using ColQwen
            embedding = visual_embed_func(image)
            embeddings.append(embedding)
            
            metadatas.append({
                "user_id": self.user_id,
                "source_type": source_type,
                "source_name": filename,
                "page_num": page_num,
                "total_pages": len(images),
                "timestamp": timestamp,
                "is_visual": True,
                "image_base64": img_base64  # Store base64 for VLM retrieval
            })
        
        self._visual_collection.add(ids=chunk_ids, documents=documents, embeddings=embeddings, metadatas=metadatas)
        logger.info(f"Ingested {len(images)} visual pages for user '{self.user_id}' from '{filename}'")
        return {
            "pages_processed": len(images),
            "chunk_ids": chunk_ids,
            "source_name": filename,
            "source_type": source_type
        }

    def search_facts(self, query: str, top_k: int = DEFAULT_TOP_K, threshold: float = SIMILARITY_THRESHOLD) -> List[GlobalFact]:
        if not query or not query.strip():
            return []
        if self._text_collection.count() == 0:
            return []

        query_embedding = self.embed_func(query.strip())
        results = self._text_collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"]
        )

        facts = []
        if results and results.get("documents") and results["documents"][0]:
            for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
                if dist <= threshold:
                    facts.append(GlobalFact(
                        chunk_id=meta.get("chunk_id", "unknown"),
                        content=doc,
                        source_type=meta.get("source_type", "unknown"),
                        source_name=meta.get("source_name", "unknown"),
                        timestamp=meta.get("timestamp", ""),
                        distance=dist
                    ))
        return facts

    def search_visual_facts(
        self,
        query: str,
        visual_query_embed_func: Callable[[str], List[float]],
        top_k: int = 5,
        threshold: float = 0.7
    ) -> List[GlobalFact]:
        """
        Search for visual documents using ColQwen query embeddings.
        
        This searches ONLY visual documents (is_visual=True in metadata).
        Uses the provided ColQwen query embedding function.
        
        Args:
            query: Text query to search
            visual_query_embed_func: ColQwen query embedding function
            top_k: Max results (default 5 for personal docs)
            threshold: Distance cutoff (default 0.3 for high relevance)
        """
        if not query or not query.strip():
            logger.debug(f"[DEBUG] search_visual_facts: Empty query")
            return []
        if self._visual_collection.count() == 0:
            logger.debug(f"[DEBUG] search_visual_facts: Visual collection empty")
            return []
        
        logger.info(f"[DEBUG] search_visual_facts: Query='{query[:50]}...', top_k={top_k}, threshold={threshold}")
        logger.info(f"[DEBUG] search_visual_facts: Visual collection has {self._visual_collection.count()} chunks")
        
        # Generate ColQwen query embedding
        query_embedding = visual_query_embed_func(query.strip())
        logger.info(f"[DEBUG] search_visual_facts: Generated query embedding, dim={len(query_embedding)}")
        
        # Search visual documents (no where filter needed - separate collection)
        results = self._visual_collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"]
        )
        
        # DEBUG: Show raw results
        if results and results.get("distances") and results["distances"][0]:
            logger.info(f"[DEBUG] search_visual_facts: Raw distances = {results['distances'][0]}")
        
        facts = []
        if results and results.get("documents") and results["documents"][0]:
            for i, (doc, meta, dist) in enumerate(zip(
                results["documents"][0], 
                results["metadatas"][0], 
                results["distances"][0]
            )):
                logger.info(f"[DEBUG] search_visual_facts: Chunk {i}: dist={dist:.4f}, threshold={threshold}, pass={dist <= threshold}")
                if dist <= threshold:
                    page_info = f" (Page {meta.get('page_num', 0) + 1})" if meta.get('page_num') is not None else ""
                    has_b64 = meta.get("image_base64") is not None
                    logger.info(f"[DEBUG] search_visual_facts: Adding fact with has_base64={has_b64}")
                    facts.append(GlobalFact(
                        chunk_id=results["ids"][0][i] if results.get("ids") else meta.get("chunk_id", "unknown"),
                        content=f"[Personal Document: {meta.get('source_name', 'unknown')}{page_info}]",
                        source_type=meta.get("source_type", "visual"),
                        source_name=meta.get("source_name", "unknown"),
                        timestamp=meta.get("timestamp", ""),
                        distance=dist,
                        image_base64=meta.get("image_base64")
                    ))
        
        logger.info(f"[DEBUG] search_visual_facts: Returning {len(facts)} facts")
        return facts



    def get_facts_count(self) -> int:
        """Get total count of text + visual facts."""
        return self._text_collection.count() + self._visual_collection.count()
    
    def get_text_facts_count(self) -> int:
        return self._text_collection.count()
    
    def get_visual_facts_count(self) -> int:
        return self._visual_collection.count()

    def get_all_facts(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get all facts (text + visual) for display in UI (paginated)."""
        all_facts = []
        
        # Get text facts
        if self._text_collection.count() > 0:
            text_results = self._text_collection.get(
                limit=limit // 2,
                include=["documents", "metadatas"]
            )
            if text_results and text_results.get("documents"):
                for i, (doc, meta) in enumerate(zip(text_results["documents"], text_results["metadatas"])):
                    all_facts.append({
                        "id": text_results["ids"][i] if text_results.get("ids") else f"text_{i}",
                        "content": doc,
                        "source_type": meta.get("source_type", "text"),
                        "source_name": meta.get("source_name", "unknown"),
                        "timestamp": meta.get("timestamp", ""),
                        "is_visual": False
                    })
        
        # Get visual facts
        if self._visual_collection.count() > 0:
            visual_results = self._visual_collection.get(
                limit=limit // 2,
                include=["documents", "metadatas"]
            )
            if visual_results and visual_results.get("documents"):
                for i, (doc, meta) in enumerate(zip(visual_results["documents"], visual_results["metadatas"])):
                    all_facts.append({
                        "id": visual_results["ids"][i] if visual_results.get("ids") else f"visual_{i}",
                        "content": doc,
                        "source_type": meta.get("source_type", "visual"),
                        "source_name": meta.get("source_name", "unknown"),
                        "timestamp": meta.get("timestamp", ""),
                        "is_visual": True
                    })
        
        return all_facts

    def delete_fact(self, chunk_id: str) -> bool:
        """Delete a specific fact by its chunk_id (tries both collections)."""
        try:
            # Try to delete from text collection
            self._text_collection.delete(ids=[chunk_id])
            logger.info(f"Deleted text fact chunk: {chunk_id}")
            return True
        except Exception:
            pass
        
        try:
            # Try to delete from visual collection
            self._visual_collection.delete(ids=[chunk_id])
            logger.info(f"Deleted visual fact chunk: {chunk_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete fact {chunk_id}: {e}")
            return False

    # -------------------------------------------------------------------------
    # Context Assembly
    # -------------------------------------------------------------------------

    def assemble_context(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        threshold: float = SIMILARITY_THRESHOLD,
        visual_query_embed_func: Optional[Callable[[str], List[float]]] = None,
        visual_top_k: int = 5,
        visual_threshold: float = 0.3
    ) -> Dict[str, Any]:
        """
        Assemble complete context from all three tiers, plus visual documents.

        Args:
            query: Query for fact retrieval
            top_k: Max text facts to retrieve
            threshold: Distance threshold for text facts
            visual_query_embed_func: Optional ColQwen query embed function for visual docs
            visual_top_k: Max visual documents (default 5)
            visual_threshold: Distance threshold for visual docs (default 0.3)
        """
        profile = self.get_profile()
        rules = self.get_all_standing_orders()
        facts = self.search_facts(query, top_k=top_k, threshold=threshold)
        
        # Visual facts (if ColQwen embedder provided)
        visual_facts = []
        if visual_query_embed_func:
            try:
                visual_facts = self.search_visual_facts(
                    query=query,
                    visual_query_embed_func=visual_query_embed_func,
                    top_k=visual_top_k,
                    threshold=visual_threshold
                )
            except Exception as e:
                logger.warning(f"Visual facts retrieval failed: {e}")

        context_parts = []

        # Tier 1: Profile
        context_parts.append("=== USER PROFILE ===")
        context_parts.append(profile.to_context_string() if profile else "No profile configured")
        context_parts.append("")

        # Tier 2: Standing Orders
        context_parts.append("=== STANDING ORDERS ===")
        if rules:
            for i, rule in enumerate(rules, 1):
                context_parts.append(f"{i}. {rule.rule_text}")
        else:
            context_parts.append("No standing orders configured")
        context_parts.append("")

        # Tier 3: Relevant Facts (text-based)
        context_parts.append("=== RELEVANT FACTS ===")
        if facts:
            for i, fact in enumerate(facts, 1):
                context_parts.append(f"[Fact {i}] [{fact.source_type}: {fact.source_name}]")
                context_parts.append(fact.content)
                context_parts.append("")
        else:
            context_parts.append("No relevant facts found for this query")
        
        # Tier 4: Personal Documents (visual, ColQwen-based)
        if visual_facts:
            context_parts.append("")
            context_parts.append("=== YOUR PERSONAL DOCUMENTS ===")
            context_parts.append("⚠️ The following are from your previously uploaded documents:")
            for i, vfact in enumerate(visual_facts, 1):
                context_parts.append(f"[Personal {i}] {vfact.source_name}")
                context_parts.append(vfact.content)
                context_parts.append("")

        return {
            "context_string": "\n".join(context_parts),
            "profile": profile.to_dict() if profile else None,
            "rules": [r.to_dict() for r in rules],
            "facts": [f.to_dict() for f in facts],
            "visual_facts": visual_facts,  # Return raw GlobalFact objects (need image_base64)
            "metadata": {
                "user_id": self.user_id,
                "assembled_at": datetime.utcnow().isoformat() + "Z",
                "profile_exists": profile is not None,
                "rules_count": len(rules),
                "facts_count": len(facts),
                "visual_facts_count": len(visual_facts),
                "query_used": query
            }
        }

    # -------------------------------------------------------------------------
    # Cleanup
    # -------------------------------------------------------------------------

    def close(self) -> None:
        self.close_sqlite()
        try:
            if self._chroma_collection is not None:
                self._chroma_collection = None
            if self._chroma_client is not None:
                self._chroma_client = None
            gc.collect()
        except Exception as e:
            logger.warning(f"Error during cleanup: {e}")
        logger.info(f"LongTermContextManager closed for user '{self.user_id}'")


# ---------------------------------------------------------------------------
# Factory for Caching Managers
# ---------------------------------------------------------------------------

class LongTermContextManagerFactory:
    """
    Factory for creating/caching LongTermContextManager instances per user.

    Use this in FastAPI to avoid recreating managers on every request.
    """

    def __init__(self, embed_func: Callable[[str], List[float]], base_path: str = LONG_TERM_DATA_BASE_PATH):
        self.embed_func = embed_func
        self.base_path = base_path
        self._managers: Dict[str, LongTermContextManager] = {}

    def get_manager(self, user_id: str) -> LongTermContextManager:
        if user_id not in self._managers:
            self._managers[user_id] = LongTermContextManager(
                user_id=user_id,
                embed_func=self.embed_func,
                base_path=self.base_path
            )
        return self._managers[user_id]

    def remove_manager(self, user_id: str) -> bool:
        if user_id in self._managers:
            self._managers[user_id].close()
            del self._managers[user_id]
            return True
        return False

    def clear_all(self) -> int:
        count = len(self._managers)
        for manager in self._managers.values():
            manager.close()
        self._managers.clear()
        return count

    def get_cached_user_ids(self) -> List[str]:
        return list(self._managers.keys())


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

__all__ = [
    "UserProfile",
    "StandingOrder",
    "GlobalFact",
    "LongTermContextManager",
    "LongTermContextManagerFactory",
    "preprocess_fact_input",
    "chunk_text",
    "LONG_TERM_DATA_BASE_PATH",
    "MAX_CHUNK_CHARS",
    "CHUNK_OVERLAP",
    "SIMILARITY_THRESHOLD",
    "DEFAULT_TOP_K",
]
