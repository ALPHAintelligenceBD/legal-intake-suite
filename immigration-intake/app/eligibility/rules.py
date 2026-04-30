"""
rules.py - Immigration Eligibility Assessment Rules
=====================================================
One function per case type. Each takes all lead fields and returns
a list of EligibilityResult objects.

Every function is simple if/elif chains. No nested complexity.
Each branch has a comment explaining the immigration law basis.

No LLM. Pure deterministic logic. Easily auditable.

Author: Privacce Labs
Version: 1.0.0
"""

from typing import List, Dict, Any
from datetime import datetime, timezone, timedelta


def _make_result(case_type, pathway, status, factors, notes):
    """Helper to avoid circular import — creates result dict that engine.py wraps."""
    from app.eligibility.engine import EligibilityResult
    return EligibilityResult(
        case_type=case_type,
        pathway=pathway,
        qualification_status=status,
        factors=factors,
        notes=notes,
    )


def _has_criminal_bar(fields: Dict[str, Any]) -> bool:
    """Check if criminal history creates a potential bar."""
    status = fields.get("criminal_history_status", "")
    return status in ("felony",)


def _has_criminal_concern(fields: Dict[str, Any]) -> bool:
    """Check if criminal history needs review but isn't an automatic bar."""
    status = fields.get("criminal_history_status", "")
    return status in ("misdemeanor", "arrests_only")


# =========================================================================
# FAMILY-BASED
# =========================================================================

def assess_family_based(fields: Dict[str, Any]) -> List:
    """
    Family-based immigration pathway assessment.

    Key rules:
    - USC petitioner + spouse/child-under-21/parent = Immediate Relative (no visa wait)
    - LPR petitioner + spouse = F2A preference category (visa wait)
    - Beneficiary entered without inspection = needs I-601A waiver
    - Felony criminal history = potential bar
    """
    results = []
    petitioner = fields.get("petitioner_status", "")
    relationship = fields.get("relationship_type", "")
    beneficiary = fields.get("beneficiary_status", "")
    entry_method = fields.get("entry_method", "")

    # INA 201(b) — Immediate relatives of USC: spouse, children under 21, parents
    if petitioner == "usc" and relationship in ("spouse", "child_under_21", "parent"):
        # Check for entry without inspection — requires I-601A waiver
        if entry_method == "ewi" or beneficiary == "in_us_no_status":
            results.append(_make_result(
                "family_based", "needs_waiver", "likely_eligible",
                {"petitioner": petitioner, "relationship": relationship,
                 "entry_method": entry_method, "requires": "I-601A waiver"},
                "Immediate relative but entered without inspection. "
                "May need I-601A provisional unlawful presence waiver.",
            ))
        else:
            results.append(_make_result(
                "family_based", "immediate_relative", "eligible",
                {"petitioner": petitioner, "relationship": relationship},
                "Qualifies as immediate relative of USC. No visa number wait.",
            ))

    # INA 203(a) — Preference categories
    elif petitioner == "usc" and relationship in ("child_over_21", "married_child", "sibling"):
        results.append(_make_result(
            "family_based", "preference_category", "eligible",
            {"petitioner": petitioner, "relationship": relationship,
             "category": _get_preference_category(petitioner, relationship)},
            f"Preference category: {_get_preference_category(petitioner, relationship)}. "
            f"Subject to visa bulletin wait times.",
        ))

    elif petitioner == "lpr":
        # LPR can only petition for spouse and unmarried children
        if relationship in ("spouse", "child_under_21", "child_over_21"):
            results.append(_make_result(
                "family_based", "preference_category", "eligible",
                {"petitioner": petitioner, "relationship": relationship,
                 "category": _get_preference_category(petitioner, relationship)},
                f"Preference category: {_get_preference_category(petitioner, relationship)}. "
                f"Subject to visa bulletin wait times.",
            ))
        elif relationship in ("married_child", "parent", "sibling"):
            # LPR cannot petition for married children, parents, or siblings
            results.append(_make_result(
                "family_based", "ineligible", "ineligible",
                {"petitioner": petitioner, "relationship": relationship},
                "LPR cannot petition for this relationship category. "
                "Petitioner would need to naturalize first.",
            ))

    # Fallback for missing data
    if not results:
        results.append(_make_result(
            "family_based", "needs_review", "needs_review",
            {"petitioner": petitioner, "relationship": relationship},
            "Insufficient information to determine pathway.",
        ))

    # Check criminal bars across all results
    if _has_criminal_bar(fields):
        for r in results:
            r.factors["criminal_bar_concern"] = True
            r.notes += " Criminal history (felony) may create a bar to admission."
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"

    return results


def _get_preference_category(petitioner: str, relationship: str) -> str:
    """Map petitioner + relationship to INA preference category."""
    if petitioner == "usc":
        if relationship == "child_over_21":
            return "F1 (Unmarried sons/daughters of USC)"
        elif relationship == "married_child":
            return "F3 (Married sons/daughters of USC)"
        elif relationship == "sibling":
            return "F4 (Brothers/sisters of USC)"
    elif petitioner == "lpr":
        if relationship in ("spouse", "child_under_21"):
            return "F2A (Spouses/children of LPR)"
        elif relationship == "child_over_21":
            return "F2B (Unmarried sons/daughters of LPR)"
    return "Unknown"


# =========================================================================
# EMPLOYMENT-BASED
# =========================================================================

def assess_employment_based(fields: Dict[str, Any]) -> List:
    """
    Employment-based immigration pathway assessment.

    Key rules:
    - Has employer sponsor + valid visa type = eligible
    - Self-petition (EB-1A, O-1, NIW) = eligible without sponsor
    - Country of birth India/China for EB-2/EB-3 = backlogged
    - No sponsor and not self-petition eligible = needs review
    """
    results = []
    visa_type = fields.get("visa_type", "")
    sponsorship = fields.get("employer_sponsorship", "")
    country = fields.get("country_of_birth", "").lower()
    education = fields.get("education_level", "")

    # Self-petition types — no employer sponsor needed
    if visa_type in ("eb1", "o1") or sponsorship == "self_petition":
        results.append(_make_result(
            "employment_based", "eligible", "eligible",
            {"visa_type": visa_type, "sponsorship": sponsorship},
            f"Self-petition pathway ({visa_type.upper()}). No employer sponsor required.",
        ))

    # Has employer sponsor
    elif sponsorship in ("yes_current", "yes_new"):
        # Check for visa bulletin backlog
        if visa_type in ("eb2", "eb3") and country in ("india", "china"):
            results.append(_make_result(
                "employment_based", "eligible", "likely_eligible",
                {"visa_type": visa_type, "country": country,
                 "backlog_concern": True},
                f"Eligible for {visa_type.upper()} but country of birth ({country}) "
                f"has significant visa bulletin backlog.",
            ))
        else:
            results.append(_make_result(
                "employment_based", "eligible", "eligible",
                {"visa_type": visa_type, "sponsorship": sponsorship},
                f"Employer-sponsored {visa_type.upper()} pathway.",
            ))

    # No sponsor
    elif sponsorship == "no":
        # Check if they might qualify for self-petition
        if education in ("doctorate", "professional") and visa_type in ("eb1", "eb2"):
            results.append(_make_result(
                "employment_based", "needs_review", "needs_review",
                {"visa_type": visa_type, "education": education},
                "No current sponsor but advanced degree may qualify for "
                "EB-2 NIW (National Interest Waiver) self-petition.",
            ))
        else:
            results.append(_make_result(
                "employment_based", "needs_review", "needs_review",
                {"visa_type": visa_type, "sponsorship": sponsorship},
                "No employer sponsor. Need to find sponsoring employer "
                "or explore self-petition options.",
            ))

    if not results:
        results.append(_make_result(
            "employment_based", "needs_review", "needs_review",
            {"visa_type": visa_type}, "Insufficient information.",
        ))

    if _has_criminal_bar(fields):
        for r in results:
            r.factors["criminal_bar_concern"] = True
            r.notes += " Criminal history (felony) may affect eligibility."
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"

    return results


# =========================================================================
# ASYLUM / REFUGEE
# =========================================================================

def assess_asylum(fields: Dict[str, Any]) -> List:
    """
    Asylum eligibility assessment.

    Key rules:
    - INA 208(a)(2)(B): Must file within 1 year of last arrival (with exceptions)
    - Valid persecution basis on protected ground = eligible
    - Prior denial = may still qualify for withholding or CAT
    - Felony conviction = potential bar (particularly aggravated felony)
    """
    results = []
    entry_date_str = fields.get("entry_date", "")
    persecution_basis = fields.get("persecution_basis", "")
    prior_filing = fields.get("prior_asylum_filing", "")

    # Check 1-year filing deadline — INA 208(a)(2)(B)
    one_year_bar = False
    if entry_date_str:
        try:
            entry_date = datetime.fromisoformat(entry_date_str.replace("Z", "+00:00"))
            if entry_date.tzinfo is None:
                entry_date = entry_date.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            days_since_entry = (now - entry_date).days
            one_year_bar = days_since_entry > 365
        except (ValueError, TypeError):
            pass

    if one_year_bar:
        # Barred from asylum but may still qualify for withholding/CAT
        results.append(_make_result(
            "asylum_refugee", "barred", "ineligible",
            {"reason": "one_year_bar", "entry_date": entry_date_str},
            "More than 1 year since last entry. Barred from affirmative asylum "
            "under INA 208(a)(2)(B) unless extraordinary/changed circumstances exception applies.",
        ))
        # But withholding of removal and CAT are still available
        results.append(_make_result(
            "asylum_refugee", "eligible", "needs_review",
            {"alternative": "withholding_or_cat"},
            "May still qualify for withholding of removal (INA 241(b)(3)) "
            "or Convention Against Torture (CAT) protection. Higher burden of proof.",
        ))
    elif persecution_basis and persecution_basis != "not_sure":
        # Within 1 year and has a basis — likely eligible
        results.append(_make_result(
            "asylum_refugee", "eligible", "eligible",
            {"persecution_basis": persecution_basis, "within_one_year": True},
            f"Within 1-year filing deadline with {persecution_basis} as protected ground. "
            f"Eligible to file affirmative asylum application (I-589).",
        ))
    else:
        results.append(_make_result(
            "asylum_refugee", "needs_review", "needs_review",
            {"persecution_basis": persecution_basis},
            "Need more information about persecution basis and timing.",
        ))

    # Prior denial adjustments
    if prior_filing == "yes_denied":
        for r in results:
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"
            r.factors["prior_denial"] = True
            r.notes += " Prior asylum denial on record — must show changed circumstances."

    # Criminal bars
    if _has_criminal_bar(fields):
        for r in results:
            r.factors["criminal_bar_concern"] = True
            r.notes += (" Felony conviction may constitute an aggravated felony bar "
                         "to asylum under INA 208(b)(2)(B)(i).")
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"

    return results


# =========================================================================
# NATURALIZATION
# =========================================================================

def assess_naturalization(fields: Dict[str, Any]) -> List:
    """
    Naturalization eligibility assessment.

    Key rules:
    - INA 316(a): LPR for 5+ years (or 3 years if married to USC — INA 319)
    - Good moral character required
    - Continuous residence and physical presence
    - Felony within 5 years = bar to good moral character
    """
    results = []
    lpr_date_str = fields.get("lpr_since_date", "")
    married_to_usc = fields.get("married_to_usc", "")
    criminal = fields.get("criminal_history_status", "")
    residence = fields.get("continuous_residence", "")

    # Determine required years — INA 319 (3yr) vs INA 316 (5yr)
    required_years = 3 if married_to_usc == "yes" else 5
    track = "3-year (married to USC)" if married_to_usc == "yes" else "5-year"

    # Check LPR duration
    if lpr_date_str:
        try:
            lpr_date = datetime.fromisoformat(lpr_date_str.replace("Z", "+00:00"))
            if lpr_date.tzinfo is None:
                lpr_date = lpr_date.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            years_as_lpr = (now - lpr_date).days / 365.25
        except (ValueError, TypeError):
            years_as_lpr = None
    else:
        years_as_lpr = None

    if years_as_lpr is not None:
        if years_as_lpr >= required_years:
            results.append(_make_result(
                "naturalization", "eligible", "eligible",
                {"years_as_lpr": round(years_as_lpr, 1), "required_years": required_years,
                 "track": track},
                f"LPR for {round(years_as_lpr, 1)} years (requirement: {required_years}). "
                f"On {track} track.",
            ))
        else:
            remaining = round(required_years - years_as_lpr, 1)
            results.append(_make_result(
                "naturalization", "not_yet_eligible", "needs_review",
                {"years_as_lpr": round(years_as_lpr, 1), "required_years": required_years,
                 "years_remaining": remaining},
                f"LPR for {round(years_as_lpr, 1)} years. Need {remaining} more year(s) "
                f"to meet {track} requirement. Can file up to 90 days early.",
            ))
    else:
        results.append(_make_result(
            "naturalization", "needs_review", "needs_review",
            {}, "LPR date not provided — cannot determine eligibility timing.",
        ))

    # Continuous residence concern
    if residence == "trip_over_6mo":
        for r in results:
            r.factors["residence_break"] = True
            r.notes += (" Trip over 6 months may break continuous residence. "
                         "Over 1 year = presumption of broken residence.")
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"

    # Criminal history — good moral character assessment
    if criminal == "felony":
        for r in results:
            r.factors["criminal_bar_concern"] = True
            r.qualification_status = "needs_review"
            r.notes += " Felony conviction may bar good moral character finding."
    elif criminal == "misdemeanor":
        for r in results:
            r.factors["criminal_concern"] = True
            r.notes += " Misdemeanor on record — needs review for good moral character."

    return results


# =========================================================================
# DACA / TPS
# =========================================================================

def assess_daca_tps(fields: Dict[str, Any]) -> List:
    """
    DACA/TPS eligibility assessment.

    Key rules:
    - DACA: Must have been continuously present, no felony/significant misdemeanor
    - TPS: Must have been continuously present since designated date
    - Active status = renewal eligible
    - Expired = may still be able to renew if within window
    """
    results = []
    program = fields.get("program_type", "")
    status = fields.get("current_program_status", "")
    presence = fields.get("continuous_presence", "")
    criminal = fields.get("criminal_history_status", "")
    expiration = fields.get("expiration_date", "")

    if program == "daca":
        if status == "active":
            results.append(_make_result(
                "daca_tps", "eligible", "eligible",
                {"program": "DACA", "status": "active"},
                "Current DACA status is active. Eligible for renewal.",
            ))
        elif status == "expired":
            results.append(_make_result(
                "daca_tps", "needs_review", "needs_review",
                {"program": "DACA", "status": "expired"},
                "DACA has expired. May be able to renew depending on current DACA policy "
                "and filing window.",
            ))
        elif status == "initial":
            results.append(_make_result(
                "daca_tps", "needs_review", "needs_review",
                {"program": "DACA", "status": "initial"},
                "First-time DACA applicant. Eligibility depends on current DACA policy "
                "and whether initial applications are being accepted.",
            ))
        elif status == "denied":
            results.append(_make_result(
                "daca_tps", "needs_review", "needs_review",
                {"program": "DACA", "status": "denied"},
                "Previously denied. Need to review denial reason and whether reapplication is possible.",
            ))

        # DACA criminal bars — felony or significant misdemeanor
        if criminal == "felony":
            for r in results:
                r.qualification_status = "ineligible"
                r.factors["criminal_bar"] = True
                r.notes += " Felony conviction is a bar to DACA."
        elif criminal == "misdemeanor":
            for r in results:
                r.factors["criminal_concern"] = True
                r.notes += (" Misdemeanor conviction — need to determine if it qualifies as "
                             "'significant misdemeanor' under DACA guidelines.")

    elif program == "tps":
        if status == "active":
            results.append(_make_result(
                "daca_tps", "eligible", "eligible",
                {"program": "TPS", "status": "active"},
                "Current TPS status is active. Eligible for re-registration "
                "during next re-registration period.",
            ))
        elif status in ("expired", "initial"):
            results.append(_make_result(
                "daca_tps", "needs_review", "needs_review",
                {"program": "TPS", "status": status},
                f"TPS status: {status}. Need to check TPS designation for country "
                f"and current registration period.",
            ))

        if criminal == "felony":
            for r in results:
                r.qualification_status = "ineligible"
                r.factors["criminal_bar"] = True
                r.notes += " Felony conviction is a bar to TPS."

    # Presence concern
    if presence == "left_without_permission":
        for r in results:
            r.factors["presence_break"] = True
            r.notes += " Departure without advance parole may break continuous presence requirement."
            if r.qualification_status == "eligible":
                r.qualification_status = "needs_review"

    if not results:
        results.append(_make_result(
            "daca_tps", "needs_review", "needs_review",
            {"program": program}, "Insufficient information for assessment.",
        ))

    return results


# =========================================================================
# REMOVAL DEFENSE
# =========================================================================

def assess_removal_defense(fields: Dict[str, Any]) -> List:
    """
    Removal defense eligibility assessment.

    Key rules:
    - 10+ years continuous presence + good moral character = cancellation of removal
      for non-LPR (INA 240A(b))
    - LPR with 5+ years LPR and 7+ years continuous residence = LPR cancellation
      (INA 240A(a))
    - Asylum/withholding/CAT may be available as defensive relief
    - In absentia order = can file motion to reopen
    """
    results = []
    proceedings = fields.get("proceedings_status", "")
    detention = fields.get("detention_status", "")
    time_in_us = fields.get("time_in_us", "")
    criminal = fields.get("criminal_history_status", "")

    # Cancellation of removal for non-LPR — INA 240A(b)
    if time_in_us in ("over_10yr", "10_plus_years") and criminal not in ("felony",):
        results.append(_make_result(
            "removal_defense", "eligible", "likely_eligible",
            {"relief": "cancellation_non_lpr", "time_in_us": time_in_us},
            "10+ years continuous presence and no felony. May qualify for "
            "cancellation of removal for non-LPR (INA 240A(b)). Must show "
            "exceptional and extremely unusual hardship to qualifying relative.",
        ))
    elif time_in_us in ("5_to_10yr", "5_to_10_years"):
        results.append(_make_result(
            "removal_defense", "needs_review", "needs_review",
            {"relief": "possible_cancellation", "time_in_us": time_in_us},
            "5-10 years in U.S. May be approaching eligibility for cancellation. "
            "Need to evaluate exact dates and other relief options.",
        ))
    else:
        results.append(_make_result(
            "removal_defense", "needs_review", "needs_review",
            {"time_in_us": time_in_us},
            "Less than 5 years in U.S. Cancellation likely not available. "
            "Need to explore voluntary departure, asylum, or other relief.",
        ))

    # In absentia order — motion to reopen
    if proceedings == "in_absentia_order":
        results.append(_make_result(
            "removal_defense", "needs_review", "needs_review",
            {"relief": "motion_to_reopen", "proceedings": proceedings},
            "In absentia removal order. May file motion to reopen if can show "
            "lack of proper notice or exceptional circumstances.",
        ))

    # Note detention status
    if detention == "detained":
        for r in results:
            r.factors["detained"] = True
            r.notes += " Client is currently detained. Immediate legal representation needed."

    # Criminal bars for cancellation
    if criminal == "felony":
        for r in results:
            if r.factors.get("relief") == "cancellation_non_lpr":
                r.qualification_status = "ineligible"
                r.notes += " Felony conviction bars cancellation of removal."
            r.factors["criminal_bar_concern"] = True

    return results


# =========================================================================
# OTHER IMMIGRATION
# =========================================================================

def assess_other(fields: Dict[str, Any]) -> List:
    """
    Catch-all assessment for other immigration matters.
    Always returns needs_review since we can't assess without more info.
    """
    return [_make_result(
        "other_immigration", "needs_review", "needs_review",
        {"matter_description": fields.get("matter_description", ""),
         "current_status": fields.get("current_status", "")},
        "Other immigration matter — requires attorney review to determine "
        "applicable pathways and eligibility.",
    )]
