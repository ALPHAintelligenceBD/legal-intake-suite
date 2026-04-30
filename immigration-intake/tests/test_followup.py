"""
test_followup.py - Follow-up Tests
======================================
Scheduling, cancellation, email building.
"""

import json
import pytest
from app.followup.scheduler import (
    schedule_followups, cancel_followups_for_lead,
    get_followups_for_lead, cancel_followup,
)
from app.followup.email_builder import build_followup_email
from app.followup.sender import send_email


class TestScheduler:

    def test_schedule_default_cadence(self, db_path, lead_id, firm_id):
        ids = schedule_followups(lead_id, firm_id, db_path=db_path)
        assert len(ids) == 3  # Default cadence [0, 3, 7]

    def test_schedule_custom_cadence(self, db_path, lead_id, firm_id):
        ids = schedule_followups(lead_id, firm_id, cadence_days=[0, 1], db_path=db_path)
        assert len(ids) == 2

    def test_schedule_respects_max(self, db_path, lead_id, firm_id):
        ids = schedule_followups(lead_id, firm_id, cadence_days=[0, 1, 3, 7],
                                  max_emails=2, db_path=db_path)
        assert len(ids) == 2

    def test_get_followups(self, db_path, lead_id, firm_id):
        schedule_followups(lead_id, firm_id, db_path=db_path)
        fups = get_followups_for_lead(lead_id, db_path)
        assert len(fups) == 3
        assert fups[0]["status"] == "pending"

    def test_cancel_all_for_lead(self, db_path, lead_id, firm_id):
        schedule_followups(lead_id, firm_id, db_path=db_path)
        cancelled = cancel_followups_for_lead(lead_id, "test_cancel", db_path)
        assert cancelled == 3
        fups = get_followups_for_lead(lead_id, db_path)
        assert all(f["status"] == "cancelled" for f in fups)

    def test_cancel_single(self, db_path, lead_id, firm_id):
        ids = schedule_followups(lead_id, firm_id, db_path=db_path)
        result = cancel_followup(ids[0], "test", db_path)
        assert result is True
        fups = get_followups_for_lead(lead_id, db_path)
        assert fups[0]["status"] == "cancelled"
        assert fups[1]["status"] == "pending"

    def test_cancel_nonexistent(self, db_path):
        result = cancel_followup(99999, "test", db_path)
        assert result is False


class TestEmailBuilder:

    def test_initial_followup(self):
        email = build_followup_email(
            {"case_type": "family_based"}, 0, "Test Firm",
            resume_url="https://example.com/resume",
        )
        assert "subject" in email
        assert "body" in email
        assert "immigration" in email["body"].lower()
        assert "Test Firm" in email["body"]

    def test_second_followup(self):
        email = build_followup_email(
            {"case_type": "asylum_refugee"}, 1, "Test Firm",
        )
        assert "following up" in email["subject"].lower()
        assert "deadline" in email["body"].lower()

    def test_final_followup(self):
        email = build_followup_email(
            {"case_type": "employment_based"}, 2, "Test Firm",
            scheduling_link="https://calendly.com/test",
        )
        assert "final" in email["subject"].lower()
        assert "calendly" in email["body"].lower()

    def test_no_resume_url(self):
        email = build_followup_email(
            {"case_type": "family_based"}, 0, "Test Firm",
        )
        assert "resume" not in email["body"].lower() or "left off" not in email["body"].lower()


class TestSender:

    def test_send_email_placeholder(self):
        result = send_email("test@example.com", "Test Subject", "Test Body")
        assert result is True
