"""
test_escalation.py - Escalation Engine Tests
================================================
Tests each trigger category and disabled category handling.

Author: Privacce Labs
"""

import pytest
from app.escalation.engine import (
    evaluate_escalations, check_high_value,
    check_severity, check_time_critical,
)
from app.escalation.categories import (
    get_default_enabled_categories, get_category_definition,
)


class TestHighValue:

    def test_surgery_clear_liability_triggers(self):
        fields = {"treatment_type": "surgery", "liability_indicator": "clear_fault"}
        flags = check_high_value(fields, 80, {"injury": 25, "liability": 25})
        assert len(flags) >= 1
        assert flags[0]["category"] == "HIGH_VALUE"
        assert flags[0]["trigger_id"] == "surgery_clear_liability"

    def test_commercial_vehicle_triggers(self):
        fields = {"accident_type": "commercial"}
        flags = check_high_value(fields, 50, {"injury": 10, "liability": 10})
        assert len(flags) >= 1
        assert flags[0]["trigger_id"] == "commercial_vehicle"

    def test_high_score_triggers(self):
        fields = {}
        flags = check_high_value(fields, 90, {"injury": 20, "liability": 20})
        assert len(flags) >= 1
        assert flags[0]["trigger_id"] == "high_score"

    def test_low_score_no_trigger(self):
        fields = {"treatment_type": "doctor", "liability_indicator": "disputed"}
        flags = check_high_value(fields, 40, {"injury": 10, "liability": 10})
        assert len(flags) == 0


class TestSeverity:

    def test_surgery_triggers(self):
        fields = {"treatment_type": "surgery"}
        flags = check_severity(fields, 80, {"injury": 25})
        assert len(flags) >= 1
        assert flags[0]["category"] == "SEVERITY"

    def test_er_ongoing_triggers(self):
        fields = {"treatment_type": "er_ongoing"}
        flags = check_severity(fields, 60, {"injury": 20})
        assert len(flags) >= 1

    def test_minor_injury_no_trigger(self):
        fields = {"treatment_type": "doctor"}
        flags = check_severity(fields, 40, {"injury": 10})
        assert len(flags) == 0


class TestTimeCritical:

    def test_near_sol_triggers(self):
        flags = check_time_critical({}, 30, {"timeliness": 3})
        assert len(flags) >= 1
        assert flags[0]["category"] == "TIME_CRITICAL"

    def test_recent_no_trigger(self):
        flags = check_time_critical({}, 80, {"timeliness": 20})
        assert len(flags) == 0


class TestDisabledCategories:

    def test_default_enabled_includes_high_value(self):
        defaults = get_default_enabled_categories()
        assert "HIGH_VALUE" in defaults

    def test_severity_not_default_enabled(self):
        defaults = get_default_enabled_categories()
        assert "SEVERITY" not in defaults

    def test_empty_enabled_list_no_triggers(self):
        fields = {"treatment_type": "surgery", "liability_indicator": "clear_fault"}
        flags = evaluate_escalations(fields, 90, {"injury": 25}, enabled_categories=[])
        assert len(flags) == 0

    def test_category_definition_exists(self):
        defn = get_category_definition("HIGH_VALUE")
        assert defn["description"]
        assert defn["default_enabled"] is True


class TestEscalationPriority:

    def test_flags_sorted_by_priority(self):
        fields = {"treatment_type": "surgery", "liability_indicator": "clear_fault"}
        # Enable all categories
        flags = evaluate_escalations(
            fields, 90,
            {"injury": 25, "liability": 25, "timeliness": 3},
            enabled_categories=["HIGH_VALUE", "SEVERITY", "TIME_CRITICAL"],
        )
        if len(flags) >= 2:
            priorities = [f["priority"] for f in flags]
            assert priorities == sorted(priorities, reverse=True)
