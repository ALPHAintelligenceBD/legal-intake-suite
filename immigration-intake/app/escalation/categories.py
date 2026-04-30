"""
categories.py - Escalation Category Definitions
==================================================
Each category defines triggers that can fire during intake.
Categories are per-firm toggleable via escalation_configs table.

V1 ships with DEADLINE_CRITICAL and DETENTION active.
REMOVAL_PROCEEDINGS and COMPLEX_ELIGIBILITY are architecture-ready but disabled by default.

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
    # DEADLINE_CRITICAL: Active in V1
    # Fires when immigration deadlines are approaching.
    # -----------------------------------------------------------------
    EscalationCategory.DEADLINE_CRITICAL.value: {
        "description": "Cases with approaching immigration deadlines requiring immediate action",
        "default_enabled": True,
        "notification_priority": 5,
        "triggers": [
            {
                "id": "status_expiring_soon",
                "description": "Immigration status expiring within 30 days",
                "conditions": {
                    "field": "__deadline_urgency_score", "op": "gte", "value": 20,
                },
            },
            {
                "id": "hearing_imminent",
                "description": "Immigration hearing scheduled within 30 days",
                "conditions": {
                    "field": "__deadline_urgency_score", "op": "gte", "value": 20,
                },
            },
            {
                "id": "asylum_one_year_bar",
                "description": "Asylum 1-year filing deadline approaching",
                "conditions": {
                    "op": "and",
                    "conditions": [
                        {"field": "case_type", "op": "eq", "value": "asylum_refugee"},
                        {"field": "__deadline_urgency_score", "op": "gte", "value": 15},
                    ],
                },
            },
        ],
    },

    # -----------------------------------------------------------------
    # DETENTION: Active in V1
    # Fires when the client is currently detained.
    # -----------------------------------------------------------------
    EscalationCategory.DETENTION.value: {
        "description": "Client is currently in immigration detention",
        "default_enabled": True,
        "notification_priority": 5,
        "triggers": [
            {
                "id": "client_detained",
                "description": "Client reports being in detention",
                "conditions": {
                    "field": "detention_status", "op": "eq", "value": "detained",
                },
            },
        ],
    },

    # -----------------------------------------------------------------
    # REMOVAL_PROCEEDINGS: Architecture-ready, disabled by default
    # Fires when client is in active removal proceedings.
    # -----------------------------------------------------------------
    EscalationCategory.REMOVAL_PROCEEDINGS.value: {
        "description": "Client is in active removal proceedings",
        "default_enabled": False,
        "notification_priority": 4,
        "triggers": [
            {
                "id": "nta_received",
                "description": "Client has received a Notice to Appear",
                "conditions": {
                    "field": "proceedings_status", "op": "eq", "value": "nta_received",
                },
            },
            {
                "id": "hearing_scheduled",
                "description": "Client has a hearing scheduled",
                "conditions": {
                    "field": "proceedings_status", "op": "eq", "value": "hearing_scheduled",
                },
            },
            {
                "id": "in_absentia_order",
                "description": "Client has an in absentia removal order",
                "conditions": {
                    "field": "proceedings_status", "op": "eq", "value": "in_absentia_order",
                },
            },
        ],
    },

    # -----------------------------------------------------------------
    # COMPLEX_ELIGIBILITY: Architecture-ready, disabled by default
    # Fires when criminal history + deadline urgency create complexity.
    # -----------------------------------------------------------------
    EscalationCategory.COMPLEX_ELIGIBILITY.value: {
        "description": "Complex eligibility requiring senior attorney review",
        "default_enabled": False,
        "notification_priority": 3,
        "triggers": [
            {
                "id": "criminal_plus_deadline",
                "description": "Criminal history combined with approaching deadline",
                "conditions": {
                    "op": "and",
                    "conditions": [
                        {"field": "criminal_history_status", "op": "in",
                         "value": ["misdemeanor", "felony"]},
                        {"field": "__deadline_urgency_score", "op": "gte", "value": 15},
                    ],
                },
            },
            {
                "id": "felony_any_case",
                "description": "Felony criminal history in any case type",
                "conditions": {
                    "field": "criminal_history_status", "op": "eq", "value": "felony",
                },
            },
            {
                "id": "high_score_complex",
                "description": "High intake score but complex eligibility factors",
                "conditions": {
                    "op": "and",
                    "conditions": [
                        {"field": "__score_total", "op": "gte", "value": 75},
                        {"field": "__complexity_risk_score", "op": "lte", "value": 8},
                    ],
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
