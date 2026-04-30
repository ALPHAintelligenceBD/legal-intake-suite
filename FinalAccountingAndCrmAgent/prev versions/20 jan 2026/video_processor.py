"""
video_processor.py - Video Processing Service

Processes uploaded videos by:
1. Extracting frames at 1fps using ffmpeg
2. Describing each frame with Qwen3-VL
3. Summarizing every 10 seconds
4. Generating a final timestamped report

Author: Corpus Legal AI Pipeline
"""

import base64
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_VIDEO_DURATION_SECONDS = 300  # 5 minutes max
FRAMES_PER_SECOND = 1
SUMMARY_BATCH_SIZE = 10  # Summarize every 10 seconds

# ---------------------------------------------------------------------------
# Database Setup
# ---------------------------------------------------------------------------

VIDEO_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    duration_seconds REAL,
    frame_count INTEGER,
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    report TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS frame_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    timestamp_sec REAL NOT NULL,
    frame_path TEXT,
    description TEXT,
    image_base64 TEXT,
    FOREIGN KEY (video_id) REFERENCES videos(id)
);

CREATE TABLE IF NOT EXISTS batch_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    summary TEXT,
    FOREIGN KEY (video_id) REFERENCES videos(id)
);
"""


def get_video_db_path(user_id: str, base_path: str = "./long_term_data") -> Path:
    """Get path to user's video database."""
    user_path = Path(base_path) / user_id
    user_path.mkdir(parents=True, exist_ok=True)
    return user_path / "videos.db"


def init_video_db(user_id: str, base_path: str = "./long_term_data") -> sqlite3.Connection:
    """Initialize video database for user."""
    db_path = get_video_db_path(user_id, base_path)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(VIDEO_DB_SCHEMA)
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# Frame Extraction (ffmpeg)
# ---------------------------------------------------------------------------

def get_video_duration(video_path: str) -> float:
    """Get video duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(result.stdout.strip())
    except Exception as e:
        logger.error(f"Failed to get video duration: {e}")
        raise ValueError(f"Cannot read video duration: {e}")


def extract_frames(video_path: str, output_dir: str, fps: int = 1) -> List[Dict[str, Any]]:
    """
    Extract frames from video at specified FPS using ffmpeg.
    
    Returns list of dicts with frame info:
        [{"path": "/tmp/frame_001.jpg", "timestamp_sec": 0.0}, ...]
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # ffmpeg command: extract 1 frame per second
    output_pattern = os.path.join(output_dir, "frame_%04d.jpg")
    cmd = [
        "ffmpeg", "-i", video_path,
        "-vf", f"fps={fps}",
        "-q:v", "2",  # High quality JPEG
        output_pattern,
        "-y"  # Overwrite
    ]
    
    logger.info(f"Extracting frames from {video_path} at {fps} fps...")
    try:
        subprocess.run(cmd, capture_output=True, check=True)
    except subprocess.CalledProcessError as e:
        logger.error(f"ffmpeg failed: {e.stderr.decode()}")
        raise ValueError(f"Frame extraction failed: {e}")
    
    # Collect extracted frames
    frames = []
    for i, frame_file in enumerate(sorted(Path(output_dir).glob("frame_*.jpg"))):
        frames.append({
            "path": str(frame_file),
            "timestamp_sec": float(i)  # 1 fps = 1 second per frame
        })
    
    logger.info(f"Extracted {len(frames)} frames")
    return frames


# ---------------------------------------------------------------------------
# Frame Description (Qwen3-VL)
# ---------------------------------------------------------------------------

def describe_frame_with_vlm(
    frame_path: str,
    llama_server_url: str = "http://localhost:8080/v1"
) -> tuple:
    """
    Describe a single frame using Qwen3-VL.
    
    Returns:
        tuple: (description: str, frame_base64: str)
    """
    import httpx
    
    # Read and encode frame
    with open(frame_path, "rb") as f:
        frame_bytes = f.read()
    frame_b64 = base64.b64encode(frame_bytes).decode("utf-8")
    
    # Anti-hallucination prompt: factual, uncertain language when unsure
    prompt_text = """Describe ONLY what you can clearly see in this video frame.

RULES:
- List visible objects, people, animals, actions
- If uncertain about something, use "appears to be", "possibly", or "unclear"
- Do NOT guess or assume what you cannot clearly see
- Be factual: colors, positions, quantities, visible text
- If you cannot identify something specifically, describe it generically (e.g., "animal" not "cow")

Keep description to 1-2 sentences."""

    content = [
        {"type": "text", "text": prompt_text},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{frame_b64}"}}
    ]
    
    messages = [{"role": "user", "content": content}]
    
    try:
        with httpx.Client(base_url=llama_server_url, timeout=60.0) as client:
            response = client.post(
                "/chat/completions",
                json={"messages": messages, "temperature": 0.1, "max_tokens": 150}
            )
            response.raise_for_status()
            description = response.json()["choices"][0]["message"]["content"]
            return (description, frame_b64)
    except Exception as e:
        logger.error(f"VLM frame description failed: {e}")
        return (f"[Error describing frame: {e}]", frame_b64)



# ---------------------------------------------------------------------------
# Batch Summarization
# ---------------------------------------------------------------------------

def summarize_batch(
    frame_logs: List[Dict[str, Any]],
    llama_server_url: str = "http://localhost:8080/v1"
) -> str:
    """
    Summarize a batch of frame descriptions (e.g., 10 seconds worth).
    """
    import httpx
    
    if not frame_logs:
        return "No activity"
    
    # Build context from frame logs
    context_lines = []
    for log in frame_logs:
        ts = log["timestamp_sec"]
        desc = log["description"]
        context_lines.append(f"[{ts:.0f}s] {desc}")
    
    context = "\n".join(context_lines)
    prompt = f"""Summarize the following sequence of video frame descriptions into a single coherent sentence describing the main activity:

{context}

Summary (1-2 sentences):"""

    messages = [{"role": "user", "content": prompt}]
    
    try:
        with httpx.Client(base_url=llama_server_url, timeout=60.0) as client:
            response = client.post(
                "/chat/completions",
                json={"messages": messages, "temperature": 0.1, "max_tokens": 100}
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"Batch summarization failed: {e}")
        return f"[Error summarizing: {e}]"


# ---------------------------------------------------------------------------
# Final Report Generation
# ---------------------------------------------------------------------------

def generate_final_report(
    summaries: List[Dict[str, Any]],
    llama_server_url: str = "http://localhost:8080/v1"
) -> str:
    """
    Generate final timestamped report from batch summaries.
    """
    import httpx
    
    if not summaries:
        return "No content to report."
    
    # Build timeline
    timeline_lines = []
    for s in summaries:
        start = int(s["start_sec"])
        end = int(s["end_sec"])
        # Format as MM:SS - MM:SS
        start_fmt = f"{start // 60}:{start % 60:02d}"
        end_fmt = f"{end // 60}:{end % 60:02d}"
        timeline_lines.append(f"{start_fmt} - {end_fmt}: {s['summary']}")
    
    timeline = "\n".join(timeline_lines)
    
    prompt = f"""Create a professional video analysis report from the following timeline summaries. 
Keep the timestamp format and make the descriptions clear and professional:

{timeline}

Format the output as a clean timestamped report:"""

    messages = [{"role": "user", "content": prompt}]
    
    try:
        with httpx.Client(base_url=llama_server_url, timeout=120.0) as client:
            response = client.post(
                "/chat/completions",
                json={"messages": messages, "temperature": 0.1, "max_tokens": 500}
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"Report generation failed: {e}")
        # Return raw timeline as fallback
        return f"VIDEO ANALYSIS REPORT\n{'='*40}\n{timeline}"


# ---------------------------------------------------------------------------
# Main Processing Pipeline
# ---------------------------------------------------------------------------

def process_video(
    video_bytes: bytes,
    filename: str,
    user_id: str,
    llama_server_url: str = "http://localhost:8080/v1",
    base_path: str = "./long_term_data"
) -> Dict[str, Any]:
    """
    Full video processing pipeline.
    
    1. Save video to temp file
    2. Validate duration
    3. Extract frames (1fps)
    4. Describe each frame with VLM
    5. Summarize every 10 seconds
    6. Generate final report
    
    Returns:
        {"video_id": str, "status": str, "report": str, ...}
    """
    video_id = f"vid_{uuid.uuid4().hex[:12]}"
    temp_dir = None
    
    # Initialize database
    conn = init_video_db(user_id, base_path)
    cursor = conn.cursor()
    
    try:
        # Create temp directory for processing
        temp_dir = tempfile.mkdtemp(prefix=f"video_{video_id}_")
        video_path = os.path.join(temp_dir, filename)
        
        # Save video
        with open(video_path, "wb") as f:
            f.write(video_bytes)
        
        # Get duration and validate
        duration = get_video_duration(video_path)
        if duration > MAX_VIDEO_DURATION_SECONDS:
            raise ValueError(f"Video too long: {duration:.0f}s (max: {MAX_VIDEO_DURATION_SECONDS}s)")
        
        logger.info(f"Processing video: {filename}, duration: {duration:.1f}s")
        
        # Insert video record
        cursor.execute("""
            INSERT INTO videos (id, user_id, filename, duration_seconds, status, created_at)
            VALUES (?, ?, ?, ?, 'processing', ?)
        """, (video_id, user_id, filename, duration, datetime.utcnow().isoformat()))
        conn.commit()
        
        # Extract frames
        frames_dir = os.path.join(temp_dir, "frames")
        frames = extract_frames(video_path, frames_dir, fps=FRAMES_PER_SECOND)
        
        # Update frame count
        cursor.execute("UPDATE videos SET frame_count = ? WHERE id = ?", (len(frames), video_id))
        conn.commit()
        
        # Describe each frame and store base64
        frame_logs = []
        for i, frame in enumerate(frames):
            logger.info(f"Describing frame {i+1}/{len(frames)}...")
            description, frame_b64 = describe_frame_with_vlm(frame["path"], llama_server_url)
            
            frame_log = {
                "timestamp_sec": frame["timestamp_sec"],
                "description": description
            }
            frame_logs.append(frame_log)
            
            # Store in database (including base64 for re-analysis)
            cursor.execute("""
                INSERT INTO frame_logs (video_id, timestamp_sec, frame_path, description, image_base64)
                VALUES (?, ?, ?, ?, ?)
            """, (video_id, frame["timestamp_sec"], frame["path"], description, frame_b64))
            conn.commit()
        
        # Summarize in batches of 10 seconds
        summaries = []
        for batch_start in range(0, len(frame_logs), SUMMARY_BATCH_SIZE):
            batch_end = min(batch_start + SUMMARY_BATCH_SIZE, len(frame_logs))
            batch = frame_logs[batch_start:batch_end]
            
            start_sec = batch[0]["timestamp_sec"]
            end_sec = batch[-1]["timestamp_sec"]
            
            logger.info(f"Summarizing batch {start_sec:.0f}s - {end_sec:.0f}s...")
            summary_text = summarize_batch(batch, llama_server_url)
            
            summary = {
                "start_sec": start_sec,
                "end_sec": end_sec,
                "summary": summary_text
            }
            summaries.append(summary)
            
            # Store in database
            cursor.execute("""
                INSERT INTO batch_summaries (video_id, start_sec, end_sec, summary)
                VALUES (?, ?, ?, ?)
            """, (video_id, start_sec, end_sec, summary_text))
            conn.commit()
        
        # Generate final report
        logger.info("Generating final report...")
        report = generate_final_report(summaries, llama_server_url)
        
        # Update video record
        cursor.execute("""
            UPDATE videos 
            SET status = 'completed', completed_at = ?, report = ?
            WHERE id = ?
        """, (datetime.utcnow().isoformat(), report, video_id))
        conn.commit()
        
        logger.info(f"Video processing complete: {video_id}")
        
        return {
            "video_id": video_id,
            "status": "completed",
            "filename": filename,
            "duration_seconds": duration,
            "frame_count": len(frames),
            "summary_count": len(summaries),
            "report": report
        }
        
    except Exception as e:
        logger.error(f"Video processing failed: {e}")
        
        # Update status to failed
        cursor.execute("""
            UPDATE videos SET status = 'failed', error = ? WHERE id = ?
        """, (str(e), video_id))
        conn.commit()
        
        raise
        
    finally:
        conn.close()
        
        # Cleanup temp directory
        if temp_dir and os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)
            logger.info(f"Cleaned up temp directory: {temp_dir}")


def get_video_status(video_id: str, user_id: str, base_path: str = "./long_term_data") -> Dict[str, Any]:
    """Get status and report for a processed video."""
    conn = init_video_db(user_id, base_path)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT id, filename, duration_seconds, frame_count, status, created_at, completed_at, report, error
        FROM videos WHERE id = ? AND user_id = ?
    """, (video_id, user_id))
    
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        return None
    
    return {
        "video_id": row[0],
        "filename": row[1],
        "duration_seconds": row[2],
        "frame_count": row[3],
        "status": row[4],
        "created_at": row[5],
        "completed_at": row[6],
        "report": row[7],
        "error": row[8]
    }


def list_user_videos(user_id: str, base_path: str = "./long_term_data") -> List[Dict[str, Any]]:
    """List all videos for a user."""
    conn = init_video_db(user_id, base_path)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT id, filename, duration_seconds, frame_count, status, created_at
        FROM videos WHERE user_id = ? ORDER BY created_at DESC
    """, (user_id,))
    
    videos = []
    for row in cursor.fetchall():
        videos.append({
            "video_id": row[0],
            "filename": row[1],
            "duration_seconds": row[2],
            "frame_count": row[3],
            "status": row[4],
            "created_at": row[5]
        })
    
    conn.close()
    return videos


# ---------------------------------------------------------------------------
# Video Query (Two-Stage: Text Search + LLM Answer)
# ---------------------------------------------------------------------------

def query_video(
    video_id: str,
    query: str,
    user_id: str,
    llama_server_url: str = "http://localhost:8080/v1",
    base_path: str = "./long_term_data",
    max_context_frames: int = 5,
    re_analyze_top_n: int = 3
) -> Dict[str, Any]:
    """
    Answer a question about a processed video using three-stage retrieval.
    
    Stage 1: Text search on frame descriptions to find relevant frames
    Stage 2: Re-analyze top frames with VLM using stored images + specific query
    Stage 3: Send VLM analysis + context to LLM for final answer
    
    Args:
        video_id: ID of the processed video
        query: User's question (e.g., "Is it a cow or a bull?")
        user_id: User ID
        llama_server_url: LLM server URL
        base_path: Base path for user data
        max_context_frames: Max frames to consider
        re_analyze_top_n: Top N frames to re-analyze with VLM (default 3)
    
    Returns:
        {"answer": str, "relevant_frames": list, "vlm_analysis": list, "video_id": str}
    """
    import httpx
    
    conn = init_video_db(user_id, base_path)
    cursor = conn.cursor()
    
    # Get video info
    cursor.execute("SELECT filename, duration_seconds, status FROM videos WHERE id = ? AND user_id = ?", 
                   (video_id, user_id))
    video_row = cursor.fetchone()
    if not video_row:
        conn.close()
        raise ValueError(f"Video not found: {video_id}")
    
    filename, duration, status = video_row
    if status != "completed":
        conn.close()
        raise ValueError(f"Video not ready (status: {status})")
    
    # Stage 1: Search frame descriptions for relevant keywords
    query_lower = query.lower()
    query_words = set(query_lower.split())
    
    # Get all frame logs WITH image_base64
    cursor.execute("""
        SELECT timestamp_sec, description, image_base64 
        FROM frame_logs 
        WHERE video_id = ? 
        ORDER BY timestamp_sec
    """, (video_id,))
    
    all_frames = cursor.fetchall()
    
    # Score frames by keyword relevance
    scored_frames = []
    for ts, desc, img_b64 in all_frames:
        desc_lower = desc.lower() if desc else ""
        # Simple scoring: count matching words
        score = sum(1 for word in query_words if word in desc_lower)
        # Boost for animal-related queries
        if any(term in query_lower for term in ["cow", "bull", "animal", "dog", "cat", "person", "car"]):
            if any(term in desc_lower for term in ["animal", "creature", "appears", "possibly", "moving", "standing"]):
                score += 1
        scored_frames.append((ts, desc, img_b64, score))
    
    # Sort by score (descending), then by timestamp
    scored_frames.sort(key=lambda x: (-x[3], x[0]))
    
    # Get top frames for re-analysis
    top_frames = scored_frames[:re_analyze_top_n]
    
    # If no good matches, use evenly spaced frames
    if all(f[3] == 0 for f in top_frames):
        step = max(1, len(all_frames) // re_analyze_top_n)
        top_frames = [(ts, desc, img_b64, 0) for ts, desc, img_b64 in all_frames[::step]][:re_analyze_top_n]
    
    # Get summaries for context
    cursor.execute("""
        SELECT start_sec, end_sec, summary 
        FROM batch_summaries 
        WHERE video_id = ? 
        ORDER BY start_sec
    """, (video_id,))
    summaries = cursor.fetchall()
    
    conn.close()
    
    # Stage 2: Re-analyze top frames with VLM + specific query
    vlm_analyses = []
    for ts, desc, img_b64, score in top_frames:
        if not img_b64:
            vlm_analyses.append({
                "timestamp_sec": ts,
                "analysis": f"[No image data available - original description: {desc}]"
            })
            continue
        
        # Build targeted VLM prompt
        ts_fmt = f"{int(ts) // 60}:{int(ts) % 60:02d}"
        targeted_prompt = f"""Look at this video frame from timestamp {ts_fmt}.

USER QUESTION: {query}

Carefully examine this frame and answer the question. 
- Be specific about what you can clearly see
- If you cannot determine the answer from this frame, say so
- Describe any relevant details that help answer the question

Your analysis:"""

        content = [
            {"type": "text", "text": targeted_prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}}
        ]
        
        messages = [{"role": "user", "content": content}]
        
        try:
            with httpx.Client(base_url=llama_server_url, timeout=60.0) as client:
                response = client.post(
                    "/chat/completions",
                    json={"messages": messages, "temperature": 0.1, "max_tokens": 200}
                )
                response.raise_for_status()
                analysis = response.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"VLM re-analysis failed for frame {ts}: {e}")
            analysis = f"[Analysis failed: {e}]"
        
        vlm_analyses.append({
            "timestamp_sec": ts,
            "analysis": analysis
        })
        logger.info(f"Re-analyzed frame at {ts_fmt}")
    
    # Stage 3: Build final context and get answer
    context_parts = []
    context_parts.append(f"VIDEO: {filename} ({duration:.0f} seconds)")
    context_parts.append("")
    
    # Add video summaries
    context_parts.append("=== VIDEO TIMELINE SUMMARY ===")
    for start, end, summary in summaries:
        start_fmt = f"{int(start) // 60}:{int(start) % 60:02d}"
        end_fmt = f"{int(end) // 60}:{int(end) % 60:02d}"
        context_parts.append(f"[{start_fmt}-{end_fmt}] {summary}")
    context_parts.append("")
    
    # Add VLM analysis (the key new part!)
    context_parts.append("=== TARGETED FRAME ANALYSIS ===")
    context_parts.append(f"(Frames re-analyzed for query: '{query}')")
    for analysis in vlm_analyses:
        ts = analysis["timestamp_sec"]
        ts_fmt = f"{int(ts) // 60}:{int(ts) % 60:02d}"
        context_parts.append(f"[{ts_fmt}] {analysis['analysis']}")
    
    context = "\n".join(context_parts)
    
    # Final answer prompt
    prompt = f"""Based on the following video analysis, answer the user's question.

{context}

USER QUESTION: {query}

Provide a clear, direct answer based on the targeted frame analysis above.
Include timestamp references when citing specific observations.
If the answer cannot be determined from the available analysis, explain why.

ANSWER:"""

    messages = [{"role": "user", "content": prompt}]
    
    try:
        with httpx.Client(base_url=llama_server_url, timeout=60.0) as client:
            response = client.post(
                "/chat/completions",
                json={"messages": messages, "temperature": 0.1, "max_tokens": 400}
            )
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"Final answer generation failed: {e}")
        answer = f"Error generating answer: {e}"
    
    return {
        "video_id": video_id,
        "query": query,
        "answer": answer,
        "vlm_analysis": vlm_analyses,
        "frames_analyzed": len(vlm_analyses),
        "summaries_used": len(summaries)
    }
