"""
engine.py - Escalation Evaluation Engine
============================================
Evaluates all enabled escalation categories for a lead.
Returns list of triggered escalation flags.

NO LLM. Pure deterministic condition evaluation.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, List

from app.escalation.categories import ESCALATION_CATEGORIES

logger = logging.getLogger(__name__)


def evaluate_escalations(
    all_fields: Dict[str, Any],
    score_total: int,
    score_breakdown: Dict[str, int],
    enabled_categories: List[str] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluate all enabled escalation categories for a lead.

    Args:
        all_fields: All lead fields.
        score_total: The lead's total score.
        score_breakdown: Per-dimension scores (e.g., {"eligibility_strength": 25, ...}).
        enabled_categories: List of enabled category names.
            If None, uses all categories marked default_enabled.

    Returns:
        List of triggered escalation dicts, each with:
            - category: EscalationCategory value
            - trigger_id: Which specific trigger fired
            - description: Human-readable description
            - priority: Notification priority (higher = more urgent)
    """
    if enabled_categories is None:
        enabled_categories = [
            cat for cat, defn in ESCALATION_CATEGORIES.items()
            if defn.get("default_enabled", False)
        ]

    # Build an enriched fields dict with computed values for condition evaluation
    enriched = dict(all_fields)
    enriched["__score_total"] = score_total
    for dim_name, dim_score in score_breakdown.items():
        enriched[f"__{dim_name}_score"] = dim_score

    triggered = []

    for category in enabled_categories:
        defn = ESCALATION_CATEGORIES.get(category)
        if not defn:
            logger.warning(f"Unknown escalation category: {category}")
            continue

        for trigger in defn.get("triggers", []):
            conditions = trigger.get("conditions", {})
            if _evaluate_condition(conditions, enriched):
                triggered.append({
                    "category": category,
                    "trigger_id": trigger["id"],
                    "description": trigger["description"],
                    "priority": defn.get("notification_priority", 1),
                })
                logger.info(
                    f"Escalation triggered: {category}/{trigger['id']} - "
                    f"{trigger['description']}"
                )
                # Only fire the first matching trigger per category
                break

    # Sort by priority (highest first)
    triggered.sort(key=lambda x: x["priority"], reverse=True)

    return triggered


def _evaluate_condition(
    condition: Dict[str, Any],
    enriched_fields: Dict[str, Any],
) -> bool:
    """
    Evaluate a single condition or compound condition against fields.

    Supports: eq, neq, in, not_in, gte, lte, gt, lt, and, or
    """
    op = condition.get("op", "eq")

    # Compound conditions
    if op == "and":
        return all(
            _evaluate_condition(c, enriched_fields)
            for c in condition.get("conditions", [])
        )
    if op == "or":
        return any(
            _evaluate_condition(c, enriched_fields)
            for c in condition.get("conditions", [])
        )

    # Simple condition
    field_key = condition.get("field", "")
    expected = condition.get("value")
    actual = enriched_fields.get(field_key)

    # Type coercion for numeric comparisons
    if op in ("gte", "lte", "gt", "lt"):
        try:
            actual = float(actual) if actual is not None else None
            expected = float(expected) if expected is not None else None
        except (ValueError, TypeError):
            return False
        if actual is None or expected is None:
            return False

    if op == "eq":
        return actual == expected
    elif op == "neq":
        return actual != expected
    elif op == "in":
        vals = expected if isinstance(expected, list) else [expected]
        return actual in vals
    elif op == "not_in":
        vals = expected if isinstance(expected, list) else [expected]
        return actual not in vals
    elif op == "gte":
        return actual >= expected
    elif op == "lte":
        return actual <= expected
    elif op == "gt":
        return actual > expected
    elif op == "lt":
        return actual < expected

    return False


def check_deadline_critical(
    all_fields: Dict[str, Any],
    score_total: int,
    score_breakdown: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Convenience: check only DEADLINE_CRITICAL escalation.
    Returns list of triggered DEADLINE_CRITICAL flags.
    """
    return evaluate_escalations(
        all_fields, score_total, score_breakdown,
        enabled_categories=["DEADLINE_CRITICAL"],
    )


def check_detention(
    all_fields: Dict[str, Any],
    score_total: int,
    score_breakdown: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Convenience: check only DETENTION escalation.
    Returns list of triggered DETENTION flags.
    """
    return evaluate_escalations(
        all_fields, score_total, score_breakdown,
        enabled_categories=["DETENTION"],
    )


def check_removal_proceedings(
    all_fields: Dict[str, Any],
    score_total: int,
    score_breakdown: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Convenience: check only REMOVAL_PROCEEDINGS escalation.
    Returns list of triggered REMOVAL_PROCEEDINGS flags.
    """
    return evaluate_escalations(
        all_fields, score_total, score_breakdown,
        enabled_categories=["REMOVAL_PROCEEDINGS"],
    )
