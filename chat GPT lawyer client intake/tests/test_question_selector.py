"""
test_question_selector.py - Question Selection Tests
========================================================
Tests that the right questions are selected based on lead data gaps.

Author: Privacce Labs
"""

import pytest
from app.engine.question_selector import select_questions, should_skip_question, reorder_questions
from app.templates.loader import load_chat_pool, clear_cache


@pytest.fixture(autouse=True)
def _clear():
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def pool():
    return load_chat_pool()


class TestAlwaysInclude:

    def test_always_includes_A_B_E_G(self, pool):
        """Questions A, B, E, G should always be selected."""
        questions = select_questions(pool, {})
        qids = [q["id"] for q in questions]
        assert "A" in qids
        assert "B" in qids
        assert "E" in qids
        assert "G" in qids

    def test_G_always_last(self, pool):
        """Question G should always be the last question."""
        questions = select_questions(pool, {})
        assert questions[-1]["id"] == "G"

    def test_min_3_questions(self, pool):
        """Should select at least 3 questions."""
        questions = select_questions(pool, {})
        assert len(questions) >= 3

    def test_max_5_questions(self, pool):
        """Should select at most 5 questions."""
        # With minimal fields, many questions should be selected
        questions = select_questions(pool, {})
        assert len(questions) <= 5


class TestConditionalQuestions:

    def test_skips_insurance_question_if_already_known(self, pool):
        """Question C should be skipped if insurance info is already present."""
        fields = {
            "other_insurer_name": "State Farm",
            "other_claim_number": "CLM-123",
            "accident_type": "rear_end",
        }
        questions = select_questions(pool, fields)
        qids = [q["id"] for q in questions]
        assert "C" not in qids

    def test_includes_own_insurance_for_hit_and_run(self, pool):
        """Question D should be included for hit-and-run cases."""
        fields = {"accident_type": "hit_and_run"}
        questions = select_questions(pool, fields)
        qids = [q["id"] for q in questions]
        assert "D" in qids

    def test_includes_own_insurance_if_uninsured(self, pool):
        """Question D should be included if other driver is uninsured."""
        fields = {
            "accident_type": "rear_end",
            "other_insurance_status": "no_uninsured",
        }
        questions = select_questions(pool, fields)
        qids = [q["id"] for q in questions]
        assert "D" in qids

    def test_excludes_D_for_normal_insured_case(self, pool):
        """Question D should NOT be included for normal insured cases."""
        fields = {
            "accident_type": "rear_end",
            "other_insurance_status": "yes_with_info",
        }
        questions = select_questions(pool, fields)
        qids = [q["id"] for q in questions]
        assert "D" not in qids


class TestOrdering:

    def test_question_ordering_by_priority(self, pool):
        """Questions should be ordered by priority (except G which is last)."""
        questions = select_questions(pool, {"accident_type": "hit_and_run"})
        # Remove G (always last)
        non_g = [q for q in questions if q["id"] != "G"]
        priorities = [q.get("order_priority", 50) for q in non_g]
        assert priorities == sorted(priorities)


class TestSkipLogic:

    def test_should_skip_with_all_fields_present(self):
        q = {"skip_if_fields_present": ["a", "b"]}
        assert should_skip_question(q, {"a": "val", "b": "val"}) is True

    def test_should_not_skip_with_missing_field(self):
        q = {"skip_if_fields_present": ["a", "b"]}
        assert should_skip_question(q, {"a": "val"}) is False

    def test_should_not_skip_no_skip_fields(self):
        q = {"key": "test"}
        assert should_skip_question(q, {"a": "val"}) is False


class TestReorder:

    def test_reorder_puts_G_last(self):
        questions = [
            {"id": "G", "order_priority": 99},
            {"id": "A", "order_priority": 1},
            {"id": "B", "order_priority": 2},
        ]
        result = reorder_questions(questions, "G")
        assert result[-1]["id"] == "G"
        assert result[0]["id"] == "A"
