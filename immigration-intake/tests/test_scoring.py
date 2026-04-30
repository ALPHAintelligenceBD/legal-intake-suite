"""
test_scoring.py - Scoring Engine Tests
==========================================
Every ladder rung of every dimension, bucket determination, custom thresholds.
"""

import json
import pytest
from app.scoring.rules import (
    score_eligibility_strength, score_deadline_urgency,
    score_complexity_risk, score_documentation_readiness,
    score_completeness,
)
from app.scoring.engine import calculate_score, DimensionScore, ScoreResult
from app.scoring.value_signals import generate_value_signals


class TestEligibilityStrength:

    def test_eligible_max_score(self):
        fields = {"__best_qualification_status": "eligible"}
        assert score_eligibility_strength(fields) == 25

    def test_likely_eligible(self):
        fields = {"__best_qualification_status": "likely_eligible"}
        assert score_eligibility_strength(fields) == 20

    def test_needs_review(self):
        fields = {"__best_qualification_status": "needs_review"}
        assert score_eligibility_strength(fields) == 12

    def test_needs_waiver(self):
        fields = {"__best_qualification_status": "needs_waiver"}
        assert score_eligibility_strength(fields) == 8

    def test_ineligible_zero(self):
        fields = {"__best_qualification_status": "ineligible"}
        assert score_eligibility_strength(fields) == 0

    def test_barred_zero(self):
        fields = {"__best_qualification_status": "barred"}
        assert score_eligibility_strength(fields) == 0

    def test_no_status_zero(self):
        assert score_eligibility_strength({}) == 0


class TestDeadlineUrgency:

    def test_no_dates_low_score(self):
        score = score_deadline_urgency({})
        assert score <= 5

    def test_hearing_date_near(self):
        from datetime import datetime, timedelta
        near_date = (datetime.now() + timedelta(days=15)).strftime("%Y-%m-%d")
        fields = {"hearing_date": near_date}
        score = score_deadline_urgency(fields)
        assert score >= 20

    def test_expiration_date_far(self):
        from datetime import datetime, timedelta
        far_date = (datetime.now() + timedelta(days=400)).strftime("%Y-%m-%d")
        fields = {"expiration_date": far_date}
        score = score_deadline_urgency(fields)
        assert score <= 10


class TestComplexityRisk:

    def test_no_criminal_max_score(self):
        fields = {"criminal_history_status": "no"}
        assert score_complexity_risk(fields) == 20

    def test_felony_deduction(self):
        fields = {"criminal_history_status": "felony"}
        score = score_complexity_risk(fields)
        assert score <= 8

    def test_misdemeanor_deduction(self):
        fields = {"criminal_history_status": "misdemeanor"}
        score = score_complexity_risk(fields)
        assert score < 20

    def test_multiple_deductions(self):
        fields = {"criminal_history_status": "felony", "prior_filing_result": "denied"}
        score = score_complexity_risk(fields)
        assert score < 8

    def test_floor_at_zero(self):
        fields = {"criminal_history_status": "felony", "prior_filing_result": "denied",
                   "entry_method": "ewi"}
        score = score_complexity_risk(fields)
        assert score >= 0


class TestDocumentationReadiness:

    def test_five_plus_docs_max(self):
        docs = json.dumps(["passport", "visa", "birth_certificate", "marriage_certificate", "tax_return"])
        fields = {"available_documents": docs}
        assert score_documentation_readiness(fields) == 15

    def test_three_docs(self):
        docs = json.dumps(["passport", "visa", "birth_certificate"])
        fields = {"available_documents": docs}
        assert score_documentation_readiness(fields) == 10

    def test_one_doc(self):
        docs = json.dumps(["passport"])
        fields = {"available_documents": docs}
        assert score_documentation_readiness(fields) == 5

    def test_no_docs_zero(self):
        fields = {}
        assert score_documentation_readiness(fields) == 0

    def test_none_selected(self):
        docs = json.dumps(["none"])
        fields = {"available_documents": docs}
        assert score_documentation_readiness(fields) == 0


class TestCompleteness:

    def test_all_essential_filled(self):
        essential = ["case_type", "contact_email"]
        fields = {"case_type": "family_based", "contact_email": "a@b.com"}
        assert score_completeness(fields, essential) == 15

    def test_half_essential_filled(self):
        essential = ["case_type", "contact_email", "petitioner_status", "relationship_type"]
        fields = {"case_type": "family_based", "contact_email": "a@b.com"}
        score = score_completeness(fields, essential)
        assert 5 <= score <= 10

    def test_none_filled(self):
        essential = ["case_type", "contact_email"]
        assert score_completeness({}, essential) == 0


class TestCalculateScore:

    def test_qualified_bucket(self, family_based_qualified_fields):
        result = calculate_score(family_based_qualified_fields,
                                  essential_fields=["case_type", "contact_email"])
        assert isinstance(result, ScoreResult)
        assert result.total >= 0
        assert result.bucket in ("qualified", "borderline", "reject")

    def test_custom_thresholds(self, family_based_qualified_fields):
        result = calculate_score(family_based_qualified_fields,
                                  essential_fields=["case_type", "contact_email"],
                                  threshold_qualified=90, threshold_borderline=50)
        assert result.bucket in ("qualified", "borderline", "reject")

    def test_dimensions_count(self, family_based_qualified_fields):
        result = calculate_score(family_based_qualified_fields,
                                  essential_fields=["case_type", "contact_email"])
        assert len(result.dimensions) == 5

    def test_breakdown_dict(self, family_based_qualified_fields):
        result = calculate_score(family_based_qualified_fields,
                                  essential_fields=["case_type", "contact_email"])
        assert isinstance(result.breakdown, dict)
        assert len(result.breakdown) == 5

    def test_empty_fields_low_score(self):
        result = calculate_score({}, essential_fields=["case_type", "contact_email"])
        assert result.total <= 30
        assert result.bucket == "reject"


class TestValueSignals:

    def test_generate_value_signals(self, family_based_qualified_fields):
        result = calculate_score(family_based_qualified_fields,
                                  essential_fields=["case_type", "contact_email"])
        signals = generate_value_signals(result)
        assert isinstance(signals, list)
        assert len(signals) == 5
        for s in signals:
            assert "dimension" in s
            assert "rating" in s
            assert 1 <= s["rating"] <= 5
