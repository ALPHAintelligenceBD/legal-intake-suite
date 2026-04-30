"""
lead.py - Lead Query Router
===============================
Read-only endpoints for querying lead status and memo.

GET /api/lead/{id}/status   - Get lead status
GET /api/lead/{id}/memo     - Get full memo

Author: Privacce Labs
Version: 1.0.0
"""

from fastapi import APIRouter, HTTPException

from app.models.lead import LeadStatusResponse, LeadMemoResponse
from app.engine.intake_engine import get_lead_status, get_lead_memo

router = APIRouter(prefix="/api/lead", tags=["lead"])


@router.get("/{lead_id}/status", response_model=LeadStatusResponse)
def api_lead_status(lead_id: str):
    """Get lead status and summary."""
    result = get_lead_status(lead_id)
    if not result:
        raise HTTPException(status_code=404, detail="Lead not found")

    return LeadStatusResponse(
        lead_id=result["lead_id"],
        case_type=result["case_type"],
        status=result["status"],
        phase=result["phase"],
        score_total=result.get("score_total"),
        score_bucket=result.get("score_bucket"),
        scheduling_link=result.get("scheduling_link"),
        recommended_next_action=result.get("recommended_next_action"),
        created_at=result["created_at"],
        updated_at=result["updated_at"],
    )


@router.get("/{lead_id}/memo", response_model=LeadMemoResponse)
def api_lead_memo(lead_id: str):
    """Get full attorney memo for a lead."""
    memo = get_lead_memo(lead_id)
    if not memo:
        raise HTTPException(status_code=404, detail="Memo not found")

    return LeadMemoResponse(lead_id=lead_id, memo=memo)
