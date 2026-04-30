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
    parts = [f"This is a {case_label} immigration matter."]

    # Case-type-specific details
    if case_type == "family_based":
        petitioner = fields.get("petitioner_status", "")
        relationship = fields.get("relationship_type", "")
        beneficiary = fields.get("beneficiary_status", "")
        if petitioner and relationship:
            parts.append(
                f"The petitioner is a {petitioner.upper().replace('_', ' ')} "
                f"filing for a {relationship.replace('_', ' ')}."
            )
        if beneficiary:
            parts.append(f"The beneficiary is currently {beneficiary.replace('_', ' ')}.")

    elif case_type == "employment_based":
        visa_type = fields.get("visa_type", "")
        sponsor = fields.get("employer_sponsorship", "")
        education = fields.get("education_level", "")
        if visa_type:
            parts.append(f"Visa category: {visa_type.upper().replace('_', '-')}.")
        if sponsor:
            parts.append(f"Employer sponsorship: {sponsor.replace('_', ' ')}.")
        if education:
            parts.append(f"Education level: {education.replace('_', ' ')}.")

    elif case_type == "asylum_refugee":
        country = fields.get("country_of_origin", "")
        basis = fields.get("persecution_basis", "")
        entry_date = fields.get("entry_date", "")
        if country:
            parts.append(f"Country of origin: {country}.")
        if basis:
            parts.append(f"Persecution basis: {basis.replace('_', ' ')}.")
        if entry_date:
            parts.append(f"Last entry to the US: {entry_date}.")

    elif case_type == "naturalization":
        lpr_since = fields.get("lpr_since_date", "")
        married_usc = fields.get("married_to_usc", "")
        if lpr_since:
            parts.append(f"Lawful permanent resident since: {lpr_since}.")
        if married_usc == "yes":
            parts.append("Married to a U.S. citizen (3-year track).")
        elif married_usc == "no":
            parts.append("Standard 5-year track.")

    elif case_type == "daca_tps":
        program = fields.get("program_type", "")
        status = fields.get("current_program_status", "")
        expiration = fields.get("expiration_date", "")
        if program:
            parts.append(f"Program: {program.upper()}.")
        if status:
            parts.append(f"Current status: {status.replace('_', ' ')}.")
        if expiration:
            parts.append(f"Expiration date: {expiration}.")

    elif case_type == "removal_defense":
        proceedings = fields.get("proceedings_status", "")
        detention = fields.get("detention_status", "")
        time_in_us = fields.get("time_in_us", "")
        if proceedings:
            parts.append(f"Proceedings status: {proceedings.replace('_', ' ')}.")
        if detention == "detained":
            parts.append("Client is currently in detention.")
        if time_in_us:
            parts.append(f"Time in the US: {time_in_us.replace('_', ' ')}.")

    elif case_type == "other_immigration":
        description = fields.get("matter_description", "")
        if description:
            parts.append(f"Matter description: {description[:200]}.")

    # Criminal history (all case types)
    criminal = fields.get("criminal_history_status", "")
    if criminal and criminal not in ("no", "none"):
        parts.append(f"Criminal history reported: {criminal.replace('_', ' ')}.")

    # Score
    parts.append(f"Lead score: {score_total}/100 ({score_bucket}).")

    return " ".join(parts)
