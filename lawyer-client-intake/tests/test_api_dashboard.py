"""
test_api_dashboard.py - Dashboard API Integration Tests
==========================================================
Tests the dashboard API endpoints.

11 tests covering:
- List leads
- Lead detail view
- Config get/update
- Filtering
- Scheduling link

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


def _create_lead(client, case_type="auto_accident"):
    """Helper: create and optionally finish a lead."""
    resp = client.post("/api/lead/start", json={
        "firm_slug": TEST_FIRM_SLUG, "case_type": case_type,
    })
    return resp.json()


class TestDashboardLeads:

    def test_list_leads(self, client):
        # Create a lead first
        _create_lead(client)
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": TEST_FIRM_SLUG,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "leads" in data
        assert data["total"] >= 1

    def test_list_leads_invalid_firm(self, client):
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": "nonexistent",
        })
        assert resp.status_code == 404

    def test_list_leads_filter_by_status(self, client):
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": TEST_FIRM_SLUG,
            "status": "form_phase",
        })
        assert resp.status_code == 200
        leads = resp.json()["leads"]
        for lead in leads:
            assert lead["status"] == "form_phase"

    def test_list_leads_pagination(self, client):
        resp = client.get("/api/dashboard/leads", params={
            "firm_slug": TEST_FIRM_SLUG,
            "page": 1, "page_size": 2,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["leads"]) <= 2
        assert data["page"] == 1


class TestDashboardLeadDetail:

    def test_lead_detail(self, client):
        lead_data = _create_lead(client)
        lead_id = lead_data["lead_id"]

        resp = client.get(f"/api/dashboard/lead/{lead_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["lead_id"] == lead_id
        assert data["case_type"] == "auto_accident"

    def test_lead_detail_not_found(self, client):
        resp = client.get("/api/dashboard/lead/nonexistent_id")
        assert resp.status_code == 404


class TestDashboardConfig:

    def test_get_config(self, client):
        resp = client.get("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["firm_name"] == "Test Law Firm"
        assert data["score_threshold_qualified"] == 70
        assert data["score_threshold_borderline"] == 40
        assert "HIGH_VALUE" in data["active_escalation_categories"]

    def test_get_config_has_scheduling_link(self, client):
        resp = client.get("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        })
        data = resp.json()
        assert data["scheduling_link"] == "https://calendly.com/testfirm/consult"

    def test_update_scheduling_link(self, client):
        resp = client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "scheduling_link": "https://calendly.com/new-link",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["scheduling_link"] == "https://calendly.com/new-link"

        # Restore
        client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "scheduling_link": "https://calendly.com/testfirm/consult",
        })

    def test_update_thresholds(self, client):
        resp = client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "score_threshold_qualified": 75,
            "score_threshold_borderline": 45,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["score_threshold_qualified"] == 75
        assert data["score_threshold_borderline"] == 45

        # Restore defaults
        client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "score_threshold_qualified": 70,
            "score_threshold_borderline": 40,
        })

    def test_update_escalation_categories(self, client):
        resp = client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "active_escalation_categories": ["HIGH_VALUE", "SEVERITY"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "SEVERITY" in data["active_escalation_categories"]

        # Restore
        client.put("/api/dashboard/config", params={
            "firm_slug": TEST_FIRM_SLUG,
        }, json={
            "active_escalation_categories": ["HIGH_VALUE"],
        })
