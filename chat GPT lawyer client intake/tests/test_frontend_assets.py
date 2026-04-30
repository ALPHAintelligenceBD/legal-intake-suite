"""
test_frontend_assets.py
=======================
Frontend smoke tests for static pages/assets served by FastAPI.

These tests validate that launch-critical UI routes are available:
- GET /
- GET /dashboard
- GET /static/styles.css
- GET /static/intake.js
- GET /static/dashboard.js
"""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.config import settings
from tests.conftest import _test_db_path


@pytest.fixture(scope="module")
def client():
    settings.intake_db_path = _test_db_path
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_root_serves_intake_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.text
    assert "Client Intake" in body
    assert "Follow-up Chat" in body
    assert "/static/intake.js" in body


def test_dashboard_serves_operations_page(client):
    resp = client.get("/dashboard")
    assert resp.status_code == 200
    body = resp.text
    assert "Attorney Command Center" in body
    assert "Operations Console" in body
    assert "/static/dashboard.js" in body


def test_stylesheet_available(client):
    resp = client.get("/static/styles.css")
    assert resp.status_code == 200
    css = resp.text
    assert "--primary: #0f766e" in css
    assert ".kpi-strip" in css
    assert ".conversation" in css


def test_intake_script_available(client):
    resp = client.get("/static/intake.js")
    assert resp.status_code == 200
    js = resp.text
    assert "Form 60% / Follow-up Chat 40%" in js
    assert "submitStep" in js
    assert "finalizeIntake" in js


def test_dashboard_script_available(client):
    resp = client.get("/static/dashboard.js")
    assert resp.status_code == 200
    js = resp.text
    assert "Attorney Command Center" not in js  # script-only content check
    assert "loadLeads" in js
    assert "saveConfig" in js
