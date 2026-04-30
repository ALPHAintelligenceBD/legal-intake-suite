"""
test_question_selector.py - Question Selection Tests
=======================================================
"""

import pytest
from app.engine.question_selector import select_questions
from app.templates.loader import load_chat_pool, load_template, clear_cache


@pytest.fixture(autouse=True)
def _clear():
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def chat_pool():
    return load_chat_pool()


@pytest.fixture
def family_template():
    return load_template("family_based")


class TestQuestionSelection:

    def test_selects_at_least_min_questions(self, chat_pool, family_template):
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        assert len(selected) >= chat_pool["min_questions"]

    def test_selects_at_most_max_questions(self, chat_pool, family_template):
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        assert len(selected) <= chat_pool["max_questions"]

    def test_always_include_questions_present(self, chat_pool, family_template):
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        selected_ids = [q["id"] for q in selected]
        for q_id in chat_pool["always_include"]:
            assert q_id in selected_ids, f"Always-include question {q_id} missing"

    def test_question_I_is_last(self, chat_pool, family_template):
        """Question I (open narrative) should always be last."""
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        if selected:
            assert selected[-1]["id"] == "I"

    def test_conditional_question_included_when_matching(self, chat_pool, family_template):
        """Question E (family in US) included for family_based."""
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        selected_ids = [q["id"] for q in selected]
        # E has condition on family_based, removal_defense, other_immigration
        assert "E" in selected_ids

    def test_conditional_question_excluded_when_not_matching(self, chat_pool):
        """Question F (employment) excluded for asylum."""
        template = load_template("asylum_refugee")
        fields = {"case_type": "asylum_refugee"}
        selected = select_questions(chat_pool, fields, template)
        selected_ids = [q["id"] for q in selected]
        assert "F" not in selected_ids

    def test_employment_includes_question_F(self, chat_pool):
        """Question F included for employment_based."""
        template = load_template("employment_based")
        fields = {"case_type": "employment_based"}
        selected = select_questions(chat_pool, fields, template)
        selected_ids = [q["id"] for q in selected]
        assert "F" in selected_ids

    def test_selected_questions_have_required_fields(self, chat_pool, family_template):
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        for q in selected:
            assert "id" in q
            assert "question_text" in q
            assert "response_type" in q

    def test_no_duplicate_questions(self, chat_pool, family_template):
        fields = {"case_type": "family_based"}
        selected = select_questions(chat_pool, fields, family_template)
        ids = [q["id"] for q in selected]
        assert len(ids) == len(set(ids))
