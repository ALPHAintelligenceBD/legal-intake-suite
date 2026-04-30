"""
value_signals.py - Value Signal Generation for Memo
======================================================
Converts dimension scores into 1-5 rated "value signals" for the attorney memo.
These are neutral labels, not judgments.

Author: Privacce Labs
Version: 1.0.0
"""

from typing import Dict, Any, List
from app.scoring.engine import ScoreResult


def generate_value_signals(score_result: ScoreResult) -> List[Dict[str, Any]]:
    """
    Convert scoring dimensions into value signals for the memo.

    Each signal has:
        - dimension: name of the dimension
        - rating: 1-5 scale
        - label: neutral human-readable label
        - max_score: the dimension's max points
        - actual_score: what the lead scored

    Args:
        score_result: The ScoreResult from calculate_score().

    Returns:
        List of value signal dicts.
    """
    signals = []
    for dim in score_result.dimensions:
        rating = _score_to_rating(dim.score, dim.max_score)
        signals.append({
            "dimension": dim.name,
            "rating": rating,
            "label": dim.label,
            "max_score": dim.max_score,
            "actual_score": dim.score,
        })
    return signals


def _score_to_rating(score: int, max_score: int) -> int:
    """
    Map a dimension score to a 1-5 rating.

    1 = lowest, 5 = highest. Proportional to max_score.
    """
    if max_score == 0:
        return 1

    ratio = score / max_score

    if ratio >= 0.9:
        return 5
    elif ratio >= 0.7:
        return 4
    elif ratio >= 0.45:
        return 3
    elif ratio >= 0.2:
        return 2
    else:
        return 1
