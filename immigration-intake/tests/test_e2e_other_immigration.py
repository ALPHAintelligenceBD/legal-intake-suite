"""
test_e2e_other_immigration.py - Full Pipeline E2E: Other Immigration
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


class TestOtherImmigrationE2E:

    def test_visa_extension(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "other_immigration",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "other_immigration"},
            {"matter_description": "Need help extending my H-4 visa"},
            {"current_status": "H-4 visa holder"},
            {"criminal_history_status": "no"},
            {"contact_email": "other@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        result = finish.json()
        assert result["score_total"] >= 0
        assert result["score_bucket"] in ("qualified", "borderline", "reject")

    def test_unknown_immigration_matter(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "other_immigration",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "other_immigration"},
            {"matter_description": "General immigration question"},
            {"current_status": "Unknown status"},
            {"criminal_history_status": "prefer_not_say"},
            {"contact_email": "unknown@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
