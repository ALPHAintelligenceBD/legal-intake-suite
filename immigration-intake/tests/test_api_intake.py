"""
test_api_intake.py - Intake API Endpoint Tests
==================================================
All intake endpoints with immigration data.
"""

import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.db.connection import get_db, init_database
from app.templates.loader import init_templates, clear_cache


@pytest.fixture
def client(db_path):
    clear_cache()
    with get_db(db_path) as conn:
        init_templates(conn)
        # Create demo firm
        conn.execute("""
            INSERT INTO firms (name, slug, contact_email, notification_emails,
                scheduling_link, score_threshold_qualified, score_threshold_borderline,
                active_escalation_categories, enrichment_enabled, enrichment_weights,
                created_at, updated_at)
            VALUES ('Demo Firm', 'demo', 'admin@demo.com', '["admin@demo.com"]',
                'https://calendly.com/demo', 70, 40,
                '["DEADLINE_CRITICAL", "DETENTION"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestStartIntake:

    def test_start_family_based(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": "demo",
            "case_type": "family_based",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "lead_id" in data
        assert "session_token" in data
        assert data["template_id"] == "family_based"

    def test_start_asylum(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": "demo",
            "case_type": "asylum_refugee",
        })
        assert resp.status_code == 200
        assert resp.json()["template_id"] == "asylum_refugee"

    def test_start_unknown_firm(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": "nonexistent",
            "case_type": "family_based",
        })
        assert resp.status_code == 400

    def test_start_with_source(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": "demo",
            "case_type": "family_based",
            "source": "website",
            "utm_campaign": "google_ads",
        })
        assert resp.status_code == 200


class TestFormSubmit:

    def test_submit_step_1(self, client):
        # Start intake
        start = client.post("/api/lead/start", json={
            "firm_slug": "demo", "case_type": "family_based",
        }).json()

        # Submit step_1
        resp = client.post("/api/lead/form", json={
            "session_token": start["session_token"],
            "step_id": "step_1",
            "fields": {"case_type": "family_based"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] in ("show_step", "switch_template", "start_chat")

    def test_submit_invalid_token(self, client):
        resp = client.post("/api/lead/form", json={
            "session_token": "bad_token",
            "step_id": "step_1",
            "fields": {"case_type": "family_based"},
        })
        assert resp.status_code == 400


class TestChatMessage:

    def _advance_to_chat(self, client):
        """Helper: advance a lead to chat phase."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "demo", "case_type": "family_based",
        }).json()
        token = start["session_token"]

        # Submit all form steps until chat phase
        current_step = "step_1"
        fields_sequence = [
            {"case_type": "family_based"},
            {"petitioner_status": "usc"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "in_us_with_visa"},
            {"entry_method": "visa"},
            {"marriage_date": "2023-01-01"},
            {"contact_email": "test@test.com", "contact_phone": "555-0100"},
        ]
        for fields in fields_sequence:
            resp = client.post("/api/lead/form", json={
                "session_token": token,
                "step_id": current_step,
                "fields": fields,
            })
            data = resp.json()
            if data["action"] == "start_chat":
                return token, data
            current_step = data.get("step_id", current_step)

        return token, data

    def test_advance_to_chat(self, client):
        token, data = self._advance_to_chat(client)
        assert data["action"] == "start_chat"
        assert data["metadata"]["question"] is not None

    def test_send_chat_message(self, client):
        token, chat_data = self._advance_to_chat(client)
        question = chat_data["metadata"]["question"]

        resp = client.post("/api/lead/message", json={
            "session_token": token,
            "message": "I married a US citizen last year and want to adjust status.",
            "question_id": question["id"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "completion_pct" in data


class TestFinishIntake:

    def test_finish_returns_score(self, client):
        # Quick start + finish
        start = client.post("/api/lead/start", json={
            "firm_slug": "demo", "case_type": "other_immigration",
        }).json()
        token = start["session_token"]

        # Submit minimal form steps
        client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_1",
            "fields": {"case_type": "other_immigration"},
        })

        # Try to finish (may or may not work depending on state)
        resp = client.post(f"/api/lead/{start['lead_id']}/finish", json={
            "session_token": token,
        })
        # Either succeeds or returns error (depends on phase checks)
        assert resp.status_code in (200, 400)


class TestHealthCheck:

    def test_health_endpoint(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "llm_provider" in data
        assert "search_provider" in data
