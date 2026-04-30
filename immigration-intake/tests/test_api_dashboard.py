"""
test_api_dashboard.py - Dashboard API Tests
===============================================
Leads list, config, enrichment config.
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
    # Disable auth for dashboard tests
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
            VALUES ('Demo Firm', 'demo', 'admin@demo.com', '["admin@demo.com"]',
                'https://calendly.com/demo', 70, 40,
                '["DEADLINE_CRITICAL", "DETENTION"]', 1, '{}',
                datetime('now'), datetime('now'))
        """)
    app = create_app()
    return TestClient(app, raise_server_exceptions=False)


class TestDashboardLeads:

    def test_list_leads_empty(self, client):
        resp = client.get("/api/dashboard/leads?firm_slug=demo")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["leads"] == []

    def test_list_leads_with_data(self, client):
        # Create a lead
        client.post("/api/lead/start", json={
            "firm_slug": "demo", "case_type": "family_based",
        })
        resp = client.get("/api/dashboard/leads?firm_slug=demo")
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1

    def test_list_leads_pagination(self, client):
        resp = client.get("/api/dashboard/leads?firm_slug=demo&page=1&page_size=10")
        assert resp.status_code == 200
        assert resp.json()["page"] == 1
        assert resp.json()["page_size"] == 10

    def test_list_leads_unknown_firm(self, client):
        resp = client.get("/api/dashboard/leads?firm_slug=nonexistent")
        assert resp.status_code == 404


class TestDashboardConfig:

    def test_get_config(self, client):
        resp = client.get("/api/dashboard/config?firm_slug=demo")
        assert resp.status_code == 200
        data = resp.json()
        assert data["firm_name"] == "Demo Firm"
        assert data["firm_slug"] == "demo"
        assert data["score_threshold_qualified"] == 70

    def test_update_config(self, client):
        resp = client.put("/api/dashboard/config?firm_slug=demo", json={
            "scheduling_link": "https://newlink.com",
            "score_threshold_qualified": 80,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["scheduling_link"] == "https://newlink.com"
        assert data["score_threshold_qualified"] == 80

    def test_update_escalation_categories(self, client):
        resp = client.put("/api/dashboard/config?firm_slug=demo", json={
            "active_escalation_categories": ["DEADLINE_CRITICAL", "DETENTION", "REMOVAL_PROCEEDINGS"],
        })
        assert resp.status_code == 200
        cats = resp.json()["active_escalation_categories"]
        assert "REMOVAL_PROCEEDINGS" in cats


class TestEnrichmentConfig:

    def test_update_enrichment_enabled(self, client):
        resp = client.put("/api/dashboard/enrichment-config?firm_slug=demo", json={
            "enrichment_enabled": False,
        })
        assert resp.status_code == 200

    def test_update_enrichment_weights(self, client):
        resp = client.put("/api/dashboard/enrichment-config?firm_slug=demo", json={
            "enrichment_weights": {
                "country_conditions": 80,
                "occupation_analysis": 30,
                "financial_profile": 50,
                "case_success_likelihood": 70,
            },
        })
        assert resp.status_code == 200

    def test_invalid_weight_rejected(self, client):
        resp = client.put("/api/dashboard/enrichment-config?firm_slug=demo", json={
            "enrichment_weights": {"country_conditions": 150},
        })
        assert resp.status_code == 400


class TestDashboardLeadDetail:

    def test_lead_detail(self, client):
        start = client.post("/api/lead/start", json={
            "firm_slug": "demo", "case_type": "family_based",
        }).json()
        resp = client.get(f"/api/dashboard/lead/{start['lead_id']}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"] == start["lead_id"]
        assert data["case_type"] == "family_based"

    def test_lead_detail_not_found(self, client):
        resp = client.get("/api/dashboard/lead/nonexistent")
        assert resp.status_code == 404
