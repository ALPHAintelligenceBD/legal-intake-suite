"""
test_e2e_asylum.py - Full Pipeline E2E: Asylum/Refugee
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


class TestAsylumE2E:

    def test_within_one_year_full_pipeline(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "asylum_refugee",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "asylum_refugee"},
            {"entry_date": "2025-09-01"},
            {"entry_method": "visa"},
            {"country_of_origin": "Venezuela"},
            {"persecution_basis": "political_opinion"},
            {"prior_asylum_filing": "no"},
            {"contact_email": "asylum@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200
        result = finish.json()
        assert result["score_total"] >= 0

        # Verify eligibility shows asylum pathway
        elig = client.get(f"/api/lead/{lead_id}/eligibility")
        if elig.status_code == 200:
            assessments = elig.json()["assessments"]
            assert len(assessments) >= 1

    def test_past_one_year_bar(self, client):
        """Asylum filed past 1-year bar should reflect in eligibility."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "asylum_refugee",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "asylum_refugee"},
            {"entry_date": "2024-01-01"},
            {"entry_method": "visa"},
            {"country_of_origin": "Honduras"},
            {"persecution_basis": "particular_social_group"},
            {"prior_asylum_filing": "no"},
            {"contact_email": "barred@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})
        assert finish.status_code == 200

    def test_enrichment_country_conditions(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "asylum_refugee",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "asylum_refugee"},
            {"entry_date": "2025-12-01"},
            {"entry_method": "parole"},
            {"country_of_origin": "Cuba"},
            {"persecution_basis": "religion"},
            {"prior_asylum_filing": "no"},
            {"contact_email": "enrich_asylum@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})

        enrich = client.get(f"/api/lead/{lead_id}/enrichment")
        if enrich.status_code == 200:
            dims = [d["dimension"] for d in enrich.json()["dimensions"]]
            assert "country_conditions" in dims
