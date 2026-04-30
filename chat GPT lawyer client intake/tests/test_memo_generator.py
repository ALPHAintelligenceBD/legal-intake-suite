"""
test_memo_generator.py - Memo Generator Tests
================================================
Tests all 11 memo sections, LLM mock, and fallback behavior.

Author: Privacce Labs
"""

import pytest
from app.scoring.engine import calculate_score
from app.memo.generator import generate_memo


@pytest.fixture
def qualified_memo(sample_qualified_fields):
    score = calculate_score(sample_qualified_fields)
    return generate_memo(
        lead_external_id="lead_abc123",
        all_fields=sample_qualified_fields,
        score_result=score,
        escalation_flags=[],
        transcript=[
            {"role": "assistant", "content": "Can you describe what happened?"},
            {"role": "user", "content": "I was rear-ended at a red light."},
        ],
        documents=[],
        missing_essentials=[],
        scheduling_link="https://calendly.com/testfirm/consult",
    )


@pytest.fixture
def borderline_memo(sample_borderline_fields):
    score = calculate_score(sample_borderline_fields)
    return generate_memo(
        lead_external_id="lead_def456",
        all_fields=sample_borderline_fields,
        score_result=score,
        escalation_flags=[],
        transcript=[],
        documents=[],
        missing_essentials=["treatment_type", "other_insurer_name"],
    )


@pytest.fixture
def escalated_memo(sample_qualified_fields):
    score = calculate_score(sample_qualified_fields)
    return generate_memo(
        lead_external_id="lead_esc789",
        all_fields=sample_qualified_fields,
        score_result=score,
        escalation_flags=[{
            "category": "HIGH_VALUE",
            "trigger_id": "surgery_clear_liability",
            "description": "Surgery + clear liability",
            "priority": 3,
        }],
        transcript=[],
        documents=[],
        missing_essentials=[],
    )


class TestMemoHeader:

    def test_header_has_lead_id(self, qualified_memo):
        assert qualified_memo["header"]["lead_id"] == "lead_abc123"

    def test_header_has_case_type(self, qualified_memo):
        assert qualified_memo["header"]["case_type"] == "auto_accident"

    def test_header_has_generated_at(self, qualified_memo):
        assert qualified_memo["header"]["generated_at"]

    def test_urgency_normal_no_escalation(self, qualified_memo):
        assert qualified_memo["header"]["urgency"] == "normal"

    def test_urgency_set_with_escalation(self, escalated_memo):
        assert escalated_memo["header"]["urgency"] in ("urgent", "critical")


class TestMemoScoreCard:

    def test_score_card_has_total(self, qualified_memo):
        assert qualified_memo["score_card"]["total"] >= 70

    def test_score_card_bucket_qualified(self, qualified_memo):
        assert qualified_memo["score_card"]["bucket"] == "qualified"

    def test_score_card_has_5_dimensions(self, qualified_memo):
        assert len(qualified_memo["score_card"]["dimensions"]) == 5

    def test_score_card_bucket_borderline(self, borderline_memo):
        assert borderline_memo["score_card"]["bucket"] == "borderline"


class TestMemoContact:

    def test_contact_email(self, qualified_memo):
        assert qualified_memo["contact"]["email"] == "qualified@example.com"


class TestMemoSummary:

    def test_summary_is_string(self, qualified_memo):
        assert isinstance(qualified_memo["summary"], str)

    def test_summary_not_empty(self, qualified_memo):
        assert len(qualified_memo["summary"]) > 20


class TestMemoKeyFacts:

    def test_key_facts_has_incident_date(self, qualified_memo):
        assert qualified_memo["key_facts"]["incident_date"] == "2026-01-15"

    def test_key_facts_auto_has_accident_type(self, qualified_memo):
        assert qualified_memo["key_facts"]["accident_type"] == "rear_end"


class TestMemoInjuryDetail:

    def test_injury_status(self, qualified_memo):
        assert qualified_memo["injury_detail"]["status"] == "yes"

    def test_treatment_type(self, qualified_memo):
        assert qualified_memo["injury_detail"]["treatment_type"] == "surgery"


class TestMemoValueDimensions:

    def test_has_5_dimensions(self, qualified_memo):
        assert len(qualified_memo["value_dimensions"]) == 5

    def test_ratings_in_range(self, qualified_memo):
        for dim in qualified_memo["value_dimensions"]:
            assert 1 <= dim["rating"] <= 5


class TestMemoMissingItems:

    def test_no_missing_for_qualified(self, qualified_memo):
        assert qualified_memo["missing_items"] == []

    def test_missing_items_listed(self, borderline_memo):
        assert "treatment_type" in borderline_memo["missing_items"]


class TestMemoEscalation:

    def test_no_flags_for_normal(self, qualified_memo):
        assert qualified_memo["escalation_flags"] == []

    def test_flags_present_when_escalated(self, escalated_memo):
        assert len(escalated_memo["escalation_flags"]) == 1
        assert escalated_memo["escalation_flags"][0]["category"] == "HIGH_VALUE"


class TestMemoTranscript:

    def test_transcript_preserved(self, qualified_memo):
        assert len(qualified_memo["transcript"]) == 2


class TestMemoSchedulingAndAction:

    def test_scheduling_link_present(self, qualified_memo):
        assert "calendly.com" in qualified_memo["scheduling_link"]

    def test_qualified_action_schedule(self, qualified_memo):
        assert "Schedule consult" in qualified_memo["recommended_next_action"]

    def test_borderline_action_followup(self, borderline_memo):
        assert "Follow up" in borderline_memo["recommended_next_action"]
