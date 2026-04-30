"""
test_memo_generator.py - Memo Generator Tests
=================================================
All 13 sections, eligibility/enrichment sections included.
"""

import json
import pytest
from app.memo.generator import generate_memo
from app.memo.summary_writer import write_summary
from app.scoring.engine import calculate_score


@pytest.fixture
def score_result(family_based_qualified_fields):
    return calculate_score(
        family_based_qualified_fields,
        essential_fields=["case_type", "contact_email"],
    )


class TestMemoGeneration:

    def test_memo_has_all_13_sections(self, family_based_qualified_fields, score_result):
        memo = generate_memo(
            lead_external_id="lead_test123",
            all_fields=family_based_qualified_fields,
            score_result=score_result,
            escalation_flags=[],
        )
        for section in ["header", "score_card", "contact", "summary", "key_facts",
                         "immigration_detail", "value_dimensions", "missing_items",
                         "documents", "escalation_flags", "transcript",
                         "eligibility_assessment", "enrichment_intelligence"]:
            assert section in memo, f"Missing section: {section}"

    def test_header_section(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["header"]["lead_id"] == "lead_test123"
        assert memo["header"]["case_type"] == "family_based"
        assert "generated_at" in memo["header"]

    def test_score_card_section(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["score_card"]["total"] == score_result.total
        assert memo["score_card"]["bucket"] == score_result.bucket
        assert len(memo["score_card"]["dimensions"]) == 5

    def test_contact_section(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["contact"]["email"] == "client@example.com"

    def test_summary_is_string(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert isinstance(memo["summary"], str)
        assert len(memo["summary"]) > 20

    def test_key_facts_family_based(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["key_facts"]["petitioner_status"] == "usc"
        assert memo["key_facts"]["relationship_type"] == "spouse"

    def test_immigration_detail_section(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert "criminal_history_status" in memo["immigration_detail"]

    def test_escalation_flags_section(self, family_based_qualified_fields, score_result):
        flags = [{"category": "DETENTION", "trigger_id": "client_detained",
                   "description": "Client detained", "priority": 5}]
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, flags)
        assert len(memo["escalation_flags"]) == 1
        assert memo["header"]["urgency"] == "critical"

    def test_eligibility_section_empty(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["eligibility_assessment"] == []

    def test_enrichment_section_not_run(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [])
        assert memo["enrichment_intelligence"]["status"] == "not_run"

    def test_recommended_action_qualified(self, family_based_qualified_fields, score_result):
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [],
                              scheduling_link="https://calendly.com/test")
        if score_result.bucket == "qualified":
            assert "Schedule" in memo["recommended_next_action"]

    def test_transcript_section(self, family_based_qualified_fields, score_result):
        transcript = [{"role": "assistant", "content": "Hello"},
                       {"role": "user", "content": "Hi"}]
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [], transcript=transcript)
        assert len(memo["transcript"]) == 2

    def test_documents_section(self, family_based_qualified_fields, score_result):
        docs = [{"original_filename": "passport.pdf", "doc_type_guess": "passport",
                  "summary": "Passport document"}]
        memo = generate_memo("lead_test123", family_based_qualified_fields,
                              score_result, [], documents=docs)
        assert len(memo["documents"]) == 1


class TestSummaryWriter:

    def test_write_summary_returns_string(self, family_based_qualified_fields):
        result = write_summary(family_based_qualified_fields, "family_based", 75, "qualified")
        assert isinstance(result, str)
        assert len(result) > 20

    def test_fallback_summary_includes_case_type(self, family_based_qualified_fields):
        # Test the template fallback directly (LLM returns generic placeholder)
        from app.memo.summary_writer import _build_template_summary
        result = _build_template_summary(family_based_qualified_fields, "family_based", 75, "qualified")
        assert "family" in result.lower()

    def test_summary_for_asylum(self, asylum_fields):
        result = write_summary(asylum_fields, "asylum_refugee", 60, "borderline")
        assert isinstance(result, str)
        assert len(result) > 20
