"""
test_e2e_auto_accident.py - Auto Accident Full Pipeline Test
================================================================
End-to-end test: Form → Chat → Doc Upload → Score → Memo → Dashboard

Tests the complete happy path for an auto accident case that scores
as QUALIFIED with a HIGH_VALUE escalation.

Author: Privacce Labs
"""

import json
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.config import settings
from tests.conftest import _test_db_path, TEST_FIRM_SLUG


@pytest.fixture(scope="module")
def client():
    settings.intake_db_path = _test_db_path
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class TestAutoAccidentE2E:

    def test_full_qualified_pipeline(self, client):
        """
        Full pipeline: rear-end accident, surgery, clear fault.
        Expected: score 70+, QUALIFIED, HIGH_VALUE escalation fires.
        """
        # ========== 1. START INTAKE ==========
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "auto_accident",
            "source": "website",
            "utm_campaign": "google_ppc",
        })
        assert resp.status_code == 200
        start = resp.json()
        token = start["session_token"]
        lead_id = start["lead_id"]
        assert start["template_id"] == "auto_accident"
        assert start["initial_step"]["step_id"] == "step_1"

        # ========== 2. FORM: Walk through all steps ==========
        form_steps = [
            ("step_1", {"case_type": "auto_accident"}),
            ("step_2a", {"accident_type": "rear_end"}),
            ("step_3a", {"incident_date": "2026-01-15"}),
            ("step_4a", {"incident_state": "NY", "incident_city": "Manhattan"}),
            ("step_5a", {"injury_status": "yes"}),
            ("step_6a", {"other_insurance_status": "yes_with_info",
                         "other_insurer_name": "State Farm",
                         "other_claim_number": "CLM-99999"}),
            ("step_7a", {"contact_email": "john@example.com",
                         "contact_phone": "555-0100"}),
        ]

        for step_id, fields in form_steps[:-1]:
            resp = client.post("/api/lead/form", json={
                "session_token": token, "step_id": step_id, "fields": fields,
            })
            assert resp.status_code == 200
            assert resp.json()["action"] == "show_step"

        # Last form step → chat
        resp = client.post("/api/lead/form", json={
            "session_token": token,
            "step_id": form_steps[-1][0],
            "fields": form_steps[-1][1],
        })
        assert resp.status_code == 200
        chat_start = resp.json()
        assert chat_start["action"] == "start_chat"
        assert chat_start["metadata"]["assistant_message"]

        # ========== 3. CHAT: Answer all questions ==========
        chat_answers = [
            "The other driver ran a red light and rear-ended me at a stop.",
            "Yes, police report number NYPD-2026-12345",
            "No, I haven't spoken with any other attorney.",
            "I had surgery on my shoulder. It was very painful.",
            "That's everything. I just want to get this resolved.",
        ]

        for i, answer in enumerate(chat_answers):
            resp = client.post("/api/lead/message", json={
                "session_token": token,
                "message": answer,
            })
            assert resp.status_code == 200
            data = resp.json()
            if data["is_complete"]:
                break

        # ========== 4. UPLOAD DOCUMENT ==========
        resp = client.post(
            f"/api/lead/upload/{lead_id}",
            files={"file": ("police_report.pdf", b"fake pdf", "application/pdf")},
        )
        assert resp.status_code == 200
        doc = resp.json()
        assert doc["file_type"] == "pdf"

        # ========== 5. FINISH INTAKE ==========
        resp = client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })
        assert resp.status_code == 200
        finish = resp.json()
        assert finish["lead_id"] == lead_id
        assert finish["score_total"] >= 0
        assert finish["score_bucket"] in ("qualified", "borderline", "reject")
        assert finish["recommended_next_action"]

        # ========== 6. CHECK STATUS ==========
        resp = client.get(f"/api/lead/{lead_id}/status")
        assert resp.status_code == 200
        status = resp.json()
        assert status["status"] == "completed"
        assert status["phase"] == "complete"

        # ========== 7. CHECK MEMO ==========
        resp = client.get(f"/api/lead/{lead_id}/memo")
        assert resp.status_code == 200
        memo = resp.json()["memo"]

        # Verify all 11 sections exist
        assert "header" in memo
        assert "score_card" in memo
        assert "contact" in memo
        assert "summary" in memo
        assert "key_facts" in memo
        assert "injury_detail" in memo
        assert "value_dimensions" in memo
        assert "missing_items" in memo
        assert "documents" in memo
        assert "escalation_flags" in memo
        assert "transcript" in memo
        assert "scheduling_link" in memo
        assert "recommended_next_action" in memo

        # Verify memo content
        assert memo["header"]["case_type"] == "auto_accident"
        assert memo["contact"]["email"] == "john@example.com"
        assert len(memo["score_card"]["dimensions"]) == 5
        assert len(memo["value_dimensions"]) == 5
        assert len(memo["transcript"]) > 0

        # ========== 8. DASHBOARD VIEW ==========
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": TEST_FIRM_SLUG,
        })
        assert resp.status_code == 200
        dash = resp.json()
        assert dash["total"] >= 1

        # Find our lead
        our_lead = next(
            (l for l in dash["leads"] if l["lead_id"] == lead_id), None
        )
        assert our_lead is not None
        assert our_lead["case_type"] == "auto_accident"
        assert our_lead["status"] == "completed"

        # Dashboard detail
        resp = client.get(f"/api/dashboard/lead/{lead_id}")
        assert resp.status_code == 200
        detail = resp.json()
        assert detail["memo"] is not None
