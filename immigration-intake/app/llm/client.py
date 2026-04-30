"""
client.py - LLM Client (Placeholder)
========================================
Single entry point for ALL LLM calls in the system.

ARCHITECTURE:
    call_llm(prompt, purpose) → str

    In 'placeholder' mode, returns deterministic test responses.
    To switch to a real LLM, change the provider in config and
    uncomment/implement one of the real provider sections below.

There are exactly 6 places in the codebase that call this function:
    1. field_extractor.py    → purpose="field_extraction"
    2. intake_engine.py      → purpose="question_polish"
    3. summary_writer.py     → purpose="memo_summary"
    4. documents/extractor.py → purpose="doc_extraction"
    5. question_selector.py  → purpose="skip_detection" (optional)
    6. enrichment/analyzer.py → purpose="enrichment_analysis"

Each purpose has a specific placeholder response so tests are deterministic.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


# =====================================================================
# PLACEHOLDER RESPONSES
# =====================================================================
# These are returned when llm_provider == "placeholder".
# They allow the full pipeline to work without any LLM dependency.

PLACEHOLDER_RESPONSES = {
    "field_extraction": json.dumps({
        "situation_description": "Placeholder: situation details would be extracted here.",
        "current_status": "Placeholder: current immigration status.",
        "criminal_history_status": "no",
    }),
    "question_polish": "Could you tell us a bit more about your immigration situation?",
    "memo_summary": (
        "This is an immigration case intake. "
        "The client is seeking legal assistance with their immigration matter. "
        "Based on the information collected, the case involves potential eligibility "
        "for the identified pathway. Criminal history has been reviewed. "
        "Documentation has been partially collected. "
        "Recommend scheduling an initial consultation to discuss case strategy "
        "and required documentation."
    ),
    "doc_extraction": json.dumps({
        "doc_type_guess": "other",
        "dates": [],
        "names": [],
        "summary": "Uploaded immigration document pending review.",
    }),
    "skip_detection": "NO",
    "enrichment_analysis": json.dumps({
        "summary": "Placeholder enrichment analysis.",
        "key_findings": ["Data would be analyzed from web search results."],
        "relevance_score": 15,
        "confidence": 0.5,
    }),
}


def call_llm(
    prompt: str,
    purpose: str,
    timeout: Optional[int] = None,
) -> str:
    """
    Send a prompt to the LLM and return the response string.

    This is the ONLY function in the codebase that talks to an LLM.
    Everything else calls this function.

    Args:
        prompt: The fully-built prompt string (from app.llm.prompts).
        purpose: Why we're calling the LLM. One of:
            "field_extraction", "question_polish", "memo_summary",
            "doc_extraction", "skip_detection", "enrichment_analysis"
        timeout: Override timeout in seconds. Defaults to settings.llm_timeout.

    Returns:
        The LLM's response as a string.

    Raises:
        LLMError: If the LLM call fails and no fallback is available.
    """
    timeout = timeout or settings.llm_timeout
    provider = settings.llm_provider

    logger.info(f"LLM call: purpose={purpose}, provider={provider}")

    # -----------------------------------------------------------------
    # PLACEHOLDER MODE (default)
    # Returns deterministic responses. No external calls.
    # -----------------------------------------------------------------
    if provider == "placeholder":
        logger.debug(f"Placeholder response for purpose={purpose}")
        return PLACEHOLDER_RESPONSES.get(purpose, "{}")

    # -----------------------------------------------------------------
    # OPENAI PROVIDER (uncomment to enable)
    # Requirements: pip install openai
    # Config: LLM_API_KEY=sk-..., LLM_MODEL=gpt-4o
    # -----------------------------------------------------------------
    # if provider == "openai":
    #     import openai
    #     client = openai.OpenAI(api_key=settings.llm_api_key)
    #     try:
    #         response = client.chat.completions.create(
    #             model=settings.llm_model or "gpt-4o",
    #             messages=[{"role": "user", "content": prompt}],
    #             temperature=0.3,
    #             max_tokens=1024,
    #             timeout=timeout,
    #         )
    #         return response.choices[0].message.content.strip()
    #     except Exception as e:
    #         logger.error(f"OpenAI LLM call failed: {e}")
    #         raise LLMError(f"OpenAI call failed: {e}") from e

    # -----------------------------------------------------------------
    # ANTHROPIC PROVIDER (uncomment to enable)
    # Requirements: pip install anthropic
    # Config: LLM_API_KEY=sk-ant-..., LLM_MODEL=claude-sonnet-4-20250514
    # -----------------------------------------------------------------
    # if provider == "anthropic":
    #     import anthropic
    #     client = anthropic.Anthropic(api_key=settings.llm_api_key)
    #     try:
    #         response = client.messages.create(
    #             model=settings.llm_model or "claude-sonnet-4-20250514",
    #             max_tokens=1024,
    #             messages=[{"role": "user", "content": prompt}],
    #         )
    #         return response.content[0].text.strip()
    #     except Exception as e:
    #         logger.error(f"Anthropic LLM call failed: {e}")
    #         raise LLMError(f"Anthropic call failed: {e}") from e

    # -----------------------------------------------------------------
    # LOCAL PROVIDER (Ollama / llama.cpp - uncomment to enable)
    # Requirements: pip install httpx
    # Config: LLM_API_URL=http://localhost:11434/api/generate, LLM_MODEL=llama3
    # -----------------------------------------------------------------
    # if provider == "local":
    #     import httpx
    #     try:
    #         response = httpx.post(
    #             settings.llm_api_url,
    #             json={
    #                 "model": settings.llm_model or "llama3",
    #                 "prompt": prompt,
    #                 "stream": False,
    #             },
    #             timeout=timeout,
    #         )
    #         response.raise_for_status()
    #         return response.json().get("response", "").strip()
    #     except Exception as e:
    #         logger.error(f"Local LLM call failed: {e}")
    #         raise LLMError(f"Local LLM call failed: {e}") from e

    # Unknown provider — fall back to placeholder
    logger.warning(f"Unknown LLM provider '{provider}', using placeholder")
    return PLACEHOLDER_RESPONSES.get(purpose, "{}")


class LLMError(Exception):
    """Raised when an LLM call fails and cannot be recovered."""
    pass


def call_llm_safe(
    prompt: str,
    purpose: str,
    fallback: str = "",
    timeout: Optional[int] = None,
) -> str:
    """
    Safe wrapper around call_llm that catches errors and returns a fallback.

    Use this when the LLM result is optional (e.g., question polishing).
    Use call_llm directly when you need to handle errors explicitly.

    Args:
        prompt: The prompt string.
        purpose: The LLM purpose tag.
        fallback: Value to return if the LLM call fails.
        timeout: Override timeout.

    Returns:
        LLM response string, or fallback if the call fails.
    """
    try:
        return call_llm(prompt, purpose, timeout)
    except (LLMError, Exception) as e:
        logger.warning(f"LLM call failed (purpose={purpose}), using fallback: {e}")
        return fallback
