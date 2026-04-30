"""
test_state_machine.py - State Machine Unit Tests
===================================================
Tests all form paths, conditional branching, chat transitions,
and completion tracking.

Author: Privacce Labs
"""

import pytest
from app.engine.state_machine import IntakeStateMachine, StepResult
from app.templates.loader import load_template, load_chat_pool, clear_cache


@pytest.fixture(autouse=True)
def _clear():
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def auto_sm():
    """State machine for auto accident template."""
    return IntakeStateMachine(load_template("auto_accident"), load_chat_pool())


@pytest.fixture
def sf_sm():
    """State machine for slip & fall template."""
    return IntakeStateMachine(load_template("slip_and_fall"), load_chat_pool())


@pytest.fixture
def other_sm():
    """State machine for other PI template."""
    return IntakeStateMachine(load_template("other_pi"), load_chat_pool())


class TestInitialStep:

    def test_initial_step_returns_step_1(self, auto_sm):
        result = auto_sm.get_initial_step()
        assert result.action == "show_step"
        assert result.step_id == "step_1"

    def test_initial_step_has_case_type_field(self, auto_sm):
        result = auto_sm.get_initial_step()
        fields = result.step_definition["fields"]
        assert fields[0]["key"] == "case_type"


class TestAutoAccidentPath:

    def test_step1_to_step2a(self, auto_sm):
        """Selecting auto_accident routes to step_2a."""
        result = auto_sm.advance_form(
            "step_1",
            {"case_type": "auto_accident"},
            {"case_type": "auto_accident"},
        )
        assert result.action == "show_step"
        assert result.step_id == "step_2a"

    def test_full_auto_path(self, auto_sm):
        """Walk through the entire auto accident form path."""
        fields = {"case_type": "auto_accident"}

        # Step 1 → 2a
        r = auto_sm.advance_form("step_1", fields, fields)
        assert r.step_id == "step_2a"

        # Step 2a → 3a
        fields["accident_type"] = "rear_end"
        r = auto_sm.advance_form("step_2a", fields, fields)
        assert r.step_id == "step_3a"

        # Step 3a → 4a
        fields["incident_date"] = "2026-01-15"
        r = auto_sm.advance_form("step_3a", fields, fields)
        assert r.step_id == "step_4a"

        # Step 4a → 5a
        fields["incident_state"] = "NY"
        r = auto_sm.advance_form("step_4a", fields, fields)
        assert r.step_id == "step_5a"

        # Step 5a → 6a
        fields["injury_status"] = "yes"
        r = auto_sm.advance_form("step_5a", fields, fields)
        assert r.step_id == "step_6a"

        # Step 6a → 7a
        fields["other_insurance_status"] = "yes_with_info"
        r = auto_sm.advance_form("step_6a", fields, fields)
        assert r.step_id == "step_7a"

        # Step 7a → chat
        fields["contact_email"] = "test@test.com"
        r = auto_sm.advance_form("step_7a", fields, fields)
        assert r.action == "start_chat"


class TestSlipAndFallPath:

    def test_step1_routing_to_slip_and_fall(self, auto_sm):
        """Selecting slip_and_fall routes to slip_and_fall template."""
        result = auto_sm.advance_form(
            "step_1",
            {"case_type": "slip_and_fall"},
            {"case_type": "slip_and_fall"},
        )
        assert result.action == "switch_template"
        assert result.metadata["target_template"] == "slip_and_fall"

    def test_full_slip_fall_path(self, sf_sm):
        """Walk through the entire slip & fall form path."""
        fields = {"case_type": "slip_and_fall"}

        # Step 1 → 2b
        r = sf_sm.advance_form("step_1", fields, fields)
        assert r.step_id == "step_2b"

        # Step 2b → 3b
        fields["location_type"] = "store"
        r = sf_sm.advance_form("step_2b", fields, fields)
        assert r.step_id == "step_3b"

        # Step 3b → 4b
        fields["business_name"] = "Walmart"
        r = sf_sm.advance_form("step_3b", fields, fields)
        assert r.step_id == "step_4b"

        # Step 4b → 5b
        fields["incident_date"] = "2026-02-01"
        r = sf_sm.advance_form("step_4b", fields, fields)
        assert r.step_id == "step_5b"

        # Step 5b → 6b
        fields["incident_state"] = "CA"
        r = sf_sm.advance_form("step_5b", fields, fields)
        assert r.step_id == "step_6b"

        # Step 6b → 7b
        fields["injury_status"] = "yes"
        r = sf_sm.advance_form("step_6b", fields, fields)
        assert r.step_id == "step_7b"

        # Step 7b → 8b
        fields["reported_to_property"] = "yes_incident_report"
        r = sf_sm.advance_form("step_7b", fields, fields)
        assert r.step_id == "step_8b"

        # Step 8b → chat
        fields["contact_email"] = "test@test.com"
        r = sf_sm.advance_form("step_8b", fields, fields)
        assert r.action == "start_chat"


class TestOtherPIPath:

    def test_full_other_pi_path(self, other_sm):
        """Walk through the entire other PI form path."""
        fields = {"case_type": "other_pi"}

        # Step 1 → 2c
        r = other_sm.advance_form("step_1", fields, fields)
        assert r.step_id == "step_2c"

        # Step 2c → 3c
        fields["description"] = "Dog bite"
        r = other_sm.advance_form("step_2c", fields, fields)
        assert r.step_id == "step_3c"

        # Step 3c → 4c
        fields["incident_date"] = "2026-02-10"
        r = other_sm.advance_form("step_3c", fields, fields)
        assert r.step_id == "step_4c"

        # Step 4c → 5c
        fields["injury_status"] = "yes"
        r = other_sm.advance_form("step_4c", fields, fields)
        assert r.step_id == "step_5c"

        # Step 5c → chat
        fields["contact_email"] = "test@test.com"
        r = other_sm.advance_form("step_5c", fields, fields)
        assert r.action == "start_chat"


class TestConditions:

    def test_evaluate_eq(self, auto_sm):
        assert auto_sm.evaluate_condition(
            {"field": "x", "op": "eq", "value": "a"}, {"x": "a"}
        ) is True
        assert auto_sm.evaluate_condition(
            {"field": "x", "op": "eq", "value": "a"}, {"x": "b"}
        ) is False

    def test_evaluate_neq(self, auto_sm):
        assert auto_sm.evaluate_condition(
            {"field": "x", "op": "neq", "value": "a"}, {"x": "b"}
        ) is True

    def test_evaluate_in(self, auto_sm):
        assert auto_sm.evaluate_condition(
            {"field": "x", "op": "in", "value": ["a", "b"]}, {"x": "a"}
        ) is True
        assert auto_sm.evaluate_condition(
            {"field": "x", "op": "in", "value": ["a", "b"]}, {"x": "c"}
        ) is False

    def test_evaluate_and(self, auto_sm):
        cond = {
            "op": "and",
            "conditions": [
                {"field": "a", "op": "eq", "value": "1"},
                {"field": "b", "op": "eq", "value": "2"},
            ]
        }
        assert auto_sm.evaluate_condition(cond, {"a": "1", "b": "2"}) is True
        assert auto_sm.evaluate_condition(cond, {"a": "1", "b": "3"}) is False

    def test_evaluate_or(self, auto_sm):
        cond = {
            "op": "or",
            "conditions": [
                {"field": "a", "op": "eq", "value": "1"},
                {"field": "b", "op": "eq", "value": "2"},
            ]
        }
        assert auto_sm.evaluate_condition(cond, {"a": "1", "b": "9"}) is True
        assert auto_sm.evaluate_condition(cond, {"a": "9", "b": "9"}) is False


class TestCompletionAndMissing:

    def test_completion_form_start(self, auto_sm):
        pct = auto_sm.get_completion_percentage("form", "step_1", [], 0)
        # Step 1 of 7 = ~8.5% of 60% = ~8
        assert 0 < pct <= 15

    def test_completion_form_middle(self, auto_sm):
        pct = auto_sm.get_completion_percentage("form", "step_5a", [], 0)
        assert 20 < pct < 60

    def test_completion_chat_half(self, auto_sm):
        pct = auto_sm.get_completion_percentage("chat", None, ["A", "B"], 4)
        assert 60 < pct < 100

    def test_completion_chat_done(self, auto_sm):
        pct = auto_sm.get_completion_percentage("chat", None, ["A", "B", "E", "G"], 4)
        assert pct == 100

    def test_missing_essentials(self, auto_sm):
        fields = {"case_type": "auto_accident", "contact_email": "test@test.com"}
        missing = auto_sm.get_missing_essentials(fields)
        assert "accident_type" in missing
        assert "incident_state" in missing
        assert "injury_status" in missing
        assert "case_type" not in missing
        assert "contact_email" not in missing

    def test_no_missing_when_complete(self, auto_sm):
        fields = {
            "case_type": "auto_accident",
            "accident_type": "rear_end",
            "incident_state": "NY",
            "injury_status": "yes",
            "contact_email": "test@test.com",
        }
        missing = auto_sm.get_missing_essentials(fields)
        assert missing == []

    def test_invalid_step_returns_finish(self, auto_sm):
        result = auto_sm.advance_form("nonexistent_step", {}, {})
        assert result.action == "finish"
        assert "error" in result.metadata
