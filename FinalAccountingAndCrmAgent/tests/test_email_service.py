"""
test_email_service.py - Unit Tests for Email Service
=====================================================
Tests for email queue management, sending, and approval flow.
"""

import pytest
import sys
import os
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock, AsyncMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestEmailQueueManager:
    """Tests for EmailQueueManager class."""

    def test_queue_email_creates_entry(self):
        """Test that queue_email creates a database entry."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()
            result = manager.queue_email(
                user_id=1,
                client_id="client-123",
                to_email="client@example.com",
                to_name="Test Client",
                subject="Test Subject",
                body="Test body content",
                email_type="reminder",
                requires_approval=True,
            )

            # Verify insert was called
            assert mock_cursor.execute.called
            assert result["status"] == "pending"
            assert "queue_id" in result

    def test_queue_email_with_invoice(self):
        """Test queueing an email linked to an invoice."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()
            result = manager.queue_email(
                user_id=1,
                client_id="client-123",
                invoice_id="invoice-456",
                to_email="client@example.com",
                to_name="Test Client",
                subject="Invoice #123",
                body="Please pay your invoice",
                email_type="invoice_delivery",
                requires_approval=False,
            )

            assert result["status"] == "pending"

    def test_approve_email_updates_status(self):
        """Test that approve_email updates the email status."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "queue_id": "queue-123",
                "status": "pending",
                "requires_approval": 1,
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()
            result = manager.approve_email(queue_id="queue-123", user_id=1)

            assert mock_cursor.execute.called
            assert result["status"] == "approved"

    def test_approve_non_pending_email_fails(self):
        """Test that approving a non-pending email fails."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "queue_id": "queue-123",
                "status": "sent",  # Already sent
                "requires_approval": 1,
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()

            with pytest.raises(ValueError):
                manager.approve_email(queue_id="queue-123", user_id=1)

    def test_cancel_email_removes_from_queue(self):
        """Test that cancel_email marks email as cancelled."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "queue_id": "queue-123",
                "status": "pending",
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()
            result = manager.cancel_email(queue_id="queue-123", user_id=1)

            assert result["status"] == "cancelled"

    def test_get_pending_emails(self):
        """Test retrieving pending emails for a user."""
        from email_service import EmailQueueManager

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {
                    "queue_id": "queue-1",
                    "to_email": "client1@example.com",
                    "subject": "Subject 1",
                    "status": "pending",
                },
                {
                    "queue_id": "queue-2",
                    "to_email": "client2@example.com",
                    "subject": "Subject 2",
                    "status": "pending",
                },
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            manager = EmailQueueManager()
            pending = manager.get_pending_emails(user_id=1)

            assert len(pending) == 2


class TestEmailSender:
    """Tests for EmailSender class."""

    def test_send_via_smtp_success(self):
        """Test successful SMTP email sending."""
        from email_service import EmailSender

        with patch("smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender = EmailSender()
            result = sender._send_via_smtp(
                to_email="recipient@example.com",
                subject="Test",
                body="Test body",
                smtp_config={
                    "host": "smtp.example.com",
                    "port": 587,
                    "username": "user",
                    "password": "pass",
                    "from_email": "sender@example.com",
                }
            )

            assert result["success"] is True
            assert mock_server.sendmail.called

    def test_send_via_smtp_failure(self):
        """Test SMTP email sending failure handling."""
        from email_service import EmailSender

        with patch("smtplib.SMTP") as mock_smtp:
            mock_smtp.return_value.__enter__.side_effect = Exception("Connection failed")

            sender = EmailSender()
            result = sender._send_via_smtp(
                to_email="recipient@example.com",
                subject="Test",
                body="Test body",
                smtp_config={
                    "host": "smtp.example.com",
                    "port": 587,
                    "username": "user",
                    "password": "pass",
                    "from_email": "sender@example.com",
                }
            )

            assert result["success"] is False
            assert "error" in result

    def test_generate_mailto_link(self):
        """Test mailto link generation."""
        from email_service import EmailSender

        sender = EmailSender()
        result = sender._generate_mailto(
            to_email="recipient@example.com",
            subject="Test Subject",
            body="Test body with spaces"
        )

        assert "mailto:" in result
        assert "recipient@example.com" in result
        assert "subject=" in result
        assert "body=" in result


class TestEmailConvenienceFunctions:
    """Tests for convenience functions."""

    def test_queue_payment_reminder(self):
        """Test queueing a payment reminder."""
        from email_service import queue_payment_reminder

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = queue_payment_reminder(
                user_id=1,
                client_id="client-123",
                invoice_id="invoice-456",
                to_email="client@example.com",
                to_name="Test Client",
                invoice_number="INV-001",
                amount_due=1000.00,
                due_date="2024-01-15",
                days_overdue=5,
            )

            assert "queue_id" in result

    def test_queue_relationship_email(self):
        """Test queueing a relationship email."""
        from email_service import queue_relationship_email

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = queue_relationship_email(
                user_id=1,
                client_id="client-123",
                to_email="client@example.com",
                to_name="Test Client",
                subject="Happy Birthday!",
                body="Wishing you a wonderful birthday!",
                email_type="birthday",
            )

            assert "queue_id" in result
            assert result.get("requires_approval", True)  # Relationship emails need approval


class TestPaymentReceivedCancellation:
    """Tests for auto-cancellation when payment is received."""

    def test_on_payment_received_cancels_pending_reminders(self):
        """Test that receiving payment cancels pending reminders."""
        from email_service import on_payment_received

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.rowcount = 2  # Two reminders cancelled
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = on_payment_received(
                user_id=1,
                invoice_id="invoice-123",
            )

            assert result["reminders_cancelled"] == 2

    def test_on_payment_received_no_pending(self):
        """Test payment received when no pending reminders."""
        from email_service import on_payment_received

        with patch("email_service.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.rowcount = 0
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = on_payment_received(
                user_id=1,
                invoice_id="invoice-123",
            )

            assert result["reminders_cancelled"] == 0


class TestEmailTypeValidation:
    """Tests for email type validation."""

    def test_valid_email_types(self):
        """Test that valid email types are accepted."""
        from email_service import validate_email_type

        valid_types = [
            "reminder",
            "invoice_delivery",
            "thank_you",
            "receipt",
            "birthday",
            "holiday",
            "checkin",
        ]

        for email_type in valid_types:
            assert validate_email_type(email_type) is True

    def test_invalid_email_type(self):
        """Test that invalid email types are rejected."""
        from email_service import validate_email_type

        assert validate_email_type("invalid_type") is False
        assert validate_email_type("") is False
        assert validate_email_type(None) is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
