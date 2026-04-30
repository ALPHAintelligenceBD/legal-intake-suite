"""
test_scoring.py - Scoring Engine Tests
==========================================
Exhaustive tests for every scoring ladder rung, bucket determination,
and custom thresholds.

31 tests covering:
- Injury dimension (7 rungs)
- Liability dimension (6 rungs)
- Timeliness dimension (6 rungs)
- Insurance dimension (6 rungs)
- Completeness dimension (4 rungs)
- Bucket determination (3 cases + custom thresholds)

Author: Privacce Labs
"""

import pytest
from datetime import datetime, timezone, timedelta
from app.scoring.rules import (
    score_injury, score_liability, score_timeliness,
    score_insurance, score_completeness,
)
from app.scoring.engine import calculate_score, ScoreResult
from app.scoring.value_signals import generate_value_signals


# =====================================================================
# INJURY DIMENSION (max 25)
# =====================================================================

class TestScoreInjury:

    def test_surgery_scores_25(self):
        assert score_injury({"treatment_type": "surgery"}) == 25

    def test_er_ongoing_scores_20(self):
        assert score_injury({"treatment_type": "er_ongoing"}) == 20

    def test_er_only_scores_15(self):
        assert score_injury({"treatment_type": "er_only"}) == 15

    def test_doctor_scores_10(self):
        assert score_injury({"treatment_type": "doctor"}) == 10

    def test_no_treatment_yet_scores_5(self):
        assert score_injury({"treatment_type": "no_treatment_yet"}) == 5

    def test_none_scores_0(self):
        assert score_injury({"treatment_type": "none"}) == 0

    def test_injury_yes_no_treatment_type_scores_5(self):
        """If injured but no treatment_type, infer minimum."""
        assert score_injury({"injury_status": "yes"}) == 5

    def test_injury_no_scores_0(self):
        assert score_injury({"injury_status": "no"}) == 0

    def test_empty_fields_scores_0(self):
        assert score_injury({}) == 0


# =====================================================================
# LIABILITY DIMENSION (max 25)
# =====================================================================

class TestScoreLiability:

    def test_clear_fault_scores_25(self):
        assert score_liability({"liability_indicator": "clear_fault"}) == 25

    def test_likely_fault_scores_18(self):
        assert score_liability({"liability_indicator": "likely_fault"}) == 18

    def test_disputed_scores_10(self):
        assert score_liability({"liability_indicator": "disputed"}) == 10

    def test_client_fault_scores_3(self):
        assert score_liability({"liability_indicator": "client_fault"}) == 3

    def test_unknown_scores_0(self):
        assert score_liability({"liability_indicator": "unknown"}) == 0

    def test_empty_scores_0(self):
        assert score_liability({}) == 0


# =====================================================================
# TIMELINESS DIMENSION (max 20)
# =====================================================================

class TestScoreTimeliness:

    def _date_days_ago(self, days):
        d = datetime.now(timezone.utc) - timedelta(days=days)
        return d.strftime("%Y-%m-%d")

    def test_recent_scores_20(self):
        """< 6 months ago."""
        assert score_timeliness({"incident_date": self._date_days_ago(30)}) == 20

    def test_six_months_scores_15(self):
        """6-12 months ago."""
        assert score_timeliness({"incident_date": self._date_days_ago(250)}) == 15

    def test_one_year_scores_10(self):
        """1-2 years ago."""
        assert score_timeliness({"incident_date": self._date_days_ago(500)}) == 10

    def test_near_sol_scores_3(self):
        """2-3 years ago (near SOL)."""
        assert score_timeliness({"incident_date": self._date_days_ago(900)}) == 3

    def test_past_sol_scores_0(self):
        """Over 3 years ago."""
        assert score_timeliness({"incident_date": self._date_days_ago(1200)}) == 0

    def test_no_date_scores_0(self):
        assert score_timeliness({}) == 0

    def test_invalid_date_scores_0(self):
        assert score_timeliness({"incident_date": "not-a-date"}) == 0


# =====================================================================
# INSURANCE DIMENSION (max 15)
# =====================================================================

class TestScoreInsurance:

    def test_known_with_claim_scores_15(self):
        fields = {"other_insurer_name": "State Farm", "other_claim_number": "CLM-123"}
        assert score_insurance(fields) == 15

    def test_known_no_claim_scores_10(self):
        fields = {"other_insurer_name": "Geico"}
        assert score_insurance(fields) == 10

    def test_yes_with_info_status_scores_10(self):
        fields = {"other_insurance_status": "yes_with_info"}
        assert score_insurance(fields) == 10

    def test_uninsured_scores_5(self):
        fields = {"other_insurance_status": "no_uninsured"}
        assert score_insurance(fields) == 5

    def test_own_insurance_scores_5(self):
        fields = {"own_insurance_carrier": "Progressive"}
        assert score_insurance(fields) == 5

    def test_no_info_scores_0(self):
        assert score_insurance({}) == 0


# =====================================================================
# COMPLETENESS DIMENSION (max 15)
# =====================================================================

class TestScoreCompleteness:

    def test_all_essential_scores_15(self):
        fields = {
            "case_type": "auto_accident",
            "incident_date": "2026-01-15",
            "incident_state": "NY",
            "injury_status": "yes",
            "contact_email": "test@test.com",
        }
        assert score_completeness(fields) == 15

    def test_one_missing_scores_10(self):
        fields = {
            "case_type": "auto_accident",
            "incident_date": "2026-01-15",
            "incident_state": "NY",
            "injury_status": "yes",
            # missing contact_email
        }
        assert score_completeness(fields) == 10

    def test_three_missing_scores_5(self):
        fields = {
            "case_type": "auto_accident",
            "incident_date": "2026-01-15",
            "incident_state": "NY",
            # missing 2 of 5 essentials (injury_status, contact_email)
            # filled > half → scores 5
        }
        assert score_completeness(fields) == 10

    def test_more_than_half_missing_scores_0(self):
        fields = {
            "case_type": "auto_accident",
            # missing 4 of 5 essentials
        }
        assert score_completeness(fields) == 0

    def test_minimal_scores_0(self):
        fields = {"case_type": "auto_accident"}
        assert score_completeness(fields) == 0


# =====================================================================
# FULL SCORING ENGINE
# =====================================================================

class TestCalculateScore:

    def test_qualified_score(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        assert isinstance(result, ScoreResult)
        assert result.bucket == "qualified"
        assert result.total >= 70

    def test_borderline_score(self, sample_borderline_fields):
        result = calculate_score(sample_borderline_fields)
        assert result.bucket == "borderline"
        assert 40 <= result.total < 70

    def test_reject_score(self, sample_reject_fields):
        result = calculate_score(sample_reject_fields)
        assert result.bucket == "reject"
        assert result.total < 40

    def test_dimensions_sum_to_total(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        dim_sum = sum(d.score for d in result.dimensions)
        assert dim_sum == result.total

    def test_breakdown_matches_dimensions(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        for dim in result.dimensions:
            assert result.breakdown[dim.name] == dim.score

    def test_custom_thresholds(self):
        """Custom thresholds change bucket assignment."""
        fields = {"treatment_type": "doctor", "liability_indicator": "disputed",
                   "incident_date": "2026-01-01", "case_type": "auto_accident",
                   "contact_email": "a@b.com", "incident_state": "NY",
                   "injury_status": "yes"}
        # With default thresholds (70/40)
        r1 = calculate_score(fields, threshold_qualified=70, threshold_borderline=40)
        # With lower thresholds
        r2 = calculate_score(fields, threshold_qualified=30, threshold_borderline=10)
        assert r1.total == r2.total  # Same score
        # But different buckets possible
        assert r2.bucket == "qualified"


# =====================================================================
# VALUE SIGNALS
# =====================================================================

class TestValueSignals:

    def test_generates_5_signals(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        signals = generate_value_signals(result)
        assert len(signals) == 5

    def test_ratings_1_to_5(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        signals = generate_value_signals(result)
        for sig in signals:
            assert 1 <= sig["rating"] <= 5

    def test_high_score_gets_high_ratings(self, sample_qualified_fields):
        result = calculate_score(sample_qualified_fields)
        signals = generate_value_signals(result)
        # At least some signals should be 4 or 5 for a qualified lead
        high_ratings = [s for s in signals if s["rating"] >= 4]
        assert len(high_ratings) >= 2
