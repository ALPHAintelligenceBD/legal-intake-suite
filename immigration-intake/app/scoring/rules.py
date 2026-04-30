"""
rules.py - Deterministic Immigration Scoring Rules
=====================================================
Each dimension has a scoring function that returns 0-max_points.
NO LLM involved. Same inputs = same score. Always.

Scoring rubric (100 points total):
    Eligibility Strength:   0-25  (best pathway qualification status)
    Deadline Urgency:       0-25  (nearest deadline proximity)
    Complexity/Risk:        0-20  (inverted — deductions for risk factors)
    Documentation Readiness:0-15  (documents available)
    Completeness:           0-15  (essential fields filled)

Author: Privacce Labs
Version: 1.0.0
"""

from datetime import datetime, timezone
from typing import Dict, Any, List


# =====================================================================
# DIMENSION 1: ELIGIBILITY STRENGTH (max 25)
# Based on the best pathway's qualification_status from eligibility engine.
# =====================================================================

ELIGIBILITY_LADDER = {
    "eligible": 25,
    "likely_eligible": 20,
    "needs_review": 12,
    "needs_waiver": 8,
    "not_yet_eligible": 8,
    "ineligible": 0,
    "barred": 0,
}


def score_eligibility_strength(fields: Dict[str, Any]) -> int:
    """
    Score the eligibility strength dimension (0-25).

    Uses the best qualification_status from eligibility assessment results.
    If no eligibility data yet, falls back to basic field analysis.

    Ladder:
        eligible        = 25  (clear pathway)
        likely_eligible = 20  (probable pathway with minor issues)
        needs_review    = 12  (possible pathway, attorney must evaluate)
        needs_waiver    = 8   (pathway exists but waiver required)
        not_yet_eligible= 8   (not yet but approaching)
        ineligible      = 0   (no pathway found)
        barred          = 0   (legal bar to relief)
    """
    # Check for pre-computed eligibility status (set by eligibility engine)
    best_status = fields.get("__best_qualification_status", "")
    if best_status and best_status in ELIGIBILITY_LADDER:
        return ELIGIBILITY_LADDER[best_status]

    # Fallback: infer from available fields
    case_type = fields.get("case_type", "")

    # Family-based with immediate relative indicators
    if case_type == "family_based":
        petitioner = fields.get("petitioner_status", "")
        relationship = fields.get("relationship_type", "")
        if petitioner == "usc" and relationship in ("spouse", "child_under_21", "parent"):
            return 25  # Immediate relative — strong case
        elif petitioner:
            return 12  # Some info but not immediate relative
        return 0

    # Employment-based with sponsor
    if case_type == "employment_based":
        sponsorship = fields.get("employer_sponsorship", "")
        if sponsorship in ("yes_current", "yes_new", "self_petition"):
            return 20
        return 8

    # Asylum within 1-year deadline
    if case_type == "asylum_refugee":
        entry_date = fields.get("entry_date", "")
        if entry_date:
            try:
                ed = datetime.fromisoformat(entry_date.replace("Z", "+00:00"))
                if ed.tzinfo is None:
                    ed = ed.replace(tzinfo=timezone.utc)
                days = (datetime.now(timezone.utc) - ed).days
                if days <= 365:
                    return 20  # Within 1-year bar
                return 0  # Past 1-year bar
            except (ValueError, TypeError):
                pass
        return 8

    # Default
    return 8 if case_type else 0


# =====================================================================
# DIMENSION 2: DEADLINE URGENCY (max 25)
# Based on nearest deadline proximity.
# =====================================================================

def score_deadline_urgency(fields: Dict[str, Any]) -> int:
    """
    Score the deadline urgency dimension (0-25).

    Checks multiple date fields for nearest deadline.

    Ladder:
        <30 days  = 25  (critical urgency)
        <90 days  = 20  (high urgency)
        <180 days = 15  (moderate urgency)
        <1 year   = 10  (standard)
        no deadline= 5  (no known deadline)
        unknown   = 0   (dates unparseable or missing)
    """
    now = datetime.now(timezone.utc)
    nearest_days = None

    # Check all date fields that represent deadlines
    date_fields = [
        "status_expiration_date",   # Visa/EAD/status expiration
        "expiration_date",          # DACA/TPS expiration
        "hearing_date",             # Immigration court hearing
    ]

    for df in date_fields:
        date_str = fields.get(df, "")
        if not date_str:
            continue
        try:
            deadline = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            days_until = (deadline - now).days
            if nearest_days is None or days_until < nearest_days:
                nearest_days = days_until
        except (ValueError, TypeError):
            continue

    # Check asylum 1-year bar deadline
    entry_date_str = fields.get("entry_date", "")
    case_type = fields.get("case_type", "")
    if entry_date_str and case_type == "asylum_refugee":
        try:
            entry_date = datetime.fromisoformat(entry_date_str.replace("Z", "+00:00"))
            if entry_date.tzinfo is None:
                entry_date = entry_date.replace(tzinfo=timezone.utc)
            asylum_deadline = entry_date.replace(year=entry_date.year + 1)
            days_until_bar = (asylum_deadline - now).days
            if nearest_days is None or days_until_bar < nearest_days:
                nearest_days = days_until_bar
        except (ValueError, TypeError):
            pass

    if nearest_days is None:
        # No dates found at all
        has_any_date = any(fields.get(f) for f in date_fields + ["entry_date"])
        return 0 if not has_any_date else 5

    if nearest_days < 0:
        # Deadline has passed — still critical (may need emergency action)
        return 25
    elif nearest_days < 30:
        return 25
    elif nearest_days < 90:
        return 20
    elif nearest_days < 180:
        return 15
    elif nearest_days < 365:
        return 10
    else:
        return 5


# =====================================================================
# DIMENSION 3: COMPLEXITY / RISK (max 20, INVERTED)
# Starts at 20 and deducts for risk factors.
# Lower risk = higher score.
# =====================================================================

def score_complexity_risk(fields: Dict[str, Any]) -> int:
    """
    Score the complexity/risk dimension (0-20).

    INVERTED scoring: starts at 20 and deducts points for risk factors.
    A "clean" case with no complications scores 20.
    A case with multiple complications scores lower.

    Deductions:
        felony conviction        = -12
        misdemeanor conviction   = -5
        prior denial             = -5
        unlawful presence        = -3
        fraud concern            = -5
    Floor: 0
    """
    score = 20

    criminal = fields.get("criminal_history_status", "")
    if criminal == "felony":
        score -= 12
    elif criminal == "misdemeanor":
        score -= 5

    # Prior denial
    prior_filing_result = fields.get("prior_filing_result", "").lower()
    prior_asylum = fields.get("prior_asylum_filing", "")
    if "denied" in prior_filing_result or prior_asylum == "yes_denied":
        score -= 5

    # Unlawful presence indicators
    beneficiary_status = fields.get("beneficiary_status", "")
    if beneficiary_status in ("in_us_no_status", "in_us_overstay"):
        score -= 3

    entry_method = fields.get("entry_method", "")
    if entry_method == "ewi":
        score -= 3  # Only deduct once for unlawful presence, cap at -3

    # Ensure we don't double-deduct for unlawful presence
    # Re-add if both triggered
    if beneficiary_status in ("in_us_no_status", "in_us_overstay") and entry_method == "ewi":
        score += 3  # Undo double count

    return max(score, 0)


# =====================================================================
# DIMENSION 4: DOCUMENTATION READINESS (max 15)
# Based on available_documents checklist.
# =====================================================================

def score_documentation_readiness(fields: Dict[str, Any]) -> int:
    """
    Score the documentation readiness dimension (0-15).

    Ladder:
        5+ documents = 15  (well-prepared client)
        3-4 documents= 10  (moderately prepared)
        1-2 documents= 5   (some documents)
        0 documents  = 0   (no documents)
    """
    docs = fields.get("available_documents", "")

    if isinstance(docs, list):
        doc_list = docs
    elif isinstance(docs, str) and docs:
        # Could be comma-separated or JSON
        if docs.startswith("["):
            import json
            try:
                doc_list = json.loads(docs)
            except (json.JSONDecodeError, TypeError):
                doc_list = [d.strip() for d in docs.split(",") if d.strip()]
        else:
            doc_list = [d.strip() for d in docs.split(",") if d.strip()]
    else:
        doc_list = []

    # Remove "none" from count
    doc_list = [d for d in doc_list if d and d.lower() != "none"]
    count = len(doc_list)

    if count >= 5:
        return 15
    elif count >= 3:
        return 10
    elif count >= 1:
        return 5
    else:
        return 0


# =====================================================================
# DIMENSION 5: COMPLETENESS (max 15)
# Based on essential fields filled.
# =====================================================================

ESSENTIAL_FIELD_KEYS = [
    "case_type",
    "contact_email",
    "criminal_history_status",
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
        3+ missing but >half   = 5
        half or more missing   = 0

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
    elif filled == 0:
        return 0
    elif missing <= 2:
        return 10
    elif filled > total / 2:
        return 5
    else:
        return 0
