"""
config.py - Application Settings
===================================
Centralized configuration via pydantic-settings.
All settings can be overridden via environment variables.

State-first architecture: the database path is the most critical setting.
Everything else (LLM, email, search, upload dir) is secondary and swappable.

Author: Privacce Labs
Version: 1.0.0
"""

import os
from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application-wide settings. Override via environment variables."""

    # =====================================================================
    # DATABASE
    # =====================================================================
    # Path to the SQLite database file. This is THE source of truth.
    intake_db_path: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "intake.db"
    )

    # =====================================================================
    # FILE UPLOADS
    # =====================================================================
    upload_dir: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "uploads"
    )
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10MB
    allowed_upload_types: list = ["pdf", "jpg", "jpeg", "png", "tiff", "heic", "docx"]

    # =====================================================================
    # LLM CONFIGURATION (PLACEHOLDER)
    # =====================================================================
    # Provider: 'placeholder' | 'openai' | 'anthropic' | 'local' | 'custom'
    # In placeholder mode, all LLM calls return deterministic test responses.
    # Swap to a real provider by changing this setting and providing API keys.
    llm_provider: str = "placeholder"
    llm_api_url: str = "http://localhost:11434/api/generate"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = 30  # seconds

    # =====================================================================
    # SERVER
    # =====================================================================
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = True

    # =====================================================================
    # DASHBOARD ACCESS CONTROL (OPTIONAL)
    # =====================================================================
    # If both are set, /dashboard and /api/dashboard/* require HTTP Basic Auth.
    dashboard_username: str = ""
    dashboard_password: str = ""

    # =====================================================================
    # EMAIL (PLACEHOLDER)
    # =====================================================================
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # =====================================================================
    # ENRICHMENT / WEB SEARCH
    # =====================================================================
    # Provider: 'placeholder' | 'google' | 'bing'
    search_api_provider: str = "placeholder"
    search_api_key: str = ""
    search_max_results: int = 5
    enrichment_enabled: bool = True

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


# Singleton settings instance
settings = Settings()
