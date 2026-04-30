"""
test_e2e_family_based.py - Full Pipeline E2E: Family Based
=============================================================
Start -> form (all steps) -> chat -> finish -> verify score + eligibility + memo + enrichment.
"""

import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.db.connection import get_db
from app.templates.loader import init_templates, clear_cache
from app.config import settings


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
                '["DEADLINE_CRITICAL", "DETENTION"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


def _walk_form(client, token, steps_fields):
    """Walk through form steps, returning final data."""
    current_step = "step_1"
    for fields in steps_fields:
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": current_step, "fields": fields,
        })
        assert resp.status_code == 200, f"Form submit failed: {resp.json()}"
        data = resp.json()
        if data["action"] == "start_chat":
            return data
        current_step = data.get("step_id", current_step)
    return data


def _walk_chat(client, token, chat_data, num_messages=None):
    """Answer chat questions until complete."""
    meta = chat_data.get("metadata", {})
    question = meta.get("question")
    answered = 0
    max_q = num_messages or 20

    while question and answered < max_q:
        q_id = question["id"]
        resp_type = question.get("response_type", "free_text")

        if resp_type == "buttons":
            options = question.get("options", [])
            selected = options[0]["value"] if options else "no"
            resp = client.post("/api/lead/message", json={
                "session_token": token, "message": selected,
                "question_id": q_id, "selected_value": selected,
            })
        elif resp_type == "checkboxes":
            options = question.get("options", [])
            selected = [o["value"] for o in options[:3]] if options else ["passport"]
            resp = client.post("/api/lead/message", json={
                "session_token": token, "message": json.dumps(selected),
                "question_id": q_id, "selected_values": selected,
            })
        else:
            resp = client.post("/api/lead/message", json={
                "session_token": token,
                "message": "I need help with my immigration case. My spouse is a US citizen.",
                "question_id": q_id,
            })

        assert resp.status_code == 200, f"Chat message failed: {resp.json()}"
        data = resp.json()
        answered += 1

        if data.get("is_complete"):
            return data
        question = data.get("question")

    return data


class TestFamilyBasedE2E:

    def test_full_pipeline_usc_spouse(self, client):
        """Full E2E: USC petitioner filing for spouse."""
        # 1. Start
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "family_based",
        })
        assert start.status_code == 200
        lead_id = start.json()["lead_id"]
        token = start.json()["session_token"]

        # 2. Walk form
        form_steps = [
            {"case_type": "family_based"},
            {"petitioner_status": "usc"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "in_us_with_visa"},
            {"entry_method": "visa"},
            {"marriage_date": "2023-06-15"},
            {"contact_email": "client@e2e.com", "contact_phone": "555-0100"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        assert chat_data["action"] == "start_chat"

        # 3. Walk chat
        final_chat = _walk_chat(client, token, chat_data)
        assert final_chat.get("is_complete") is True

        # 4. Finish
        finish = client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })
        assert finish.status_code == 200
        result = finish.json()
        assert result["score_total"] >= 0
        assert result["score_bucket"] in ("qualified", "borderline", "reject")

        # 5. Verify memo
        memo_resp = client.get(f"/api/lead/{lead_id}/memo")
        if memo_resp.status_code == 200:
            memo = memo_resp.json()["memo"]
            assert "header" in memo
            assert "eligibility_assessment" in memo
            assert "enrichment_intelligence" in memo

        # 6. Verify lead status
        status_resp = client.get(f"/api/lead/{lead_id}/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["case_type"] == "family_based"

    def test_full_pipeline_lpr_spouse_undocumented(self, client):
        """E2E: LPR petitioner, undocumented beneficiary (needs waiver)."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "family_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "family_based"},
            {"petitioner_status": "lpr"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "undocumented"},
            {"entry_method": "ewi"},
            {"marriage_date": "2022-01-01"},
            {"contact_email": "client2@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)

        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        finish = client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })
        assert finish.status_code == 200

    def test_eligibility_endpoint_after_finish(self, client):
        """Eligibility assessment is accessible after finish."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "family_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "family_based"},
            {"petitioner_status": "usc"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "in_us_with_visa"},
            {"entry_method": "visa"},
            {"marriage_date": "2023-01-01"},
            {"contact_email": "elig@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})

        elig = client.get(f"/api/lead/{lead_id}/eligibility")
        assert elig.status_code == 200
        data = elig.json()
        assert len(data["assessments"]) >= 1

    def test_enrichment_endpoint_after_finish(self, client):
        """Enrichment results are accessible after finish."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "family_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "family_based"},
            {"petitioner_status": "usc"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "in_us_with_visa"},
            {"entry_method": "visa"},
            {"marriage_date": "2023-01-01"},
            {"contact_email": "enrich@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})

        enrich = client.get(f"/api/lead/{lead_id}/enrichment")
        assert enrich.status_code == 200
        data = enrich.json()
        assert len(data["dimensions"]) == 4

    def test_dashboard_sees_completed_lead(self, client):
        """Dashboard leads list shows the completed lead."""
        start = client.post("/api/lead/start", json={
            "firm_slug": "e2e", "case_type": "family_based",
        }).json()
        token = start["session_token"]
        lead_id = start["lead_id"]

        form_steps = [
            {"case_type": "family_based"},
            {"petitioner_status": "usc"},
            {"relationship_type": "spouse"},
            {"beneficiary_status": "abroad"},
            {"entry_method": "visa"},
            {"marriage_date": "2023-01-01"},
            {"contact_email": "dash@e2e.com"},
        ]
        chat_data = _walk_form(client, token, form_steps)
        if chat_data["action"] == "start_chat":
            _walk_chat(client, token, chat_data)

        client.post(f"/api/lead/{lead_id}/finish", json={"session_token": token})

        leads = client.get("/api/dashboard/leads?firm_slug=e2e").json()
        assert leads["total"] >= 1
        found = any(l["lead_id"] == lead_id for l in leads["leads"])
        assert found
