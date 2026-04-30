"""
summary_writer.py - Memo Summary Writer
==========================================
LLM TOUCHPOINT #3: memo_summary

Generates a 5-8 line attorney-ready case summary paragraph.
Graceful fallback: template-based summary from collected fields.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from typing import Dict, Any, List, Optional

from app.llm.client import call_llm_safe
from app.llm.prompts import build_memo_summary_prompt

logger = logging.getLogger(__name__)


def write_summary(
    all_fields: Dict[str, Any],
    case_type: str,
    score_total: int,
    score_bucket: str,
    transcript: List[Dict[str, str]] = None,
) -> str:
    """
    Generate the summary paragraph for the attorney memo.

    This is LLM TOUCHPOINT #3. If the LLM fails, returns a template-based
    summary built from the collected fields.

    Args:
        all_fields: All lead fields.
        case_type: Case type string.
        score_total: Total score (0-100).
        score_bucket: "qualified", "borderline", or "reject".
        transcript: Chat messages for context.

    Returns:
        Summary paragraph string (5-8 lines).
    """
    # Build the fallback first (always available)
    fallback = _build_template_summary(all_fields, case_type, score_total, score_bucket)

    # Try LLM
    prompt = build_memo_summary_prompt(
        all_fields=all_fields,
        case_type=case_type,
        score_total=score_total,
        score_bucket=score_bucket,
        transcript=transcript,
    )

    result = call_llm_safe(
        prompt=prompt,
        purpose="memo_summary",
        fallback=fallback,
    )

    # Validate the result isn't garbage
    if result and len(result) > 20:
        return result

    return fallback


def _build_template_summary(
    fields: Dict[str, Any],
    case_type: str,
    score_total: int,
    score_bucket: str,
) -> str:
    """
    Build a deterministic template-based summary when LLM is unavailable.
    """
    case_label = case_type.replace("_", " ").title()
    parts = [f"This is a {case_label} case."]

    # Incident details
    date = fields.get("incident_date", "")
    state = fields.get("incident_state", "")
    city = fields.get("incident_city", "")
    if date:
        location = f" in {city}, {state}" if city and state else (f" in {state}" if state else "")
        parts.append(f"The incident occurred on {date}{location}.")

    # Accident type (auto-specific)
    acc_type = fields.get("accident_type", "")
    if acc_type:
        parts.append(f"Accident type: {acc_type.replace('_', ' ')}.")

    # Injury
    injury = fields.get("injury_status", "")
    treatment = fields.get("treatment_type", "")
    if injury == "yes":
        if treatment:
            parts.append(f"The claimant reports injuries with {treatment.replace('_', ' ')} treatment.")
        else:
            parts.append("The claimant reports injuries.")
    elif injury == "no":
        parts.append("No injuries reported.")

    # Liability
    liability = fields.get("liability_indicator", "")
    if liability:
        parts.append(f"Liability assessment: {liability.replace('_', ' ')}.")

    # Insurance
    insurer = fields.get("other_insurer_name", "")
    if insurer:
        parts.append(f"Other party insured by {insurer}.")

    # Score
    parts.append(f"Lead score: {score_total}/100 ({score_bucket}).")

    return " ".join(parts)
