"""
schema.py - Database Schema for Immigration Intake
====================================================
SQLite database initialization. State-first architecture:
the database is the master, not the LLM.

All tables use:
- INTEGER PRIMARY KEY (SQLite auto-increment)
- created_at / updated_at timestamps (UTC ISO-8601 strings)
- Foreign keys enforced via PRAGMA foreign_keys = ON

Author: Privacce Labs
Version: 1.0.0
"""

SCHEMA_VERSION = 1

TABLES = {

    # =========================================================================
    # FIRMS - Law firm configuration and settings
    # =========================================================================
    "firms": """
        CREATE TABLE IF NOT EXISTS firms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            contact_email TEXT NOT NULL,
            notification_emails TEXT DEFAULT '[]',
            scheduling_link TEXT,
            coverage_states TEXT DEFAULT '[]',
            coverage_cities TEXT DEFAULT '[]',
            score_threshold_qualified INTEGER DEFAULT 70,
            score_threshold_borderline INTEGER DEFAULT 40,
            retention_days INTEGER DEFAULT 365,
            followup_max_emails INTEGER DEFAULT 3,
            followup_cadence_days TEXT DEFAULT '[0, 3, 7]',
            active_escalation_categories TEXT DEFAULT '["DEADLINE_CRITICAL", "DETENTION"]',
            config_json TEXT DEFAULT '{}',
            enrichment_weights TEXT DEFAULT '{}',
            enrichment_enabled INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """,

    # =========================================================================
    # LEADS - Core lead record, one per intake session
    # =========================================================================
    "leads": """
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firm_id INTEGER NOT NULL,
            external_id TEXT NOT NULL UNIQUE,
            case_type TEXT NOT NULL,
            template_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'form_phase',
            phase TEXT NOT NULL DEFAULT 'form',
            current_step TEXT,
            score_total INTEGER,
            score_bucket TEXT,
            score_breakdown TEXT,
            value_signals TEXT,
            escalation_flags TEXT DEFAULT '[]',
            urgency_level TEXT DEFAULT 'normal',
            memo_json TEXT,
            recommended_next_action TEXT,
            source TEXT,
            utm_campaign TEXT,
            utm_medium TEXT,
            contact_email TEXT,
            contact_phone TEXT,
            preferred_contact TEXT DEFAULT 'email',
            session_token TEXT,
            completed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (firm_id) REFERENCES firms(id)
        )
    """,

    # =========================================================================
    # LEAD_FIELDS - Key-value store for all structured data extracted from lead
    # Template-agnostic: different templates produce different field keys.
    # =========================================================================
    "lead_fields": """
        CREATE TABLE IF NOT EXISTS lead_fields (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            field_key TEXT NOT NULL,
            field_value TEXT,
            source TEXT NOT NULL DEFAULT 'form',
            confidence REAL DEFAULT 1.0,
            step_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id),
            UNIQUE(lead_id, field_key)
        )
    """,

    # =========================================================================
    # MESSAGES - Full chat transcript (Phase 2 + any Phase 1 notes)
    # =========================================================================
    "messages": """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            phase TEXT NOT NULL DEFAULT 'chat',
            question_id TEXT,
            metadata TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id)
        )
    """,

    # =========================================================================
    # DOCUMENTS - Uploaded files linked to leads
    # =========================================================================
    "documents": """
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            external_id TEXT NOT NULL UNIQUE,
            original_filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            file_type TEXT NOT NULL,
            file_size_bytes INTEGER NOT NULL,
            doc_type_guess TEXT,
            extracted_dates TEXT DEFAULT '[]',
            extracted_names TEXT DEFAULT '[]',
            summary TEXT,
            extraction_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id)
        )
    """,

    # =========================================================================
    # EVENTS - Audit trail for all state changes
    # Every action is logged. This is non-negotiable for compliance.
    # =========================================================================
    "events": """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER,
            firm_id INTEGER,
            event_type TEXT NOT NULL,
            event_data TEXT DEFAULT '{}',
            actor TEXT DEFAULT 'system',
            created_at TEXT NOT NULL
        )
    """,

    # =========================================================================
    # CONSENTS - GDPR/privacy consent tracking
    # =========================================================================
    "consents": """
        CREATE TABLE IF NOT EXISTS consents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            consent_type TEXT NOT NULL,
            granted INTEGER NOT NULL DEFAULT 0,
            ip_address TEXT,
            user_agent TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id)
        )
    """,

    # =========================================================================
    # ESCALATION_CONFIGS - Per-firm escalation category overrides
    # Each firm can enable/disable trigger categories independently.
    # =========================================================================
    "escalation_configs": """
        CREATE TABLE IF NOT EXISTS escalation_configs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firm_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0,
            config_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (firm_id) REFERENCES firms(id),
            UNIQUE(firm_id, category)
        )
    """,

    # =========================================================================
    # FOLLOW_UPS - Scheduled follow-up emails for borderline leads
    # "Scheduler" here means email cadence only, NOT consult booking.
    # =========================================================================
    "follow_ups": """
        CREATE TABLE IF NOT EXISTS follow_ups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            firm_id INTEGER NOT NULL,
            sequence_number INTEGER NOT NULL,
            scheduled_at TEXT NOT NULL,
            sent_at TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            cancel_reason TEXT,
            email_subject TEXT,
            email_body TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id),
            FOREIGN KEY (firm_id) REFERENCES firms(id)
        )
    """,

    # =========================================================================
    # TEMPLATES - Template metadata (data lives in JSON files, metadata in DB)
    # =========================================================================
    "templates": """
        CREATE TABLE IF NOT EXISTS templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            practice_area TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            active INTEGER NOT NULL DEFAULT 1,
            config_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """,

    # =========================================================================
    # ENRICHMENT_RESULTS - Web intelligence per lead per dimension
    # =========================================================================
    "enrichment_results": """
        CREATE TABLE IF NOT EXISTS enrichment_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            dimension TEXT NOT NULL,
            raw_search_data TEXT,
            analysis_json TEXT,
            score INTEGER,
            max_score INTEGER DEFAULT 25,
            confidence REAL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id),
            UNIQUE(lead_id, dimension)
        )
    """,

    # =========================================================================
    # ELIGIBILITY_ASSESSMENTS - Deterministic pathway assessments per lead
    # =========================================================================
    "eligibility_assessments": """
        CREATE TABLE IF NOT EXISTS eligibility_assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            case_type TEXT NOT NULL,
            pathway TEXT NOT NULL,
            qualification_status TEXT NOT NULL,
            factors_json TEXT DEFAULT '{}',
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id)
        )
    """,
}

# =========================================================================
# INDEXES - For query performance
# =========================================================================
INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_leads_firm_id ON leads(firm_id)",
    "CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status)",
    "CREATE INDEX IF NOT EXISTS idx_leads_external_id ON leads(external_id)",
    "CREATE INDEX IF NOT EXISTS idx_leads_case_type ON leads(case_type)",
    "CREATE INDEX IF NOT EXISTS idx_leads_score_bucket ON leads(score_bucket)",
    "CREATE INDEX IF NOT EXISTS idx_leads_created_at ON leads(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_lead_fields_lead_id ON lead_fields(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_lead_fields_key ON lead_fields(field_key)",
    "CREATE INDEX IF NOT EXISTS idx_messages_lead_id ON messages(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_documents_lead_id ON documents(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_lead_id ON events(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type)",
    "CREATE INDEX IF NOT EXISTS idx_events_created_at ON events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_follow_ups_lead_id ON follow_ups(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_follow_ups_status ON follow_ups(status)",
    "CREATE INDEX IF NOT EXISTS idx_follow_ups_scheduled ON follow_ups(scheduled_at)",
    "CREATE INDEX IF NOT EXISTS idx_consents_lead_id ON consents(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_enrichment_lead_id ON enrichment_results(lead_id)",
    "CREATE INDEX IF NOT EXISTS idx_enrichment_dimension ON enrichment_results(dimension)",
    "CREATE INDEX IF NOT EXISTS idx_eligibility_lead_id ON eligibility_assessments(lead_id)",
]

# All table names for verification
ALL_TABLE_NAMES = list(TABLES.keys())
