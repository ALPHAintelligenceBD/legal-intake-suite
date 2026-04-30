"""
field_extractor.py - Extract Structured Fields from Free Text
================================================================
LLM TOUCHPOINT #1: field_extraction

Takes a user's free-text response and extracts structured key-value pairs.
Example: "I entered the US last year on a tourist visa" → {"entry_method": "visa"}

Graceful fallback: if LLM fails, store the raw text as-is.
The system continues to work — the text is preserved in the transcript,
and scoring uses whatever fields are available.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, List

from app.llm.client import call_llm_safe
from app.llm.prompts import build_field_extraction_prompt

logger = logging.getLogger(__name__)


def extract_fields(
    user_text: str,
    target_fields: List[str],
    case_type: str,
    existing_fields: Dict[str, Any] = None,
) -> Dict[str, Any]:
    """
    Extract structured fields from a user's free-text response.

    This is LLM TOUCHPOINT #1. If the LLM fails, returns an empty dict.
    The raw text is ALWAYS preserved in the messages table regardless.

    Args:
        user_text: The user's raw message text.
        target_fields: List of field keys we want to extract.
        case_type: The case type (for LLM context).
        existing_fields: Already-collected fields to avoid re-extracting.

    Returns:
        Dict of extracted field_key → value pairs. Empty dict if extraction fails.
    """
    if not user_text or not user_text.strip():
        return {}

    if not target_fields:
        return {}

    # Build the prompt
    prompt = build_field_extraction_prompt(
        user_text=user_text,
        target_fields=target_fields,
        case_type=case_type,
        existing_fields=existing_fields or {},
    )

    # Call LLM with graceful fallback
    raw_response = call_llm_safe(
        prompt=prompt,
        purpose="field_extraction",
        fallback="{}",
    )

    # Parse the JSON response
    extracted = _parse_extraction_response(raw_response, target_fields)

    if extracted:
        logger.info(f"Extracted {len(extracted)} fields: {list(extracted.keys())}")
    else:
        logger.debug("No fields extracted from user text")

    return extracted


def _parse_extraction_response(
    raw_response: str,
    target_fields: List[str],
) -> Dict[str, Any]:
    """
    Parse the LLM's JSON response, filtering to only target fields.

    Handles common LLM output issues:
    - Markdown code blocks around JSON
    - Extra whitespace
    - Fields not in our target list
    """
    if not raw_response:
        return {}

    # Strip markdown code blocks if present
    text = raw_response.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first and last lines (```json and ```)
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.warning(f"Failed to parse LLM extraction response as JSON: {text[:200]}")
        return {}

    if not isinstance(data, dict):
        logger.warning(f"LLM extraction response is not a dict: {type(data)}")
        return {}

    # Filter to only requested fields, exclude empty/null values
    result = {}
    for key in target_fields:
        if key in data and data[key] is not None and data[key] != "":
            result[key] = str(data[key])

    return result


def extract_fields_from_buttons(
    selected_value: str,
    question_key: str,
    extract_fields_config: List[str],
) -> Dict[str, Any]:
    """
    Extract fields from a button/checkbox selection (no LLM needed).

    For structured responses (buttons, checkboxes), we don't need the LLM.
    The mapping is direct: the question key gets the selected value.

    Args:
        selected_value: The value the user selected.
        question_key: The question's key (e.g., "criminal_history").
        extract_fields_config: The question's extract_fields list.

    Returns:
        Dict of field_key → value pairs.
    """
    result = {}

    # The primary field gets the selected value
    if extract_fields_config:
        result[extract_fields_config[0]] = selected_value
    else:
        result[question_key] = selected_value

    return result
