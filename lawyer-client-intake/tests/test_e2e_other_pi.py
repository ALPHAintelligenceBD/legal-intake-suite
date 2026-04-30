"""
test_e2e_other_pi.py - Other PI Full Pipeline Test
======================================================
End-to-end test for the other PI (e.g., dog bite) path.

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


class TestOtherPIE2E:

    def test_full_other_pi_pipeline(self, client):
        """
        Full pipeline for other PI (dog bite case).
        """
        # 1. START
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "other_pi",
        })
        assert resp.status_code == 200
        start = resp.json()
        token = start["session_token"]
        lead_id = start["lead_id"]
        assert start["template_id"] == "other_pi"

        # 2. FORM STEPS
        form_steps = [
            ("step_1", {"case_type": "other_pi"}),
            ("step_2c", {"description": "Dog bite at neighbor's house, needed stitches."}),
            ("step_3c", {"incident_date": "2026-02-10",
                         "incident_state": "TX", "incident_city": "Houston"}),
            ("step_4c", {"injury_status": "yes"}),
            ("step_5c", {"contact_email": "bob@example.com"}),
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
                "message": f"Other PI answer {i}",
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

        # 5. MEMO
        resp = client.get(f"/api/lead/{lead_id}/memo")
        assert resp.status_code == 200
        memo = resp.json()["memo"]
        assert memo["header"]["case_type"] == "other_pi"
        assert "Dog bite" in memo["key_facts"].get("description", "")

        # 6. STATUS
        resp = client.get(f"/api/lead/{lead_id}/status")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"

        # 7. DASHBOARD SEES IT
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": TEST_FIRM_SLUG,
        })
        assert resp.status_code == 200
        all_leads = resp.json()["leads"]
        our_lead = next(
            (l for l in all_leads if l["lead_id"] == lead_id), None
        )
        assert our_lead is not None
        assert our_lead["case_type"] == "other_pi"
