"""
test_db_schema.py - Database Schema Tests
============================================
Verify all 10 tables exist, foreign keys work,
unique constraints enforced, and indexes created.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import pytest
import sqlite3
from datetime import datetime, timezone

from app.db.schema import ALL_TABLE_NAMES, INDEXES
from app.db.connection import init_database, get_db


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


class TestTablesCreated:
    """Verify all expected tables exist in the database."""

    def test_all_tables_created(self, db_conn):
        """All 10 tables should exist after init_database()."""
        cursor = db_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        actual_tables = {row["name"] for row in cursor.fetchall()}

        for expected_table in ALL_TABLE_NAMES:
            assert expected_table in actual_tables, f"Table '{expected_table}' not found"

    def test_expected_table_count(self, db_conn):
        """Should have exactly 10 tables."""
        cursor = db_conn.execute(
            "SELECT COUNT(*) as cnt FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        count = cursor.fetchone()["cnt"]
        assert count == 10, f"Expected 10 tables, got {count}"


class TestForeignKeys:
    """Verify foreign key constraints are enforced."""

    def test_lead_requires_valid_firm(self, fresh_db):
        """Inserting a lead with non-existent firm_id should fail."""
        with get_db(fresh_db) as conn:
            # firm_id=9999 doesn't exist
            with pytest.raises(sqlite3.IntegrityError):
                now = _now_iso()
                conn.execute("""
                    INSERT INTO leads (firm_id, external_id, case_type, template_id,
                                       status, phase, created_at, updated_at)
                    VALUES (9999, 'test-ext-id', 'auto_accident', 'auto_accident',
                            'form_phase', 'form', ?, ?)
                """, (now, now))

    def test_lead_field_requires_valid_lead(self, fresh_db):
        """Inserting a lead_field with non-existent lead_id should fail."""
        with get_db(fresh_db) as conn:
            with pytest.raises(sqlite3.IntegrityError):
                now = _now_iso()
                conn.execute("""
                    INSERT INTO lead_fields (lead_id, field_key, field_value,
                                            source, created_at, updated_at)
                    VALUES (9999, 'test_key', 'test_value', 'form', ?, ?)
                """, (now, now))

    def test_message_requires_valid_lead(self, fresh_db):
        """Inserting a message with non-existent lead_id should fail."""
        with get_db(fresh_db) as conn:
            with pytest.raises(sqlite3.IntegrityError):
                now = _now_iso()
                conn.execute("""
                    INSERT INTO messages (lead_id, role, content, created_at)
                    VALUES (9999, 'user', 'test', ?)
                """, (now,))


class TestUniqueConstraints:
    """Verify unique constraints prevent duplicate data."""

    def test_firm_slug_unique(self, fresh_db):
        """Cannot create two firms with the same slug."""
        with get_db(fresh_db) as conn:
            now = _now_iso()
            # First firm already seeded as 'test-firm'
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO firms (name, slug, contact_email, created_at, updated_at)
                    VALUES ('Duplicate', 'test-firm', 'dup@test.com', ?, ?)
                """, (now, now))

    def test_lead_external_id_unique(self, fresh_db):
        """Cannot create two leads with the same external_id."""
        with get_db(fresh_db) as conn:
            now = _now_iso()
            conn.execute("""
                INSERT INTO leads (firm_id, external_id, case_type, template_id,
                                   status, phase, created_at, updated_at)
                VALUES (1, 'unique-ext-id', 'auto_accident', 'auto_accident',
                        'form_phase', 'form', ?, ?)
            """, (now, now))
            conn.commit()
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO leads (firm_id, external_id, case_type, template_id,
                                       status, phase, created_at, updated_at)
                    VALUES (1, 'unique-ext-id', 'slip_and_fall', 'slip_and_fall',
                            'form_phase', 'form', ?, ?)
                """, (now, now))

    def test_lead_field_key_unique_per_lead(self, fresh_db):
        """Cannot have duplicate field_key for the same lead."""
        with get_db(fresh_db) as conn:
            now = _now_iso()
            # Create a lead first
            conn.execute("""
                INSERT INTO leads (firm_id, external_id, case_type, template_id,
                                   status, phase, created_at, updated_at)
                VALUES (1, 'field-test-lead', 'auto_accident', 'auto_accident',
                        'form_phase', 'form', ?, ?)
            """, (now, now))
            lead_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

            # First field
            conn.execute("""
                INSERT INTO lead_fields (lead_id, field_key, field_value,
                                        source, created_at, updated_at)
                VALUES (?, 'accident_type', 'rear_end', 'form', ?, ?)
            """, (lead_id, now, now))
            conn.commit()

            # Duplicate field_key for same lead
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO lead_fields (lead_id, field_key, field_value,
                                            source, created_at, updated_at)
                    VALUES (?, 'accident_type', 'intersection', 'form', ?, ?)
                """, (lead_id, now, now))


class TestIndexes:
    """Verify all performance indexes are created."""

    def test_indexes_created(self, db_conn):
        """All defined indexes should exist."""
        cursor = db_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
        )
        actual_indexes = {row["name"] for row in cursor.fetchall()}

        for index_sql in INDEXES:
            # Extract index name from CREATE INDEX statement
            # Format: "CREATE INDEX IF NOT EXISTS idx_name ON ..."
            parts = index_sql.split()
            idx_name = parts[5]  # After "CREATE INDEX IF NOT EXISTS"
            assert idx_name in actual_indexes, f"Index '{idx_name}' not found"
