"""
test_db_schema.py - Database Schema Tests
============================================
Verify all tables, columns, indexes, and constraints.
"""

import json
import pytest
from app.db.connection import get_db, init_database


def test_database_initializes(db_path):
    """Database initializes without error."""
    with get_db(db_path) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    table_names = [t[0] for t in tables]
    assert "firms" in table_names
    assert "leads" in table_names


def test_all_12_tables_exist(db_path):
    """All 12 tables are created."""
    expected = {
        "firms", "leads", "lead_fields", "messages", "documents",
        "events", "consents", "escalation_configs", "follow_ups",
        "templates", "enrichment_results", "eligibility_assessments",
    }
    with get_db(db_path) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    actual = {t[0] for t in tables}
    assert expected.issubset(actual), f"Missing tables: {expected - actual}"


def test_firms_table_has_enrichment_columns(db_path):
    """Firms table has enrichment_enabled and enrichment_weights."""
    with get_db(db_path) as conn:
        info = conn.execute("PRAGMA table_info(firms)").fetchall()
    col_names = [row[1] for row in info]
    assert "enrichment_enabled" in col_names
    assert "enrichment_weights" in col_names


def test_leads_table_columns(db_path):
    """Leads table has all expected columns."""
    with get_db(db_path) as conn:
        info = conn.execute("PRAGMA table_info(leads)").fetchall()
    col_names = [row[1] for row in info]
    for col in ["id", "firm_id", "external_id", "case_type", "template_id",
                 "status", "phase", "score_total", "score_bucket",
                 "memo_json", "session_token", "created_at"]:
        assert col in col_names, f"Missing column: {col}"


def test_enrichment_results_table(db_path):
    """Enrichment results table exists with correct columns."""
    with get_db(db_path) as conn:
        info = conn.execute("PRAGMA table_info(enrichment_results)").fetchall()
    col_names = [row[1] for row in info]
    for col in ["lead_id", "dimension", "raw_search_data", "analysis_json",
                 "score", "max_score", "confidence", "status"]:
        assert col in col_names, f"Missing column: {col}"


def test_eligibility_assessments_table(db_path):
    """Eligibility assessments table exists with correct columns."""
    with get_db(db_path) as conn:
        info = conn.execute("PRAGMA table_info(eligibility_assessments)").fetchall()
    col_names = [row[1] for row in info]
    for col in ["lead_id", "case_type", "pathway", "qualification_status",
                 "factors_json", "notes"]:
        assert col in col_names, f"Missing column: {col}"


def test_foreign_keys_enforced(db_path):
    """Foreign key constraints are active."""
    with get_db(db_path) as conn:
        fk = conn.execute("PRAGMA foreign_keys").fetchone()
    assert fk[0] == 1


def test_lead_fields_unique_constraint(db_path, firm_id):
    """lead_fields has UNIQUE(lead_id, field_key)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        conn.execute("""
            INSERT INTO leads (firm_id, external_id, case_type, template_id,
                status, phase, current_step, session_token, created_at, updated_at)
            VALUES (?, 'test_ext', 'family_based', 'family_based',
                'form_phase', 'form', 'step_1', 'tok', ?, ?)
        """, (firm_id, now, now))
        lid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        conn.execute("""
            INSERT INTO lead_fields (lead_id, field_key, field_value, source, created_at, updated_at)
            VALUES (?, 'test_key', 'val1', 'form', ?, ?)
        """, (lid, now, now))

        # INSERT OR REPLACE should work
        conn.execute("""
            INSERT INTO lead_fields (lead_id, field_key, field_value, source, created_at, updated_at)
            VALUES (?, 'test_key', 'val2', 'form', ?, ?)
            ON CONFLICT(lead_id, field_key) DO UPDATE SET field_value = excluded.field_value
        """, (lid, now, now))

        val = conn.execute(
            "SELECT field_value FROM lead_fields WHERE lead_id = ? AND field_key = 'test_key'", (lid,)
        ).fetchone()
        assert val[0] == "val2"


def test_indexes_exist(db_path):
    """Key indexes are created."""
    with get_db(db_path) as conn:
        indexes = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
    idx_names = [i[0] for i in indexes]
    assert any("leads" in n for n in idx_names)


def test_enrichment_results_unique_constraint(db_path, lead_id):
    """enrichment_results has UNIQUE(lead_id, dimension)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO enrichment_results
                (lead_id, dimension, score, max_score, confidence, status, created_at, updated_at)
            VALUES (?, 'country_conditions', 15, 25, 0.8, 'completed', ?, ?)
        """, (lead_id, now, now))
        conn.execute("""
            INSERT OR REPLACE INTO enrichment_results
                (lead_id, dimension, score, max_score, confidence, status, created_at, updated_at)
            VALUES (?, 'country_conditions', 20, 25, 0.9, 'completed', ?, ?)
        """, (lead_id, now, now))
        count = conn.execute(
            "SELECT COUNT(*) FROM enrichment_results WHERE lead_id = ? AND dimension = 'country_conditions'",
            (lead_id,)
        ).fetchone()[0]
        assert count == 1


def test_wal_mode_enabled(db_path):
    """WAL journal mode is set."""
    with get_db(db_path) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()
    assert mode[0] == "wal"


def test_idempotent_init(db_path):
    """Running init_database twice doesn't error."""
    init_database(db_path)
    init_database(db_path)
    with get_db(db_path) as conn:
        tables = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()
    assert tables[0] >= 12


def test_firm_insert_and_read(db_path):
    """Can insert and read a firm."""
    with get_db(db_path) as conn:
        conn.execute("""
            INSERT INTO firms (name, slug, contact_email, created_at, updated_at)
            VALUES ('Test Firm', 'test', 'test@test.com', datetime('now'), datetime('now'))
        """)
        row = conn.execute("SELECT name, slug FROM firms WHERE slug = 'test'").fetchone()
    assert row[0] == "Test Firm"
    assert row[1] == "test"


def test_events_table_columns(db_path):
    """Events table has required columns for audit trail."""
    with get_db(db_path) as conn:
        info = conn.execute("PRAGMA table_info(events)").fetchall()
    col_names = [row[1] for row in info]
    for col in ["lead_id", "firm_id", "event_type", "event_data", "created_at"]:
        assert col in col_names
