"""
asr_whisper.py - Whisper ASR Module for SLSMAIN.py

GPU-accelerated speech-to-text using pywhispercpp (whisper.cpp CUDA bindings).
Model stays loaded in memory for fast transcription (~0.5-2s per audio).

Usage:
    from asr_whisper import transcribe_audio, get_asr_status
    text = transcribe_audio(audio_bytes)  # Returns transcribed text
"""

import os
import sys
import tempfile
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ============================================================================
# Configuration
# ============================================================================

MODEL_PATH = r"D:\models\Whisper large v3 f16\whisper-large-v3-f16.gguf"

# Add CUDA DLL directory (required for pywhispercpp on Windows)
if sys.platform == 'win32':
    cuda_path = r'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.1\bin'
    if os.path.exists(cuda_path):
        os.add_dll_directory(cuda_path)

# ============================================================================
# Model Singleton
# ============================================================================

_model = None
_model_load_time = None

def _load_model():
    """Load Whisper model (called once at startup)."""
    global _model, _model_load_time
    
    if _model is not None:
        return _model
    
    try:
        from pywhispercpp.model import Model
        
        logger.info(f"Loading Whisper model from: {MODEL_PATH}")
        start = time.time()
        
        # translate=False keeps original language (Bangla stays Bangla)
        # language='auto' for automatic detection
        _model = Model(MODEL_PATH, n_threads=4, language='auto', translate=False)
        
        _model_load_time = time.time() - start
        logger.info(f"Whisper model loaded in {_model_load_time:.2f}s")
        
        return _model
        
    except ImportError:
        logger.error("pywhispercpp not installed. Run: pip install pywhispercpp")
        return None
    except Exception as e:
        logger.error(f"Failed to load Whisper model: {e}")
        return None

def get_asr_status() -> dict:
    """Get ASR service status."""
    return {
        "available": _model is not None,
        "model_path": MODEL_PATH,
        "model_loaded": _model is not None,
        "load_time_seconds": _model_load_time,
    }

# ============================================================================
# Transcription API
# ============================================================================

def transcribe_audio(audio_bytes: bytes, language: str = "auto") -> Optional[str]:
    """
    Transcribe audio bytes to text.
    
    Args:
        audio_bytes: Audio data (any format - WebM, MP3, WAV, etc.)
        language: Language code or 'auto' for detection
        
    Returns:
        Transcribed text or None if failed
    """
    import subprocess
    
    model = _load_model()
    
    if model is None:
        logger.error("ASR model not available")
        return None
    
    input_path = None
    wav_path = None
    
    try:
        # Save input audio to temp file
        with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as f:
            f.write(audio_bytes)
            input_path = f.name
        
        # Convert to WAV using ffmpeg (16kHz mono, required by Whisper)
        wav_path = input_path.replace('.webm', '.wav')
        
        ffmpeg_cmd = [
            'ffmpeg', '-y', '-i', input_path,
            '-ar', '16000',  # 16kHz sample rate
            '-ac', '1',       # Mono
            '-c:a', 'pcm_s16le',  # 16-bit PCM
            wav_path
        ]
        
        result = subprocess.run(
            ffmpeg_cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode != 0:
            logger.error(f"FFmpeg conversion failed: {result.stderr}")
            return None
        
        # Transcribe the WAV file
        start = time.time()
        segments = model.transcribe(wav_path)
        elapsed = time.time() - start
        
        # Combine segments
        full_text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
        
        logger.info(f"Transcribed {len(audio_bytes)} bytes in {elapsed:.2f}s: {full_text[:50]}...")
        
        return full_text
        
    except subprocess.TimeoutExpired:
        logger.error("FFmpeg conversion timed out")
        return None
    except FileNotFoundError:
        logger.error("FFmpeg not found. Please install FFmpeg and add to PATH.")
        return None
    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        return None
        
    finally:
        # Cleanup temp files
        for path in [input_path, wav_path]:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except:
                    pass

# ============================================================================
# Preload on import (optional - can also lazy-load on first call)
# ============================================================================

def preload_model():
    """Preload model at startup for faster first transcription."""
    _load_model()
