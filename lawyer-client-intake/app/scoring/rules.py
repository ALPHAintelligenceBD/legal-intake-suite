"""
rules.py - Deterministic Scoring Rules
=========================================
Each dimension has a scoring function that returns 0-max_points.
NO LLM involved. Same inputs = same score. Always.

Scoring rubric (100 points total):
    Injury:        0-25  (treatment level)
    Liability:     0-25  (fault clarity)
    Timeliness:    0-20  (time since incident)
    Insurance:     0-15  (coverage status)
    Completeness:  0-15  (data completeness)

Author: Privacce Labs
Version: 1.0.0
"""

from datetime import datetime, timezone
from typing import Dict, Any, List


# =====================================================================
# DIMENSION 1: INJURY (max 25)
# Based on treatment_type field.
# =====================================================================

INJURY_LADDER = {
    "surgery": 25,
    "er_ongoing": 20,
    "er_only": 15,
    "doctor": 10,
    "no_treatment_yet": 5,
    "none": 0,
}


def score_injury(fields: Dict[str, Any]) -> int:
    """
    Score the injury dimension (0-25).

    Ladder:
        surgery           = 25  (max: surgical intervention needed)
        er_ongoing        = 20  (ER visit + ongoing treatment)
        er_only           = 15  (ER visit only)
        doctor            = 10  (doctor visit, no ER)
        no_treatment_yet  = 5   (injured but no treatment yet)
        none              = 0   (no injury reported)
    """
    treatment = fields.get("treatment_type", "").lower().strip()

    # Direct ladder match
    if treatment in INJURY_LADDER:
        return INJURY_LADDER[treatment]

    # Infer from injury_status if treatment_type not set
    injury_status = fields.get("injury_status", "").lower().strip()
    if injury_status == "yes":
        return 5  # Injured but no treatment info → minimum injury score
    elif injury_status == "no":
        return 0

    return 0


# =====================================================================
# DIMENSION 2: LIABILITY (max 25)
# Based on liability_indicator field.
# =====================================================================

LIABILITY_LADDER = {
    "clear_fault": 25,
    "likely_fault": 18,
    "disputed": 10,
    "client_fault": 3,
    "unknown": 0,
}


def score_liability(fields: Dict[str, Any]) -> int:
    """
    Score the liability dimension (0-25).

    Ladder:
        clear_fault   = 25  (clear other-party fault)
        likely_fault  = 18  (likely other-party fault)
        disputed      = 10  (fault is disputed)
        client_fault  = 3   (client may be at fault)
        unknown       = 0   (no liability info)
    """
    indicator = fields.get("liability_indicator", "").lower().strip()
    return LIABILITY_LADDER.get(indicator, 0)


# =====================================================================
# DIMENSION 3: TIMELINESS (max 20)
# Based on incident_date relative to now.
# =====================================================================

def score_timeliness(fields: Dict[str, Any]) -> int:
    """
    Score the timeliness dimension (0-20).

    Ladder:
        <6 months        = 20  (very recent, ideal)
        6-12 months      = 15  (recent, still good)
        1-2 years        = 10  (getting old)
        near SOL (2-3yr) = 3   (near statute of limitations)
        past SOL (>3yr)  = 0   (likely time-barred)

    Note: Uses a general 3-year SOL estimate. Actual SOL varies by state.
    The attorney makes the final determination.
    """
    date_str = fields.get("incident_date", "")
    if not date_str:
        return 0

    try:
        incident_date = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        # Try common date formats
        for fmt in ["%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y"]:
            try:
                incident_date = datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        else:
            return 0  # Unparseable date

    now = datetime.now(timezone.utc)
    days_ago = (now - incident_date).days

    if days_ago < 0:
        # Future date — likely an error, but don't penalize
        return 20

    months_ago = days_ago / 30.44  # Average days per month

    if months_ago < 6:
        return 20
    elif months_ago < 12:
        return 15
    elif months_ago < 24:
        return 10
    elif months_ago < 36:
        return 3
    else:
        return 0


# =====================================================================
# DIMENSION 4: INSURANCE (max 15)
# Based on insurance status and detail fields.
# =====================================================================

def score_insurance(fields: Dict[str, Any]) -> int:
    """
    Score the insurance dimension (0-15).

    Ladder:
        known + claim#     = 15  (insurer name AND claim number)
        known, no details  = 10  (insurer name but no claim#)
        uninsured/UM       = 5   (uninsured motorist path)
        no info            = 0   (don't know / no data)
    """
    status = fields.get("other_insurance_status", "").lower().strip()
    insurer_name = fields.get("other_insurer_name", "").strip()
    claim_number = fields.get("other_claim_number", "").strip()

    # Best case: we have both name and claim number
    if insurer_name and claim_number:
        return 15

    # Have insurer name but no claim number
    if insurer_name or status == "yes_with_info":
        return 10

    # Uninsured motorist path — client has own UM coverage
    if status in ("no_uninsured", "uninsured"):
        um = fields.get("um_coverage", "").lower().strip()
        if um in ("yes", "true", "1"):
            return 5
        return 5  # Even without UM confirmation, they're pursuing UM path

    # Has own insurance info
    if fields.get("own_insurance_carrier", "").strip():
        return 5

    # No info at all
    return 0


# =====================================================================
# DIMENSION 5: COMPLETENESS (max 15)
# Based on how many essential fields are filled.
# =====================================================================

ESSENTIAL_FIELD_KEYS = [
    "case_type",
    "incident_date",
    "incident_state",
    "injury_status",
    "contact_email",
]


def score_completeness(
    fields: Dict[str, Any],
    essential_fields: List[str] = None,
) -> int:
    """
    Score the completeness dimension (0-15).

    Ladder:
        all essential filled   = 15
        1-2 missing            = 10
        3+ missing             = 5
        minimal (>half missing)= 0

    Args:
        fields: All lead fields.
        essential_fields: Custom essential fields list (from template).
            Falls back to ESSENTIAL_FIELD_KEYS if not provided.
    """
    essentials = essential_fields or ESSENTIAL_FIELD_KEYS
    total = len(essentials)
    if total == 0:
        return 15  # No essentials defined → full score

    filled = sum(
        1 for key in essentials
        if fields.get(key) is not None and fields.get(key) != ""
    )

    missing = total - filled

    if missing == 0:
        return 15
    elif missing <= 2:
        return 10
    elif filled > total / 2:
        return 5
    else:
        return 0
