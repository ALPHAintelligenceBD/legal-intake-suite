"""
test_templates.py - Template Loading and Validation Tests
============================================================
Author: Privacce Labs
"""

import pytest
from app.templates.loader import (
    load_template, load_chat_pool, get_all_template_slugs,
    validate_template, get_template_for_case_type, clear_cache,
)


@pytest.fixture(autouse=True)
def _clear_template_cache():
    """Clear cache before each test."""
    clear_cache()
    yield
    clear_cache()


class TestTemplateLoading:

    def test_load_auto_accident(self):
        t = load_template("auto_accident")
        assert t["id"] == "auto_accident"
        assert t["practice_area"] == "personal_injury"
        assert len(t["steps"]) == 7  # step_1 + 2a-7a

    def test_load_slip_and_fall(self):
        t = load_template("slip_and_fall")
        assert t["id"] == "slip_and_fall"
        assert len(t["steps"]) == 8  # step_1 + 2b-8b

    def test_load_other_pi(self):
        t = load_template("other_pi")
        assert t["id"] == "other_pi"
        assert len(t["steps"]) == 5  # step_1 + 2c-5c

    def test_load_chat_pool(self):
        pool = load_chat_pool()
        assert pool["id"] == "pi_chat_pool"
        assert len(pool["questions"]) == 7
        assert pool["min_questions"] == 3
        assert pool["max_questions"] == 5

    def test_unknown_template_raises(self):
        with pytest.raises(ValueError, match="Unknown template"):
            load_template("immigration")

    def test_get_all_slugs(self):
        slugs = get_all_template_slugs()
        assert "auto_accident" in slugs
        assert "slip_and_fall" in slugs
        assert "other_pi" in slugs

    def test_get_template_for_case_type(self):
        assert get_template_for_case_type("auto_accident") == "auto_accident"
        assert get_template_for_case_type("slip_and_fall") == "slip_and_fall"
        with pytest.raises(ValueError):
            get_template_for_case_type("immigration")


class TestTemplateValidation:

    def test_valid_template_passes(self):
        t = load_template("auto_accident")
        errors = validate_template(t)
        assert errors == []

    def test_missing_required_keys(self):
        errors = validate_template({"id": "test"})
        assert any("steps" in e for e in errors)

    def test_all_step_ids_unique(self):
        for slug in get_all_template_slugs():
            t = load_template(slug)
            step_ids = [s["id"] for s in t["steps"]]
            assert len(step_ids) == len(set(step_ids)), f"Duplicate step IDs in {slug}"

    def test_routing_targets_valid(self):
        """All routing targets should point to valid steps or template references."""
        for slug in get_all_template_slugs():
            t = load_template(slug)
            step_ids = {s["id"] for s in t["steps"]}
            for step in t["steps"]:
                if "routing" in step:
                    for target in step["routing"]["routes"].values():
                        if target.startswith("__template:") or target == "__phase:chat":
                            continue
                        assert target in step_ids, \
                            f"Routing target '{target}' not found in {slug}"

    def test_essential_fields_defined(self):
        """Essential fields should be non-empty for every template."""
        for slug in get_all_template_slugs():
            t = load_template(slug)
            assert len(t["essential_fields"]) > 0, f"No essential_fields in {slug}"

    def test_chat_pool_always_include_valid(self):
        pool = load_chat_pool()
        question_ids = {q["id"] for q in pool["questions"]}
        for qid in pool["always_include"]:
            assert qid in question_ids, f"always_include '{qid}' not in questions"
        assert pool["always_last"] in question_ids
