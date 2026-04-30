"""
test_eligibility.py - Eligibility Pre-Screening Tests
========================================================
Every pathway for every case type, criminal history cross-cutting.
"""

import pytest
from app.eligibility.engine import assess_eligibility
from app.eligibility.rules import (
    assess_family_based, assess_employment_based, assess_asylum,
    assess_naturalization, assess_daca_tps, assess_removal_defense,
)


class TestFamilyBased:

    def test_usc_spouse_immediate_relative(self):
        fields = {"petitioner_status": "usc", "relationship_type": "spouse",
                   "beneficiary_status": "in_us_with_visa", "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "immediate_relative" for r in results)
        assert any(r.qualification_status == "eligible" for r in results)

    def test_usc_parent_immediate_relative(self):
        fields = {"petitioner_status": "usc", "relationship_type": "parent",
                   "beneficiary_status": "abroad", "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "immediate_relative" for r in results)

    def test_usc_child_under_21_immediate(self):
        fields = {"petitioner_status": "usc", "relationship_type": "child_under_21",
                   "beneficiary_status": "abroad", "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "immediate_relative" for r in results)

    def test_lpr_spouse_preference_category(self):
        fields = {"petitioner_status": "lpr", "relationship_type": "spouse",
                   "beneficiary_status": "abroad", "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "preference_category" for r in results)

    def test_usc_sibling_preference_category(self):
        fields = {"petitioner_status": "usc", "relationship_type": "sibling",
                   "beneficiary_status": "abroad", "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "preference_category" for r in results)

    def test_ewi_needs_waiver(self):
        fields = {"petitioner_status": "usc", "relationship_type": "spouse",
                   "beneficiary_status": "undocumented", "entry_method": "ewi",
                   "criminal_history_status": "no"}
        results = assess_family_based(fields)
        assert any(r.pathway == "needs_waiver" for r in results)

    def test_felony_adds_bar_note(self):
        fields = {"petitioner_status": "usc", "relationship_type": "spouse",
                   "beneficiary_status": "in_us_with_visa", "criminal_history_status": "felony"}
        results = assess_family_based(fields)
        assert any("criminal" in r.notes.lower() or "bar" in r.notes.lower() for r in results)


class TestEmploymentBased:

    def test_h1b_with_sponsor_eligible(self):
        fields = {"visa_type": "h1b", "employer_sponsorship": "yes_current",
                   "education_level": "bachelors", "criminal_history_status": "no"}
        results = assess_employment_based(fields)
        assert any(r.qualification_status in ("eligible", "likely_eligible") for r in results)

    def test_no_sponsor_needs_review(self):
        fields = {"visa_type": "h1b", "employer_sponsorship": "no",
                   "education_level": "bachelors", "criminal_history_status": "no"}
        results = assess_employment_based(fields)
        assert any(r.qualification_status == "needs_review" for r in results)

    def test_eb1_self_petition(self):
        fields = {"visa_type": "eb1", "employer_sponsorship": "self_petition",
                   "education_level": "doctorate", "criminal_history_status": "no"}
        results = assess_employment_based(fields)
        assert len(results) >= 1

    def test_india_eb2_backlog_noted(self):
        fields = {"visa_type": "eb2", "employer_sponsorship": "yes_current",
                   "education_level": "masters", "country_of_birth": "India",
                   "criminal_history_status": "no"}
        results = assess_employment_based(fields)
        assert any("backlog" in r.notes.lower() for r in results)


class TestAsylum:

    def test_within_one_year_eligible(self):
        fields = {"entry_date": "2025-09-01", "country_of_origin": "Venezuela",
                   "persecution_basis": "political_opinion", "prior_asylum_filing": "no",
                   "criminal_history_status": "no"}
        results = assess_asylum(fields)
        assert any(r.qualification_status in ("eligible", "likely_eligible") for r in results)

    def test_past_one_year_barred(self):
        fields = {"entry_date": "2024-01-01", "country_of_origin": "Venezuela",
                   "persecution_basis": "political_opinion", "prior_asylum_filing": "no",
                   "criminal_history_status": "no"}
        results = assess_asylum(fields)
        has_barred = any(r.pathway == "barred" or r.qualification_status == "ineligible" for r in results)
        has_alternative = any("withholding" in r.notes.lower() or "cat" in r.notes.lower() for r in results)
        assert has_barred or has_alternative

    def test_valid_persecution_basis(self):
        for basis in ["race", "religion", "nationality", "political_opinion", "particular_social_group"]:
            fields = {"entry_date": "2025-09-01", "persecution_basis": basis,
                       "country_of_origin": "Test", "criminal_history_status": "no"}
            results = assess_asylum(fields)
            assert len(results) >= 1

    def test_felony_noted(self):
        fields = {"entry_date": "2025-09-01", "country_of_origin": "Venezuela",
                   "persecution_basis": "political_opinion", "criminal_history_status": "felony"}
        results = assess_asylum(fields)
        assert any("criminal" in r.notes.lower() or "bar" in r.notes.lower() for r in results)


class TestNaturalization:

    def test_5_year_track_eligible(self):
        fields = {"lpr_since_date": "2019-01-01", "married_to_usc": "no",
                   "continuous_residence": "yes", "criminal_history_status": "no"}
        results = assess_naturalization(fields)
        assert any(r.qualification_status in ("eligible", "likely_eligible") for r in results)

    def test_3_year_track_married_to_usc(self):
        fields = {"lpr_since_date": "2022-06-01", "married_to_usc": "yes",
                   "continuous_residence": "yes", "criminal_history_status": "no"}
        results = assess_naturalization(fields)
        assert len(results) >= 1

    def test_not_yet_eligible_insufficient_time(self):
        fields = {"lpr_since_date": "2025-01-01", "married_to_usc": "no",
                   "continuous_residence": "yes", "criminal_history_status": "no"}
        results = assess_naturalization(fields)
        assert any(r.qualification_status in ("not_yet_eligible", "needs_review") for r in results)


class TestDacaTps:

    def test_active_daca_eligible(self):
        fields = {"program_type": "daca", "current_program_status": "active",
                   "continuous_presence": "yes", "criminal_history_status": "no"}
        results = assess_daca_tps(fields)
        assert any(r.qualification_status in ("eligible", "likely_eligible") for r in results)

    def test_expired_daca_needs_review(self):
        fields = {"program_type": "daca", "current_program_status": "expired",
                   "continuous_presence": "yes", "criminal_history_status": "no"}
        results = assess_daca_tps(fields)
        assert any(r.qualification_status in ("needs_review", "eligible") for r in results)

    def test_felony_bars_daca(self):
        fields = {"program_type": "daca", "current_program_status": "active",
                   "criminal_history_status": "felony"}
        results = assess_daca_tps(fields)
        assert any("bar" in r.notes.lower() or "criminal" in r.notes.lower()
                    or r.qualification_status == "ineligible" for r in results)


class TestRemovalDefense:

    def test_10_plus_years_cancellation(self):
        fields = {"proceedings_status": "hearing_scheduled", "time_in_us": "10_plus_years",
                   "detention_status": "not_detained", "criminal_history_status": "no"}
        results = assess_removal_defense(fields)
        assert len(results) >= 1

    def test_detained_noted(self):
        fields = {"proceedings_status": "nta_received", "time_in_us": "5_to_10_years",
                   "detention_status": "detained", "criminal_history_status": "no"}
        # Note: 5_to_10_years is accepted alongside 5_to_10yr
        results = assess_removal_defense(fields)
        assert any("detention" in r.notes.lower() or "detained" in r.notes.lower()
                    for r in results)


class TestDispatcher:

    def test_dispatch_family_based(self):
        results = assess_eligibility("family_based", {
            "petitioner_status": "usc", "relationship_type": "spouse",
            "criminal_history_status": "no",
        })
        assert len(results) >= 1
        assert all(r.case_type == "family_based" for r in results)

    def test_dispatch_unknown_case_type(self):
        results = assess_eligibility("unknown_type", {})
        assert len(results) >= 1
        assert any(r.qualification_status == "needs_review" for r in results)

    def test_dispatch_all_case_types(self):
        for ct in ["family_based", "employment_based", "asylum_refugee",
                    "naturalization", "daca_tps", "removal_defense", "other_immigration"]:
            results = assess_eligibility(ct, {"criminal_history_status": "no"})
            assert isinstance(results, list)
            assert len(results) >= 1
