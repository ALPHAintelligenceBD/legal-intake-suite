"""
EUR-Lex ChromaDB Ingestion Pipeline

High-performance ingestion pipeline for 40k+ EUR-Lex HTML documents.

Features:
- Parallel processing with multiprocessing
- Efficient batch writing to ChromaDB
- Resume capability (tracks processed files)
- Progress monitoring with ETA
- Structure-preserving chunking

Usage:
    python eurlex_ingestion_pipeline.py --input /path/to/html --collection eurlex
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
import multiprocessing as mp

# Local imports
from eurlex_html_processor import (
    EURLexHTMLParser,
    SemanticChunker,
    ProcessedDocument,
    DocumentChunk,
    EURLexConfig,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('eurlex_ingestion.log')
    ]
)
logger = logging.getLogger(__name__)


# =============================================================================
# CONFIGURATION
# =============================================================================

class IngestionConfig:
    """Configuration for the ingestion pipeline."""
    
    # Chunking parameters
    MAX_CHUNK_CHARS: int = 2000
    MIN_CHUNK_CHARS: int = 200
    CHUNK_OVERLAP: int = 200
    
    # ChromaDB batch limits
    CHROMA_BATCH_SIZE: int = 5000  # Max ~5461, use 5000 for safety
    
    # Processing
    NUM_WORKERS: int = max(1, mp.cpu_count() - 1)
    FILES_PER_BATCH: int = 100  # Files to process before writing
    
    # Progress
    LOG_INTERVAL_SECONDS: int = 30
    CHECKPOINT_INTERVAL: int = 500  # Save progress every N files
    
    # File patterns
    HTML_EXTENSIONS: tuple = ('.html', '.xhtml')


# =============================================================================
# FILE PROCESSOR (Single File)
# =============================================================================

def process_single_file(filepath: Path, config: IngestionConfig = None) -> Dict[str, Any]:
    """
    Process a single HTML file into chunks.
    
    Returns dict with chunks and metadata for batch writing.
    This function is designed to be called in parallel.
    """
    config = config or IngestionConfig()
    parser = EURLexHTMLParser()
    chunker = SemanticChunker(
        max_chunk_chars=config.MAX_CHUNK_CHARS,
        min_chunk_chars=config.MIN_CHUNK_CHARS
    )
    
    result = {
        "filepath": str(filepath),
        "success": False,
        "chunks": [],
        "error": None,
        "doc_id": None,
        "celex_id": None,
        "num_sections": 0,
    }
    
    try:
        # Read HTML
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            html_content = f.read()
        
        if not html_content.strip():
            result["error"] = "Empty file"
            return result
        
        # Parse HTML
        doc = parser.parse(html_content, filepath.name)
        result["doc_id"] = doc.celex_id or filepath.stem
        result["celex_id"] = doc.celex_id
        result["num_sections"] = len(doc.sections)
        
        # Create chunks
        chunks = chunker.chunk_document(doc)
        
        # Convert chunks to dicts for serialization
        result["chunks"] = [
            {
                "id": chunk.chunk_id,
                "content": chunk.content,
                "metadata": {
                    "doc_id": chunk.doc_id,
                    "celex_id": chunk.celex_id,
                    "section_id": chunk.section_id,
                    "section_type": chunk.section_type,
                    "section_title": chunk.section_title,
                    "parent_section": chunk.parent_section,
                    "sibling_sections": json.dumps(chunk.sibling_sections),
                    "chunk_index": chunk.chunk_index,
                    "total_chunks_in_section": chunk.total_chunks_in_section,
                    "document_order": chunk.document_order,
                    "source_filename": chunk.source_filename,
                    "document_title": chunk.document_title,
                    "document_type": chunk.document_type,
                    "document_date": chunk.document_date,
                    "oj_reference": chunk.oj_reference,
                    "content_type": chunk.content_type,
                    "created_at": datetime.utcnow().isoformat(),
                }
            }
            for chunk in chunks
        ]
        
        result["success"] = True
        
    except Exception as e:
        result["error"] = str(e)
    
    return result


# =============================================================================
# BATCH PROCESSOR
# =============================================================================

class EURLexIngestionPipeline:
    """
    Main ingestion pipeline for EUR-Lex documents.
    
    Handles:
    - File discovery
    - Parallel processing
    - Batch embedding and writing
    - Progress tracking
    - Error recovery
    """
    
    def __init__(
        self,
        collection,
        embed_func: Callable[[str], List[float]],
        config: IngestionConfig = None,
    ):
        self.collection = collection
        self.embed_func = embed_func
        self.config = config or IngestionConfig()
        
        # State tracking
        self.processed_files: set = set()
        self.checkpoint_file: Optional[Path] = None
        
        # Statistics
        self.stats = {
            "files_found": 0,
            "files_processed": 0,
            "files_skipped": 0,
            "files_failed": 0,
            "chunks_created": 0,
            "chunks_written": 0,
            "errors": [],
        }
    
    def run(
        self,
        html_root: str,
        checkpoint_file: str = None,
        resume: bool = True,
    ) -> Dict[str, Any]:
        """
        Run the full ingestion pipeline.
        
        Args:
            html_root: Root directory containing HTML files
            checkpoint_file: File to save/load progress
            resume: Whether to resume from checkpoint
        """
        start_time = time.time()
        root_path = Path(html_root)
        
        if not root_path.exists():
            raise FileNotFoundError(f"Directory not found: {html_root}")
        
        # Setup checkpoint
        if checkpoint_file:
            self.checkpoint_file = Path(checkpoint_file)
            if resume and self.checkpoint_file.exists():
                self._load_checkpoint()
        
        # Phase 1: Discovery
        logger.info("=" * 80)
        logger.info("PHASE 1: FILE DISCOVERY")
        logger.info("=" * 80)
        
        html_files = self._discover_files(root_path)
        self.stats["files_found"] = len(html_files)
        
        # Filter already processed files
        if self.processed_files:
            original_count = len(html_files)
            html_files = [f for f in html_files if str(f) not in self.processed_files]
            logger.info(f"Resuming: {original_count - len(html_files)} files already processed")
        
        logger.info(f"Files to process: {len(html_files)}")
        
        if not html_files:
            logger.info("No new files to process")
            return self.stats
        
        # Phase 2: Processing
        logger.info("=" * 80)
        logger.info("PHASE 2: PROCESSING & EMBEDDING")
        logger.info("=" * 80)
        
        self._process_files(html_files)
        
        # Final summary
        elapsed = time.time() - start_time
        self._log_final_summary(elapsed)
        
        return self.stats
    
    def _discover_files(self, root: Path) -> List[Path]:
        """Discover all HTML files in directory tree."""
        html_files = []
        folder_count = 0
        
        for dirpath, dirnames, filenames in os.walk(root):
            folder_count += 1
            for filename in filenames:
                if filename.endswith(self.config.HTML_EXTENSIONS):
                    html_files.append(Path(dirpath) / filename)
        
        logger.info(f"Scanned {folder_count} directories")
        logger.info(f"Found {len(html_files)} HTML files")
        
        return html_files
    
    def _process_files(self, files: List[Path]):
        """Process files in batches with parallel parsing."""
        total_files = len(files)
        batch_start = 0
        last_log_time = time.time()
        processing_start = time.time()
        
        # Accumulators for batch writing
        ids_batch = []
        docs_batch = []
        metas_batch = []
        embeddings_batch = []
        
        while batch_start < total_files:
            batch_end = min(batch_start + self.config.FILES_PER_BATCH, total_files)
            batch_files = files[batch_start:batch_end]
            
            # Process batch in parallel
            logger.info(f"Processing files {batch_start + 1} to {batch_end}...")
            
            # For multiprocessing, we need to serialize the function
            # Using ThreadPoolExecutor for I/O bound work with shared state
            from concurrent.futures import ThreadPoolExecutor
            
            with ThreadPoolExecutor(max_workers=self.config.NUM_WORKERS) as executor:
                futures = {
                    executor.submit(process_single_file, f, self.config): f 
                    for f in batch_files
                }
                
                for future in as_completed(futures):
                    filepath = futures[future]
                    try:
                        result = future.result()
                        
                        if result["success"]:
                            self.stats["files_processed"] += 1
                            
                            # Process chunks
                            for chunk_data in result["chunks"]:
                                try:
                                    # Embed content
                                    embedding = self.embed_func(chunk_data["content"])
                                    
                                    ids_batch.append(chunk_data["id"])
                                    docs_batch.append(chunk_data["content"])
                                    metas_batch.append(chunk_data["metadata"])
                                    embeddings_batch.append(embedding)
                                    
                                    self.stats["chunks_created"] += 1
                                    
                                    # Flush if batch is full
                                    if len(ids_batch) >= self.config.CHROMA_BATCH_SIZE:
                                        self._write_batch(
                                            ids_batch, docs_batch, 
                                            metas_batch, embeddings_batch
                                        )
                                        ids_batch, docs_batch = [], []
                                        metas_batch, embeddings_batch = [], []
                                
                                except Exception as e:
                                    logger.error(f"Embedding error: {e}")
                        else:
                            if result["error"] == "Empty file":
                                self.stats["files_skipped"] += 1
                            else:
                                self.stats["files_failed"] += 1
                                self.stats["errors"].append({
                                    "file": str(filepath),
                                    "error": result["error"]
                                })
                        
                        # Track processed
                        self.processed_files.add(str(filepath))
                        
                    except Exception as e:
                        logger.error(f"Processing error for {filepath}: {e}")
                        self.stats["files_failed"] += 1
            
            batch_start = batch_end
            
            # Progress logging
            current_time = time.time()
            if current_time - last_log_time >= self.config.LOG_INTERVAL_SECONDS:
                self._log_progress(processing_start, total_files)
                last_log_time = current_time
            
            # Checkpoint
            processed_count = (
                self.stats["files_processed"] + 
                self.stats["files_skipped"] + 
                self.stats["files_failed"]
            )
            if processed_count % self.config.CHECKPOINT_INTERVAL == 0:
                self._save_checkpoint()
        
        # Write remaining chunks
        if ids_batch:
            self._write_batch(ids_batch, docs_batch, metas_batch, embeddings_batch)
        
        # Final checkpoint
        self._save_checkpoint()
    
    def _write_batch(
        self,
        ids: List[str],
        documents: List[str],
        metadatas: List[Dict],
        embeddings: List[List[float]]
    ):
        """Write a batch to ChromaDB."""
        try:
            self.collection.add(
                ids=ids,
                documents=documents,
                metadatas=metadatas,
                embeddings=embeddings,
            )
            self.stats["chunks_written"] += len(ids)
            logger.info(f"✅ Wrote batch of {len(ids)} chunks")
        except Exception as e:
            logger.error(f"❌ ChromaDB write failed: {e}")
            raise
    
    def _log_progress(self, start_time: float, total_files: int):
        """Log progress with ETA."""
        elapsed = time.time() - start_time
        processed = (
            self.stats["files_processed"] + 
            self.stats["files_skipped"] + 
            self.stats["files_failed"]
        )
        
        if processed > 0:
            rate = processed / elapsed
            remaining = total_files - processed
            eta_seconds = remaining / rate if rate > 0 else 0
            
            eta_mins = int(eta_seconds // 60)
            eta_secs = int(eta_seconds % 60)
            progress_pct = (processed / total_files) * 100
            
            logger.info("")
            logger.info("📊 PROGRESS UPDATE")
            logger.info(f"   Completed: {processed:,} / {total_files:,} ({progress_pct:.1f}%)")
            logger.info(f"   Processed: {self.stats['files_processed']:,}")
            logger.info(f"   Skipped: {self.stats['files_skipped']:,}")
            logger.info(f"   Failed: {self.stats['files_failed']:,}")
            logger.info(f"   Chunks created: {self.stats['chunks_created']:,}")
            logger.info(f"   Chunks written: {self.stats['chunks_written']:,}")
            logger.info(f"   Rate: {rate:.1f} files/sec")
            logger.info(f"   ETA: {eta_mins}m {eta_secs}s")
            logger.info("")
    
    def _log_final_summary(self, elapsed: float):
        """Log final ingestion summary."""
        logger.info("")
        logger.info("=" * 80)
        logger.info("✅ INGESTION COMPLETE")
        logger.info("=" * 80)
        logger.info("📊 FINAL STATISTICS")
        logger.info(f"   Total files found: {self.stats['files_found']:,}")
        logger.info(f"   Files processed: {self.stats['files_processed']:,}")
        logger.info(f"   Files skipped: {self.stats['files_skipped']:,}")
        logger.info(f"   Files failed: {self.stats['files_failed']:,}")
        logger.info(f"   Chunks created: {self.stats['chunks_created']:,}")
        logger.info(f"   Chunks written: {self.stats['chunks_written']:,}")
        logger.info("")
        logger.info("⏱️ TIMING")
        logger.info(f"   Total time: {elapsed:.1f}s ({elapsed/60:.1f} minutes)")
        if self.stats['files_processed'] > 0:
            logger.info(f"   Average: {self.stats['files_processed']/elapsed:.2f} files/sec")
        logger.info("=" * 80)
        
        if self.stats["errors"]:
            logger.info("")
            logger.info(f"❌ ERRORS ({len(self.stats['errors'])} total, showing first 10):")
            for err in self.stats["errors"][:10]:
                logger.info(f"   {err['file']}: {err['error']}")
    
    def _save_checkpoint(self):
        """Save progress checkpoint."""
        if self.checkpoint_file:
            checkpoint = {
                "processed_files": list(self.processed_files),
                "stats": self.stats,
                "timestamp": datetime.utcnow().isoformat(),
            }
            with open(self.checkpoint_file, 'w') as f:
                json.dump(checkpoint, f)
            logger.info(f"💾 Checkpoint saved: {len(self.processed_files)} files")
    
    def _load_checkpoint(self):
        """Load progress from checkpoint."""
        try:
            with open(self.checkpoint_file, 'r') as f:
                checkpoint = json.load(f)
            self.processed_files = set(checkpoint.get("processed_files", []))
            self.stats = checkpoint.get("stats", self.stats)
            logger.info(f"📂 Loaded checkpoint: {len(self.processed_files)} files already processed")
        except Exception as e:
            logger.warning(f"Could not load checkpoint: {e}")


# =============================================================================
# STANDALONE EXECUTION
# =============================================================================

def create_dummy_embed_func(dim: int = 1024):
    """Create a dummy embedding function for testing."""
    import random
    def embed(text: str) -> List[float]:
        # In production, replace with actual embedding model
        return [random.random() for _ in range(dim)]
    return embed


def main():
    """Main entry point for CLI."""
    parser = argparse.ArgumentParser(
        description="EUR-Lex HTML Ingestion Pipeline"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Root directory containing HTML files"
    )
    parser.add_argument(
        "--collection", "-c",
        default="eurlex",
        help="ChromaDB collection name"
    )
    parser.add_argument(
        "--checkpoint", "-p",
        default="ingestion_checkpoint.json",
        help="Checkpoint file for resume capability"
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Start fresh, ignore checkpoint"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Files per processing batch"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Number of parallel workers"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Process without writing to database"
    )
    
    args = parser.parse_args()
    
    # Configuration
    config = IngestionConfig()
    if args.batch_size:
        config.FILES_PER_BATCH = args.batch_size
    if args.workers:
        config.NUM_WORKERS = args.workers
    
    if args.dry_run:
        logger.info("🧪 DRY RUN MODE - No data will be written")
        
        # Create dummy collection and embed function
        class DummyCollection:
            def add(self, **kwargs):
                logger.info(f"   [DRY RUN] Would write {len(kwargs.get('ids', []))} chunks")
        
        collection = DummyCollection()
        embed_func = create_dummy_embed_func()
    else:
        # Import actual ChromaDB and embedding model
        try:
            import chromadb
            # You'll need to configure this for your actual setup
            client = chromadb.PersistentClient(path="./chroma_db")
            collection = client.get_or_create_collection(
                name=args.collection,
                metadata={"hnsw:space": "cosine"}
            )
            
            # Use your actual embedding function here
            # For BGE-M3, you'd use something like:
            # from FlagEmbedding import BGEM3FlagModel
            # model = BGEM3FlagModel('BAAI/bge-m3')
            # embed_func = lambda x: model.encode(x)['dense_vecs'].tolist()
            
            embed_func = create_dummy_embed_func()
            logger.warning("⚠️ Using dummy embeddings - replace with actual model!")
            
        except ImportError:
            logger.error("ChromaDB not installed. Install with: pip install chromadb")
            sys.exit(1)
    
    # Run pipeline
    pipeline = EURLexIngestionPipeline(
        collection=collection,
        embed_func=embed_func,
        config=config,
    )
    
    stats = pipeline.run(
        html_root=args.input,
        checkpoint_file=args.checkpoint,
        resume=not args.no_resume,
    )
    
    # Return success/failure code
    sys.exit(0 if stats["files_failed"] == 0 else 1)


if __name__ == "__main__":
    main()
