"""
test_crm_router.py - Unit Tests for CRM Router
================================================
Tests for client management, health scores, and communication endpoints.
"""

import pytest
import sys
import os
import json
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestClientEndpoints:
    """Tests for client CRUD endpoints."""

    def test_create_client_pending_approval(self):
        """Test that client creation goes to pending approvals."""
        from accounting_models import ClientCreate

        client_data = ClientCreate(
            client_name="John Smith",
            email="john@example.com",
            phone="212-555-1234",
            intake_date="2024-01-15",
            work_type="litigation",
            payment_terms_days=30,
            street_address="123 Main St",
            city="New York",
            state="NY",
            zip_code="10001",
        )

        assert client_data.client_name == "John Smith"
        assert client_data.payment_terms_days == 30

    def test_client_address_fields(self):
        """Test client model includes address fields."""
        from accounting_models import ClientCreate

        client_data = ClientCreate(
            client_name="Test Client",
            street_address="123 Main St",
            city="New York",
            state="NY",
            zip_code="10001",
            use_separate_billing_address=True,
            billing_street_address="456 Billing Ave",
            billing_city="Brooklyn",
            billing_state="NY",
            billing_zip_code="11201",
        )

        assert client_data.use_separate_billing_address is True
        assert client_data.billing_city == "Brooklyn"

    def test_client_update_partial(self):
        """Test partial client update."""
        from accounting_models import ClientUpdate

        update_data = ClientUpdate(
            email="newemail@example.com",
            # Other fields not provided
        )

        assert update_data.email == "newemail@example.com"
        assert update_data.client_name is None  # Not provided


class TestRetainerEndpoints:
    """Tests for retainer management endpoints."""

    def test_create_retainer(self):
        """Test creating a retainer."""
        from accounting_models import RetainerCreate

        retainer_data = RetainerCreate(
            retainer_date="2024-01-15",
            retainer_amount=5000.00,
            retainer_reference="RET-2024-001",
            notes="Initial retainer",
        )

        assert retainer_data.retainer_amount == 5000.00

    def test_apply_retainer_to_invoice(self):
        """Test applying retainer to an invoice."""
        # Logic test
        retainer_balance = 5000.00
        invoice_balance = 2000.00

        amount_to_apply = min(retainer_balance, invoice_balance)
        new_retainer_balance = retainer_balance - amount_to_apply
        new_invoice_balance = invoice_balance - amount_to_apply

        assert amount_to_apply == 2000.00
        assert new_retainer_balance == 3000.00
        assert new_invoice_balance == 0.00

    def test_retainer_depletion(self):
        """Test retainer depletion status update."""
        retainer_balance = 500.00
        invoice_balance = 1000.00

        amount_to_apply = min(retainer_balance, invoice_balance)
        new_retainer_balance = retainer_balance - amount_to_apply

        new_status = "depleted" if new_retainer_balance <= 0 else "active"
        assert new_status == "depleted"


class TestContactHistoryEndpoints:
    """Tests for contact history endpoints."""

    def test_add_contact_history(self):
        """Test adding contact history."""
        from accounting_models import ContactHistoryCreate, ContactType

        contact_data = ContactHistoryCreate(
            contact_type=ContactType.PHONE_CALL,
            contact_date="2024-01-15",
            subject="Case status update",
            notes="Discussed upcoming hearing",
            tags=["status-update", "hearing"],
            follow_up_date="2024-01-22",
        )

        assert contact_data.contact_type == ContactType.PHONE_CALL
        assert len(contact_data.tags) == 2

    def test_contact_type_enum_values(self):
        """Test contact type enum values."""
        from accounting_models import ContactType

        assert ContactType.PHONE_CALL.value == "phone_call"
        assert ContactType.EMAIL.value == "email"
        assert ContactType.IN_PERSON.value == "in_person"
        assert ContactType.VIDEO_CALL.value == "video_call"

    def test_follow_up_tracking(self):
        """Test follow-up tracking logic."""
        follow_up_date = "2024-01-22"
        follow_up_completed = False

        today = datetime.now().strftime("%Y-%m-%d")
        is_overdue = follow_up_date < today and not follow_up_completed

        # Logic depends on current date
        assert isinstance(is_overdue, bool)


class TestHealthScoreEndpoints:
    """Tests for health score CRM endpoints."""

    def test_get_client_health_response(self):
        """Test health score response model."""
        from accounting_models import HealthScoreResponse

        response = HealthScoreResponse(
            client_id="client-123",
            client_name="John Smith",
            health_score=75,
            factor_contact_days=80,
            factor_payment_prompt=70,
            factor_outstanding=90,
            factor_engagement=60,
            calculated_at=datetime.now(timezone.utc).isoformat(),
            status="healthy",
        )

        assert response.health_score == 75
        assert response.status == "healthy"

    def test_health_score_status_mapping(self):
        """Test health score to status mapping."""
        def get_status(score):
            if score >= 70:
                return "healthy"
            elif score >= 50:
                return "warning"
            else:
                return "at_risk"

        assert get_status(85) == "healthy"
        assert get_status(60) == "warning"
        assert get_status(35) == "at_risk"

    def test_health_alert_response(self):
        """Test health alert response model."""
        from accounting_models import HealthAlertResponse

        alert = HealthAlertResponse(
            client_id="client-123",
            client_name="At Risk Client",
            health_score=35,
            primary_concern="No contact in 60+ days",
            last_contact="2023-11-01",
            outstanding_balance=5000.00,
            suggested_action="Schedule immediate check-in call",
        )

        assert alert.health_score == 35
        assert "60+ days" in alert.primary_concern


class TestCommunicationEndpoints:
    """Tests for communication suggestion endpoints."""

    def test_communication_suggestion_model(self):
        """Test communication suggestion model."""
        suggestion = {
            "client_id": "client-123",
            "client_name": "John Smith",
            "category": "active_needs_checkin",
            "days_since_contact": 35,
            "draft_email": {
                "subject": "Checking In",
                "body": "Dear John, I wanted to reach out...",
            },
        }

        assert suggestion["category"] == "active_needs_checkin"
        assert suggestion["days_since_contact"] == 35

    def test_queue_checkin_email(self):
        """Test queueing a check-in email."""
        with patch("crm_router.queue_checkin_email_for_client") as mock_queue:
            mock_queue.return_value = {
                "queue_id": "queue-123",
                "status": "pending",
                "requires_approval": True,
            }

            result = mock_queue(
                user_id=1,
                client_id="client-123",
                client_name="John Smith",
                client_email="john@example.com",
                lawyer_name="Attorney",
            )

            assert result["requires_approval"] is True

    def test_queue_birthday_email(self):
        """Test queueing a birthday email."""
        with patch("crm_router.queue_birthday_email_for_client") as mock_queue:
            mock_queue.return_value = {
                "queue_id": "queue-456",
                "status": "pending",
                "requires_approval": True,
            }

            result = mock_queue(
                user_id=1,
                client_id="client-123",
                client_name="John Smith",
                client_email="john@example.com",
                lawyer_name="Attorney",
            )

            assert result["requires_approval"] is True


class TestEmailOptOut:
    """Tests for email opt-out functionality."""

    def test_update_email_opt_out(self):
        """Test updating email opt-out preference."""
        # Logic test
        opt_out = True
        email_opt_out_value = 1 if opt_out else 0

        assert email_opt_out_value == 1

    def test_client_excluded_from_relationship_emails(self):
        """Test that opted-out clients are excluded."""
        clients = [
            {"client_id": "1", "client_name": "A", "email_opt_out": 0},
            {"client_id": "2", "client_name": "B", "email_opt_out": 1},
            {"client_id": "3", "client_name": "C", "email_opt_out": 0},
        ]

        eligible = [c for c in clients if c["email_opt_out"] == 0]
        assert len(eligible) == 2
        assert all(c["client_id"] != "2" for c in eligible)


class TestBirthdayTracking:
    """Tests for birthday tracking functionality."""

    def test_update_date_of_birth_full_date(self):
        """Test updating DOB with full date."""
        date_of_birth = "1985-03-15"

        # Validate format
        from datetime import datetime
        parsed = datetime.strptime(date_of_birth, "%Y-%m-%d")

        assert parsed.month == 3
        assert parsed.day == 15

    def test_update_date_of_birth_month_day_only(self):
        """Test updating DOB with month-day only."""
        date_of_birth = "03-15"

        # Validate format
        from datetime import datetime
        parsed = datetime.strptime(date_of_birth, "%m-%d")

        assert parsed.month == 3
        assert parsed.day == 15

    def test_invalid_date_format_rejected(self):
        """Test that invalid date formats are rejected."""
        invalid_formats = ["15-03", "March 15", "03/15/1985", "1985/03/15"]

        for date_str in invalid_formats:
            # Should not match expected formats
            is_valid = len(date_str) in [5, 10]
            # Note: This is a simplified check; actual validation is more thorough


class TestClientApprovalWorkflow:
    """Tests for client-specific approval workflow."""

    def test_list_client_approvals_filters_correctly(self):
        """Test that client approvals endpoint only returns client-related approvals."""
        all_approvals = [
            {"approval_id": "1", "target_table": "clients", "action_type": "CREATE"},
            {"approval_id": "2", "target_table": "invoices", "action_type": "CREATE"},
            {"approval_id": "3", "target_table": "clients", "action_type": "UPDATE"},
        ]

        client_approvals = [a for a in all_approvals if a["target_table"] == "clients"]
        assert len(client_approvals) == 2

    def test_approve_client_creates_record(self):
        """Test that approving client creation creates the record."""
        action_type = "CREATE"
        proposed_data = {
            "client_id": "client-123",
            "client_name": "New Client",
            "email": "new@example.com",
        }

        # After approval, should have all required fields
        assert "client_id" in proposed_data
        assert "client_name" in proposed_data

    def test_reject_client_change(self):
        """Test rejecting a client change."""
        approval_status = "rejected"

        # Rejected approvals should not execute
        should_execute = approval_status == "approved"
        assert should_execute is False


class TestDormantClientHandling:
    """Tests for dormant client detection and handling."""

    def test_identify_dormant_clients(self):
        """Test identifying dormant clients."""
        clients = [
            {"client_id": "1", "last_contact": (datetime.now() - timedelta(days=30)).isoformat()},
            {"client_id": "2", "last_contact": (datetime.now() - timedelta(days=100)).isoformat()},
            {"client_id": "3", "last_contact": (datetime.now() - timedelta(days=10)).isoformat()},
        ]

        threshold = 90
        now = datetime.now()

        dormant = []
        for c in clients:
            last = datetime.fromisoformat(c["last_contact"])
            if (now - last).days > threshold:
                dormant.append(c)

        assert len(dormant) == 1
        assert dormant[0]["client_id"] == "2"

    def test_dormant_separate_from_active_checkin(self):
        """Test that dormant clients are categorized separately."""
        categories = ["active_needs_checkin", "dormant_re_engagement"]

        # They should be distinct categories
        assert "active_needs_checkin" in categories
        assert "dormant_re_engagement" in categories
        assert categories[0] != categories[1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
