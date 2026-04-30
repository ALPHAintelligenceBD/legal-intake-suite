"""
connection.py - SQLite Connection Utilities
==============================================
State-first architecture: the database is the master.
All connections enforce foreign keys and use WAL journal mode.

Context manager with auto-commit on success, rollback on error.

Author: Privacce Labs
Version: 1.0.0
"""

import sqlite3
import logging
from contextlib import contextmanager
from typing import Generator

from app.config import settings

logger = logging.getLogger("IntakeDB")


def get_connection(db_path: str = None) -> sqlite3.Connection:
    """
    Create a SQLite connection with:
    - Row factory (access columns by name)
    - Foreign keys enforced
    - WAL journal mode (better concurrent read performance)

    Args:
        db_path: Override database path (used in tests). Defaults to settings.intake_db_path.
    """
    path = db_path or settings.intake_db_path
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def get_db(db_path: str = None) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager for database connections.
    Auto-commits on success, rolls back on error.

    Usage:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO ...")
    """
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_database(db_path: str = None) -> None:
    """
    Initialize all tables and indexes. Idempotent (safe to call multiple times).

    Args:
        db_path: Override database path (used in tests).
    """
    from app.db.schema import TABLES, INDEXES

    conn = get_connection(db_path)
    try:
        for table_name, create_sql in TABLES.items():
            conn.execute(create_sql)
            logger.info(f"Table ensured: {table_name}")

        for index_sql in INDEXES:
            conn.execute(index_sql)

        conn.commit()
        logger.info("Database initialization complete")
    finally:
        conn.close()
