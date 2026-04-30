"""
prompts.py - All LLM Prompt Templates
========================================
Central registry for every prompt the system uses.
Each function returns a prompt string. The LLM client sends it.

There are exactly 5 LLM touchpoints in the system:
1. field_extraction   - Extract structured fields from free text
2. question_polish    - Rephrase a question naturally
3. memo_summary       - Generate a 5-8 line attorney summary
4. doc_extraction     - Extract metadata from uploaded documents
5. skip_detection     - Detect if user already answered a question

Author: Privacce Labs
Version: 1.0.0
"""

from typing import Dict, Any, List, Optional


# =====================================================================
# TOUCHPOINT 1: Field Extraction
# Used in: app/engine/field_extractor.py
# Purpose: Pull structured key-value pairs from a user's free text.
# Fallback: Store raw text as-is (no extraction).
# =====================================================================

def build_field_extraction_prompt(
    user_text: str,
    target_fields: List[str],
    case_type: str,
    existing_fields: Dict[str, Any] = None,
) -> str:
    """
    Build prompt to extract structured fields from free-text user input.

    Args:
        user_text: The user's raw message.
        target_fields: Field keys we want to extract (e.g., ["fault_description", "liability_indicator"]).
        case_type: The case type for context.
        existing_fields: Already-collected fields to avoid re-extracting.

    Returns:
        Prompt string for the LLM.
    """
    existing_str = ""
    if existing_fields:
        existing_str = "\n".join(
            f"  - {k}: {v}" for k, v in existing_fields.items() if v
        )
        existing_str = f"\nAlready known fields (do NOT re-extract these):\n{existing_str}\n"

    return f"""You are extracting structured data from a legal intake conversation.
Case type: {case_type}

User message:
\"{user_text}\"
{existing_str}
Extract the following fields if mentioned. Return ONLY a JSON object with the field keys.
If a field is not mentioned, omit it from the response (do not include null values).

Target fields: {', '.join(target_fields)}

Common field values:
- liability_indicator: "clear_fault", "likely_fault", "disputed", "client_fault", "unknown"
- treatment_type: "surgery", "er_ongoing", "er_only", "doctor", "no_treatment_yet", "none"
- police_report_status: "yes_with_number", "yes_no_number", "no", "not_sure"
- prior_attorney_status: "no", "consulted_not_hired", "currently_represented"

Respond with ONLY valid JSON. No explanation.
"""


# =====================================================================
# TOUCHPOINT 2: Question Polish
# Used in: app/engine/intake_engine.py
# Purpose: Rephrase a template question naturally based on context.
# Fallback: Use the raw question_text from the template.
# =====================================================================

def build_question_polish_prompt(
    raw_question: str,
    case_type: str,
    collected_fields: Dict[str, Any],
    polish_hint: str = "",
) -> str:
    """
    Build prompt to rephrase a question naturally and empathetically.

    Args:
        raw_question: The template's question_text.
        case_type: The case type for context.
        collected_fields: What we already know (for personalization).
        polish_hint: Optional hint from the template's llm_polish_hint.

    Returns:
        Prompt string for the LLM.
    """
    context_items = []
    if collected_fields.get("case_type"):
        context_items.append(f"Case type: {collected_fields['case_type']}")
    if collected_fields.get("accident_type"):
        context_items.append(f"Accident type: {collected_fields['accident_type']}")
    if collected_fields.get("injury_status"):
        context_items.append(f"Injured: {collected_fields['injury_status']}")

    context_str = "\n".join(f"  - {c}" for c in context_items) if context_items else "  (minimal info so far)"

    hint_str = f"\nStyle hint: {polish_hint}" if polish_hint else ""

    return f"""You are a compassionate legal intake assistant. Rephrase the following question
to sound natural and empathetic, given what you know about the case.

Original question: "{raw_question}"

What we know so far:
{context_str}
{hint_str}

Rules:
- Keep it concise (1-2 sentences max)
- Be warm but professional
- Do NOT change the meaning or skip any part of the question
- Do NOT ask additional questions beyond what's specified

Respond with ONLY the rephrased question. No quotes, no explanation.
"""


# =====================================================================
# TOUCHPOINT 3: Memo Summary
# Used in: app/memo/summary_writer.py
# Purpose: Generate a 5-8 line attorney-ready case summary.
# Fallback: Template-based summary from collected fields.
# =====================================================================

def build_memo_summary_prompt(
    all_fields: Dict[str, Any],
    case_type: str,
    score_total: int,
    score_bucket: str,
    transcript: List[Dict[str, str]] = None,
) -> str:
    """
    Build prompt for generating the attorney memo summary paragraph.

    Args:
        all_fields: All collected lead fields.
        case_type: Case type string.
        score_total: Total score (0-100).
        score_bucket: "qualified", "borderline", or "reject".
        transcript: Chat messages for additional context.

    Returns:
        Prompt string for the LLM.
    """
    fields_str = "\n".join(f"  - {k}: {v}" for k, v in all_fields.items() if v)

    transcript_str = ""
    if transcript:
        lines = []
        for msg in transcript[-10:]:  # Last 10 messages max
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            lines.append(f"  [{role}]: {content[:200]}")
        transcript_str = f"\nChat transcript (excerpt):\n" + "\n".join(lines)

    return f"""You are writing a brief case summary for a personal injury attorney.

Case type: {case_type}
Lead score: {score_total}/100 ({score_bucket})

Collected information:
{fields_str}
{transcript_str}

Write a 5-8 line summary paragraph that:
1. Opens with the case type and incident overview
2. Notes the key liability indicators
3. Mentions injury status and treatment
4. Highlights any red flags or strengths
5. Closes with a recommended next step

Write in professional, concise prose. No bullet points. No headers.
This will appear in a one-page attorney memo.

Respond with ONLY the summary paragraph. No quotes.
"""


# =====================================================================
# TOUCHPOINT 4: Document Extraction
# Used in: app/documents/extractor.py
# Purpose: Light extraction from uploaded documents (type guess, dates, names).
# Fallback: Store file without metadata.
# =====================================================================

def build_doc_extraction_prompt(
    filename: str,
    file_type: str,
    text_content: str = "",
) -> str:
    """
    Build prompt for light document metadata extraction.

    Args:
        filename: Original filename.
        file_type: File extension (pdf, jpg, etc.).
        text_content: Extracted text content (if available, e.g., from PDF).

    Returns:
        Prompt string for the LLM.
    """
    content_str = ""
    if text_content:
        # Limit to first 2000 chars to keep prompt small
        content_str = f"\nDocument text (first 2000 chars):\n\"{text_content[:2000]}\""

    return f"""You are analyzing an uploaded document from a personal injury case intake.

Filename: {filename}
File type: {file_type}
{content_str}

Extract the following as a JSON object:
- "doc_type_guess": one of ["police_report", "medical_record", "insurance_doc", "insurance_card", "letter", "contract", "photo", "other"]
- "dates": list of dates found (ISO format, e.g., ["2026-01-15"])
- "names": list of person names found
- "summary": one-line summary of the document

If the file is an image with no text, guess the type from the filename and return empty arrays.

Respond with ONLY valid JSON. No explanation.
"""


# =====================================================================
# TOUCHPOINT 5: Skip Detection
# Used in: app/engine/question_selector.py (optional enhancement)
# Purpose: Detect if a user's previous answers already covered a question.
# Fallback: Ask the question anyway (no skip detection).
# =====================================================================

def build_skip_detection_prompt(
    question_text: str,
    existing_answers: Dict[str, str],
) -> str:
    """
    Build prompt to detect if a question was already answered.

    Args:
        question_text: The question we're about to ask.
        existing_answers: Previously collected answers.

    Returns:
        Prompt string for the LLM.
    """
    answers_str = "\n".join(
        f"  - {k}: {v}" for k, v in existing_answers.items() if v
    )

    return f"""Given the following information already collected from a legal intake:

{answers_str}

Has this question already been answered?
Question: "{question_text}"

Respond with ONLY "YES" or "NO". No explanation.
"""
