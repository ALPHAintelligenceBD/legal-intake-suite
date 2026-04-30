"""
engine.py - Eligibility Assessment Dispatcher
===============================================
Routes case type to the correct eligibility assessment function.
Returns a list of EligibilityResult because one client may have
multiple possible pathways.

No LLM. Pure deterministic logic.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from typing import List, Dict, Any
from dataclasses import dataclass, field

from app.eligibility.rules import (
    assess_family_based,
    assess_employment_based,
    assess_asylum,
    assess_naturalization,
    assess_daca_tps,
    assess_removal_defense,
    assess_other,
)

logger = logging.getLogger("EligibilityEngine")


@dataclass
class EligibilityResult:
    """One pathway assessment for a lead."""
    case_type: str
    pathway: str                    # EligibilityPathway enum value
    qualification_status: str       # "eligible", "likely_eligible", "needs_review", "ineligible"
    factors: Dict[str, Any] = field(default_factory=dict)
    notes: str = ""


# Dispatcher map
_ASSESSORS = {
    "family_based": assess_family_based,
    "employment_based": assess_employment_based,
    "asylum_refugee": assess_asylum,
    "naturalization": assess_naturalization,
    "daca_tps": assess_daca_tps,
    "removal_defense": assess_removal_defense,
    "other_immigration": assess_other,
}


def assess_eligibility(
    case_type: str,
    all_fields: Dict[str, Any],
) -> List[EligibilityResult]:
    """
    Assess immigration eligibility pathways for a lead.

    Args:
        case_type: The immigration case type (e.g., 'family_based')
        all_fields: All collected lead fields

    Returns:
        List of EligibilityResult (one per pathway identified)
    """
    assessor = _ASSESSORS.get(case_type)
    if assessor is None:
        logger.warning(f"No eligibility assessor for case_type: {case_type}")
        return [EligibilityResult(
            case_type=case_type,
            pathway="needs_review",
            qualification_status="needs_review",
            factors={},
            notes=f"No assessment rules defined for case type: {case_type}",
        )]

    results = assessor(all_fields)
    logger.info(
        f"Eligibility assessed for {case_type}: "
        f"{len(results)} pathway(s) — "
        f"{[r.qualification_status for r in results]}"
    )
    return results
