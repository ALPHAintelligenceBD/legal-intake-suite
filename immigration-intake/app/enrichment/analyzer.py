"""
analyzer.py - Enrichment Analysis (LLM Touchpoint #6)
=======================================================
Analyzes web search results using LLM to extract structured intelligence.

Fallback: basic keyword matching on snippets (no LLM needed).

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import List, Dict, Any

from app.llm.client import call_llm_safe
from app.llm.prompts import build_enrichment_analysis_prompt
from app.enrichment.crawler import SearchResult

logger = logging.getLogger("EnrichmentAnalyzer")


def analyze_search_results(
    dimension: str,
    search_results: List[SearchResult],
    case_context: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Analyze search results for a dimension using LLM.

    Falls back to basic keyword analysis if LLM fails.

    Args:
        dimension: The enrichment dimension.
        search_results: Web search results to analyze.
        case_context: Case context for the LLM.

    Returns:
        Analysis dict with: summary, key_findings, relevance_score, confidence.
    """
    if not search_results:
        return _empty_analysis(dimension)

    # Convert SearchResult objects to dicts for the prompt
    results_dicts = [
        {"title": r.title, "url": r.url, "snippet": r.snippet}
        for r in search_results
    ]

    # Build and call LLM
    prompt = build_enrichment_analysis_prompt(
        dimension=dimension,
        search_results=results_dicts,
        case_context=case_context,
    )

    raw_response = call_llm_safe(
        prompt=prompt,
        purpose="enrichment_analysis",
        fallback="",
    )

    # Parse LLM response
    if raw_response:
        analysis = _parse_analysis_response(raw_response)
        if analysis:
            return analysis

    # Fallback: basic keyword analysis
    logger.info(f"Using fallback keyword analysis for {dimension}")
    return _fallback_keyword_analysis(dimension, search_results)


def _parse_analysis_response(raw_response: str) -> Dict[str, Any]:
    """Parse LLM analysis response JSON."""
    if not raw_response:
        return {}

    text = raw_response.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        data = json.loads(text)
        # Validate expected fields
        return {
            "summary": data.get("summary", ""),
            "key_findings": data.get("key_findings", []),
            "relevance_score": min(max(int(data.get("relevance_score", 0)), 0), 25),
            "confidence": min(max(float(data.get("confidence", 0.0)), 0.0), 1.0),
        }
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        logger.warning(f"Failed to parse enrichment analysis response: {e}")
        return {}


def _empty_analysis(dimension: str) -> Dict[str, Any]:
    """Return empty analysis when no search results available."""
    return {
        "summary": f"No search results available for {dimension}.",
        "key_findings": [],
        "relevance_score": 0,
        "confidence": 0.0,
    }


def _fallback_keyword_analysis(
    dimension: str,
    search_results: List[SearchResult],
) -> Dict[str, Any]:
    """
    Basic keyword-based analysis when LLM is unavailable.
    Counts relevant keywords in snippets to generate a rough score.
    """
    # Dimension-specific positive keywords
    keyword_sets = {
        "country_conditions": {
            "positive": ["persecution", "human rights violations", "unstable",
                         "conflict", "danger", "violence", "repression"],
            "negative": ["stable", "improving", "democratic", "safe"],
        },
        "occupation_analysis": {
            "positive": ["high demand", "shortage", "STEM", "growing",
                         "projected growth", "specialized"],
            "negative": ["declining", "oversupply", "low demand"],
        },
        "financial_profile": {
            "positive": ["above poverty", "sufficient income", "qualified sponsor"],
            "negative": ["below poverty", "insufficient"],
        },
        "case_success_likelihood": {
            "positive": ["high approval", "approved", "granted", "success"],
            "negative": ["denied", "low approval", "backlog", "delays"],
        },
    }

    keywords = keyword_sets.get(dimension, {"positive": [], "negative": []})
    all_text = " ".join(r.snippet.lower() for r in search_results)

    pos_count = sum(1 for kw in keywords["positive"] if kw.lower() in all_text)
    neg_count = sum(1 for kw in keywords["negative"] if kw.lower() in all_text)

    # Simple scoring: each positive keyword = 3 points, negative = -2
    raw_score = pos_count * 3 - neg_count * 2
    score = max(0, min(25, raw_score + 10))  # Baseline of 10, capped at 25

    findings = []
    for kw in keywords["positive"]:
        if kw.lower() in all_text:
            findings.append(f"Found indicator: {kw}")
    for kw in keywords["negative"]:
        if kw.lower() in all_text:
            findings.append(f"Found concern: {kw}")

    return {
        "summary": f"Keyword analysis for {dimension}: {pos_count} positive, {neg_count} negative indicators found.",
        "key_findings": findings[:5],
        "relevance_score": score,
        "confidence": 0.3,  # Low confidence for keyword-only analysis
    }
