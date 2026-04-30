"""
prompts.py - All LLM Prompt Templates
========================================
Central registry for every prompt the system uses.
Each function returns a prompt string. The LLM client sends it.

There are exactly 6 LLM touchpoints in the system:
1. field_extraction     - Extract structured fields from free text
2. question_polish      - Rephrase a question naturally
3. memo_summary         - Generate attorney case summary
4. doc_extraction       - Extract metadata from uploaded documents
5. skip_detection       - Detect if user already answered a question
6. enrichment_analysis  - Analyze web search results for enrichment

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
    existing_str = ""
    if existing_fields:
        existing_str = "\n".join(
            f"  - {k}: {v}" for k, v in existing_fields.items() if v
        )
        existing_str = f"\nAlready known fields (do NOT re-extract these):\n{existing_str}\n"

    return f"""You are extracting structured data from an immigration legal intake conversation.
Case type: {case_type}

User message:
\"{user_text}\"
{existing_str}
Extract the following fields if mentioned. Return ONLY a JSON object with the field keys.
If a field is not mentioned, omit it from the response (do not include null values).

Target fields: {', '.join(target_fields)}

Common field values:
- criminal_history_status: "no", "arrests_only", "misdemeanor", "felony", "prefer_not_say"
- current_status: "usc", "lpr", "valid_visa", "expired_visa", "no_status", "other"
- persecution_basis: "race", "religion", "nationality", "political_opinion", "particular_social_group"
- detention_status: "not_detained", "detained", "released_bond", "released_supervision"
- proceedings_status: "nta_received", "hearing_scheduled", "in_absentia_order", "appeal"
- urgency_indicator: "critical", "urgent", "normal"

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
    context_items = []
    if collected_fields.get("case_type"):
        context_items.append(f"Case type: {collected_fields['case_type']}")
    if collected_fields.get("country_of_origin"):
        context_items.append(f"Country: {collected_fields['country_of_origin']}")
    if collected_fields.get("visa_type"):
        context_items.append(f"Visa type: {collected_fields['visa_type']}")
    if collected_fields.get("preferred_language"):
        context_items.append(f"Preferred language: {collected_fields['preferred_language']}")

    context_str = "\n".join(f"  - {c}" for c in context_items) if context_items else "  (minimal info so far)"
    hint_str = f"\nStyle hint: {polish_hint}" if polish_hint else ""

    return f"""You are a compassionate immigration legal intake assistant. Rephrase the following question
to sound natural, empathetic, and culturally sensitive given what you know about the case.

Original question: "{raw_question}"

What we know so far:
{context_str}
{hint_str}

Rules:
- Keep it concise (1-2 sentences max)
- Be warm but professional
- Be culturally sensitive — the client may be in a vulnerable situation
- If the client has a preferred language, acknowledge it but respond in English
- Do NOT change the meaning or skip any part of the question
- Do NOT ask additional questions beyond what's specified

Respond with ONLY the rephrased question. No quotes, no explanation.
"""


# =====================================================================
# TOUCHPOINT 3: Memo Summary
# Used in: app/memo/summary_writer.py
# Purpose: Generate attorney-ready case summary.
# Fallback: Template-based summary from collected fields.
# =====================================================================

def build_memo_summary_prompt(
    all_fields: Dict[str, Any],
    case_type: str,
    score_total: int,
    score_bucket: str,
    transcript: List[Dict[str, str]] = None,
) -> str:
    fields_str = "\n".join(f"  - {k}: {v}" for k, v in all_fields.items() if v)

    transcript_str = ""
    if transcript:
        lines = []
        for msg in transcript[-10:]:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            lines.append(f"  [{role}]: {content[:200]}")
        transcript_str = f"\nChat transcript (excerpt):\n" + "\n".join(lines)

    return f"""You are writing a brief case summary for an immigration attorney.

Case type: {case_type}
Lead score: {score_total}/100 ({score_bucket})

Collected information:
{fields_str}
{transcript_str}

Write a 5-8 line summary paragraph that:
1. Opens with the case type and immigration matter overview
2. Notes the identified eligibility pathway (if any)
3. Highlights any deadlines or time-sensitive issues
4. Mentions criminal history status and any concerns
5. Notes documentation readiness
6. Closes with a recommended next step

Write in professional, concise prose. No bullet points. No headers.
This will appear in a one-page attorney memo.

Respond with ONLY the summary paragraph. No quotes.
"""


# =====================================================================
# TOUCHPOINT 4: Document Extraction
# Used in: app/documents/extractor.py
# Purpose: Light extraction from uploaded documents.
# Fallback: Store file without metadata.
# =====================================================================

def build_doc_extraction_prompt(
    filename: str,
    file_type: str,
    text_content: str = "",
) -> str:
    content_str = ""
    if text_content:
        content_str = f"\nDocument text (first 2000 chars):\n\"{text_content[:2000]}\""

    return f"""You are analyzing an uploaded document from an immigration case intake.

Filename: {filename}
File type: {file_type}
{content_str}

Extract the following as a JSON object:
- "doc_type_guess": one of ["passport", "visa", "i94", "ead", "green_card", "i20", "ds2019", "birth_certificate", "marriage_certificate", "divorce_decree", "petition_receipt_i797", "court_notice_nta", "tax_return", "pay_stub", "employment_letter", "sponsor_affidavit", "police_clearance", "medical_exam_i693", "foreign_degree", "photo_id", "other"]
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
    answers_str = "\n".join(
        f"  - {k}: {v}" for k, v in existing_answers.items() if v
    )

    return f"""Given the following information already collected from an immigration legal intake:

{answers_str}

Has this question already been answered?
Question: "{question_text}"

Respond with ONLY "YES" or "NO". No explanation.
"""


# =====================================================================
# TOUCHPOINT 6: Enrichment Analysis (NEW)
# Used in: app/enrichment/analyzer.py
# Purpose: Analyze web search results for client intelligence.
# Fallback: Basic keyword matching on snippets.
# =====================================================================

def build_enrichment_analysis_prompt(
    dimension: str,
    search_results: List[Dict[str, str]],
    case_context: Dict[str, Any],
) -> str:
    results_str = ""
    for i, r in enumerate(search_results[:10], 1):
        results_str += f"\n  Result {i}:\n"
        results_str += f"    Title: {r.get('title', 'N/A')}\n"
        results_str += f"    Snippet: {r.get('snippet', 'N/A')[:300]}\n"

    context_str = "\n".join(f"  - {k}: {v}" for k, v in case_context.items() if v)

    dimension_instructions = {
        "country_conditions": (
            "Analyze the country conditions relevant to this immigration case. "
            "Consider human rights, political stability, economic conditions, "
            "and any known persecution patterns."
        ),
        "occupation_analysis": (
            "Analyze the occupation/industry relevance for this immigration case. "
            "Consider demand for the occupation, STEM classification, "
            "labor market conditions, and prevailing wage data."
        ),
        "financial_profile": (
            "Analyze financial indicators relevant to this immigration case. "
            "Consider income levels, cost of living, poverty guidelines, "
            "and affidavit of support requirements."
        ),
        "case_success_likelihood": (
            "Analyze historical case success indicators. "
            "Consider approval rates, processing times, "
            "denial trends, and common issues for this case type."
        ),
    }

    instruction = dimension_instructions.get(
        dimension,
        "Analyze the search results for relevant immigration case intelligence."
    )

    return f"""You are analyzing web search results to provide intelligence for an immigration case.

Dimension: {dimension}
{instruction}

Case context:
{context_str}

Search results:
{results_str}

Analyze these results and return a JSON object with:
- "summary": 2-3 sentence analysis summary
- "key_findings": list of 3-5 key findings relevant to the case
- "relevance_score": 0-25 score indicating how relevant/favorable the findings are
- "confidence": 0.0-1.0 confidence in the analysis

Respond with ONLY valid JSON. No explanation.
"""
