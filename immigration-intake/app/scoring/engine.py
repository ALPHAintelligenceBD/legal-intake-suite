"""
engine.py - Immigration Scoring Engine
========================================
Orchestrates all 5 scoring dimensions to produce a total score and bucket.

NO LLM. Pure deterministic rules. Same inputs = same score.

Total: 100 points
    Eligibility Strength:    25  (app.scoring.rules.score_eligibility_strength)
    Deadline Urgency:        25  (app.scoring.rules.score_deadline_urgency)
    Complexity/Risk:         20  (app.scoring.rules.score_complexity_risk)
    Documentation Readiness: 15  (app.scoring.rules.score_documentation_readiness)
    Completeness:            15  (app.scoring.rules.score_completeness)

Buckets (configurable per firm):
    70-100  → QUALIFIED
    40-69   → BORDERLINE
    0-39    → REJECT

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, Any, List

from app.models.enums import ScoreBucket
from app.scoring.rules import (
    score_eligibility_strength,
    score_deadline_urgency,
    score_complexity_risk,
    score_documentation_readiness,
    score_completeness,
)

logger = logging.getLogger(__name__)


@dataclass
class DimensionScore:
    """Score for a single dimension."""
    name: str
    score: int
    max_score: int
    label: str  # Human-readable neutral label


@dataclass
class ScoreResult:
    """Complete scoring result for a lead."""
    total: int
    bucket: str  # ScoreBucket value
    dimensions: List[DimensionScore]
    breakdown: Dict[str, int] = field(default_factory=dict)


def calculate_score(
    all_fields: Dict[str, Any],
    essential_fields: List[str] = None,
    threshold_qualified: int = 70,
    threshold_borderline: int = 40,
) -> ScoreResult:
    """
    Calculate the total lead score from all collected fields.

    This is the ONLY scoring entry point. Every dimension is calculated
    deterministically from the lead's fields.

    Args:
        all_fields: All lead fields (from lead_fields table).
        essential_fields: Template-specific essential fields for completeness scoring.
        threshold_qualified: Score >= this → QUALIFIED. Default 70.
        threshold_borderline: Score >= this → BORDERLINE. Default 40.

    Returns:
        ScoreResult with total, bucket, and per-dimension breakdown.
    """
    # Calculate each dimension
    elig = score_eligibility_strength(all_fields)
    dead = score_deadline_urgency(all_fields)
    comp_risk = score_complexity_risk(all_fields)
    docs = score_documentation_readiness(all_fields)
    compl = score_completeness(all_fields, essential_fields)

    total = elig + dead + comp_risk + docs + compl

    # Determine bucket
    bucket = _determine_bucket(total, threshold_qualified, threshold_borderline)

    # Build dimension details with neutral labels
    dimensions = [
        DimensionScore(
            name="eligibility_strength",
            score=elig,
            max_score=25,
            label=_eligibility_label(elig),
        ),
        DimensionScore(
            name="deadline_urgency",
            score=dead,
            max_score=25,
            label=_urgency_label(dead),
        ),
        DimensionScore(
            name="complexity_risk",
            score=comp_risk,
            max_score=20,
            label=_complexity_label(comp_risk),
        ),
        DimensionScore(
            name="documentation_readiness",
            score=docs,
            max_score=15,
            label=_documentation_label(docs),
        ),
        DimensionScore(
            name="completeness",
            score=compl,
            max_score=15,
            label=_completeness_label(compl),
        ),
    ]

    breakdown = {d.name: d.score for d in dimensions}

    logger.info(
        f"Score calculated: total={total}, bucket={bucket}, "
        f"breakdown={breakdown}"
    )

    return ScoreResult(
        total=total,
        bucket=bucket,
        dimensions=dimensions,
        breakdown=breakdown,
    )


def _determine_bucket(
    total: int,
    threshold_qualified: int,
    threshold_borderline: int,
) -> str:
    """Map total score to a bucket."""
    if total >= threshold_qualified:
        return ScoreBucket.QUALIFIED.value
    elif total >= threshold_borderline:
        return ScoreBucket.BORDERLINE.value
    else:
        return ScoreBucket.REJECT.value


# =====================================================================
# NEUTRAL LABELS (for memo display)
# =====================================================================

def _eligibility_label(score: int) -> str:
    if score >= 25:
        return "Strong eligibility pathway identified"
    elif score >= 20:
        return "Likely eligible with minor issues"
    elif score >= 12:
        return "Possible pathway, attorney review needed"
    elif score >= 8:
        return "Limited pathway, waiver or wait required"
    else:
        return "No clear eligibility pathway"


def _urgency_label(score: int) -> str:
    if score >= 25:
        return "Critical deadline (< 30 days)"
    elif score >= 20:
        return "Approaching deadline (< 90 days)"
    elif score >= 15:
        return "Moderate deadline (< 180 days)"
    elif score >= 10:
        return "Standard timeline (< 1 year)"
    elif score >= 5:
        return "No immediate deadline"
    else:
        return "Deadline information unavailable"


def _complexity_label(score: int) -> str:
    if score >= 18:
        return "Straightforward case"
    elif score >= 12:
        return "Minor complications"
    elif score >= 8:
        return "Moderate complications"
    elif score >= 3:
        return "Significant complications"
    else:
        return "Highly complex case"


def _documentation_label(score: int) -> str:
    if score >= 15:
        return "Well-documented (5+ documents)"
    elif score >= 10:
        return "Moderately documented (3-4 documents)"
    elif score >= 5:
        return "Some documentation (1-2 documents)"
    else:
        return "No documentation available"


def _completeness_label(score: int) -> str:
    if score >= 15:
        return "All essential information collected"
    elif score >= 10:
        return "Most information collected"
    elif score >= 5:
        return "Partial information collected"
    else:
        return "Minimal information available"
