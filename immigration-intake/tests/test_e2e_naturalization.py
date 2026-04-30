"""
test_e2e_naturalization.py - Full Pipeline E2E: Naturalization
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
            INSERT INTO firms (name, slug, contact_email,
                active_escalation_categories, enrichment_enabled, enrichment_weights,
                created_at, updated_at)
            VALUES ('E2E Firm', 'e2e', 'admin@e2e.com',
                '["DEADLINE_CRITICAL"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestNaturalizationE2E:

    def test_5_year_track(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "naturalization",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "naturalization"},
            {"lpr_since_date": "2019-01-15"},
            {"married_to_usc": "no"},
            {"continuous_residence": "yes"},
            {"criminal_history_status": "no"},
            {"contact_email": "nat5@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        assert finish.json()["score_total"] >= 0

    def test_3_year_track_married(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "naturalization",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "naturalization"},
            {"lpr_since_date": "2022-06-01"},
            {"married_to_usc": "yes"},
            {"continuous_residence": "yes"},
            {"criminal_history_status": "no"},
            {"contact_email": "nat3@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
