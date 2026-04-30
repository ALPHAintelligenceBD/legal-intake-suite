"""
generator.py - Memo Generator
================================
Generates the full 13-section attorney-ready memo from lead data.

Memo sections:
    1.  header                  - Case type, lead ID, date, urgency
    2.  score_card              - Total score, bucket, per-dimension breakdown
    3.  contact                 - Email, phone, preferred language
    4.  summary                 - 5-8 line LLM-generated summary (with fallback)
    5.  key_facts               - Structured key facts from form fields
    6.  immigration_detail      - Current status, country, visa type, criminal history
    7.  value_dimensions        - 1-5 rated value signals
    8.  missing_items           - What data is still missing
    9.  documents               - Uploaded documents summary
    10. escalation_flags        - Triggered escalation categories
    11. transcript              - Chat conversation transcript
    12. eligibility_assessment  - Pathways, qualification status, factors
    13. enrichment_intelligence - 4 dimension scores with analysis summaries
    + scheduling_link           - Firm's external booking URL
    + recommended_next_action   - Based on score bucket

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
    eligibility_results: List[Any] = None,
    enrichment_result: Any = None,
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
        eligibility_results: List of EligibilityResult from eligibility engine.
        enrichment_result: EnrichmentResult from enrichment engine.

    Returns:
        Complete memo dict with all 13 sections.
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
            "preferred_language": all_fields.get("preferred_language", "English"),
        },

        # Section 4: Summary (LLM-generated or template fallback)
        "summary": summary_text,

        # Section 5: Key Facts
        "key_facts": _build_key_facts(all_fields, case_type),

        # Section 6: Immigration Detail
        "immigration_detail": _build_immigration_detail(all_fields, case_type),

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

        # Section 12: Eligibility Assessment
        "eligibility_assessment": _build_eligibility_section(eligibility_results),

        # Section 13: Enrichment Intelligence
        "enrichment_intelligence": _build_enrichment_section(enrichment_result),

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
        "case_type": case_type,
        "case_type_label": case_type.replace("_", " ").title(),
    }

    if case_type == "family_based":
        facts.update({
            "petitioner_status": fields.get("petitioner_status", ""),
            "relationship_type": fields.get("relationship_type", ""),
            "beneficiary_status": fields.get("beneficiary_status", ""),
            "entry_method": fields.get("entry_method", ""),
            "marriage_date": fields.get("marriage_date", ""),
        })
    elif case_type == "employment_based":
        facts.update({
            "visa_type": fields.get("visa_type", ""),
            "employer_sponsorship": fields.get("employer_sponsorship", ""),
            "education_level": fields.get("education_level", ""),
            "country_of_birth": fields.get("country_of_birth", ""),
            "priority_date": fields.get("priority_date", ""),
        })
    elif case_type == "asylum_refugee":
        facts.update({
            "entry_date": fields.get("entry_date", ""),
            "entry_method": fields.get("entry_method", ""),
            "country_of_origin": fields.get("country_of_origin", ""),
            "persecution_basis": fields.get("persecution_basis", ""),
            "prior_asylum_filing": fields.get("prior_asylum_filing", ""),
        })
    elif case_type == "naturalization":
        facts.update({
            "lpr_since_date": fields.get("lpr_since_date", ""),
            "married_to_usc": fields.get("married_to_usc", ""),
            "continuous_residence": fields.get("continuous_residence", ""),
        })
    elif case_type == "daca_tps":
        facts.update({
            "program_type": fields.get("program_type", ""),
            "current_program_status": fields.get("current_program_status", ""),
            "expiration_date": fields.get("expiration_date", ""),
            "continuous_presence": fields.get("continuous_presence", ""),
        })
    elif case_type == "removal_defense":
        facts.update({
            "proceedings_status": fields.get("proceedings_status", ""),
            "hearing_date": fields.get("hearing_date", ""),
            "detention_status": fields.get("detention_status", ""),
            "time_in_us": fields.get("time_in_us", ""),
        })
    elif case_type == "other_immigration":
        facts.update({
            "matter_description": fields.get("matter_description", ""),
            "current_status": fields.get("current_status", ""),
        })

    # Common fields
    facts["criminal_history_status"] = fields.get("criminal_history_status", "")

    return facts


def _build_immigration_detail(fields: Dict[str, Any], case_type: str) -> Dict[str, Any]:
    """Build immigration-specific detail section."""
    return {
        "current_status": fields.get("current_status", ""),
        "country_of_origin": fields.get("country_of_origin", ""),
        "country_of_birth": fields.get("country_of_birth", ""),
        "visa_type": fields.get("visa_type", ""),
        "entry_date": fields.get("entry_date", ""),
        "entry_method": fields.get("entry_method", ""),
        "criminal_history_status": fields.get("criminal_history_status", ""),
        "prior_filing_type": fields.get("prior_filing_type", ""),
        "prior_filing_result": fields.get("prior_filing_result", ""),
        "detention_status": fields.get("detention_status", ""),
        "proceedings_status": fields.get("proceedings_status", ""),
        "available_documents": fields.get("available_documents", ""),
        "preferred_language": fields.get("preferred_language", ""),
    }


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


def _build_eligibility_section(
    eligibility_results: List[Any] = None,
) -> List[Dict[str, Any]]:
    """Build eligibility assessment section from EligibilityResult objects."""
    if not eligibility_results:
        return []

    return [
        {
            "case_type": r.case_type,
            "pathway": r.pathway,
            "qualification_status": r.qualification_status,
            "factors": r.factors if hasattr(r, "factors") else {},
            "notes": r.notes if hasattr(r, "notes") else "",
        }
        for r in eligibility_results
    ]


def _build_enrichment_section(enrichment_result: Any = None) -> Dict[str, Any]:
    """Build enrichment intelligence section from EnrichmentResult."""
    if not enrichment_result:
        return {"status": "not_run", "dimensions": [], "total_score": 0, "max_total": 100}

    return {
        "status": "completed",
        "total_score": enrichment_result.total_score,
        "max_total": enrichment_result.max_total,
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
            for d in enrichment_result.dimensions
        ],
    }
