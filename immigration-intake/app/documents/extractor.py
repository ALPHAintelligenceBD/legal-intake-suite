"""
extractor.py - Document Metadata Extraction
===============================================
LLM TOUCHPOINT #4: doc_extraction

Light extraction from uploaded documents:
- Document type guess
- Dates found
- Names found
- One-line summary

Graceful fallback: store file without metadata.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, Optional

from app.llm.client import call_llm_safe
from app.llm.prompts import build_doc_extraction_prompt
from app.db.connection import get_db
from app.config import settings

logger = logging.getLogger(__name__)


def extract_document_metadata(
    doc_id: int,
    filename: str,
    file_type: str,
    text_content: str = "",
    db_path: str = None,
) -> Dict[str, Any]:
    """
    Extract metadata from an uploaded document.

    This is LLM TOUCHPOINT #4. If the LLM fails, returns basic metadata
    guessed from the filename.

    Args:
        doc_id: Database document ID.
        filename: Original filename.
        file_type: File extension.
        text_content: Extracted text (e.g., from PDF OCR).
        db_path: Override DB path for testing.

    Returns:
        Dict with doc_type_guess, dates, names, summary.
    """
    # Build the prompt
    prompt = build_doc_extraction_prompt(
        filename=filename,
        file_type=file_type,
        text_content=text_content,
    )

    # Fallback: guess from filename
    fallback = json.dumps({
        "doc_type_guess": _guess_type_from_filename(filename),
        "dates": [],
        "names": [],
        "summary": f"Uploaded document: {filename}",
    })

    raw_response = call_llm_safe(
        prompt=prompt,
        purpose="doc_extraction",
        fallback=fallback,
    )

    # Parse response
    metadata = _parse_extraction_response(raw_response)

    # Update database record
    _update_document_metadata(doc_id, metadata, db_path)

    return metadata


def _parse_extraction_response(raw_response: str) -> Dict[str, Any]:
    """Parse the LLM's JSON response for document extraction."""
    if not raw_response:
        return {"doc_type_guess": "other", "dates": [], "names": [], "summary": ""}

    text = raw_response.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"doc_type_guess": "other", "dates": [], "names": [], "summary": ""}

    return {
        "doc_type_guess": data.get("doc_type_guess", "other"),
        "dates": data.get("dates", []),
        "names": data.get("names", []),
        "summary": data.get("summary", ""),
    }


def _guess_type_from_filename(filename: str) -> str:
    """Guess document type from filename keywords (immigration-specific)."""
    lower = filename.lower()

    # Immigration-specific document types
    if any(kw in lower for kw in ["passport"]):
        return "passport"
    elif any(kw in lower for kw in ["visa", "i-94", "i94"]):
        return "visa"
    elif any(kw in lower for kw in ["ead", "employment_auth", "work_permit"]):
        return "ead"
    elif any(kw in lower for kw in ["green_card", "greencard", "lpr", "i-551"]):
        return "green_card"
    elif any(kw in lower for kw in ["i-20", "i20"]):
        return "i20"
    elif any(kw in lower for kw in ["ds-2019", "ds2019"]):
        return "ds2019"
    elif any(kw in lower for kw in ["birth", "nacimiento"]):
        return "birth_certificate"
    elif any(kw in lower for kw in ["marriage", "matrimonio"]):
        return "marriage_certificate"
    elif any(kw in lower for kw in ["divorce", "divorcio"]):
        return "divorce_decree"
    elif any(kw in lower for kw in ["i-797", "i797", "receipt", "petition"]):
        return "petition_receipt_i797"
    elif any(kw in lower for kw in ["nta", "notice_to_appear", "court_notice"]):
        return "court_notice_nta"
    elif any(kw in lower for kw in ["tax", "1040", "w-2", "w2"]):
        return "tax_return"
    elif any(kw in lower for kw in ["pay_stub", "paystub", "payslip"]):
        return "pay_stub"
    elif any(kw in lower for kw in ["employment_letter", "employer_letter", "job_letter"]):
        return "employment_letter"
    elif any(kw in lower for kw in ["affidavit", "sponsor", "i-864", "i864"]):
        return "sponsor_affidavit"
    elif any(kw in lower for kw in ["police", "clearance", "antecedentes"]):
        return "police_clearance"
    elif any(kw in lower for kw in ["medical", "i-693", "i693", "exam"]):
        return "medical_exam_i693"
    elif any(kw in lower for kw in ["degree", "diploma", "transcript", "credential"]):
        return "foreign_degree"
    elif any(kw in lower for kw in ["id", "license", "identification"]):
        return "photo_id"
    elif any(kw in lower for kw in ["photo", "image", "img", "pic"]):
        return "photo_id"
    return "other"


def _update_document_metadata(
    doc_id: int,
    metadata: Dict[str, Any],
    db_path: str = None,
) -> None:
    """Update the document record with extracted metadata."""
    with get_db(db_path or settings.intake_db_path) as conn:
        conn.execute("""
            UPDATE documents
            SET doc_type_guess = ?,
                extracted_dates = ?,
                extracted_names = ?,
                summary = ?,
                extraction_json = ?
            WHERE id = ?
        """, (
            metadata.get("doc_type_guess", "other"),
            json.dumps(metadata.get("dates", [])),
            json.dumps(metadata.get("names", [])),
            metadata.get("summary", ""),
            json.dumps(metadata),
            doc_id,
        ))
