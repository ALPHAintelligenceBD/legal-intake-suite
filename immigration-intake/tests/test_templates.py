"""
test_templates.py - Template Loading & Validation Tests
=========================================================
Verify all 7 templates load, validate, and have correct structure.
"""

import json
import pytest
from app.templates.loader import (
    load_template, load_chat_pool, get_template_for_case_type,
    init_templates, clear_cache,
)
from app.db.connection import get_db


ALL_CASE_TYPES = [
    "family_based", "employment_based", "asylum_refugee",
    "naturalization", "daca_tps", "removal_defense", "other_immigration",
]


@pytest.fixture(autouse=True)
def _clear_template_cache():
    clear_cache()
    yield
    clear_cache()


class TestTemplateLoading:

    @pytest.mark.parametrize("case_type", ALL_CASE_TYPES)
    def test_template_loads(self, case_type):
        """Each case type template loads without error."""
        template_id = get_template_for_case_type(case_type)
        template = load_template(template_id)
        assert template is not None
        assert "steps" in template

    @pytest.mark.parametrize("case_type", ALL_CASE_TYPES)
    def test_template_has_steps(self, case_type):
        """Each template has at least 2 steps."""
        template = load_template(get_template_for_case_type(case_type))
        assert len(template["steps"]) >= 2

    @pytest.mark.parametrize("case_type", ALL_CASE_TYPES)
    def test_template_has_essential_fields(self, case_type):
        """Each template defines essential_fields."""
        template = load_template(get_template_for_case_type(case_type))
        assert "essential_fields" in template
        assert len(template["essential_fields"]) >= 2

    @pytest.mark.parametrize("case_type", ALL_CASE_TYPES)
    def test_step_1_is_case_type_selector(self, case_type):
        """First step is always the shared case type selector."""
        template = load_template(get_template_for_case_type(case_type))
        step_1 = template["steps"][0]
        assert step_1["id"] == "step_1"

    @pytest.mark.parametrize("case_type", ALL_CASE_TYPES)
    def test_last_step_transitions_to_chat(self, case_type):
        """Last step transitions to chat phase via 'next' field."""
        template = load_template(get_template_for_case_type(case_type))
        last_step = template["steps"][-1]
        # Templates use "next": "__phase:chat" for the final step
        next_target = last_step.get("next", "")
        has_chat = next_target.startswith("__phase:")
        assert has_chat, f"Last step of {case_type} doesn't route to chat"

    def test_all_templates_share_step_1(self):
        """All templates share the same step_1 structure."""
        steps_1 = []
        for ct in ALL_CASE_TYPES:
            template = load_template(get_template_for_case_type(ct))
            steps_1.append(template["steps"][0])
        # All step_1s should have the same field key
        field_keys = [s["fields"][0]["key"] for s in steps_1]
        assert len(set(field_keys)) == 1  # All the same


class TestChatPool:

    def test_chat_pool_loads(self):
        """Chat pool loads without error."""
        pool = load_chat_pool()
        assert pool is not None
        assert "questions" in pool

    def test_chat_pool_has_9_questions(self):
        """Chat pool has 9 questions (A through I)."""
        pool = load_chat_pool()
        assert len(pool["questions"]) == 9

    def test_chat_pool_question_ids(self):
        """Questions have IDs A through I."""
        pool = load_chat_pool()
        ids = [q["id"] for q in pool["questions"]]
        assert ids == ["A", "B", "C", "D", "E", "F", "G", "H", "I"]

    def test_always_include_questions(self):
        """always_include has at least 5 questions."""
        pool = load_chat_pool()
        assert len(pool["always_include"]) >= 5

    def test_chat_pool_min_max(self):
        """min_questions and max_questions are set."""
        pool = load_chat_pool()
        assert pool["min_questions"] >= 3
        assert pool["max_questions"] >= pool["min_questions"]

    def test_each_question_has_required_fields(self):
        """Each question has id, question_text, response_type, extract_fields."""
        pool = load_chat_pool()
        for q in pool["questions"]:
            assert "id" in q, f"Question missing id"
            assert "question_text" in q, f"Question {q.get('id')} missing question_text"
            assert "response_type" in q, f"Question {q.get('id')} missing response_type"
            assert "extract_fields" in q, f"Question {q.get('id')} missing extract_fields"

    def test_criminal_history_is_buttons(self):
        """Question C (criminal history) uses buttons."""
        pool = load_chat_pool()
        q_c = next(q for q in pool["questions"] if q["id"] == "C")
        assert q_c["response_type"] == "buttons"
        assert len(q_c.get("options", [])) >= 4

    def test_documents_is_checkboxes(self):
        """Question G (documents) uses checkboxes."""
        pool = load_chat_pool()
        q_g = next(q for q in pool["questions"] if q["id"] == "G")
        assert q_g["response_type"] == "checkboxes"
        assert len(q_g.get("options", [])) >= 8

    def test_language_is_buttons(self):
        """Question H (language) uses buttons."""
        pool = load_chat_pool()
        q_h = next(q for q in pool["questions"] if q["id"] == "H")
        assert q_h["response_type"] == "buttons"


class TestTemplateRouting:

    def test_step_1_routes_to_all_case_types(self):
        """Step 1 routing dict covers all 7 case types."""
        template = load_template("family_based")
        step_1 = template["steps"][0]
        routing = step_1.get("routing", {})
        routes = routing.get("routes", {})
        targets = list(routes.values())
        # Should have __template: directives for cross-template routing
        template_targets = [t for t in targets if "__template:" in t]
        assert len(template_targets) >= 5  # At least 5 cross-template routes

    def test_get_template_for_unknown_case_type(self):
        """Unknown case type falls back to other_immigration."""
        result = get_template_for_case_type("unknown_type")
        assert result == "other_immigration"


class TestTemplateRegistration:

    def test_init_templates(self, db_path):
        """Templates register in the database."""
        with get_db(db_path) as conn:
            init_templates(conn)
            count = conn.execute("SELECT COUNT(*) FROM templates").fetchone()[0]
        assert count == 7

    def test_init_templates_idempotent(self, db_path):
        """Running init_templates twice doesn't duplicate."""
        with get_db(db_path) as conn:
            init_templates(conn)
            init_templates(conn)
            count = conn.execute("SELECT COUNT(*) FROM templates").fetchone()[0]
        assert count == 7
