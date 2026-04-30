"""
test_api_intake.py - Intake API Integration Tests
=====================================================
Tests the full intake API flow using FastAPI TestClient.

18 tests covering:
- Start intake
- Form submission (all paths)
- Chat messages
- Document upload
- Finish intake
- Error handling

Author: Privacce Labs
"""

import json
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.config import settings
from app.db.connection import init_database, get_db
from tests.conftest import _test_db_path, _seed_test_firm, TEST_FIRM_SLUG


@pytest.fixture(scope="module")
def client():
    """Create a test client with a fresh database."""
    settings.intake_db_path = _test_db_path
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def started_auto(client):
    """Start an auto accident intake and return the response."""
    resp = client.post("/api/lead/start", json={
        "firm_slug": TEST_FIRM_SLUG,
        "case_type": "auto_accident",
        "source": "test",
    })
    assert resp.status_code == 200
    return resp.json()


class TestStartIntake:

    def test_start_auto_accident(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "auto_accident",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"].startswith("lead_")
        assert data["session_token"]
        assert data["template_id"] == "auto_accident"
        assert data["initial_step"]["step_id"] == "step_1"

    def test_start_slip_and_fall(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "slip_and_fall",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["template_id"] == "slip_and_fall"

    def test_start_other_pi(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "other_pi",
        })
        assert resp.status_code == 200

    def test_start_invalid_firm(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": "nonexistent",
            "case_type": "auto_accident",
        })
        assert resp.status_code == 400

    def test_start_invalid_case_type(self, client):
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "immigration",
        })
        assert resp.status_code == 400


class TestFormSubmission:

    def test_submit_step1_auto(self, client, started_auto):
        token = started_auto["session_token"]
        resp = client.post("/api/lead/form", json={
            "session_token": token,
            "step_id": "step_1",
            "fields": {"case_type": "auto_accident"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "show_step"
        assert data["step_id"] == "step_2a"

    def test_full_auto_form_to_chat(self, client):
        """Submit all form steps until chat starts."""
        # Start
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG,
            "case_type": "auto_accident",
        })
        token = resp.json()["session_token"]

        # Step 1
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_1",
            "fields": {"case_type": "auto_accident"},
        })
        assert resp.json()["step_id"] == "step_2a"

        # Step 2a
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_2a",
            "fields": {"accident_type": "rear_end"},
        })
        assert resp.json()["step_id"] == "step_3a"

        # Step 3a
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_3a",
            "fields": {"incident_date": "2026-01-15"},
        })
        assert resp.json()["step_id"] == "step_4a"

        # Step 4a
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_4a",
            "fields": {"incident_state": "NY", "incident_city": "Manhattan"},
        })
        assert resp.json()["step_id"] == "step_5a"

        # Step 5a
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_5a",
            "fields": {"injury_status": "yes"},
        })
        assert resp.json()["step_id"] == "step_6a"

        # Step 6a
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_6a",
            "fields": {"other_insurance_status": "yes_with_info"},
        })
        assert resp.json()["step_id"] == "step_7a"

        # Step 7a → chat
        resp = client.post("/api/lead/form", json={
            "session_token": token, "step_id": "step_7a",
            "fields": {"contact_email": "test@test.com"},
        })
        data = resp.json()
        assert data["action"] == "start_chat"
        assert data["metadata"]["assistant_message"]

    def test_invalid_session_token(self, client):
        resp = client.post("/api/lead/form", json={
            "session_token": "invalid_token",
            "step_id": "step_1",
            "fields": {"case_type": "auto_accident"},
        })
        assert resp.status_code == 400


class TestChatMessages:

    def _get_to_chat(self, client):
        """Helper: run through the auto form to get to chat phase."""
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG, "case_type": "auto_accident",
        })
        token = resp.json()["session_token"]

        steps = [
            ("step_1", {"case_type": "auto_accident"}),
            ("step_2a", {"accident_type": "rear_end"}),
            ("step_3a", {"incident_date": "2026-01-15"}),
            ("step_4a", {"incident_state": "NY"}),
            ("step_5a", {"injury_status": "yes"}),
            ("step_6a", {"other_insurance_status": "yes_with_info"}),
            ("step_7a", {"contact_email": "chat@test.com"}),
        ]
        for step_id, fields in steps:
            client.post("/api/lead/form", json={
                "session_token": token, "step_id": step_id, "fields": fields,
            })
        return token

    def test_send_chat_message(self, client):
        token = self._get_to_chat(client)
        resp = client.post("/api/lead/message", json={
            "session_token": token,
            "message": "The other driver ran a red light and hit me.",
            "question_id": "A",
        })
        assert resp.status_code == 200
        data = resp.json()
        # Should either have next question or be complete
        assert "is_complete" in data

    def test_chat_message_invalid_token(self, client):
        resp = client.post("/api/lead/message", json={
            "session_token": "bad_token",
            "message": "test",
        })
        assert resp.status_code == 400

    def test_complete_chat_returns_is_complete(self, client):
        """Send enough messages to complete all chat questions."""
        token = self._get_to_chat(client)

        # Send responses until complete
        for i in range(10):  # Safety limit
            resp = client.post("/api/lead/message", json={
                "session_token": token,
                "message": f"Test answer {i}",
            })
            data = resp.json()
            if data["is_complete"]:
                break

        assert data["is_complete"] is True


class TestFinishIntake:

    def _run_full_intake(self, client):
        """Run complete intake through form and chat."""
        resp = client.post("/api/lead/start", json={
            "firm_slug": TEST_FIRM_SLUG, "case_type": "auto_accident",
        })
        data = resp.json()
        token = data["session_token"]
        lead_id = data["lead_id"]

        steps = [
            ("step_1", {"case_type": "auto_accident"}),
            ("step_2a", {"accident_type": "rear_end"}),
            ("step_3a", {"incident_date": "2026-01-15"}),
            ("step_4a", {"incident_state": "NY"}),
            ("step_5a", {"injury_status": "yes"}),
            ("step_6a", {"other_insurance_status": "yes_with_info"}),
            ("step_7a", {"contact_email": "finish@test.com"}),
        ]
        for step_id, fields in steps:
            client.post("/api/lead/form", json={
                "session_token": token, "step_id": step_id, "fields": fields,
            })

        for i in range(10):
            resp = client.post("/api/lead/message", json={
                "session_token": token, "message": f"Answer {i}",
            })
            if resp.json()["is_complete"]:
                break

        return token, lead_id

    def test_finish_returns_score(self, client):
        token, lead_id = self._run_full_intake(client)
        resp = client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"] == lead_id
        assert data["score_total"] >= 0
        assert data["score_bucket"] in ("qualified", "borderline", "reject")
        assert data["recommended_next_action"]

    def test_lead_status_after_finish(self, client):
        token, lead_id = self._run_full_intake(client)
        client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })

        resp = client.get(f"/api/lead/{lead_id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["phase"] == "complete"
        assert data["score_total"] is not None

    def test_memo_after_finish(self, client):
        token, lead_id = self._run_full_intake(client)
        client.post(f"/api/lead/{lead_id}/finish", json={
            "session_token": token,
        })

        resp = client.get(f"/api/lead/{lead_id}/memo")
        assert resp.status_code == 200
        memo = resp.json()["memo"]
        assert "header" in memo
        assert "score_card" in memo
        assert "summary" in memo
        assert "key_facts" in memo


class TestDocumentUpload:

    def test_upload_document(self, client, started_auto):
        lead_id = started_auto["lead_id"]
        resp = client.post(
            f"/api/lead/upload/{lead_id}",
            files={"file": ("test.pdf", b"fake pdf content", "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["document_id"].startswith("doc_")
        assert data["file_type"] == "pdf"

    def test_upload_invalid_type(self, client, started_auto):
        lead_id = started_auto["lead_id"]
        resp = client.post(
            f"/api/lead/upload/{lead_id}",
            files={"file": ("virus.exe", b"bad content", "application/octet-stream")},
        )
        assert resp.status_code == 400
