"""
scheduler.py - Follow-up Email Scheduler
============================================
Schedules follow-up emails for borderline leads.
"Scheduler" here means email cadence ONLY, NOT consult booking.

Cadence is configurable per firm (default: day 0, 3, 7).
Follow-ups are cancelled when:
- Lead becomes QUALIFIED (converted)
- Lead is manually CLOSED
- Lead responds (session resumed)
- Max emails reached

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional

from app.db.connection import get_db
from app.config import settings

logger = logging.getLogger(__name__)


def schedule_followups(
    lead_id: int,
    firm_id: int,
    cadence_days: List[int] = None,
    max_emails: int = 3,
    db_path: str = None,
) -> List[int]:
    """
    Schedule follow-up emails for a borderline lead.

    Args:
        lead_id: Internal lead ID.
        firm_id: Firm ID (for config lookup).
        cadence_days: List of days from now to send follow-ups.
            Default: [0, 3, 7] (immediate, day 3, day 7).
        max_emails: Maximum number of follow-up emails.
        db_path: Override DB path for testing.

    Returns:
        List of created follow_up IDs.
    """
    cadence = cadence_days or [0, 3, 7]
    cadence = cadence[:max_emails]  # Respect max

    now = datetime.now(timezone.utc)
    created_ids = []

    with get_db(db_path or settings.intake_db_path) as conn:
        for seq, days in enumerate(cadence):
            scheduled_at = now + timedelta(days=days)
            now_iso = now.isoformat()

            cursor = conn.execute("""
                INSERT INTO follow_ups (
                    lead_id, firm_id, sequence_number,
                    scheduled_at, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, ?)
            """, (
                lead_id, firm_id, seq,
                scheduled_at.isoformat(),
                now_iso, now_iso,
            ))
            created_ids.append(cursor.lastrowid)

    logger.info(
        f"Scheduled {len(created_ids)} follow-ups for lead {lead_id}, "
        f"cadence={cadence}"
    )
    return created_ids


def process_due_followups(
    db_path: str = None,
) -> List[int]:
    """
    Find and process all due follow-up emails.

    This would be called by a cron job or background task.

    Returns:
        List of follow_up IDs that were processed.
    """
    now = datetime.now(timezone.utc).isoformat()
    processed = []

    with get_db(db_path or settings.intake_db_path) as conn:
        rows = conn.execute("""
            SELECT f.id, f.lead_id, f.firm_id, f.sequence_number,
                   l.contact_email, l.external_id
            FROM follow_ups f
            JOIN leads l ON l.id = f.lead_id
            WHERE f.status = 'pending'
              AND f.scheduled_at <= ?
            ORDER BY f.scheduled_at ASC
        """, (now,)).fetchall()

        for row in rows:
            fup_id = row[0]
            lead_id = row[1]

            # Check if lead is still eligible for follow-up
            lead = conn.execute(
                "SELECT status, score_bucket FROM leads WHERE id = ?",
                (lead_id,)
            ).fetchone()

            if not lead or lead[0] in ("completed", "closed") or lead[1] == "qualified":
                # Lead no longer needs follow-up
                cancel_followup(fup_id, "lead_status_changed", db_path)
                continue

            # Mark as sent (placeholder - actual sending in sender.py)
            conn.execute("""
                UPDATE follow_ups
                SET status = 'sent', sent_at = ?, updated_at = ?
                WHERE id = ?
            """, (now, now, fup_id))

            processed.append(fup_id)
            logger.info(f"Processed follow-up {fup_id} for lead {lead_id}")

    return processed


def cancel_followups_for_lead(
    lead_id: int,
    reason: str = "manual_cancel",
    db_path: str = None,
) -> int:
    """
    Cancel all pending follow-ups for a lead.

    Returns:
        Number of cancelled follow-ups.
    """
    now = datetime.now(timezone.utc).isoformat()

    with get_db(db_path or settings.intake_db_path) as conn:
        cursor = conn.execute("""
            UPDATE follow_ups
            SET status = 'cancelled', cancel_reason = ?, updated_at = ?
            WHERE lead_id = ? AND status = 'pending'
        """, (reason, now, lead_id))

    cancelled = cursor.rowcount
    if cancelled:
        logger.info(f"Cancelled {cancelled} follow-ups for lead {lead_id}: {reason}")
    return cancelled


def cancel_followup(
    followup_id: int,
    reason: str = "manual_cancel",
    db_path: str = None,
) -> bool:
    """Cancel a single follow-up by ID."""
    now = datetime.now(timezone.utc).isoformat()

    with get_db(db_path or settings.intake_db_path) as conn:
        cursor = conn.execute("""
            UPDATE follow_ups
            SET status = 'cancelled', cancel_reason = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
        """, (reason, now, followup_id))

    return cursor.rowcount > 0


def get_followups_for_lead(
    lead_id: int,
    db_path: str = None,
) -> List[dict]:
    """Get all follow-ups for a lead."""
    with get_db(db_path or settings.intake_db_path) as conn:
        rows = conn.execute("""
            SELECT id, sequence_number, scheduled_at, sent_at,
                   status, cancel_reason
            FROM follow_ups
            WHERE lead_id = ?
            ORDER BY sequence_number ASC
        """, (lead_id,)).fetchall()

    return [
        {
            "id": r[0],
            "sequence_number": r[1],
            "scheduled_at": r[2],
            "sent_at": r[3],
            "status": r[4],
            "cancel_reason": r[5],
        }
        for r in rows
    ]
