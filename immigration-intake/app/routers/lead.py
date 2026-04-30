"""
lead.py - Lead Query Router
===============================
Read-only endpoints for querying lead status, memo, eligibility, and enrichment.

GET /api/lead/{id}/status      - Get lead status
GET /api/lead/{id}/memo        - Get full memo
GET /api/lead/{id}/eligibility - Get eligibility assessment
GET /api/lead/{id}/enrichment  - Get enrichment results

Author: Privacce Labs
Version: 1.0.0
"""

from fastapi import APIRouter, HTTPException

from app.models.lead import LeadStatusResponse, LeadMemoResponse
from app.engine.intake_engine import get_lead_status, get_lead_memo
from app.eligibility.engine import assess_eligibility
from app.enrichment.engine import get_enrichment_results
from app.db.connection import get_db
from app.config import settings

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


@router.get("/{lead_id}/eligibility")
def api_lead_eligibility(lead_id: str):
    """Get eligibility assessment for a lead."""
    with get_db(settings.intake_db_path) as conn:
        row = conn.execute(
            "SELECT id FROM leads WHERE external_id = ?", (lead_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Lead not found")

        internal_id = row[0]
        rows = conn.execute("""
            SELECT case_type, pathway, qualification_status,
                   factors_json, notes, created_at
            FROM eligibility_assessments
            WHERE lead_id = ?
            ORDER BY created_at DESC
        """, (internal_id,)).fetchall()

    if not rows:
        raise HTTPException(status_code=404, detail="No eligibility assessment found")

    import json
    return {
        "lead_id": lead_id,
        "assessments": [
            {
                "case_type": r[0],
                "pathway": r[1],
                "qualification_status": r[2],
                "factors": json.loads(r[3]) if r[3] else {},
                "notes": r[4],
                "created_at": r[5],
            }
            for r in rows
        ],
    }


@router.get("/{lead_id}/enrichment")
def api_lead_enrichment(lead_id: str):
    """Get enrichment results for a lead."""
    result = get_enrichment_results(lead_id)
    if not result:
        raise HTTPException(status_code=404, detail="No enrichment results found")

    return {
        "lead_id": lead_id,
        "total_score": result.total_score,
        "max_total": result.max_total,
        "dimensions": [
            {
                "dimension": d.dimension,
                "score": d.score,
                "max_score": d.max_score,
                "confidence": d.confidence,
                "summary": d.summary,
                "key_findings": d.key_findings,
                "status": d.status,
            }
            for d in result.dimensions
        ],
    }
