"""
test_dashboard_auth.py - Dashboard Auth Tests
=================================================
Auth on/off, valid/invalid credentials.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.db.connection import get_db
from app.templates.loader import init_templates, clear_cache
from app.config import settings


@pytest.fixture
def _setup_firm(db_path):
    clear_cache()
    with get_db(db_path) as conn:
        init_templates(conn)
        conn.execute("""
            INSERT INTO firms (name, slug, contact_email,
                active_escalation_categories, enrichment_enabled, enrichment_weights,
                created_at, updated_at)
            VALUES ('Demo', 'demo', 'a@b.com',
                '["DEADLINE_CRITICAL"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)


class TestAuthDisabled:

    def test_no_auth_required_when_disabled(self, db_path, _setup_firm, monkeypatch):
        monkeypatch.setattr(settings, "dashboard_username", "")
        monkeypatch.setattr(settings, "dashboard_password", "")
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/api/dashboard/config?firm_slug=demo")
        assert resp.status_code == 200


class TestAuthEnabled:

    def test_valid_credentials(self, db_path, _setup_firm, monkeypatch):
        monkeypatch.setattr(settings, "dashboard_username", "admin")
        monkeypatch.setattr(settings, "dashboard_password", "secret")
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/api/dashboard/config?firm_slug=demo",
                           auth=("admin", "secret"))
        assert resp.status_code == 200

    def test_invalid_credentials(self, db_path, _setup_firm, monkeypatch):
        monkeypatch.setattr(settings, "dashboard_username", "admin")
        monkeypatch.setattr(settings, "dashboard_password", "secret")
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/api/dashboard/config?firm_slug=demo",
                           auth=("admin", "wrong"))
        assert resp.status_code == 401

    def test_no_credentials_returns_401(self, db_path, _setup_firm, monkeypatch):
        monkeypatch.setattr(settings, "dashboard_username", "admin")
        monkeypatch.setattr(settings, "dashboard_password", "secret")
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/api/dashboard/config?firm_slug=demo")
        assert resp.status_code == 401

    def test_intake_endpoints_not_auth_protected(self, db_path, _setup_firm, monkeypatch):
        monkeypatch.setattr(settings, "dashboard_username", "admin")
        monkeypatch.setattr(settings, "dashboard_password", "secret")
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        # Health should be open
        resp = client.get("/health")
        assert resp.status_code == 200
