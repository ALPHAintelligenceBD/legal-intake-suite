"""
accounting_db.py - Accounting Database Setup and Utilities
===========================================================
Database layer for the BHR Receipt Agent accounting system.
Handles SQLite database initialization, connections, and utility functions.

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import sqlite3
import logging
from datetime import datetime, timezone
from contextlib import contextmanager
from typing import Optional, Dict, Any, List

# =============================================================================
# CONFIGURATION
# =============================================================================

# Database path - stored in same directory as this file by default
# NOTE: Change this path for production deployment
ACCOUNTING_DB_PATH = os.getenv(
    "ACCOUNTING_DB_PATH",
    os.path.join(os.path.dirname(__file__), "accounting.db")
)

# Path to existing BHR database for reading cases/billable_reports
# NOTE: Update this path to match your deployment
BHR_DB_PATH = os.getenv("LG5_DATABASE_PATH", "lg5_billable_tracker.db")

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("AccountingDB")

# =============================================================================
# DATABASE CONNECTION UTILITIES
# =============================================================================

def get_accounting_db_connection() -> sqlite3.Connection:
    """
    Create a connection to the accounting database.
    Uses row factory for dict-like access to rows.

    Returns:
        sqlite3.Connection: Database connection with row factory enabled
    """
    conn = sqlite3.connect(ACCOUNTING_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_bhr_db_connection() -> sqlite3.Connection:
    """
    Create a read-only connection to the existing BHR database.
    Used for fetching cases and billable_reports.

    Returns:
        sqlite3.Connection: Database connection to BHR database
    """
    conn = sqlite3.connect(BHR_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_accounting_db():
    """
    Context manager for accounting database connections.
    Automatically commits on success, rolls back on error.

    Usage:
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM clients")
    """
    conn = get_accounting_db_connection()
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database error: {e}")
        raise e
    finally:
        conn.close()


@contextmanager
def get_bhr_db():
    """
    Context manager for BHR database connections (read-only operations).

    Usage:
        with get_bhr_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM cases WHERE user_id = ?", (user_id,))
    """
    conn = get_bhr_db_connection()
    try:
        yield conn
    finally:
        conn.close()


# =============================================================================
# DATABASE INITIALIZATION
# =============================================================================

def init_accounting_database():
    """
    Initialize the accounting database with all required tables.
    Call this on application startup.

    Creates tables for:
    - clients: Client information
    - invoices: Invoice records
    - invoice_line_items: Itemized billing (no block billing per NY standards)
    - pending_approvals: Human-in-the-loop approval queue
    - payment_log: Immutable payment audit trail
    - invoice_log: Immutable invoice change audit trail
    - notification_log: Per-lawyer notification records
    - reminder_log: Payment reminder tracking
    - scheduler_state: Database polling scheduler state
    - tax_config: Per-user tax configuration

    NOTE: Extend jurisdiction here for other states/countries (currently NY)
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # =================================================================
        # CLIENTS TABLE
        # =================================================================
        # Stores client information for invoicing
        # EXTENSIBILITY: Add more client fields as needed (address, notes, etc.)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS clients (
                client_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                client_name TEXT NOT NULL,
                email TEXT,
                phone TEXT,
                intake_date TEXT,
                work_type TEXT,
                payment_terms_days INTEGER DEFAULT 30,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # INVOICES TABLE
        # =================================================================
        # Main invoice records
        # EXTENSIBILITY: Add more invoice fields as needed
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS invoices (
                invoice_id TEXT PRIMARY KEY,
                invoice_number INTEGER NOT NULL,
                client_id TEXT,
                client_name TEXT,
                case_id TEXT NOT NULL,
                case_name TEXT,
                user_id INTEGER NOT NULL,
                invoice_date TEXT,
                due_date TEXT,
                billing_type TEXT CHECK(billing_type IN ('HOURLY', 'FIXED')),
                subtotal REAL,
                tax_rate REAL,
                tax_amount REAL,
                total REAL,
                payment_status TEXT CHECK(payment_status IN ('unpaid', 'partial', 'paid')) DEFAULT 'unpaid',
                amount_paid REAL DEFAULT 0,
                work_summary TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (client_id) REFERENCES clients(client_id)
            )
        """)
        
        # Migration: Add client_name column if it doesn't exist (for existing databases)
        try:
            cursor.execute("ALTER TABLE invoices ADD COLUMN client_name TEXT")
            logger.info("Added client_name column to invoices table")
        except sqlite3.OperationalError:
            pass  # Column already exists

        # =================================================================
        # MIGRATION: Add address columns to clients table
        # =================================================================
        # Mailing address fields
        address_columns = [
            ("street_address", "TEXT"),
            ("city", "TEXT"),
            ("state", "TEXT DEFAULT 'NY'"),
            ("zip_code", "TEXT"),
            # Billing address fields (if different from mailing)
            ("billing_street_address", "TEXT"),
            ("billing_city", "TEXT"),
            ("billing_state", "TEXT"),
            ("billing_zip_code", "TEXT"),
            ("use_separate_billing_address", "INTEGER DEFAULT 0"),
        ]

        for col_name, col_type in address_columns:
            try:
                cursor.execute(f"ALTER TABLE clients ADD COLUMN {col_name} {col_type}")
                logger.info(f"Added {col_name} column to clients table")
            except sqlite3.OperationalError:
                pass  # Column already exists

        # =================================================================
        # INVOICE LINE ITEMS TABLE
        # =================================================================
        # Itemized billing - no block billing per NY legal billing standards
        # Each task should be a separate line item with specific description
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS invoice_line_items (
                line_item_id TEXT PRIMARY KEY,
                invoice_id TEXT NOT NULL,
                description TEXT NOT NULL,
                service_date TEXT,
                billing_type TEXT CHECK(billing_type IN ('HOURLY', 'FIXED')),
                hours REAL,
                hourly_rate REAL,
                fixed_amount REAL,
                amount REAL NOT NULL,
                FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id)
            )
        """)

        # =================================================================
        # PENDING APPROVALS TABLE
        # =================================================================
        # Human-in-the-loop approval queue for all CRUD operations
        # All changes go through here first, then lawyer approves/rejects
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_approvals (
                approval_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                action_type TEXT CHECK(action_type IN ('CREATE', 'UPDATE', 'DELETE')),
                target_table TEXT,
                target_id TEXT,
                proposed_data TEXT,
                status TEXT CHECK(status IN ('pending', 'approved', 'rejected')) DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # PAYMENT LOG TABLE (IMMUTABLE)
        # =================================================================
        # Audit trail for all payment operations
        # CRITICAL: NEVER DELETE FROM THIS TABLE - prevents double billing/unbilled
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS payment_log (
                log_id TEXT PRIMARY KEY,
                invoice_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                action TEXT CHECK(action IN ('PAYMENT_RECEIVED', 'PAYMENT_REVERSED', 'REFUND')),
                amount REAL NOT NULL,
                previous_status TEXT,
                new_status TEXT,
                timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                notes TEXT
            )
        """)

        # =================================================================
        # INVOICE LOG TABLE (IMMUTABLE)
        # =================================================================
        # Audit trail for all invoice changes
        # CRITICAL: NEVER DELETE FROM THIS TABLE
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS invoice_log (
                log_id TEXT PRIMARY KEY,
                invoice_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                action TEXT CHECK(action IN ('CREATED', 'UPDATED', 'VOIDED')),
                old_data TEXT,
                new_data TEXT,
                timestamp TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # NOTIFICATION LOG TABLE
        # =================================================================
        # Per-lawyer record of all notifications sent
        # Used for in-app notifications and email tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notification_log (
                notification_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                notification_type TEXT,
                content TEXT,
                delivery_method TEXT,
                email_text TEXT,
                delivered_at TEXT DEFAULT CURRENT_TIMESTAMP,
                read_at TEXT
            )
        """)

        # =================================================================
        # REMINDER LOG TABLE
        # =================================================================
        # Tracks payment reminders generated and sent
        # CONNECTOR: Update sent_status when email integration added
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reminder_log (
                reminder_id TEXT PRIMARY KEY,
                invoice_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                generated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                email_text TEXT,
                sent_status TEXT CHECK(sent_status IN ('generated', 'sent', 'failed')) DEFAULT 'generated'
            )
        """)

        # =================================================================
        # TREND REPORTS TABLE
        # =================================================================
        # Stores the latest LLM-generated trend analysis per user
        # Single record per user (overwrite/replace)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trend_reports (
                user_id INTEGER PRIMARY KEY,
                generated_at TEXT,
                period_start TEXT,
                period_end TEXT,
                metrics_json TEXT,
                narrative TEXT
            )
        """)

        # =================================================================
        # SCHEDULER STATE TABLE
        # =================================================================
        # Database polling scheduler state
        # Tracks when each scheduled job should next run
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS scheduler_state (
                job_name TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                last_run TEXT,
                next_run TEXT,
                interval_hours REAL,
                enabled INTEGER DEFAULT 1
            )
        """)

        # =================================================================
        # TAX CONFIGURATION TABLE
        # =================================================================
        # Per-user tax rate configuration
        # NOTE: If frontend tax config functionality needed, expose via API endpoint
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tax_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                tax_rate REAL DEFAULT 0.0,
                tax_name TEXT DEFAULT 'Sales Tax',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # FEE DISCLOSURE CONFIGURATION TABLE (NY Part 1215 Compliance)
        # =================================================================
        # Per-user customizable fee disclosure text for receipts
        # Default text follows NY 22 NYCRR Part 1215 requirements
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fee_disclosure_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                disclosure_text TEXT,
                include_on_receipts INTEGER DEFAULT 1,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # RETAINERS TABLE
        # =================================================================
        # Track retainer agreements with clients
        # Supports active, expired, depleted status tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS retainers (
                retainer_id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                retainer_date TEXT NOT NULL,
                retainer_amount REAL NOT NULL,
                retainer_reference TEXT,
                retainer_status TEXT CHECK(retainer_status IN ('active', 'expired', 'depleted', 'none')) DEFAULT 'active',
                balance_remaining REAL,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (client_id) REFERENCES clients(client_id)
            )
        """)

        # =================================================================
        # RETAINER-INVOICE LINKS TABLE
        # =================================================================
        # Links retainers to invoices when funds are applied
        # Tracks how much was applied from each retainer to each invoice
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS retainer_invoice_links (
                link_id TEXT PRIMARY KEY,
                retainer_id TEXT NOT NULL,
                invoice_id TEXT NOT NULL,
                amount_applied REAL NOT NULL,
                applied_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (retainer_id) REFERENCES retainers(retainer_id),
                FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id)
            )
        """)

        # =================================================================
        # CONTACT HISTORY TABLE
        # =================================================================
        # Log communications with clients (calls, emails, meetings, etc.)
        # Includes follow-up tracking for task management
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS contact_history (
                contact_id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                contact_type TEXT CHECK(contact_type IN ('call', 'email', 'meeting', 'letter', 'other')) NOT NULL,
                contact_date TEXT NOT NULL,
                subject TEXT,
                notes TEXT,
                tags TEXT,
                follow_up_date TEXT,
                follow_up_completed INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (client_id) REFERENCES clients(client_id)
            )
        """)

        # =================================================================
        # CLIENT HEALTH SCORES TABLE (NEW - v2.0.0)
        # =================================================================
        # Stores calculated health scores for each client
        # Health score = weighted sum of contact frequency, payment history, etc.
        # Only calculated for clients with at least 1 invoice (per design decision)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS client_health_scores (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                health_score INTEGER NOT NULL,
                factor_contact_days INTEGER,
                factor_payment_prompt INTEGER,
                factor_outstanding INTEGER,
                factor_engagement INTEGER,
                calculated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (client_id) REFERENCES clients(client_id)
            )
        """)

        # =================================================================
        # HOLIDAY CALENDAR TABLE (NEW - v2.0.0)
        # =================================================================
        # System and user-defined holidays for relationship emails
        # send_days_before: how many days before to send the email
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS holiday_calendar (
                id TEXT PRIMARY KEY,
                holiday_name TEXT NOT NULL,
                month INTEGER NOT NULL,
                day INTEGER NOT NULL,
                send_days_before INTEGER DEFAULT 0,
                email_template_key TEXT,
                enabled INTEGER DEFAULT 1,
                created_by INTEGER
            )
        """)

        # =================================================================
        # EMAIL QUEUE TABLE (NEW - v2.0.0)
        # =================================================================
        # Unified email queue for all email types
        # All emails go through this queue for approval/sending
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_queue (
                queue_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                client_id TEXT,
                invoice_id TEXT,
                email_type TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                to_email TEXT NOT NULL,
                to_name TEXT,
                status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'sent', 'cancelled', 'failed')),
                requires_approval INTEGER DEFAULT 1,
                approval_id TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                approved_at TEXT,
                sent_at TEXT,
                cancelled_at TEXT,
                cancel_reason TEXT
            )
        """)

        # =================================================================
        # EMAIL CONFIG TABLE (NEW - v2.0.0)
        # =================================================================
        # Per-user email configuration (SMTP settings, approval preferences)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_config (
                user_id INTEGER PRIMARY KEY,
                smtp_enabled INTEGER DEFAULT 0,
                smtp_host TEXT,
                smtp_port INTEGER DEFAULT 587,
                smtp_username TEXT,
                smtp_password_encrypted TEXT,
                smtp_from_email TEXT,
                smtp_from_name TEXT,
                require_approval_for TEXT DEFAULT '["all"]',
                auto_send_enabled_for TEXT DEFAULT '[]',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # EMAIL LOG TABLE (NEW - v2.0.0)
        # =================================================================
        # Audit trail for all sent emails (immutable)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_log (
                log_id TEXT PRIMARY KEY,
                queue_id TEXT,
                user_id INTEGER NOT NULL,
                client_id TEXT,
                email_type TEXT NOT NULL,
                to_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT,
                status TEXT NOT NULL,
                sent_at TEXT,
                error_message TEXT,
                delivery_method TEXT CHECK(delivery_method IN ('smtp', 'mailto', 'manual'))
            )
        """)

        # =================================================================
        # VOICE COMMAND LOG TABLE (NEW - v2.0.0)
        # =================================================================
        # Audit trail for all voice commands processed
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS voice_command_log (
                log_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                transcription TEXT,
                confidence REAL,
                intent_type TEXT,
                entities TEXT,
                action_taken TEXT,
                requires_approval INTEGER DEFAULT 0,
                approval_id TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # =================================================================
        # BHR INVOICE LINKS TABLE (NEW - v2.0.0)
        # =================================================================
        # Links BHR sessions/activities to invoices for double-billing prevention
        # Tracks which BHR records have been "claimed" by which invoice
        # override_allowed: lawyer can explicitly re-include if needed
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bhr_invoice_links (
                link_id TEXT PRIMARY KEY,
                bhr_activity_id TEXT NOT NULL,
                bhr_session_id TEXT,
                invoice_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                hours_claimed REAL,
                amount_claimed REAL,
                override_previous INTEGER DEFAULT 0,
                linked_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id)
            )
        """)

        # =================================================================
        # MIGRATION: Add new columns to clients table (v2.0.0)
        # =================================================================
        new_client_columns = [
            ("date_of_birth", "TEXT"),
            ("email_opt_out", "INTEGER DEFAULT 0"),
            ("notification_frequency", "TEXT DEFAULT 'immediate'"),
        ]

        for col_name, col_type in new_client_columns:
            try:
                cursor.execute(f"ALTER TABLE clients ADD COLUMN {col_name} {col_type}")
                logger.info(f"Added {col_name} column to clients table")
            except sqlite3.OperationalError:
                pass  # Column already exists

        # =================================================================
        # MIGRATION: Add action_type values for emails (v2.0.0)
        # =================================================================
        # Note: SQLite doesn't support ALTER TABLE to modify CHECK constraints
        # The pending_approvals table already has action_type CHECK
        # We handle EMAIL_SEND and DOCUMENT_GENERATE in application code

        # =================================================================
        # CREATE INDEXES FOR PERFORMANCE
        # =================================================================
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_clients_user ON clients(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_invoices_user ON invoices(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_invoices_client ON invoices(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_invoices_case ON invoices(case_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(payment_status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_invoices_due ON invoices(due_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_line_items_invoice ON invoice_line_items(invoice_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_payment_log_invoice ON payment_log(invoice_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_log_user ON notification_log(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_scheduler_state_user ON scheduler_state(user_id)")

        # Indexes for new tables (v1.1.0)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_retainers_client ON retainers(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_retainers_user ON retainers(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_retainers_status ON retainers(retainer_status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_retainer_links_retainer ON retainer_invoice_links(retainer_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_retainer_links_invoice ON retainer_invoice_links(invoice_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contact_history_client ON contact_history(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contact_history_user ON contact_history(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contact_history_date ON contact_history(contact_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contact_history_followup ON contact_history(follow_up_date)")

        # Indexes for new tables (v2.0.0)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_health_scores_client ON client_health_scores(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_health_scores_user ON client_health_scores(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_health_scores_score ON client_health_scores(health_score)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_queue_user ON email_queue(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_queue_status ON email_queue(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_queue_client ON email_queue(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_log_user ON email_log(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_log_client ON email_log(client_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_voice_log_user ON voice_command_log(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_bhr_links_invoice ON bhr_invoice_links(invoice_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_bhr_links_activity ON bhr_invoice_links(bhr_activity_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_holiday_calendar_month ON holiday_calendar(month)")

        logger.info("Accounting database initialized successfully")


def init_scheduler_jobs_for_user(user_id: int):
    """
    Initialize scheduler jobs for a new user.
    Sets up all scheduled jobs with their default intervals.

    Args:
        user_id: The user ID to create scheduler jobs for

    Jobs created:
    - reminder_check: Every 3 hours
    - daily_summary: Every 24 hours (9 AM target)
    - weekly_trend: Every 168 hours (Monday 9 AM target)
    - health_score: Every 24 hours (midnight target)
    - communication_suggestions: Every 24 hours (9 AM target)
    - birthday_holiday: Every 24 hours (8 AM target)
    """
    now = datetime.now(timezone.utc).isoformat()

    jobs = [
        ("reminder_check", 3.0),            # Every 3 hours
        ("daily_summary", 24.0),            # Every 24 hours
        ("weekly_trend", 168.0),            # Every 168 hours (weekly)
        ("health_score", 24.0),             # Every 24 hours (midnight)
        ("communication_suggestions", 24.0), # Every 24 hours (9 AM)
        ("birthday_holiday", 24.0),          # Every 24 hours (8 AM)
    ]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        for job_name, interval_hours in jobs:
            # Check if job already exists for this user
            cursor.execute(
                "SELECT job_name FROM scheduler_state WHERE job_name = ? AND user_id = ?",
                (f"{job_name}_{user_id}", user_id)
            )
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO scheduler_state (job_name, user_id, last_run, next_run, interval_hours, enabled)
                    VALUES (?, ?, ?, ?, ?, 1)
                """, (f"{job_name}_{user_id}", user_id, now, now, interval_hours))

        logger.info(f"Scheduler jobs initialized for user {user_id}")


def init_tax_config_for_user(user_id: int, tax_rate: float = 0.0):
    """
    Initialize tax configuration for a new user.

    Args:
        user_id: The user ID to create tax config for
        tax_rate: Default tax rate (default 0.0 - lawyer sets their rate)

    NOTE: If frontend tax config functionality needed, expose via API endpoint
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM tax_config WHERE user_id = ?",
            (user_id,)
        )
        if not cursor.fetchone():
            cursor.execute("""
                INSERT INTO tax_config (user_id, tax_rate, tax_name, updated_at)
                VALUES (?, ?, 'Sales Tax', ?)
            """, (user_id, tax_rate, datetime.now(timezone.utc).isoformat()))
            logger.info(f"Tax config initialized for user {user_id}")


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def get_next_invoice_number(user_id: int) -> int:
    """
    Get the next invoice number for a user.
    Invoice numbers are sequential per user: 1, 2, 3, ...

    Args:
        user_id: The user ID to get next invoice number for

    Returns:
        int: The next invoice number (1 if first invoice)
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT MAX(invoice_number) as max_num FROM invoices WHERE user_id = ?",
            (user_id,)
        )
        result = cursor.fetchone()
        if result and result["max_num"]:
            return result["max_num"] + 1
        return 1


def format_invoice_id(invoice_number: int) -> str:
    """
    Format an invoice number into the display ID format.

    Args:
        invoice_number: The sequential invoice number

    Returns:
        str: Formatted invoice ID (e.g., "INV-001")
    """
    return f"INV-{invoice_number:03d}"


def get_user_tax_rate(user_id: int) -> float:
    """
    Get the tax rate configured for a user.

    Args:
        user_id: The user ID to get tax rate for

    Returns:
        float: The tax rate (0.0 if not configured)
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT tax_rate FROM tax_config WHERE user_id = ?",
            (user_id,)
        )
        result = cursor.fetchone()
        if result:
            return result["tax_rate"]
        return 0.0


def check_invoice_exists_for_case(user_id: int, case_id: str) -> bool:
    """
    Check if an invoice already exists for a given case.
    Used to prevent duplicate invoices.

    Args:
        user_id: The user ID
        case_id: The case ID to check

    Returns:
        bool: True if invoice exists, False otherwise
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT invoice_id FROM invoices WHERE user_id = ? AND case_id = ?",
            (user_id, case_id)
        )
        return cursor.fetchone() is not None


def get_billable_reports_for_case(user_id: int, case_id: str) -> List[Dict[str, Any]]:
    """
    Fetch all billable reports for a case from the BHR database.
    Auto-pulls work summaries for invoice generation.

    Args:
        user_id: The user ID
        case_id: The case ID to fetch reports for

    Returns:
        List of billable report records with dates mentioned properly
        
    NOTE: Returns empty list if BHR database/tables don't exist.
    """
    try:
        with get_bhr_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, case_id, report_json, period_start, period_end,
                       total_hours, generated_at
                FROM billable_reports
                WHERE user_id = ? AND case_id = ?
                ORDER BY generated_at DESC
            """, (user_id, case_id))

            reports = []
            for row in cursor.fetchall():
                reports.append({
                    "id": row["id"],
                    "case_id": row["case_id"],
                    "report_json": row["report_json"],
                    "period_start": row["period_start"],
                    "period_end": row["period_end"],
                    "total_hours": row["total_hours"],
                    "generated_at": row["generated_at"],
                })
            return reports
    except Exception as e:
        logger.warning(f"Could not query billable_reports table: {e}")
        return []


def get_case_info(user_id: int, case_id: str) -> Optional[Dict[str, Any]]:
    """
    Fetch case information from the BHR database.

    Args:
        user_id: The user ID
        case_id: The case ID to fetch

    Returns:
        Case information dict or None if not found
        
    NOTE: Returns None if BHR database/tables don't exist.
    """
    try:
        with get_bhr_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT case_id, client_name, case_title, jurisdiction,
                       matter_type, status, created_at
                FROM cases
                WHERE user_id = ? AND case_id = ?
            """, (user_id, case_id))

            row = cursor.fetchone()
            if row:
                return {
                    "case_id": row["case_id"],
                    "client_name": row["client_name"],
                    "case_title": row["case_title"],
                    "jurisdiction": row["jurisdiction"],
                    "matter_type": row["matter_type"],
                    "status": row["status"],
                    "created_at": row["created_at"],
                }
            return None
    except Exception as e:
        logger.warning(f"Could not query cases table: {e}")
        return None


def get_closed_cases_without_invoices(user_id: int) -> List[Dict[str, Any]]:
    """
    Find cases that are closed but have no invoice.
    Used for unbilled work detection.

    Args:
        user_id: The user ID

    Returns:
        List of case records that are closed but unbilled
        
    NOTE: Returns empty list if BHR cases table doesn't exist.
    """
    # First get all closed cases from BHR database
    closed_cases = []
    try:
        with get_bhr_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT case_id, client_name, case_title, created_at
                FROM cases
                WHERE user_id = ? AND status = 'closed'
            """, (user_id,))

            for row in cursor.fetchall():
                closed_cases.append({
                    "case_id": row["case_id"],
                    "client_name": row["client_name"],
                    "case_title": row["case_title"],
                    "created_at": row["created_at"],
                })
    except Exception as e:
        # BHR database or cases table may not exist
        logger.warning(f"Could not query cases table: {e}")
        return []

    # Then check which ones have no invoice
    unbilled = []
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        for case in closed_cases:
            cursor.execute(
                "SELECT invoice_id FROM invoices WHERE user_id = ? AND case_id = ?",
                (user_id, case["case_id"])
            )
            if not cursor.fetchone():
                unbilled.append(case)

    return unbilled


# =============================================================================
# DATABASE HEALTH CHECK
# =============================================================================

# Default NY Part 1215 fee disclosure text
DEFAULT_NY_FEE_DISCLOSURE = """FEE DISCLOSURE (22 NYCRR Part 1215)

This invoice represents legal services rendered pursuant to our written fee agreement. The scope of representation and fee arrangement are as stated in our engagement letter.

CLIENT RIGHTS: If you have a dispute regarding fees, you may have the right to arbitration under the New York State Fee Dispute Resolution Program (22 NYCRR Part 137). For information, contact the local bar association or visit the NYS Unified Court System website."""


def get_fee_disclosure_config(user_id: int) -> Dict[str, Any]:
    """
    Get the fee disclosure configuration for a user.
    Returns default NY disclosure if not configured.

    Args:
        user_id: The user ID

    Returns:
        Dict with disclosure_text and include_on_receipts
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT disclosure_text, include_on_receipts FROM fee_disclosure_config WHERE user_id = ?",
            (user_id,)
        )
        row = cursor.fetchone()
        if row:
            return {
                "disclosure_text": row["disclosure_text"] or DEFAULT_NY_FEE_DISCLOSURE,
                "include_on_receipts": bool(row["include_on_receipts"]),
            }
        # Return default if not configured
        return {
            "disclosure_text": DEFAULT_NY_FEE_DISCLOSURE,
            "include_on_receipts": True,
        }


def init_fee_disclosure_for_user(user_id: int):
    """
    Initialize fee disclosure configuration for a new user.
    Uses default NY Part 1215 disclosure text.

    Args:
        user_id: The user ID to create config for
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM fee_disclosure_config WHERE user_id = ?",
            (user_id,)
        )
        if not cursor.fetchone():
            cursor.execute("""
                INSERT INTO fee_disclosure_config (user_id, disclosure_text, include_on_receipts, updated_at)
                VALUES (?, ?, 1, ?)
            """, (user_id, DEFAULT_NY_FEE_DISCLOSURE, datetime.now(timezone.utc).isoformat()))
            logger.info(f"Fee disclosure config initialized for user {user_id}")


def init_default_holidays():
    """
    Initialize the holiday calendar with default US holidays.
    Only inserts if the table is empty (first-time setup).

    Default holidays:
    - New Year's Day (Jan 1)
    - Valentine's Day (Feb 14)
    - Independence Day (Jul 4)
    - Thanksgiving (Nov 28 - approximate)
    - Christmas (Dec 25)
    """
    import uuid

    default_holidays = [
        ("New Year's Day", 1, 1, 0, "new_year"),
        ("Valentine's Day", 2, 14, 1, "valentines"),
        ("Independence Day", 7, 4, 1, "independence"),
        ("Thanksgiving", 11, 28, 1, "thanksgiving"),
        ("Christmas", 12, 25, 3, "christmas"),
        ("Easter", 4, 9, 1, "easter"),  # Approximate - varies by year
    ]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM holiday_calendar")
        if cursor.fetchone()["count"] == 0:
            for name, month, day, days_before, template_key in default_holidays:
                cursor.execute("""
                    INSERT INTO holiday_calendar
                    (id, holiday_name, month, day, send_days_before, email_template_key, enabled, created_by)
                    VALUES (?, ?, ?, ?, ?, ?, 1, NULL)
                """, (str(uuid.uuid4()), name, month, day, days_before, template_key))
            logger.info("Default holidays initialized")


def init_email_config_for_user(user_id: int):
    """
    Initialize email configuration for a new user.
    Default: SMTP disabled, all emails require approval.

    Args:
        user_id: The user ID to create config for
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT user_id FROM email_config WHERE user_id = ?",
            (user_id,)
        )
        if not cursor.fetchone():
            cursor.execute("""
                INSERT INTO email_config
                (user_id, smtp_enabled, require_approval_for, auto_send_enabled_for, updated_at)
                VALUES (?, 0, '["all"]', '[]', ?)
            """, (user_id, datetime.now(timezone.utc).isoformat()))
            logger.info(f"Email config initialized for user {user_id}")


def get_email_config(user_id: int) -> Dict[str, Any]:
    """
    Get email configuration for a user.

    Args:
        user_id: The user ID

    Returns:
        Dict with email configuration
    """
    import json

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT smtp_enabled, smtp_host, smtp_port, smtp_username,
                   smtp_from_email, smtp_from_name, require_approval_for,
                   auto_send_enabled_for
            FROM email_config WHERE user_id = ?
        """, (user_id,))
        row = cursor.fetchone()
        if row:
            return {
                "smtp_enabled": bool(row["smtp_enabled"]),
                "smtp_host": row["smtp_host"],
                "smtp_port": row["smtp_port"],
                "smtp_username": row["smtp_username"],
                "smtp_from_email": row["smtp_from_email"],
                "smtp_from_name": row["smtp_from_name"],
                "require_approval_for": json.loads(row["require_approval_for"] or '["all"]'),
                "auto_send_enabled_for": json.loads(row["auto_send_enabled_for"] or '[]'),
            }
        # Return defaults if not configured
        return {
            "smtp_enabled": False,
            "smtp_host": None,
            "smtp_port": 587,
            "smtp_username": None,
            "smtp_from_email": None,
            "smtp_from_name": None,
            "require_approval_for": ["all"],
            "auto_send_enabled_for": [],
        }


def get_upcoming_holidays(days_ahead: int = 7) -> List[Dict[str, Any]]:
    """
    Get holidays coming up within the specified number of days.
    Used by the birthday/holiday scheduler.

    Args:
        days_ahead: How many days ahead to look

    Returns:
        List of holiday records that should trigger emails
    """
    from datetime import timedelta

    now = datetime.now()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, holiday_name, month, day, send_days_before, email_template_key
            FROM holiday_calendar
            WHERE enabled = 1
        """)

        upcoming = []
        for row in cursor.fetchall():
            # Check if this holiday falls within our window
            try:
                holiday_date = datetime(now.year, row["month"], row["day"])
                if holiday_date < now:
                    # Holiday already passed this year, check next year
                    holiday_date = datetime(now.year + 1, row["month"], row["day"])

                send_date = holiday_date - timedelta(days=row["send_days_before"])
                days_until_send = (send_date - now).days

                if 0 <= days_until_send <= days_ahead:
                    upcoming.append({
                        "id": row["id"],
                        "holiday_name": row["holiday_name"],
                        "holiday_date": holiday_date.strftime("%Y-%m-%d"),
                        "send_date": send_date.strftime("%Y-%m-%d"),
                        "days_until_send": days_until_send,
                        "email_template_key": row["email_template_key"],
                    })
            except ValueError:
                # Invalid date (e.g., Feb 30)
                continue

        return upcoming


def cancel_pending_reminders_for_invoice(invoice_id: str) -> int:
    """
    Cancel all pending email reminders for an invoice.
    Called when a payment is received to auto-cancel pending reminders.

    Args:
        invoice_id: The invoice ID

    Returns:
        int: Number of reminders cancelled
    """
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE email_queue
            SET status = 'cancelled',
                cancelled_at = ?,
                cancel_reason = 'Payment received'
            WHERE invoice_id = ?
            AND status IN ('pending', 'approved')
            AND email_type IN ('payment_reminder', 'REMINDER')
        """, (now, invoice_id))

        cancelled_count = cursor.rowcount
        if cancelled_count > 0:
            logger.info(f"Auto-cancelled {cancelled_count} pending reminders for invoice {invoice_id}")

        return cancelled_count


def check_database_health() -> Dict[str, Any]:
    """
    Check the health of the accounting database.

    Returns:
        Dict with health status information
    """
    try:
        with get_accounting_db() as conn:
            cursor = conn.cursor()

            # Check table counts
            tables = ["clients", "invoices", "invoice_line_items", "pending_approvals",
                     "payment_log", "invoice_log", "notification_log", "reminder_log",
                     "scheduler_state", "tax_config", "fee_disclosure_config",
                     "retainers", "retainer_invoice_links", "contact_history",
                     "client_health_scores", "holiday_calendar", "email_queue",
                     "email_config", "email_log", "voice_command_log", "bhr_invoice_links"]

            counts = {}
            for table in tables:
                cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
                counts[table] = cursor.fetchone()["count"]

            return {
                "status": "healthy",
                "database_path": ACCOUNTING_DB_PATH,
                "table_counts": counts,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return {
            "status": "unhealthy",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


# =============================================================================
# INITIALIZATION ON IMPORT
# =============================================================================

# Initialize database when module is imported
# This ensures tables exist before any operations
if __name__ == "__main__":
    init_accounting_database()
    print(f"Accounting database initialized at: {ACCOUNTING_DB_PATH}")
    print(check_database_health())
