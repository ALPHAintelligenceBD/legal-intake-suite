"""
test_api_post_intake_details.py
===============================
Validates the UI-supported flow where, after chat completion, the client can
provide optional extra details before final finish.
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


def _run_to_chat_complete(client):
    start = client.post("/api/lead/start", json={
        "firm_slug": TEST_FIRM_SLUG,
        "case_type": "auto_accident",
    }).json()
    token = start["session_token"]
    lead_id = start["lead_id"]

    # Auto path form -> chat
    steps = [
        ("step_1", {"case_type": "auto_accident"}),
        ("step_2a", {"accident_type": "rear_end"}),
        ("step_3a", {"incident_date": "2026-02-10"}),
        ("step_4a", {"incident_state": "NY", "incident_city": "Manhattan"}),
        ("step_5a", {"injury_status": "yes"}),
        ("step_6a", {"other_insurance_status": "yes_with_info", "other_insurer_name": "Geico"}),
        ("step_7a", {"contact_email": "frontend-flow@test.com"}),
    ]
    for step_id, fields in steps:
        client.post("/api/lead/form", json={
            "session_token": token,
            "step_id": step_id,
            "fields": fields,
        })

    # Chat until complete
    for i in range(10):
        resp = client.post("/api/lead/message", json={
            "session_token": token,
            "message": f"Chat answer {i}",
        })
        if resp.json()["is_complete"]:
            break

    return token, lead_id


def test_post_chat_extra_details_before_finish(client):
    token, lead_id = _run_to_chat_complete(client)

    # UI post-intake details message
    resp = client.post("/api/lead/message", json={
        "session_token": token,
        "question_id": "post_intake_details",
        "message": "Opponent: ACME Logistics. Additional notes: client has scene photos.",
    })
    assert resp.status_code == 200
    assert resp.json()["is_complete"] is True

    # Finalize
    finish = client.post(f"/api/lead/{lead_id}/finish", json={
        "session_token": token,
    })
    assert finish.status_code == 200

    memo_resp = client.get(f"/api/lead/{lead_id}/memo")
    assert memo_resp.status_code == 200
    transcript = memo_resp.json()["memo"]["transcript"]
    assert any("Opponent: ACME Logistics" in msg["content"] for msg in transcript)
