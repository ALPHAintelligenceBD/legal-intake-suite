"""
categories.py - Escalation Category Definitions
==================================================
Each category defines triggers that can fire during intake.
Categories are per-firm toggleable via escalation_configs table.

V1 ships with HIGH_VALUE active.
SEVERITY and TIME_CRITICAL are architecture-ready but disabled by default.

Author: Privacce Labs
Version: 1.0.0
"""

from app.models.enums import EscalationCategory


# =====================================================================
# CATEGORY DEFINITIONS
# =====================================================================
# Each category has:
#   - description: What this category catches
#   - default_enabled: Whether it's on by default for new firms
#   - triggers: List of trigger definitions (evaluated in engine.py)
#   - notification_priority: higher = more urgent notification

ESCALATION_CATEGORIES = {
    # -----------------------------------------------------------------
    # HIGH_VALUE: Active in V1
    # Fires when the case has strong value indicators.
    # -----------------------------------------------------------------
    EscalationCategory.HIGH_VALUE.value: {
        "description": "High-value case indicators requiring immediate attorney attention",
        "default_enabled": True,
        "notification_priority": 3,
        "triggers": [
            {
                "id": "surgery_clear_liability",
                "description": "Surgery + clear liability = high-value case",
                "conditions": {
                    "op": "and",
                    "conditions": [
                        {"field": "treatment_type", "op": "eq", "value": "surgery"},
                        {"field": "liability_indicator", "op": "in",
                         "value": ["clear_fault", "likely_fault"]},
                    ],
                },
            },
            {
                "id": "commercial_vehicle",
                "description": "Commercial vehicle involved = potential high-value",
                "conditions": {
                    "field": "accident_type", "op": "in",
                    "value": ["commercial", "rideshare", "truck"],
                },
            },
            {
                "id": "high_score",
                "description": "Score >= 85 = strong overall case",
                "conditions": {
                    "field": "__score_total", "op": "gte", "value": 85,
                },
            },
        ],
    },

    # -----------------------------------------------------------------
    # SEVERITY: Architecture-ready, disabled by default
    # Fires for severe injury cases needing expedited handling.
    # -----------------------------------------------------------------
    EscalationCategory.SEVERITY.value: {
        "description": "Severe injury cases requiring expedited handling",
        "default_enabled": False,
        "notification_priority": 5,
        "triggers": [
            {
                "id": "surgery_required",
                "description": "Surgical treatment indicates severity",
                "conditions": {
                    "field": "treatment_type", "op": "eq", "value": "surgery",
                },
            },
            {
                "id": "er_plus_ongoing",
                "description": "ER + ongoing treatment indicates significant injury",
                "conditions": {
                    "field": "treatment_type", "op": "eq", "value": "er_ongoing",
                },
            },
        ],
    },

    # -----------------------------------------------------------------
    # TIME_CRITICAL: Architecture-ready, disabled by default
    # Fires when statute of limitations is approaching.
    # -----------------------------------------------------------------
    EscalationCategory.TIME_CRITICAL.value: {
        "description": "Cases approaching statute of limitations deadline",
        "default_enabled": False,
        "notification_priority": 4,
        "triggers": [
            {
                "id": "near_sol",
                "description": "Incident 2-3 years ago, approaching SOL",
                "conditions": {
                    "field": "__timeliness_score", "op": "lte", "value": 3,
                },
            },
        ],
    },
}


def get_category_definition(category: str) -> dict:
    """Get the full definition for an escalation category."""
    return ESCALATION_CATEGORIES.get(category, {})


def get_default_enabled_categories() -> list:
    """Return list of categories that are enabled by default."""
    return [
        cat for cat, defn in ESCALATION_CATEGORIES.items()
        if defn.get("default_enabled", False)
    ]
