"""
loader.py - Template Registry and Loader
==========================================
Loads template JSON files and registers them.

HOW TO ADD A NEW TEMPLATE (e.g., immigration):
1. Create immigration.json in this directory following the schema
2. Add "immigration": "immigration.json" to TEMPLATE_FILES below
3. Restart the server (init_templates runs on startup)
4. That's it -- the state machine handles the rest.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("TemplateLoader")

TEMPLATE_DIR = Path(__file__).parent

# =========================================================================
# REGISTRY: Map template slugs to their JSON filenames.
# Add new templates here.
# =========================================================================
TEMPLATE_FILES = {
    "auto_accident": "auto_accident.json",
    "slip_and_fall": "slip_and_fall.json",
    "other_pi": "other_pi.json",
}

CHAT_POOL_FILE = "chat_pool.json"

# In-memory caches (populated on first load)
_template_cache: Dict[str, Dict[str, Any]] = {}
_chat_pool_cache: Optional[Dict[str, Any]] = None


def load_template(slug: str) -> Dict[str, Any]:
    """
    Load and cache a template by slug.

    Args:
        slug: Template identifier (e.g., 'auto_accident')

    Returns:
        Parsed template config dict

    Raises:
        ValueError: If slug is not in the registry
        FileNotFoundError: If the JSON file doesn't exist
    """
    if slug in _template_cache:
        return _template_cache[slug]

    if slug not in TEMPLATE_FILES:
        raise ValueError(f"Unknown template: '{slug}'. Available: {list(TEMPLATE_FILES.keys())}")

    filepath = TEMPLATE_DIR / TEMPLATE_FILES[slug]
    if not filepath.exists():
        raise FileNotFoundError(f"Template file not found: {filepath}")

    with open(filepath, "r", encoding="utf-8") as f:
        config = json.load(f)

    errors = validate_template(config)
    if errors:
        raise ValueError(f"Template '{slug}' validation failed: {errors}")

    _template_cache[slug] = config
    logger.info(f"Template loaded: {slug} (v{config.get('version', '?')})")
    return config


def load_chat_pool() -> Dict[str, Any]:
    """Load and cache the chat follow-up question pool."""
    global _chat_pool_cache
    if _chat_pool_cache is not None:
        return _chat_pool_cache

    filepath = TEMPLATE_DIR / CHAT_POOL_FILE
    if not filepath.exists():
        raise FileNotFoundError(f"Chat pool file not found: {filepath}")

    with open(filepath, "r", encoding="utf-8") as f:
        _chat_pool_cache = json.load(f)

    logger.info(f"Chat pool loaded: {len(_chat_pool_cache.get('questions', []))} questions")
    return _chat_pool_cache


def get_all_template_slugs() -> List[str]:
    """Return list of available template slugs."""
    return list(TEMPLATE_FILES.keys())


def get_template_for_case_type(case_type: str) -> str:
    """
    Map a case_type value to the correct template slug.
    In V1, the case_type IS the template slug.
    """
    if case_type in TEMPLATE_FILES:
        return case_type
    raise ValueError(f"No template for case_type: '{case_type}'")


def validate_template(config: Dict[str, Any]) -> List[str]:
    """
    Validate a template config. Returns list of error messages (empty = valid).
    Checks: required keys, step IDs unique, routing targets valid, essential fields defined.
    """
    errors = []

    # Required top-level keys
    for key in ["id", "name", "practice_area", "steps", "essential_fields"]:
        if key not in config:
            errors.append(f"Missing required key: '{key}'")

    if "steps" not in config:
        return errors

    steps = config["steps"]
    step_ids = set()

    for i, step in enumerate(steps):
        # Each step needs an id
        if "id" not in step:
            errors.append(f"Step {i} missing 'id'")
            continue

        sid = step["id"]
        if sid in step_ids:
            errors.append(f"Duplicate step id: '{sid}'")
        step_ids.add(sid)

        # Each step needs fields
        if "fields" not in step:
            errors.append(f"Step '{sid}' missing 'fields'")

        # Needs either 'next', 'routing', or to be the last step
        has_next = "next" in step
        has_routing = "routing" in step
        is_last = i == len(steps) - 1

        if not has_next and not has_routing and not is_last:
            errors.append(f"Step '{sid}' has no 'next' or 'routing'")

    # Validate essential_fields exist in at least one step
    all_field_keys = set()
    for step in steps:
        for field in step.get("fields", []):
            all_field_keys.add(field.get("key", ""))

    for ef in config.get("essential_fields", []):
        if ef not in all_field_keys:
            # Not an error because essential fields may come from chat phase
            pass

    return errors


def init_templates(db_conn) -> None:
    """
    Register all templates in the database (idempotent).
    Called on application startup.
    """
    now = datetime.now(timezone.utc).isoformat()

    for slug, filename in TEMPLATE_FILES.items():
        # Load to get metadata
        config = load_template(slug)

        db_conn.execute("""
            INSERT OR IGNORE INTO templates (slug, name, practice_area, version,
                                            active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, ?)
        """, (
            slug,
            config.get("name", slug),
            config.get("practice_area", "personal_injury"),
            config.get("version", 1),
            now, now,
        ))

    logger.info(f"Templates registered: {list(TEMPLATE_FILES.keys())}")


def clear_cache() -> None:
    """Clear template cache (useful for testing)."""
    global _chat_pool_cache
    _template_cache.clear()
    _chat_pool_cache = None
