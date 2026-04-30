"""
test_e2e_removal_defense.py - Full Pipeline E2E: Removal Defense
"""

import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.db.connection import get_db
from app.templates.loader import init_templates, clear_cache
from app.config import settings
from tests.test_e2e_family_based import _walk_form, _walk_chat


@pytest.fixture
def client(db_path, monkeypatch):
    monkeypatch.setattr(settings, "dashboard_username", "")
    monkeypatch.setattr(settings, "dashboard_password", "")
    clear_cache()
    with get_db(db_path) as conn:
        init_templates(conn)
        conn.execute("""
            INSERT INTO firms (name, slug, contact_email, notification_emails,
                active_escalation_categories, enrichment_enabled, enrichment_weights,
                created_at, updated_at)
            VALUES ('E2E Firm', 'e2e', 'admin@e2e.com', '["admin@e2e.com"]',
                '["DEADLINE_CRITICAL", "DETENTION"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestRemovalDefenseE2E:

    def test_hearing_scheduled_not_detained(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "removal_defense",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "removal_defense"},
            {"proceedings_status": "hearing_scheduled"},
            {"hearing_date": "2026-03-15"},
            {"detention_status": "not_detained"},
            {"time_in_us": "10_plus_years"},
            {"criminal_history_status": "no"},
            {"contact_email": "removal@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        result = finish.json()
        assert result["score_total"] >= 0

    def test_detained_triggers_escalation(self, client):
        """Detained client should trigger DETENTION escalation."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "removal_defense",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "removal_defense"},
            {"proceedings_status": "nta_received"},
            {"hearing_date": ""},
            {"detention_status": "detained"},
            {"time_in_us": "5_to_10_years"},
            {"criminal_history_status": "misdemeanor"},
            {"contact_email": "detained@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        result = finish.json()
        # Check for detention escalation
        escalation_categories = [f["category"] for f in result.get("escalation_flags", [])]
        assert "DETENTION" in escalation_categories

    def test_in_absentia_order(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "removal_defense",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "removal_defense"},
            {"proceedings_status": "in_absentia_order"},
            {"hearing_date": ""},
            {"detention_status": "not_detained"},
            {"time_in_us": "10_plus_years"},
            {"criminal_history_status": "no"},
            {"contact_email": "absentia@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
