"""
upload.py - Document Upload Handler
=======================================
Validates, stores, and records uploaded documents.

Supports: PDF, JPG, JPEG, PNG, TIFF, HEIC, DOCX (configurable).
Max size: 10MB (configurable).
Storage: Local filesystem (uploads/ directory).

Author: Privacce Labs
Version: 1.0.0
"""

import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Tuple, Optional

from app.config import settings
from app.db.connection import get_db

logger = logging.getLogger(__name__)


class UploadError(Exception):
    """Raised when a file upload fails validation."""
    pass


def validate_upload(
    filename: str,
    file_size: int,
    allowed_types: list = None,
    max_size: int = None,
) -> Tuple[str, str]:
    """
    Validate an uploaded file.

    Args:
        filename: Original filename.
        file_size: File size in bytes.
        allowed_types: List of allowed extensions. Defaults to settings.
        max_size: Max file size in bytes. Defaults to settings.

    Returns:
        Tuple of (file_extension, sanitized_filename).

    Raises:
        UploadError: If validation fails.
    """
    if not filename:
        raise UploadError("No filename provided")

    # Extract extension
    parts = filename.rsplit(".", 1)
    if len(parts) < 2:
        raise UploadError(f"File has no extension: {filename}")

    ext = parts[1].lower()
    allowed = allowed_types or settings.allowed_upload_types

    if ext not in allowed:
        raise UploadError(
            f"File type '{ext}' not allowed. Allowed: {', '.join(allowed)}"
        )

    # Check size
    max_bytes = max_size or settings.max_upload_size_bytes
    if file_size > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise UploadError(
            f"File too large ({file_size} bytes). Maximum: {max_mb:.0f}MB"
        )

    if file_size == 0:
        raise UploadError("File is empty")

    # Sanitize filename
    safe_name = "".join(
        c for c in filename if c.isalnum() or c in "._-"
    ).strip(".")
    if not safe_name:
        safe_name = f"upload.{ext}"

    return ext, safe_name


def store_document(
    lead_id: int,
    filename: str,
    file_content: bytes,
    db_path: str = None,
) -> dict:
    """
    Store an uploaded document and create a database record.

    Args:
        lead_id: The lead this document belongs to.
        filename: Original filename.
        file_content: Raw file bytes.
        db_path: Override DB path for testing.

    Returns:
        Dict with document metadata (id, external_id, stored_path, etc.).

    Raises:
        UploadError: If validation fails.
    """
    file_size = len(file_content)
    ext, safe_name = validate_upload(filename, file_size)

    # Generate unique ID and storage path
    external_id = f"doc_{uuid.uuid4().hex[:12]}"
    stored_filename = f"{external_id}.{ext}"
    upload_dir = settings.upload_dir

    # Ensure upload directory exists
    os.makedirs(upload_dir, exist_ok=True)
    stored_path = os.path.join(upload_dir, stored_filename)

    # Write file to disk
    with open(stored_path, "wb") as f:
        f.write(file_content)

    logger.info(f"Stored document: {stored_path} ({file_size} bytes)")

    # Create database record
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path or settings.intake_db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO documents (
                lead_id, external_id, original_filename, stored_path,
                file_type, file_size_bytes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            lead_id, external_id, filename, stored_path,
            ext, file_size, now,
        ))
        doc_id = cursor.lastrowid

    return {
        "id": doc_id,
        "external_id": external_id,
        "original_filename": filename,
        "stored_path": stored_path,
        "file_type": ext,
        "file_size_bytes": file_size,
        "created_at": now,
    }


def get_documents_for_lead(
    lead_id: int,
    db_path: str = None,
) -> list:
    """Get all documents for a lead."""
    with get_db(db_path or settings.intake_db_path) as conn:
        rows = conn.execute("""
            SELECT id, external_id, original_filename, stored_path,
                   file_type, file_size_bytes, doc_type_guess, summary, created_at
            FROM documents
            WHERE lead_id = ?
            ORDER BY created_at ASC
        """, (lead_id,)).fetchall()

    return [
        {
            "id": r[0],
            "external_id": r[1],
            "original_filename": r[2],
            "stored_path": r[3],
            "file_type": r[4],
            "file_size_bytes": r[5],
            "doc_type_guess": r[6],
            "summary": r[7],
            "created_at": r[8],
        }
        for r in rows
    ]
