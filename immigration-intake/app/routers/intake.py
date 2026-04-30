"""
intake.py - Intake API Router
=================================
All endpoints for the client-facing intake flow.

POST /api/lead/start          - Start a new intake session
POST /api/lead/form           - Submit a form step
POST /api/lead/message        - Send a chat message
POST /api/lead/upload/{id}    - Upload a document
POST /api/lead/{id}/finish    - Finish intake and get score

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from fastapi import APIRouter, HTTPException, UploadFile, File

from app.models.lead import (
    LeadStartRequest, LeadStartResponse,
    FormSubmitRequest, FormSubmitResponse,
    ChatMessageRequest, ChatMessageResponse,
    DocumentUploadResponse,
    FinishIntakeRequest, FinishIntakeResponse,
)
from app.engine.intake_engine import (
    start_intake, process_form_submit, process_chat_message,
    finish_intake,
)
from app.documents.upload import store_document, UploadError
from app.documents.extractor import extract_document_metadata
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/lead", tags=["intake"])


@router.post("/start", response_model=LeadStartResponse)
def api_start_intake(req: LeadStartRequest):
    """Start a new intake session."""
    try:
        result = start_intake(
            firm_slug=req.firm_slug,
            case_type=req.case_type,
            source=req.source,
            utm_campaign=req.utm_campaign,
            utm_medium=req.utm_medium,
        )
        return LeadStartResponse(
            lead_id=result["lead_id"],
            session_token=result["session_token"],
            template_id=result["template_id"],
            initial_step=result["initial_step"],
            completion_pct=result["completion_pct"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/form", response_model=FormSubmitResponse)
def api_submit_form(req: FormSubmitRequest):
    """Submit form fields for the current step."""
    try:
        result = process_form_submit(
            session_token=req.session_token,
            step_id=req.step_id,
            submitted_fields=req.fields,
        )
        return FormSubmitResponse(
            action=result["action"],
            step_id=result.get("step_id"),
            step_definition=result.get("step_definition"),
            completion_pct=result.get("completion_pct", 0),
            metadata=result.get("metadata"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/message", response_model=ChatMessageResponse)
def api_chat_message(req: ChatMessageRequest):
    """Send a chat message (response to a question)."""
    try:
        result = process_chat_message(
            session_token=req.session_token,
            message=req.message,
            question_id=req.question_id,
            selected_value=req.selected_value,
            selected_values=req.selected_values,
        )
        return ChatMessageResponse(
            assistant_message=result.get("assistant_message"),
            question=result.get("question"),
            extracted_fields=result.get("extracted_fields"),
            completion_pct=result.get("completion_pct", 0),
            is_complete=result.get("is_complete", False),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/upload/{lead_id}", response_model=DocumentUploadResponse)
def api_upload_document(lead_id: str, file: UploadFile = File(...)):
    """Upload a document for a lead."""
    # Look up lead by external ID
    from app.db.connection import get_db
    with get_db(settings.intake_db_path) as conn:
        row = conn.execute(
            "SELECT id FROM leads WHERE external_id = ?", (lead_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Lead not found")

    internal_id = row[0]

    try:
        content = file.file.read()
        doc = store_document(internal_id, file.filename, content)

        # Run light extraction
        meta = extract_document_metadata(
            doc_id=doc["id"],
            filename=file.filename,
            file_type=doc["file_type"],
        )

        return DocumentUploadResponse(
            document_id=doc["external_id"],
            original_filename=doc["original_filename"],
            file_type=doc["file_type"],
            doc_type_guess=meta.get("doc_type_guess"),
            summary=meta.get("summary"),
        )
    except UploadError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{lead_id}/finish", response_model=FinishIntakeResponse)
def api_finish_intake(lead_id: str, req: FinishIntakeRequest):
    """Finish the intake and trigger scoring/eligibility/memo/escalation/enrichment."""
    try:
        result = finish_intake(session_token=req.session_token)
        return FinishIntakeResponse(
            lead_id=result["lead_id"],
            score_total=result["score_total"],
            score_bucket=result["score_bucket"],
            recommended_next_action=result["recommended_next_action"],
            scheduling_link=result.get("scheduling_link"),
            escalation_flags=result.get("escalation_flags", []),
            enrichment_status=result.get("enrichment_status"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
