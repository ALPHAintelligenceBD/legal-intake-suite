"""
test_e2e_slip_and_fall.py - Slip & Fall Full Pipeline Test
=============================================================
End-to-end test for the slip & fall path.

Author: Privacce Labs
"""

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


class TestSlipAndFallE2E:

    def test_full_slip_and_fall_pipeline(self, client):
        """
        Full pipeline for slip & fall: store injury, incident report filed.
        """
        # 1. START
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "slip_and_fall",
        })
        assert resp.status_code == 200
        start = resp.json()
        token = start["session_token"]
        lead_id = start["lead_id"]
        assert start["template_id"] == "slip_and_fall"

        # 2. FORM STEPS
        form_steps = [
            ("step_1", {"case_type": "slip_and_fall"}),
            ("step_2b", {"location_type": "store"}),
            ("step_3b", {"business_name": "Walmart Supercenter"}),
            ("step_4b", {"incident_date": "2026-02-01"}),
            ("step_5b", {"incident_state": "CA", "incident_city": "Los Angeles"}),
            ("step_6b", {"injury_status": "yes"}),
            ("step_7b", {"reported_to_property": "yes_incident_report"}),
            ("step_8b", {"contact_email": "jane@example.com"}),
        ]

        for step_id, fields in form_steps[:-1]:
            resp = client.post("/api/lead/form", json={
                "session_token": token, "step_id": step_id, "fields": fields,
            })
            assert resp.status_code == 200
            assert resp.json()["action"] == "show_step"

        # Last step → chat
        resp = client.post("/api/lead/form", json={
            "session_token": token,
            "step_id": form_steps[-1][0],
            "fields": form_steps[-1][1],
        })
        assert resp.json()["action"] == "start_chat"

        # 3. CHAT
        for i in range(10):
            resp = client.post("/api/lead/message", json={
                "session_token": token,
                "message": f"Slip and fall answer {i}",
            })
            if resp.json()["is_complete"]:
                break

        # 4. FINISH
        resp = client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })
        assert resp.status_code == 200
        finish = resp.json()
        assert finish["lead_id"] == lead_id
        assert finish["score_total"] >= 0

        # 5. MEMO
        resp = client.get(f"/api/lead/{lead_id}/memo")
        assert resp.status_code == 200
        memo = resp.json()["memo"]
        assert memo["header"]["case_type"] == "slip_and_fall"
        assert memo["key_facts"]["location_type"] == "store"
        assert memo["key_facts"]["business_name"] == "Walmart Supercenter"

        # 6. STATUS
        resp = client.get(f"/api/lead/{lead_id}/status")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"
