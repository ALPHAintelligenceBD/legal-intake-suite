"""
test_followup.py - Follow-up Scheduler Tests
=================================================
Tests scheduling, cadence, and stop conditions.

Author: Privacce Labs
"""

import json
import pytest
from datetime import datetime, timezone
from app.followup.scheduler import (
    schedule_followups, cancel_followups_for_lead,
    get_followups_for_lead, cancel_followup,
)
from app.followup.email_builder import build_followup_email
from app.followup.sender import send_email
from app.db.connection import get_db, init_database
from tests.conftest import TEST_FIRM_ID


def _create_test_lead(db_path, firm_id=TEST_FIRM_ID):
    """Helper: create a lead and return its ID."""
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO leads (
                firm_id, external_id, case_type, template_id,
                status, phase, contact_email,
                created_at, updated_at
            ) VALUES (?, ?, 'auto_accident', 'auto_accident',
                      'chat_phase', 'chat', 'test@test.com', ?, ?)
        """, (firm_id, f"lead_{now}", now, now))
        return cursor.lastrowid


class TestScheduleFollowups:

    def test_schedules_default_cadence(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        ids = schedule_followups(lead_id, TEST_FIRM_ID, db_path=fresh_db)
        assert len(ids) == 3  # Default cadence [0, 3, 7]

    def test_schedules_custom_cadence(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        ids = schedule_followups(lead_id, TEST_FIRM_ID,
                                 cadence_days=[0, 1, 2, 5],
                                 max_emails=4,
                                 db_path=fresh_db)
        assert len(ids) == 4

    def test_respects_max_emails(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        ids = schedule_followups(lead_id, TEST_FIRM_ID,
                                 cadence_days=[0, 1, 2, 5, 10],
                                 max_emails=2,
                                 db_path=fresh_db)
        assert len(ids) == 2

    def test_followups_have_pending_status(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        schedule_followups(lead_id, TEST_FIRM_ID, db_path=fresh_db)
        fups = get_followups_for_lead(lead_id, db_path=fresh_db)
        assert all(f["status"] == "pending" for f in fups)

    def test_followups_have_sequence_numbers(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        schedule_followups(lead_id, TEST_FIRM_ID, db_path=fresh_db)
        fups = get_followups_for_lead(lead_id, db_path=fresh_db)
        seqs = [f["sequence_number"] for f in fups]
        assert seqs == [0, 1, 2]


class TestCancelFollowups:

    def test_cancel_all_for_lead(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        schedule_followups(lead_id, TEST_FIRM_ID, db_path=fresh_db)
        cancelled = cancel_followups_for_lead(lead_id, "converted", fresh_db)
        assert cancelled == 3
        fups = get_followups_for_lead(lead_id, db_path=fresh_db)
        assert all(f["status"] == "cancelled" for f in fups)

    def test_cancel_single_followup(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        ids = schedule_followups(lead_id, TEST_FIRM_ID, db_path=fresh_db)
        result = cancel_followup(ids[0], "test", fresh_db)
        assert result is True
        fups = get_followups_for_lead(lead_id, db_path=fresh_db)
        assert fups[0]["status"] == "cancelled"
        assert fups[1]["status"] == "pending"

    def test_cancel_nonexistent_returns_false(self, fresh_db):
        result = cancel_followup(99999, "test", fresh_db)
        assert result is False


class TestEmailBuilder:

    def test_initial_followup_email(self):
        email = build_followup_email(
            {"case_type": "auto_accident"},
            sequence_number=0,
            firm_name="Test Firm",
            resume_url="https://intake.test/resume/abc",
        )
        assert "subject" in email
        assert "body" in email
        assert "Test Firm" in email["subject"]

    def test_second_followup_email(self):
        email = build_followup_email(
            {"case_type": "slip_and_fall"},
            sequence_number=1,
            firm_name="Test Firm",
        )
        assert "Following up" in email["subject"]

    def test_final_followup_email(self):
        email = build_followup_email(
            {"case_type": "auto_accident"},
            sequence_number=2,
            firm_name="Test Firm",
            scheduling_link="https://calendly.com/test",
        )
        assert "Final" in email["subject"]
        assert "calendly.com" in email["body"]


class TestEmailSender:

    def test_placeholder_send_returns_true(self):
        result = send_email("test@test.com", "Test Subject", "Test Body")
        assert result is True
