"""
conftest.py - Test Fixtures
===============================
Shared fixtures for all tests: temp DB, sample fields, firm setup.

Author: Privacce Labs
"""

import os
import json
import tempfile
import pytest

from app.db.connection import init_database, get_db
from app.config import settings


@pytest.fixture(autouse=True)
def _patch_settings(tmp_path, monkeypatch):
    """Point all tests at a fresh temp DB and upload dir."""
    db_path = str(tmp_path / "test_intake.db")
    upload_dir = str(tmp_path / "uploads")
    os.makedirs(upload_dir, exist_ok=True)

    monkeypatch.setattr(settings, "intake_db_path", db_path)
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(settings, "llm_provider", "placeholder")
    monkeypatch.setattr(settings, "search_api_provider", "placeholder")
    monkeypatch.setattr(settings, "enrichment_enabled", True)
    monkeypatch.setattr(settings, "debug", False)

    init_database(db_path)
    yield db_path


@pytest.fixture
def db_path(_patch_settings):
    """Return the temp DB path."""
    return _patch_settings


@pytest.fixture
def firm_id(db_path):
    """Create a demo firm and return its ID."""
    with get_db(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO firms (
                name, slug, contact_email, notification_emails,
                scheduling_link, coverage_states, coverage_cities,
                score_threshold_qualified, score_threshold_borderline,
                retention_days, followup_max_emails, followup_cadence_days,
                active_escalation_categories,
                enrichment_enabled, enrichment_weights,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
        """, (
            "Demo Immigration Firm", "demo", "admin@demo.com",
            json.dumps(["admin@demo.com"]),
            "https://calendly.com/demo",
            json.dumps(["CA", "NY", "TX"]),
            json.dumps([]),
            70, 40, 365, 3,
            json.dumps([0, 3, 7]),
            json.dumps(["DEADLINE_CRITICAL", "DETENTION"]),
            1, json.dumps({}),
        ))
        return cursor.lastrowid


@pytest.fixture
def lead_id(db_path, firm_id):
    """Create a sample lead and return its internal ID."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO leads (
                firm_id, external_id, case_type, template_id,
                status, phase, current_step, session_token,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            firm_id, "lead_test123456", "family_based", "family_based",
            "form_phase", "form", "step_1", "test_session_token_abc",
            now, now,
        ))
        return cursor.lastrowid


# =====================================================================
# SAMPLE FIELD SETS
# =====================================================================

@pytest.fixture
def family_based_qualified_fields():
    """Fields for a qualified family-based case."""
    return {
        "case_type": "family_based",
        "petitioner_status": "usc",
        "relationship_type": "spouse",
        "beneficiary_status": "in_us_with_visa",
        "entry_method": "visa",
        "marriage_date": "2023-06-15",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "contact_phone": "555-0100",
        "preferred_language": "English",
        "available_documents": '["passport", "marriage_certificate", "visa", "birth_certificate", "tax_return"]',
        "situation_description": "I married a US citizen and want to adjust status.",
        "current_status": "H-1B visa holder",
    }


@pytest.fixture
def family_based_borderline_fields():
    """Fields for a borderline family-based case."""
    return {
        "case_type": "family_based",
        "petitioner_status": "lpr",
        "relationship_type": "spouse",
        "beneficiary_status": "undocumented",
        "entry_method": "ewi",
        "criminal_history_status": "misdemeanor",
        "contact_email": "client@example.com",
        "available_documents": '["passport", "marriage_certificate"]',
    }


@pytest.fixture
def employment_based_fields():
    """Fields for an employment-based case."""
    return {
        "case_type": "employment_based",
        "visa_type": "h1b",
        "employer_sponsorship": "yes_sponsoring",
        "education_level": "masters",
        "country_of_birth": "India",
        "occupation": "Software Engineer",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "available_documents": '["passport", "visa", "i20", "employment_letter", "pay_stub"]',
    }


@pytest.fixture
def asylum_fields():
    """Fields for an asylum case."""
    return {
        "case_type": "asylum_refugee",
        "entry_date": "2025-09-01",
        "entry_method": "visa",
        "country_of_origin": "Venezuela",
        "persecution_basis": "political_opinion",
        "prior_asylum_filing": "no",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "available_documents": '["passport", "visa"]',
    }


@pytest.fixture
def asylum_barred_fields():
    """Fields for an asylum case past the 1-year bar."""
    return {
        "case_type": "asylum_refugee",
        "entry_date": "2024-01-01",
        "entry_method": "visa",
        "country_of_origin": "Venezuela",
        "persecution_basis": "political_opinion",
        "prior_asylum_filing": "no",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
    }


@pytest.fixture
def naturalization_fields():
    """Fields for a naturalization case."""
    return {
        "case_type": "naturalization",
        "lpr_since_date": "2019-01-15",
        "married_to_usc": "no",
        "continuous_residence": "yes",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "available_documents": '["green_card", "passport", "tax_return", "pay_stub"]',
    }


@pytest.fixture
def daca_fields():
    """Fields for a DACA case."""
    return {
        "case_type": "daca_tps",
        "program_type": "daca",
        "current_program_status": "active",
        "expiration_date": "2026-06-15",
        "continuous_presence": "yes",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "available_documents": '["ead", "passport"]',
    }


@pytest.fixture
def removal_defense_fields():
    """Fields for a removal defense case."""
    return {
        "case_type": "removal_defense",
        "proceedings_status": "hearing_scheduled",
        "hearing_date": "2026-03-15",
        "detention_status": "not_detained",
        "time_in_us": "10_plus_years",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
        "available_documents": '["passport", "court_notice_nta", "tax_return"]',
    }


@pytest.fixture
def removal_defense_detained_fields():
    """Fields for a detained removal defense case."""
    return {
        "case_type": "removal_defense",
        "proceedings_status": "nta_received",
        "detention_status": "detained",
        "time_in_us": "5_to_10_years",
        "criminal_history_status": "misdemeanor",
        "contact_email": "client@example.com",
    }


@pytest.fixture
def other_immigration_fields():
    """Fields for an other immigration case."""
    return {
        "case_type": "other_immigration",
        "matter_description": "Need help with visa extension",
        "current_status": "H-4 visa holder",
        "criminal_history_status": "no",
        "contact_email": "client@example.com",
    }


def set_lead_fields(db_path, lead_id, fields):
    """Helper: insert fields for a lead."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        for key, value in fields.items():
            conn.execute("""
                INSERT INTO lead_fields (lead_id, field_key, field_value, source, created_at, updated_at)
                VALUES (?, ?, ?, 'form', ?, ?)
                ON CONFLICT(lead_id, field_key) DO UPDATE SET
                    field_value = excluded.field_value, updated_at = excluded.updated_at
            """, (lead_id, key, str(value), now, now))
