"""
scorer.py - Enrichment Dimension Scoring
==========================================
Deterministic scoring from analysis results.
Each dimension scores 0-25. Firm weights can adjust the final display.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from typing import Dict, Any

logger = logging.getLogger("EnrichmentScorer")


def score_dimension(
    dimension: str,
    analysis: Dict[str, Any],
    case_context: Dict[str, Any] = None,
) -> int:
    """
    Score a single enrichment dimension from analysis results.

    Args:
        dimension: The enrichment dimension name.
        analysis: Analysis dict from analyzer.py.
        case_context: Case fields for context-sensitive scoring.

    Returns:
        Score 0-25.
    """
    scorers = {
        "country_conditions": score_country_conditions,
        "occupation_analysis": score_occupation_analysis,
        "financial_profile": score_financial_profile,
        "case_success_likelihood": score_case_success_likelihood,
    }

    scorer = scorers.get(dimension)
    if scorer is None:
        return analysis.get("relevance_score", 0)

    return scorer(analysis, case_context or {})


def score_country_conditions(
    analysis: Dict[str, Any],
    case_context: Dict[str, Any],
) -> int:
    """
    Score country conditions (0-25).

    For asylum cases: worse conditions = higher score (stronger case).
    For employment/family: stable conditions = higher score.
    """
    base_score = analysis.get("relevance_score", 0)
    case_type = case_context.get("case_type", "")

    if case_type == "asylum_refugee":
        # For asylum: bad conditions support the case
        findings = analysis.get("key_findings", [])
        concern_keywords = ["persecution", "violence", "danger", "conflict",
                            "repression", "unstable", "violations"]
        concern_count = sum(
            1 for f in findings
            if any(kw in f.lower() for kw in concern_keywords)
        )
        # More concerning findings = higher asylum score
        return min(25, base_score + concern_count * 2)
    else:
        # For non-asylum: stable conditions are positive
        return min(25, base_score)


def score_occupation_analysis(
    analysis: Dict[str, Any],
    case_context: Dict[str, Any],
) -> int:
    """
    Score occupation analysis (0-25).

    STEM + high demand = 25. Low demand = 5.
    """
    base_score = analysis.get("relevance_score", 0)
    findings = " ".join(analysis.get("key_findings", [])).lower()

    score = base_score

    if "stem" in findings:
        score = max(score, 20)
    if "high demand" in findings or "shortage" in findings:
        score = min(score + 5, 25)
    if "growing" in findings or "projected growth" in findings:
        score = min(score + 3, 25)
    if "declining" in findings or "low demand" in findings:
        score = max(score - 5, 0)

    return min(25, max(0, score))


def score_financial_profile(
    analysis: Dict[str, Any],
    case_context: Dict[str, Any],
) -> int:
    """
    Score financial profile (0-25).

    Sponsor income vs poverty guidelines.
    """
    base_score = analysis.get("relevance_score", 0)
    findings = " ".join(analysis.get("key_findings", [])).lower()

    score = base_score

    # Check negative indicators first (order matters: "insufficient" contains "sufficient")
    if "below poverty" in findings or "insufficient" in findings:
        score = max(score - 10, 0)
    elif "above poverty" in findings or " sufficient" in findings:
        score = max(score, 20)
    if "qualified sponsor" in findings:
        score = min(score + 5, 25)

    return min(25, max(0, score))


def score_case_success_likelihood(
    analysis: Dict[str, Any],
    case_context: Dict[str, Any],
) -> int:
    """
    Score case success likelihood (0-25).

    Historical approval rates + processing times.
    """
    base_score = analysis.get("relevance_score", 0)
    findings = " ".join(analysis.get("key_findings", [])).lower()

    score = base_score

    if "high approval" in findings or "approved" in findings:
        score = max(score, 18)
    if "granted" in findings or "success" in findings:
        score = min(score + 3, 25)
    if "denied" in findings or "low approval" in findings:
        score = max(score - 8, 0)
    if "backlog" in findings or "delays" in findings:
        score = max(score - 3, 0)

    return min(25, max(0, score))


def apply_firm_weights(
    dimension_scores: Dict[str, int],
    firm_weights: Dict[str, int],
) -> Dict[str, float]:
    """
    Apply firm-specific weights to enrichment scores.

    Weights are 0-100 per dimension (default 50 = no adjustment).
    Weight 100 = double importance, weight 0 = dimension ignored.

    Args:
        dimension_scores: Raw scores per dimension (0-25 each).
        firm_weights: Firm weight config (dimension -> 0-100).

    Returns:
        Weighted scores per dimension.
    """
    weighted = {}
    for dim, raw_score in dimension_scores.items():
        weight = firm_weights.get(dim, 50)  # Default weight = 50 (neutral)
        multiplier = weight / 50.0  # 50 = 1.0x, 100 = 2.0x, 0 = 0.0x
        weighted[dim] = min(25.0, raw_score * multiplier)

    return weighted
