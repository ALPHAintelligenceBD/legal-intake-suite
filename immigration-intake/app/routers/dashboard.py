"""
dashboard.py - Dashboard API Router
=======================================
Endpoints for the attorney/firm dashboard.

GET  /api/dashboard/leads              - List all leads (paginated, filterable)
GET  /api/dashboard/lead/{id}          - Get detailed lead view
GET  /api/dashboard/config             - Get firm configuration
PUT  /api/dashboard/config             - Update firm configuration
PUT  /api/dashboard/enrichment-config  - Update enrichment configuration

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Optional
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Depends

from app.models.dashboard import (
    DashboardLeadSummary, DashboardLeadsResponse,
    DashboardConfigResponse, DashboardConfigUpdateRequest,
    EnrichmentConfigUpdateRequest,
)
from app.models.lead import LeadMemoResponse
from app.db.connection import get_db
from app.config import settings
from app.models.enums import EventType
from app.security.dashboard_auth import require_dashboard_auth

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_dashboard_auth)],
)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


@router.get("/leads", response_model=DashboardLeadsResponse)
def api_dashboard_leads(
    firm_slug: str = Query(..., description="Firm identifier"),
    status: Optional[str] = Query(None, description="Filter by status"),
    score_bucket: Optional[str] = Query(None, description="Filter by bucket"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    """List all leads for a firm."""
    with get_db(settings.intake_db_path) as conn:
        firm = conn.execute(
            "SELECT id FROM firms WHERE slug = ?", (firm_slug,)
        ).fetchone()
        if not firm:
            raise HTTPException(status_code=404, detail="Firm not found")
        firm_id = firm[0]

        # Build query
        where = ["l.firm_id = ?"]
        params = [firm_id]

        if status:
            where.append("l.status = ?")
            params.append(status)
        if score_bucket:
            where.append("l.score_bucket = ?")
            params.append(score_bucket)

        where_clause = " AND ".join(where)

        # Count
        total = conn.execute(
            f"SELECT COUNT(*) FROM leads l WHERE {where_clause}", params
        ).fetchone()[0]

        # Fetch page
        offset = (page - 1) * page_size
        rows = conn.execute(f"""
            SELECT l.external_id, l.case_type, l.status,
                   l.score_total, l.score_bucket, l.contact_email,
                   l.escalation_flags, l.urgency_level, l.created_at
            FROM leads l
            WHERE {where_clause}
            ORDER BY l.created_at DESC
            LIMIT ? OFFSET ?
        """, params + [page_size, offset]).fetchall()

    leads = []
    for r in rows:
        esc_flags = json.loads(r[6]) if r[6] else []
        leads.append(DashboardLeadSummary(
            lead_id=r[0],
            case_type=r[1],
            status=r[2],
            score_total=r[3],
            score_bucket=r[4],
            contact_email=r[5],
            escalation_flags=esc_flags,
            urgency_level=r[7] or "normal",
            created_at=r[8],
        ))

    return DashboardLeadsResponse(
        leads=leads, total=total, page=page, page_size=page_size,
    )


@router.get("/lead/{lead_id}")
def api_dashboard_lead_detail(lead_id: str):
    """Get detailed lead view for the dashboard."""
    with get_db(settings.intake_db_path) as conn:
        row = conn.execute("""
            SELECT l.external_id, l.case_type, l.status, l.phase,
                   l.score_total, l.score_bucket, l.score_breakdown,
                   l.escalation_flags, l.urgency_level, l.memo_json,
                   l.contact_email, l.contact_phone, l.recommended_next_action,
                   l.created_at, l.updated_at
            FROM leads l
            WHERE l.external_id = ?
        """, (lead_id,)).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Lead not found")

    return {
        "lead_id": row[0],
        "case_type": row[1],
        "status": row[2],
        "phase": row[3],
        "score_total": row[4],
        "score_bucket": row[5],
        "score_breakdown": json.loads(row[6]) if row[6] else None,
        "escalation_flags": json.loads(row[7]) if row[7] else [],
        "urgency_level": row[8],
        "memo": json.loads(row[9]) if row[9] else None,
        "contact_email": row[10],
        "contact_phone": row[11],
        "recommended_next_action": row[12],
        "created_at": row[13],
        "updated_at": row[14],
    }


@router.get("/config", response_model=DashboardConfigResponse)
def api_get_config(firm_slug: str = Query(...)):
    """Get firm configuration."""
    with get_db(settings.intake_db_path) as conn:
        row = conn.execute("""
            SELECT name, slug, contact_email, notification_emails,
                   scheduling_link, coverage_states, coverage_cities,
                   score_threshold_qualified, score_threshold_borderline,
                   retention_days, followup_max_emails, followup_cadence_days,
                   active_escalation_categories,
                   enrichment_enabled, enrichment_weights
            FROM firms WHERE slug = ?
        """, (firm_slug,)).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Firm not found")

    return DashboardConfigResponse(
        firm_name=row[0],
        firm_slug=row[1],
        contact_email=row[2],
        notification_emails=json.loads(row[3]) if row[3] else [],
        scheduling_link=row[4],
        coverage_states=json.loads(row[5]) if row[5] else [],
        coverage_cities=json.loads(row[6]) if row[6] else [],
        score_threshold_qualified=row[7],
        score_threshold_borderline=row[8],
        retention_days=row[9],
        followup_max_emails=row[10],
        followup_cadence_days=json.loads(row[11]) if row[11] else [0, 3, 7],
        active_escalation_categories=json.loads(row[12]) if row[12] else ["DEADLINE_CRITICAL", "DETENTION"],
        enrichment_enabled=bool(row[13]) if row[13] is not None else True,
        enrichment_weights=json.loads(row[14]) if row[14] else {},
    )


@router.put("/config", response_model=DashboardConfigResponse)
def api_update_config(
    firm_slug: str = Query(...),
    req: DashboardConfigUpdateRequest = None,
):
    """Update firm configuration."""
    now = _now_iso()

    with get_db(settings.intake_db_path) as conn:
        firm = conn.execute(
            "SELECT id FROM firms WHERE slug = ?", (firm_slug,)
        ).fetchone()
        if not firm:
            raise HTTPException(status_code=404, detail="Firm not found")
        firm_id = firm[0]

        updates = []
        params = []

        if req.notification_emails is not None:
            updates.append("notification_emails = ?")
            params.append(json.dumps(req.notification_emails))
        if req.scheduling_link is not None:
            updates.append("scheduling_link = ?")
            params.append(req.scheduling_link)
        if req.coverage_states is not None:
            updates.append("coverage_states = ?")
            params.append(json.dumps(req.coverage_states))
        if req.coverage_cities is not None:
            updates.append("coverage_cities = ?")
            params.append(json.dumps(req.coverage_cities))
        if req.score_threshold_qualified is not None:
            updates.append("score_threshold_qualified = ?")
            params.append(req.score_threshold_qualified)
        if req.score_threshold_borderline is not None:
            updates.append("score_threshold_borderline = ?")
            params.append(req.score_threshold_borderline)
        if req.retention_days is not None:
            updates.append("retention_days = ?")
            params.append(req.retention_days)
        if req.followup_max_emails is not None:
            updates.append("followup_max_emails = ?")
            params.append(req.followup_max_emails)
        if req.followup_cadence_days is not None:
            updates.append("followup_cadence_days = ?")
            params.append(json.dumps(req.followup_cadence_days))
        if req.active_escalation_categories is not None:
            updates.append("active_escalation_categories = ?")
            params.append(json.dumps(req.active_escalation_categories))

        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(firm_id)
            conn.execute(
                f"UPDATE firms SET {', '.join(updates)} WHERE id = ?",
                params,
            )

            # Log config change
            conn.execute("""
                INSERT INTO events (firm_id, event_type, event_data, created_at)
                VALUES (?, ?, ?, ?)
            """, (firm_id, EventType.CONFIG_UPDATED.value,
                  json.dumps({"updated_fields": [u.split(" = ")[0] for u in updates[:-1]]}),
                  now))

    # Return updated config
    return api_get_config(firm_slug)


@router.put("/enrichment-config")
def api_update_enrichment_config(
    firm_slug: str = Query(...),
    req: EnrichmentConfigUpdateRequest = None,
):
    """Update enrichment configuration (weights, enabled/disabled)."""
    now = _now_iso()

    with get_db(settings.intake_db_path) as conn:
        firm = conn.execute(
            "SELECT id FROM firms WHERE slug = ?", (firm_slug,)
        ).fetchone()
        if not firm:
            raise HTTPException(status_code=404, detail="Firm not found")
        firm_id = firm[0]

        updates = []
        params = []

        if req.enrichment_enabled is not None:
            updates.append("enrichment_enabled = ?")
            params.append(1 if req.enrichment_enabled else 0)
        if req.enrichment_weights is not None:
            # Validate weights are 0-100
            for dim, weight in req.enrichment_weights.items():
                if not 0 <= weight <= 100:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Weight for '{dim}' must be 0-100, got {weight}",
                    )
            updates.append("enrichment_weights = ?")
            params.append(json.dumps(req.enrichment_weights))

        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(firm_id)
            conn.execute(
                f"UPDATE firms SET {', '.join(updates)} WHERE id = ?",
                params,
            )

            # Log config change
            conn.execute("""
                INSERT INTO events (firm_id, event_type, event_data, created_at)
                VALUES (?, ?, ?, ?)
            """, (firm_id, EventType.CONFIG_UPDATED.value,
                  json.dumps({"updated_fields": [u.split(" = ")[0] for u in updates[:-1]],
                              "type": "enrichment_config"}),
                  now))

    return {"status": "updated", "firm_slug": firm_slug}
