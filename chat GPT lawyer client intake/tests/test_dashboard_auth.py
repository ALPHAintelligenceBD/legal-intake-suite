"""
test_dashboard_auth.py
======================
Ensures optional dashboard auth behaves correctly:
- Disabled by default
- Enforced when credentials are configured
"""

import base64

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import create_app
from tests.conftest import _test_db_path, TEST_FIRM_SLUG


def _basic_auth(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("utf-8")
    return {"Authorization": f"Basic {token}"}


@pytest.fixture(autouse=True)
def _reset_auth_settings():
    original_user = settings.dashboard_username
    original_pass = settings.dashboard_password
    yield
    settings.dashboard_username = original_user
    settings.dashboard_password = original_pass


def _client():
    settings.intake_db_path = _test_db_path
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


def test_dashboard_open_when_auth_not_configured():
    settings.dashboard_username = ""
    settings.dashboard_password = ""
    with _client() as client:
        ui = client.get("/dashboard")
        assert ui.status_code == 200
        api = client.get("/api/dashboard/config", params={"firm_slug": TEST_FIRM_SLUG})
        assert api.status_code == 200


def test_dashboard_requires_auth_when_credentials_configured():
    settings.dashboard_username = "ops"
    settings.dashboard_password = "secret"
    with _client() as client:
        ui = client.get("/dashboard")
        assert ui.status_code == 401
        api = client.get("/api/dashboard/config", params={"firm_slug": TEST_FIRM_SLUG})
        assert api.status_code == 401


def test_dashboard_accepts_valid_auth_when_configured():
    settings.dashboard_username = "ops"
    settings.dashboard_password = "secret"
    headers = _basic_auth("ops", "secret")
    with _client() as client:
        ui = client.get("/dashboard", headers=headers)
        assert ui.status_code == 200
        api = client.get("/api/dashboard/config", params={"firm_slug": TEST_FIRM_SLUG}, headers=headers)
        assert api.status_code == 200
