"""
conftest.py - Pytest Fixtures for Accounting & CRM Agent Tests
================================================================
Shared fixtures for all test modules.

Includes:
- Test database setup/teardown
- Mock user authentication
- Sample data fixtures
- Mock external services (Ollama, SMTP)
"""

import os
import sys
import json
import uuid
import tempfile
import shutil
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Generator
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# =============================================================================
# DATABASE FIXTURES
# =============================================================================

@pytest.fixture(scope="function")
def temp_db_path() -> Generator[str, None, None]:
    """Create a temporary database path for testing."""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_accounting.db")
    yield db_path
    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(scope="function")
def mock_db(temp_db_path: str, monkeypatch):
    """
    Create a mock database for testing.

    Patches the DATABASE_PATH to use a temporary test database.
    """
    # Patch the database path
    monkeypatch.setenv("ACCOUNTING_DB_PATH", temp_db_path)

    # Import after patching
    from accounting_db import init_accounting_db

    # Initialize the database with schema
    init_accounting_db()

    yield temp_db_path


# =============================================================================
# AUTHENTICATION FIXTURES
# =============================================================================

@pytest.fixture
def test_user() -> Dict[str, Any]:
    """Test user data."""
    return {
        "user_id": 1,
        "username": "testlawyer",
        "email": "lawyer@testfirm.com",
        "full_name": "Test Lawyer, Esq.",
    }


@pytest.fixture
def mock_current_user(test_user):
    """Mock the get_current_user dependency."""
    async def _mock_get_current_user():
        return test_user
    return _mock_get_current_user


# =============================================================================
# SAMPLE DATA FIXTURES
# =============================================================================

@pytest.fixture
def sample_client() -> Dict[str, Any]:
    """Sample client data."""
    return {
        "client_id": str(uuid.uuid4()),
        "user_id": 1,
        "client_name": "John Smith",
        "email": "john.smith@example.com",
        "phone": "212-555-1234",
        "intake_date": "2024-01-15",
        "work_type": "litigation",
        "payment_terms_days": 30,
        "street_address": "123 Main St",
        "city": "New York",
        "state": "NY",
        "zip_code": "10001",
    }


@pytest.fixture
def sample_invoice(sample_client) -> Dict[str, Any]:
    """Sample invoice data."""
    return {
        "invoice_id": str(uuid.uuid4()),
        "user_id": 1,
        "client_id": sample_client["client_id"],
        "invoice_number": "INV-2024-001",
        "invoice_date": datetime.now().strftime("%Y-%m-%d"),
        "due_date": (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"),
        "case_id": str(uuid.uuid4()),
        "case_name": "Smith v. Jones",
        "billing_type": "hourly",
        "hours": 5.0,
        "rate": 350.00,
        "total": 1750.00,
        "amount_paid": 0.0,
        "payment_status": "unpaid",
        "line_items": [
            {"description": "Legal research", "hours": 2.0, "rate": 350.00, "amount": 700.00},
            {"description": "Court filing preparation", "hours": 3.0, "rate": 350.00, "amount": 1050.00},
        ],
    }


@pytest.fixture
def sample_retainer(sample_client) -> Dict[str, Any]:
    """Sample retainer data."""
    return {
        "retainer_id": str(uuid.uuid4()),
        "client_id": sample_client["client_id"],
        "user_id": 1,
        "retainer_date": datetime.now().strftime("%Y-%m-%d"),
        "retainer_amount": 5000.00,
        "retainer_reference": "RET-2024-001",
        "retainer_status": "active",
        "balance_remaining": 5000.00,
        "notes": "Initial retainer for Smith matter",
    }


@pytest.fixture
def sample_contact_history(sample_client) -> Dict[str, Any]:
    """Sample contact history data."""
    return {
        "contact_id": str(uuid.uuid4()),
        "client_id": sample_client["client_id"],
        "user_id": 1,
        "contact_type": "phone_call",
        "contact_date": datetime.now().strftime("%Y-%m-%d"),
        "subject": "Case status update",
        "notes": "Discussed upcoming hearing dates",
        "tags": ["status-update", "hearing"],
        "follow_up_date": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d"),
        "follow_up_completed": False,
    }


@pytest.fixture
def sample_voice_command() -> Dict[str, str]:
    """Sample voice command data."""
    return {
        "transcription": "Generate an invoice for John Smith for the contract review",
        "confidence": 0.92,
    }


# =============================================================================
# MOCK EXTERNAL SERVICES
# =============================================================================

@pytest.fixture
def mock_ollama():
    """Mock Ollama LLM service."""
    with patch("httpx.AsyncClient") as mock_client:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "response": json.dumps({
                "intent_type": "ACCOUNTING_GENERATE_INVOICE",
                "entities": {"client_name": "John Smith", "matter": "contract review"},
                "confidence": 0.92,
            })
        }
        mock_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_response)
        yield mock_client


@pytest.fixture
def mock_smtp():
    """Mock SMTP email service."""
    with patch("smtplib.SMTP") as mock_smtp:
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__.return_value = mock_server
        yield mock_server


@pytest.fixture
def mock_chromadb():
    """Mock ChromaDB vector database."""
    with patch("chromadb.PersistentClient") as mock_client:
        mock_collection = MagicMock()
        mock_collection.add = MagicMock()
        mock_collection.query = MagicMock(return_value={"documents": [], "ids": [], "metadatas": []})
        mock_client.return_value.get_or_create_collection = MagicMock(return_value=mock_collection)
        yield mock_client


# =============================================================================
# ASYNC TEST SUPPORT
# =============================================================================

@pytest.fixture
def anyio_backend():
    """Backend for anyio async tests."""
    return "asyncio"


# =============================================================================
# FASTAPI TEST CLIENT
# =============================================================================

@pytest.fixture
def test_app(mock_db, mock_current_user):
    """Create a test FastAPI application."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    # Import routers
    from accounting_router import accounting_router
    from crm_router import crm_router
    from voice_command_router import voice_router
    from bhr_router import get_current_user

    app = FastAPI()
    app.include_router(accounting_router)
    app.include_router(crm_router)
    app.include_router(voice_router)

    # Override authentication
    app.dependency_overrides[get_current_user] = mock_current_user

    return app


@pytest.fixture
def client(test_app):
    """Create a test client for the FastAPI app."""
    from fastapi.testclient import TestClient
    return TestClient(test_app)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def create_test_client_in_db(conn, client_data: Dict[str, Any]):
    """Helper to create a client directly in the test database."""
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()

    cursor.execute("""
        INSERT INTO clients
        (client_id, user_id, client_name, email, phone, intake_date, work_type,
         payment_terms_days, street_address, city, state, zip_code, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        client_data["client_id"],
        client_data["user_id"],
        client_data["client_name"],
        client_data.get("email"),
        client_data.get("phone"),
        client_data.get("intake_date"),
        client_data.get("work_type"),
        client_data.get("payment_terms_days", 30),
        client_data.get("street_address"),
        client_data.get("city"),
        client_data.get("state"),
        client_data.get("zip_code"),
        now,
        now,
    ))
    conn.commit()
    return client_data["client_id"]


def create_test_invoice_in_db(conn, invoice_data: Dict[str, Any]):
    """Helper to create an invoice directly in the test database."""
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()

    cursor.execute("""
        INSERT INTO invoices
        (invoice_id, user_id, client_id, invoice_number, invoice_date, due_date,
         case_id, case_name, billing_type, hours, rate, total, amount_paid,
         payment_status, line_items_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        invoice_data["invoice_id"],
        invoice_data["user_id"],
        invoice_data["client_id"],
        invoice_data["invoice_number"],
        invoice_data.get("invoice_date"),
        invoice_data.get("due_date"),
        invoice_data.get("case_id"),
        invoice_data.get("case_name"),
        invoice_data.get("billing_type", "hourly"),
        invoice_data.get("hours", 0.0),
        invoice_data.get("rate", 0.0),
        invoice_data.get("total", 0.0),
        invoice_data.get("amount_paid", 0.0),
        invoice_data.get("payment_status", "unpaid"),
        json.dumps(invoice_data.get("line_items", [])),
        now,
        now,
    ))
    conn.commit()
    return invoice_data["invoice_id"]
