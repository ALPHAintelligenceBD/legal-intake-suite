"""
generator.py - Memo Generator
================================
Generates the full 11-section attorney-ready memo from lead data.

Memo sections:
    1.  header              - Case type, lead ID, date, urgency
    2.  score_card          - Total score, bucket, per-dimension breakdown
    3.  contact             - Email, phone, preferred contact
    4.  summary             - 5-8 line LLM-generated summary (with fallback)
    5.  key_facts           - Structured key facts from form fields
    6.  injury_detail       - Injury and treatment information
    7.  value_dimensions    - 1-5 rated value signals
    8.  missing_items       - What data is still missing
    9.  documents           - Uploaded documents summary
    10. escalation_flags    - Triggered escalation categories
    11. transcript          - Chat conversation transcript
    + scheduling_link       - Firm's external booking URL
    + recommended_next_action - Based on score bucket

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from app.memo.summary_writer import write_summary
from app.scoring.engine import ScoreResult
from app.scoring.value_signals import generate_value_signals

logger = logging.getLogger(__name__)


def generate_memo(
    lead_external_id: str,
    all_fields: Dict[str, Any],
    score_result: ScoreResult,
    escalation_flags: List[Dict[str, Any]],
    transcript: List[Dict[str, str]] = None,
    documents: List[Dict[str, Any]] = None,
    missing_essentials: List[str] = None,
    scheduling_link: str = None,
) -> Dict[str, Any]:
    """
    Generate the complete attorney memo.

    Args:
        lead_external_id: External-facing lead ID.
        all_fields: All lead fields.
        score_result: ScoreResult from scoring engine.
        escalation_flags: List of triggered escalation dicts.
        transcript: Chat messages list.
        documents: Uploaded document metadata list.
        missing_essentials: List of missing essential field keys.
        scheduling_link: Firm's external scheduling URL (Calendly, etc.).

    Returns:
        Complete memo dict with all 11 sections.
    """
    case_type = all_fields.get("case_type", "unknown")

    # Generate summary (LLM touchpoint #3 with fallback)
    summary_text = write_summary(
        all_fields=all_fields,
        case_type=case_type,
        score_total=score_result.total,
        score_bucket=score_result.bucket,
        transcript=transcript,
    )

    # Generate value signals
    value_signals = generate_value_signals(score_result)

    # Determine recommended next action
    next_action = _recommended_action(score_result.bucket, scheduling_link)

    memo = {
        # Section 1: Header
        "header": {
            "lead_id": lead_external_id,
            "case_type": case_type,
            "case_type_label": case_type.replace("_", " ").title(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "urgency": _determine_urgency(escalation_flags),
        },

        # Section 2: Score Card
        "score_card": {
            "total": score_result.total,
            "max": 100,
            "bucket": score_result.bucket,
            "dimensions": [
                {
                    "name": d.name,
                    "score": d.score,
                    "max": d.max_score,
                    "label": d.label,
                }
                for d in score_result.dimensions
            ],
        },

        # Section 3: Contact Information
        "contact": {
            "email": all_fields.get("contact_email", ""),
            "phone": all_fields.get("contact_phone", ""),
            "preferred": all_fields.get("preferred_contact", "email"),
        },

        # Section 4: Summary (LLM-generated or template fallback)
        "summary": summary_text,

        # Section 5: Key Facts
        "key_facts": _build_key_facts(all_fields, case_type),

        # Section 6: Injury Detail
        "injury_detail": {
            "status": all_fields.get("injury_status", "unknown"),
            "treatment_type": all_fields.get("treatment_type", ""),
            "fault_description": all_fields.get("fault_description", ""),
            "liability_indicator": all_fields.get("liability_indicator", ""),
        },

        # Section 7: Value Dimensions (1-5 ratings)
        "value_dimensions": value_signals,

        # Section 8: Missing Items
        "missing_items": missing_essentials or [],

        # Section 9: Documents
        "documents": _build_documents_section(documents or []),

        # Section 10: Escalation Flags
        "escalation_flags": [
            {
                "category": f["category"],
                "trigger": f["trigger_id"],
                "description": f["description"],
                "priority": f["priority"],
            }
            for f in escalation_flags
        ],

        # Section 11: Transcript
        "transcript": _build_transcript_section(transcript or []),

        # Additional fields
        "scheduling_link": scheduling_link or "",
        "recommended_next_action": next_action,
    }

    return memo


def _determine_urgency(escalation_flags: List[Dict[str, Any]]) -> str:
    """Determine urgency level from escalation flags."""
    if not escalation_flags:
        return "normal"

    max_priority = max(f.get("priority", 1) for f in escalation_flags)
    if max_priority >= 5:
        return "critical"
    elif max_priority >= 3:
        return "urgent"
    return "normal"


def _recommended_action(bucket: str, scheduling_link: str = None) -> str:
    """Determine recommended next action based on score bucket."""
    if bucket == "qualified":
        if scheduling_link:
            return f"Schedule consult: {scheduling_link}"
        return "Schedule consult"
    elif bucket == "borderline":
        return "Follow up for missing info"
    else:
        return "Not a fit — decline politely"


def _build_key_facts(fields: Dict[str, Any], case_type: str) -> Dict[str, Any]:
    """Build key facts section based on case type."""
    facts = {
        "incident_date": fields.get("incident_date", ""),
        "incident_state": fields.get("incident_state", ""),
        "incident_city": fields.get("incident_city", ""),
    }

    if case_type == "auto_accident":
        facts.update({
            "accident_type": fields.get("accident_type", ""),
            "other_insurance_status": fields.get("other_insurance_status", ""),
            "other_insurer_name": fields.get("other_insurer_name", ""),
            "other_claim_number": fields.get("other_claim_number", ""),
            "police_report_status": fields.get("police_report_status", ""),
            "police_report_number": fields.get("police_report_number", ""),
            "prior_attorney_status": fields.get("prior_attorney_status", ""),
        })
    elif case_type == "slip_and_fall":
        facts.update({
            "location_type": fields.get("location_type", ""),
            "business_name": fields.get("business_name", ""),
            "reported_to_property": fields.get("reported_to_property", ""),
        })
    elif case_type == "other_pi":
        facts.update({
            "description": fields.get("description", ""),
        })

    return facts


def _build_documents_section(documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build documents section for the memo."""
    return [
        {
            "filename": doc.get("original_filename", ""),
            "type_guess": doc.get("doc_type_guess", "other"),
            "summary": doc.get("summary", ""),
        }
        for doc in documents
    ]


def _build_transcript_section(transcript: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Build transcript section for the memo."""
    return [
        {
            "role": msg.get("role", "unknown"),
            "content": msg.get("content", ""),
        }
        for msg in transcript
    ]
