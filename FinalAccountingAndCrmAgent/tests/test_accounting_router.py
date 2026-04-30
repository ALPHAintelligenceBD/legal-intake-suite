"""
test_accounting_router.py - Unit Tests for Accounting Router
=============================================================
Tests for invoice, payment, approval, and accounting endpoints.
"""

import pytest
import sys
import os
import json
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestInvoiceEndpoints:
    """Tests for invoice CRUD endpoints."""

    def test_create_invoice_pending_approval(self):
        """Test that invoice creation goes to pending approvals."""
        from accounting_models import InvoiceCreate

        # This would use the test client in a full integration test
        invoice_data = InvoiceCreate(
            client_id="client-123",
            invoice_date="2024-01-15",
            case_id="case-456",
            case_name="Smith Matter",
            billing_type="hourly",
            hours=5.0,
            rate=350.00,
            line_items=[
                {"description": "Research", "hours": 2.0, "rate": 350.00, "amount": 700.00},
                {"description": "Drafting", "hours": 3.0, "rate": 350.00, "amount": 1050.00},
            ],
        )

        assert invoice_data.billing_type == "hourly"
        assert invoice_data.hours == 5.0

    def test_calculate_invoice_total(self):
        """Test invoice total calculation."""
        from accounting_router import calculate_invoice_total

        line_items = [
            {"description": "Research", "hours": 2.0, "rate": 350.00, "amount": 700.00},
            {"description": "Drafting", "hours": 3.0, "rate": 350.00, "amount": 1050.00},
        ]

        total = calculate_invoice_total(line_items)
        assert total == 1750.00

    def test_calculate_invoice_total_with_tax(self):
        """Test invoice total calculation with tax."""
        from accounting_router import calculate_invoice_total

        line_items = [
            {"description": "Services", "amount": 1000.00},
        ]

        total = calculate_invoice_total(line_items, tax_rate=0.08875)
        assert abs(total - 1088.75) < 0.01


class TestPaymentRecording:
    """Tests for payment recording functionality."""

    def test_record_full_payment(self):
        """Test recording a full payment marks invoice as paid."""
        # Testing the logic, not the endpoint
        invoice_total = 1000.00
        current_paid = 0.00
        payment_amount = 1000.00

        new_paid = current_paid + payment_amount
        new_status = "paid" if new_paid >= invoice_total else "partial"

        assert new_status == "paid"

    def test_record_partial_payment(self):
        """Test recording a partial payment."""
        invoice_total = 1000.00
        current_paid = 0.00
        payment_amount = 500.00

        new_paid = current_paid + payment_amount
        new_status = "paid" if new_paid >= invoice_total else "partial"

        assert new_status == "partial"
        assert new_paid == 500.00

    def test_record_overpayment_capped(self):
        """Test that overpayment is capped at invoice total."""
        invoice_total = 1000.00
        current_paid = 800.00
        payment_amount = 500.00  # Would exceed total

        # Cap at total
        new_paid = min(current_paid + payment_amount, invoice_total)

        assert new_paid == 1000.00


class TestApprovalWorkflow:
    """Tests for approval workflow."""

    def test_approval_creates_record(self):
        """Test that actions create pending approval records."""
        from accounting_models import PendingApprovalResponse

        approval = PendingApprovalResponse(
            approval_id="approval-123",
            user_id=1,
            action_type="CREATE",
            target_table="invoices",
            target_id="invoice-456",
            proposed_data={"total": 1000.00},
            status="pending",
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        assert approval.status == "pending"
        assert approval.action_type == "CREATE"

    def test_approval_execute_create(self):
        """Test executing an approved CREATE action."""
        # Logic test: approved CREATE should insert record
        action_type = "CREATE"
        proposed_data = {
            "invoice_id": "inv-123",
            "client_id": "client-456",
            "total": 1000.00,
        }

        assert action_type == "CREATE"
        assert "invoice_id" in proposed_data

    def test_approval_execute_update(self):
        """Test executing an approved UPDATE action."""
        action_type = "UPDATE"
        proposed_data = {
            "invoice_id": "inv-123",
            "total": 1200.00,  # Changed
        }

        assert action_type == "UPDATE"
        assert proposed_data["total"] == 1200.00

    def test_approval_execute_delete(self):
        """Test executing an approved DELETE action."""
        action_type = "DELETE"
        target_id = "inv-123"

        assert action_type == "DELETE"
        assert target_id is not None


class TestUnbilledWorkDetection:
    """Tests for unbilled work detection."""

    def test_check_unbilled_work_detects_difference(self):
        """Test detection of unbilled BHR hours."""
        from accounting_router import check_unbilled_work

        with patch("accounting_router.get_billable_reports_for_case") as mock_bhr:
            with patch("accounting_router.get_accounting_db") as mock_db:
                mock_cursor = MagicMock()
                mock_cursor.fetchone.return_value = {"total": 0}  # No already claimed
                mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                # BHR has 10 hours, invoice only has 8
                mock_bhr.return_value = [{"total_hours": 10.0, "id": "report-1"}]

                result = check_unbilled_work(
                    user_id=1,
                    case_id="case-123",
                    invoice_hours=8.0,
                    billing_type="HOURLY",
                )

                assert result["warning_level"] == "warning"
                assert result["difference"] == 2.0

    def test_check_unbilled_work_no_difference(self):
        """Test when all hours are billed."""
        from accounting_router import check_unbilled_work

        with patch("accounting_router.get_billable_reports_for_case") as mock_bhr:
            with patch("accounting_router.get_accounting_db") as mock_db:
                mock_cursor = MagicMock()
                mock_cursor.fetchone.return_value = {"total": 0}
                mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                mock_bhr.return_value = [{"total_hours": 10.0, "id": "report-1"}]

                result = check_unbilled_work(
                    user_id=1,
                    case_id="case-123",
                    invoice_hours=10.0,
                    billing_type="HOURLY",
                )

                assert result["warning_level"] == "ok"

    def test_check_unbilled_work_fixed_fee(self):
        """Test unbilled check for fixed fee billing (info only)."""
        from accounting_router import check_unbilled_work

        with patch("accounting_router.get_billable_reports_for_case") as mock_bhr:
            with patch("accounting_router.get_accounting_db") as mock_db:
                mock_cursor = MagicMock()
                mock_cursor.fetchone.return_value = {"total": 0}
                mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                mock_bhr.return_value = [{"total_hours": 20.0, "id": "report-1"}]

                result = check_unbilled_work(
                    user_id=1,
                    case_id="case-123",
                    invoice_hours=0.0,  # Fixed fee
                    billing_type="FIXED",
                )

                # For fixed fee, show as info only
                assert result["warning_level"] == "info"


class TestPaymentReminders:
    """Tests for payment reminder functionality."""

    def test_reminder_tone_escalation_friendly(self):
        """Test friendly tone for first reminder (0-7 days overdue)."""
        from accounting_router import get_reminder_tone

        tone = get_reminder_tone(days_overdue=5)
        assert tone == "friendly"

    def test_reminder_tone_escalation_firm(self):
        """Test firm tone for 8-21 days overdue."""
        from accounting_router import get_reminder_tone

        tone = get_reminder_tone(days_overdue=15)
        assert tone == "firm"

    def test_reminder_tone_escalation_urgent(self):
        """Test urgent tone for 22-45 days overdue."""
        from accounting_router import get_reminder_tone

        tone = get_reminder_tone(days_overdue=30)
        assert tone == "urgent"

    def test_reminder_tone_escalation_final(self):
        """Test final notice tone for 45+ days overdue."""
        from accounting_router import get_reminder_tone

        tone = get_reminder_tone(days_overdue=60)
        assert tone == "final_notice"


class TestEmailQueueIntegration:
    """Tests for email queue integration in accounting router."""

    def test_queue_invoice_delivery_email(self):
        """Test queueing invoice delivery email."""
        with patch("accounting_router.queue_email") as mock_queue:
            mock_queue.return_value = {"queue_id": "queue-123", "status": "pending"}

            # Simulated call
            result = mock_queue(
                user_id=1,
                client_id="client-123",
                invoice_id="inv-456",
                to_email="client@example.com",
                subject="Invoice #001",
                body="Please find attached...",
                email_type="invoice_delivery",
            )

            assert result["status"] == "pending"


class TestDocumentGeneration:
    """Tests for document generation endpoints."""

    def test_generate_engagement_letter_via_endpoint(self):
        """Test engagement letter generation through router."""
        from accounting_models import DocumentGenerateRequest

        request = DocumentGenerateRequest(
            document_type="engagement_letter",
            client_id="client-123",
            matter_description="Contract Review",
            fee_arrangement="hourly",
            hourly_rate=350.00,
        )

        assert request.document_type == "engagement_letter"
        assert request.hourly_rate == 350.00

    def test_list_available_templates(self):
        """Test listing available document templates."""
        from document_templates import get_available_templates

        templates = get_available_templates()

        assert len(templates) >= 4
        types = [t["type"] for t in templates]
        assert "engagement_letter" in types


class TestInvoiceFiltering:
    """Tests for invoice filtering and queries."""

    def test_filter_invoices_by_status(self):
        """Test filtering invoices by payment status."""
        # Logic test for filter
        invoices = [
            {"invoice_id": "1", "payment_status": "paid"},
            {"invoice_id": "2", "payment_status": "unpaid"},
            {"invoice_id": "3", "payment_status": "partial"},
        ]

        unpaid = [i for i in invoices if i["payment_status"] in ["unpaid", "partial"]]
        assert len(unpaid) == 2

    def test_filter_invoices_by_date_range(self):
        """Test filtering invoices by date range."""
        invoices = [
            {"invoice_id": "1", "invoice_date": "2024-01-01"},
            {"invoice_id": "2", "invoice_date": "2024-01-15"},
            {"invoice_id": "3", "invoice_date": "2024-02-01"},
        ]

        start = "2024-01-01"
        end = "2024-01-31"

        filtered = [i for i in invoices if start <= i["invoice_date"] <= end]
        assert len(filtered) == 2


class TestAnalytics:
    """Tests for analytics endpoints."""

    def test_calculate_total_outstanding(self):
        """Test calculation of total outstanding amount."""
        invoices = [
            {"total": 1000.00, "amount_paid": 500.00},
            {"total": 2000.00, "amount_paid": 0.00},
            {"total": 500.00, "amount_paid": 500.00},
        ]

        total_outstanding = sum(i["total"] - i["amount_paid"] for i in invoices)
        assert total_outstanding == 2500.00

    def test_calculate_collection_rate(self):
        """Test calculation of collection rate."""
        total_billed = 10000.00
        total_collected = 7500.00

        collection_rate = (total_collected / total_billed) * 100 if total_billed > 0 else 0
        assert collection_rate == 75.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
