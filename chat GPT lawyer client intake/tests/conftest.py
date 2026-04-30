"""
conftest.py - Shared Test Fixtures
=====================================
Test database setup, FastAPI test client, seed data, and sample field fixtures.

Every test gets a fresh or shared database depending on the fixture used.
The test DB is a temporary file that gets cleaned up automatically.

Author: Privacce Labs
Version: 1.0.0
"""

import os
import sys
import json
import tempfile
import pytest
from datetime import datetime, timezone

# Ensure the project root is on the path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Set test database and upload dir BEFORE importing app modules
_test_db_fd, _test_db_path = tempfile.mkstemp(suffix=".db")
os.close(_test_db_fd)
_test_upload_dir = tempfile.mkdtemp()

os.environ["INTAKE_DB_PATH"] = _test_db_path
os.environ["UPLOAD_DIR"] = _test_upload_dir
os.environ["LLM_PROVIDER"] = "placeholder"

from app.config import settings
settings.intake_db_path = _test_db_path
settings.upload_dir = _test_upload_dir

from app.db.connection import init_database, get_db


def _now_iso() -> str:
    """UTC ISO-8601 timestamp."""
    return datetime.now(timezone.utc).isoformat()


def _seed_test_firm(conn):
    """Insert a default test firm for all tests."""
    now = _now_iso()
    conn.execute("""
        INSERT OR IGNORE INTO firms (
            name, slug, contact_email, notification_emails,
            scheduling_link, coverage_states, coverage_cities,
            score_threshold_qualified, score_threshold_borderline,
            retention_days, followup_max_emails, followup_cadence_days,
            active_escalation_categories, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        "Test Law Firm", "test-firm", "intake@testfirm.com",
        json.dumps(["intake@testfirm.com", "partner@testfirm.com"]),
        "https://calendly.com/testfirm/consult",
        json.dumps(["NY", "NJ", "CT"]),
        json.dumps(["New York", "Manhattan", "Brooklyn"]),
        70, 40,     # thresholds
        365,        # retention days
        3,          # max follow-up emails
        json.dumps([0, 3, 7]),  # cadence
        json.dumps(["HIGH_VALUE"]),
        now, now,
    ))


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Initialize the test database once for the entire test session."""
    init_database(_test_db_path)
    with get_db(_test_db_path) as conn:
        _seed_test_firm(conn)
    yield
    # Cleanup
    try:
        os.unlink(_test_db_path)
    except OSError:
        pass


@pytest.fixture
def db_conn():
    """Provide a database connection for individual tests."""
    from app.db.connection import get_connection
    conn = get_connection(_test_db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def fresh_db():
    """Per-test fresh database for tests that need full isolation."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_database(path)
    with get_db(path) as conn:
        _seed_test_firm(conn)
    yield path
    try:
        os.unlink(path)
    except OSError:
        pass


# =========================================================================
# SAMPLE FIELD FIXTURES
# =========================================================================

@pytest.fixture
def sample_auto_accident_fields():
    """Complete auto accident form fields (Phase 1)."""
    return {
        "case_type": "auto_accident",
        "accident_type": "rear_end",
        "incident_date": "2026-01-15",
        "incident_state": "NY",
        "incident_city": "Manhattan",
        "injury_status": "yes",
        "other_insurance_status": "yes_with_info",
        "other_insurer_name": "State Farm",
        "other_claim_number": "CLM-12345",
        "contact_email": "john@example.com",
        "contact_phone": "555-0100",
    }


@pytest.fixture
def sample_slip_and_fall_fields():
    """Complete slip & fall form fields (Phase 1)."""
    return {
        "case_type": "slip_and_fall",
        "location_type": "store",
        "business_name": "Walmart Supercenter",
        "incident_date": "2026-02-01",
        "incident_state": "CA",
        "incident_city": "Los Angeles",
        "injury_status": "yes",
        "reported_to_property": "yes_incident_report",
        "contact_email": "jane@example.com",
        "contact_phone": "555-0200",
    }


@pytest.fixture
def sample_other_pi_fields():
    """Complete other PI form fields (Phase 1)."""
    return {
        "case_type": "other_pi",
        "description": "Dog bite at neighbor's house, needed stitches.",
        "incident_date": "2026-02-10",
        "incident_state": "TX",
        "incident_city": "Houston",
        "injury_status": "yes",
        "contact_email": "bob@example.com",
    }


@pytest.fixture
def sample_qualified_fields():
    """Fields that should score as QUALIFIED (70+)."""
    return {
        "case_type": "auto_accident",
        "accident_type": "rear_end",
        "incident_date": "2026-01-15",
        "incident_state": "NY",
        "incident_city": "Manhattan",
        "injury_status": "yes",
        "treatment_type": "surgery",
        "liability_indicator": "clear_fault",
        "other_insurance_status": "yes_with_info",
        "other_insurer_name": "State Farm",
        "other_claim_number": "CLM-99999",
        "police_report_status": "yes_with_number",
        "police_report_number": "NYPD-2026-12345",
        "prior_attorney_status": "no",
        "contact_email": "qualified@example.com",
        "contact_phone": "555-9999",
        "fault_description": "Other driver rear-ended me at a red light.",
    }


@pytest.fixture
def sample_borderline_fields():
    """Fields that should score as BORDERLINE (40-69)."""
    return {
        "case_type": "auto_accident",
        "accident_type": "intersection",
        "incident_date": "2025-06-15",  # ~8 months ago
        "incident_state": "NY",
        "injury_status": "yes",
        "treatment_type": "doctor",
        "liability_indicator": "disputed",
        "other_insurance_status": "dont_know",
        "contact_email": "borderline@example.com",
    }


@pytest.fixture
def sample_reject_fields():
    """Fields that should score as REJECT (<40)."""
    return {
        "case_type": "auto_accident",
        "accident_type": "other",
        "incident_date": "2023-01-01",  # >2 years ago
        "incident_state": "NY",
        "injury_status": "no",
        "treatment_type": "none",
        "other_insurance_status": "dont_know",
        "contact_email": "reject@example.com",
    }


# =========================================================================
# CONSTANTS
# =========================================================================

TEST_FIRM_ID = 1
TEST_FIRM_SLUG = "test-firm"
