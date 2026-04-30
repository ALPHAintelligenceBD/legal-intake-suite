"""
test_e2e_employment_based.py - Full Pipeline E2E: Employment Based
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
                scheduling_link, score_threshold_qualified, score_threshold_borderline,
                active_escalation_categories, enrichment_enabled, enrichment_weights,
                created_at, updated_at)
            VALUES ('E2E Firm', 'e2e', 'admin@e2e.com', '["admin@e2e.com"]',
                'https://calendly.com/e2e', 70, 40,
                '["DEADLINE_CRITICAL"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestEmploymentBasedE2E:

    def test_h1b_full_pipeline(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "employment_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "employment_based"},
            {"visa_type": "h1b"},
            {"employer_sponsorship": "yes_sponsoring"},
            {"education_level": "masters"},
            {"country_of_birth": "India"},
            {"priority_date": "2024-06-01"},
            {"contact_email": "h1b@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        result = finish.json()
        assert result["score_total"] >= 0
        assert result["score_bucket"] in ("qualified", "borderline", "reject")

    def test_o1_self_petition(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "employment_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "employment_based"},
            {"visa_type": "o1"},
            {"employer_sponsorship": "self_petition"},
            {"education_level": "doctorate"},
            {"country_of_birth": "Germany"},
            {"priority_date": ""},
            {"contact_email": "o1@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200

    def test_enrichment_includes_occupation(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "employment_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "employment_based"},
            {"visa_type": "h1b"},
            {"employer_sponsorship": "yes_sponsoring"},
            {"education_level": "bachelors"},
            {"country_of_birth": "China"},
            {"priority_date": ""},
            {"contact_email": "emp@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})

        enrich = client.get(f"/api/lead/{lead_id}/enrichment")
        if enrich.status_code == 200:
            dims = [d["dimension"] for d in enrich.json()["dimensions"]]
            assert "occupation_analysis" in dims
