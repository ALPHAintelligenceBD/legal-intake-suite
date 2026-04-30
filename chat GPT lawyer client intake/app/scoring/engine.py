"""
engine.py - Scoring Engine
=============================
Orchestrates all 5 scoring dimensions to produce a total score and bucket.

NO LLM. Pure deterministic rules. Same inputs = same score.

Total: 100 points
    Injury:       25  (app.scoring.rules.score_injury)
    Liability:    25  (app.scoring.rules.score_liability)
    Timeliness:   20  (app.scoring.rules.score_timeliness)
    Insurance:    15  (app.scoring.rules.score_insurance)
    Completeness: 15  (app.scoring.rules.score_completeness)

Buckets (configurable per firm):
    70-100  → QUALIFIED
    40-69   → BORDERLINE
    0-39    → REJECT

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional

from app.models.enums import ScoreBucket
from app.scoring.rules import (
    score_injury,
    score_liability,
    score_timeliness,
    score_insurance,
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
    inj = score_injury(all_fields)
    lia = score_liability(all_fields)
    tim = score_timeliness(all_fields)
    ins = score_insurance(all_fields)
    com = score_completeness(all_fields, essential_fields)

    total = inj + lia + tim + ins + com

    # Determine bucket
    bucket = _determine_bucket(total, threshold_qualified, threshold_borderline)

    # Build dimension details with neutral labels
    dimensions = [
        DimensionScore(
            name="injury",
            score=inj,
            max_score=25,
            label=_injury_label(inj),
        ),
        DimensionScore(
            name="liability",
            score=lia,
            max_score=25,
            label=_liability_label(lia),
        ),
        DimensionScore(
            name="timeliness",
            score=tim,
            max_score=20,
            label=_timeliness_label(tim),
        ),
        DimensionScore(
            name="insurance",
            score=ins,
            max_score=15,
            label=_insurance_label(ins),
        ),
        DimensionScore(
            name="completeness",
            score=com,
            max_score=15,
            label=_completeness_label(com),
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
# NEUTRAL LABELS (1-5 scale for value signals)
# These are displayed in the memo. They're neutral, not judgmental.
# =====================================================================

def _injury_label(score: int) -> str:
    if score >= 25:
        return "Significant treatment (surgical)"
    elif score >= 20:
        return "Emergency + ongoing treatment"
    elif score >= 15:
        return "Emergency treatment"
    elif score >= 10:
        return "Medical treatment sought"
    elif score >= 5:
        return "Injury reported, treatment pending"
    else:
        return "No injury reported"


def _liability_label(score: int) -> str:
    if score >= 25:
        return "Clear other-party liability"
    elif score >= 18:
        return "Likely other-party liability"
    elif score >= 10:
        return "Liability disputed"
    elif score >= 3:
        return "Potential client liability"
    else:
        return "Liability information unavailable"


def _timeliness_label(score: int) -> str:
    if score >= 20:
        return "Recent incident (< 6 months)"
    elif score >= 15:
        return "Within 6-12 months"
    elif score >= 10:
        return "1-2 years ago"
    elif score >= 3:
        return "Approaching statute of limitations"
    else:
        return "May exceed statute of limitations"


def _insurance_label(score: int) -> str:
    if score >= 15:
        return "Insurance identified with details"
    elif score >= 10:
        return "Insurance carrier identified"
    elif score >= 5:
        return "Uninsured motorist pathway"
    else:
        return "Insurance information unavailable"


def _completeness_label(score: int) -> str:
    if score >= 15:
        return "All essential information collected"
    elif score >= 10:
        return "Most information collected"
    elif score >= 5:
        return "Partial information collected"
    else:
        return "Minimal information available"
