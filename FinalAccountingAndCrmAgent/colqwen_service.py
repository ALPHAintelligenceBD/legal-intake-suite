"""
colqwen_service.py - ColQwen2.5 Visual Embedding Service

Provides visual document embedding using ColQwen2.5 for the Long-Term Context system.
This replaces BGE-M3 text embeddings with visual page embeddings.

Usage:
    from colqwen_service import ColQwenService, get_colqwen_embedder
    
    # Get singleton service
    service = ColQwenService.get_instance()
    
    # Embed a document page (PIL Image)
    embedding = service.embed_image(pil_image)
    
    # Embed text query for retrieval
    query_embedding = service.embed_query("What is the GDPR requirement?")
    
    # Get embedder function for LongTermContextManager
    embed_func = get_colqwen_embedder()
"""

import gc
import io
import logging
from pathlib import Path
from typing import List, Optional, Union, Callable

import torch
from PIL import Image

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

COLQWEN_MODEL_NAME = "vidore/colqwen2.5-v0.2"
COLQWEN_DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

# ---------------------------------------------------------------------------
# ColQwen Service (Singleton)
# ---------------------------------------------------------------------------

class ColQwenService:
    """
    Singleton service for ColQwen2.5 visual embeddings.
    
    Lazy loads the model on first use to save memory.
    """
    
    _instance: Optional["ColQwenService"] = None
    
    def __init__(self):
        self._model = None
        self._processor = None
        self._device = COLQWEN_DEVICE
        self._loaded = False
        
    @classmethod
    def get_instance(cls) -> "ColQwenService":
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    def _ensure_loaded(self) -> None:
        """Lazy load model on first use."""
        if self._loaded:
            return
            
        logger.info(f"Loading ColQwen2.5 model on {self._device}...")
        
        try:
            from colpali_engine.models import ColQwen2_5, ColQwen2_5_Processor
            
            self._model = ColQwen2_5.from_pretrained(
                COLQWEN_MODEL_NAME,
                torch_dtype=torch.bfloat16,
                device_map=self._device
            ).eval()
            
            self._processor = ColQwen2_5_Processor.from_pretrained(COLQWEN_MODEL_NAME)
            
            self._loaded = True
            logger.info(f"✅ ColQwen2.5 loaded successfully on {self._device}")
            
        except Exception as e:
            logger.error(f"❌ Failed to load ColQwen2.5: {e}")
            raise RuntimeError(f"ColQwen2.5 initialization failed: {e}")
    
    def embed_image(self, image: Image.Image) -> List[float]:
        """
        Embed a single image (document page) using ColQwen2.5.
        
        Returns a flattened embedding vector suitable for ChromaDB.
        """
        self._ensure_loaded()
        
        with torch.no_grad():
            # Process image
            batch = self._processor.process_images([image])
            batch = {k: v.to(self._device) for k, v in batch.items()}
            
            # Get embeddings
            embeddings = self._model(**batch)
            
            # ColQwen returns multi-vector, we average to single vector
            # Shape: [1, num_patches, embed_dim] -> [embed_dim]
            avg_embedding = embeddings.mean(dim=1).squeeze(0)
            
            return avg_embedding.cpu().float().tolist()
    
    def embed_images(self, images: List[Image.Image]) -> List[List[float]]:
        """Embed multiple images in a batch."""
        self._ensure_loaded()
        
        with torch.no_grad():
            batch = self._processor.process_images(images)
            batch = {k: v.to(self._device) for k, v in batch.items()}
            
            embeddings = self._model(**batch)
            
            # Average each image's patch embeddings
            avg_embeddings = embeddings.mean(dim=1)
            
            return [emb.cpu().float().tolist() for emb in avg_embeddings]
    
    def embed_query(self, query: str) -> List[float]:
        """
        Embed a text query for retrieval.
        
        ColQwen uses the same embedding space for queries and documents.
        """
        self._ensure_loaded()
        
        with torch.no_grad():
            batch = self._processor.process_queries([query])
            batch = {k: v.to(self._device) for k, v in batch.items()}
            
            embeddings = self._model(**batch)
            
            # Average query token embeddings
            avg_embedding = embeddings.mean(dim=1).squeeze(0)
            
            return avg_embedding.cpu().float().tolist()
    
    def embed_queries(self, queries: List[str]) -> List[List[float]]:
        """Embed multiple queries in a batch."""
        self._ensure_loaded()
        
        with torch.no_grad():
            batch = self._processor.process_queries(queries)
            batch = {k: v.to(self._device) for k, v in batch.items()}
            
            embeddings = self._model(**batch)
            avg_embeddings = embeddings.mean(dim=1)
            
            return [emb.cpu().float().tolist() for emb in avg_embeddings]
    
    def unload(self) -> None:
        """Unload model to free GPU memory."""
        if self._loaded:
            del self._model
            del self._processor
            self._model = None
            self._processor = None
            self._loaded = False
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            logger.info("ColQwen2.5 unloaded")
    
    @property
    def is_loaded(self) -> bool:
        return self._loaded
    
    @property
    def embedding_dim(self) -> int:
        """Return embedding dimension (ColQwen2.5 uses 128-dim)."""
        return 128


# ---------------------------------------------------------------------------
# PDF to Images Utility
# ---------------------------------------------------------------------------

def pdf_to_images(pdf_bytes: bytes, dpi: int = 150) -> List[Image.Image]:
    """
    Convert PDF bytes to list of PIL Images (one per page).
    
    Requires PyMuPDF (fitz).
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise ImportError("PyMuPDF is required: pip install pymupdf")
    
    images = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    
    for page_num in range(len(doc)):
        page = doc[page_num]
        # Render at specified DPI
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        
        # Convert to PIL Image
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    
    doc.close()
    return images


def load_image_from_bytes(image_bytes: bytes) -> Image.Image:
    """Load a single image from bytes."""
    return Image.open(io.BytesIO(image_bytes)).convert("RGB")


# ---------------------------------------------------------------------------
# Embedder Function for LongTermContextManager
# ---------------------------------------------------------------------------

def get_colqwen_embedder() -> Callable[[str], List[float]]:
    """
    Get ColQwen query embedder function compatible with LongTermContextManager.
    
    This returns embeddings for TEXT queries (for retrieval).
    For document ingestion, use embed_image/embed_images directly.
    """
    service = ColQwenService.get_instance()
    return service.embed_query


# ---------------------------------------------------------------------------
# VLM Reading Function (Qwen3-VL)
# ---------------------------------------------------------------------------

def read_images_with_vlm(
    images_base64: List[str],
    query: str,
    llama_server_url: str = "http://localhost:8080/v1",
    max_images: int = 3
) -> str:
    """
    Send images to Qwen3-VL for reading/understanding.
    
    Uses llama-server's OpenAI-compatible vision API.
    
    Args:
        images_base64: List of base64-encoded images
        query: Question about the images
        llama_server_url: URL of llama-server
        max_images: Max images to send (to limit context)
    
    Returns:
        VLM's response describing/answering about the images
    """
    import httpx
    
    # Limit number of images
    images_to_send = images_base64[:max_images]
    
    # Build vision message content
    content = [{"type": "text", "text": f"Look at these document pages and answer: {query}"}]
    
    for i, img_b64 in enumerate(images_to_send):
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{img_b64}"}
        })
    
    messages = [{
        "role": "user",
        "content": content
    }]
    
    try:
        with httpx.Client(base_url=llama_server_url, timeout=300.0) as client:
            response = client.post(
                "/chat/completions",
                json={
                    "messages": messages,
                    "temperature": 0.1,
                    "max_tokens": 2048
                }
            )
            response.raise_for_status()
            result = response.json()
            return result["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"VLM reading failed: {e}")
        return f"[Error reading visual documents: {e}]"


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

__all__ = [
    "ColQwenService",
    "get_colqwen_embedder",
    "pdf_to_images",
    "load_image_from_bytes",
    "read_images_with_vlm",
    "COLQWEN_MODEL_NAME",
    "COLQWEN_DEVICE",
]

