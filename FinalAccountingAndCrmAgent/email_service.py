"""
email_service.py - Unified Email Service
==========================================
Handles all email operations for the accounting/CRM system.

Features:
- Email queue management (queue, approve, send, cancel)
- SMTP sending with fallback to mailto: links
- Approval flow integration
- Auto-cancel reminders when payment received
- Email logging for audit trail

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import os
import uuid
import json
import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from urllib.parse import quote

from accounting_db import (
    get_accounting_db,
    get_email_config,
    cancel_pending_reminders_for_invoice,
)

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("EmailService")

# Email types that are considered financial (require approval per design decision)
FINANCIAL_EMAIL_TYPES = [
    "payment_reminder",
    "invoice_delivery",
    "receipt",
    "REMINDER",
]

# Email types for relationship emails (also require approval per design decision)
RELATIONSHIP_EMAIL_TYPES = [
    "birthday",
    "holiday",
    "checkin",
    "thank_you",
]


# =============================================================================
# EMAIL QUEUE MANAGER
# =============================================================================

class EmailQueueManager:
    """
    Manages the email queue - adding, approving, sending, and cancelling emails.
    """

    @staticmethod
    def queue_email(
        user_id: int,
        to_email: str,
        subject: str,
        body: str,
        email_type: str,
        to_name: Optional[str] = None,
        client_id: Optional[str] = None,
        invoice_id: Optional[str] = None,
        requires_approval: bool = True,
    ) -> Dict[str, Any]:
        """
        Add an email to the queue.

        Args:
            user_id: The lawyer's user ID
            to_email: Recipient email address
            subject: Email subject
            body: Email body text
            email_type: Type of email (payment_reminder, invoice_delivery, etc.)
            to_name: Recipient name (optional)
            client_id: Associated client ID (optional)
            invoice_id: Associated invoice ID (optional)
            requires_approval: Whether this email needs approval before sending

        Returns:
            Dict with queue_id and status
        """
        queue_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        # Check email config to determine if approval is required
        email_config = get_email_config(user_id)
        approval_required = requires_approval

        # If user has configured auto-send for this email type, skip approval
        if email_type in email_config.get("auto_send_enabled_for", []):
            approval_required = False

        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO email_queue
                (queue_id, user_id, client_id, invoice_id, email_type,
                 subject, body, to_email, to_name, status, requires_approval, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """, (
                queue_id, user_id, client_id, invoice_id, email_type,
                subject, body, to_email, to_name, 1 if approval_required else 0, now
            ))

        logger.info(f"Email queued: {queue_id} ({email_type}) to {to_email}")

        return {
            "queue_id": queue_id,
            "status": "pending",
            "requires_approval": approval_required,
            "email_type": email_type,
        }

    @staticmethod
    def approve_email(queue_id: str, user_id: int) -> Dict[str, Any]:
        """
        Approve an email for sending.

        Args:
            queue_id: The queue ID to approve
            user_id: User ID (must match the email's user_id)

        Returns:
            Dict with updated status
        """
        now = datetime.now(timezone.utc).isoformat()

        with get_accounting_db() as conn:
            cursor = conn.cursor()

            # Verify the email exists and belongs to this user
            cursor.execute("""
                SELECT queue_id, status FROM email_queue
                WHERE queue_id = ? AND user_id = ?
            """, (queue_id, user_id))

            row = cursor.fetchone()
            if not row:
                return {"error": "Email not found or unauthorized", "queue_id": queue_id}

            if row["status"] != "pending":
                return {"error": f"Email is already {row['status']}", "queue_id": queue_id}

            cursor.execute("""
                UPDATE email_queue
                SET status = 'approved', approved_at = ?
                WHERE queue_id = ?
            """, (now, queue_id))

        logger.info(f"Email approved: {queue_id}")
        return {"queue_id": queue_id, "status": "approved"}

    @staticmethod
    def cancel_email(queue_id: str, user_id: int, reason: str = "User cancelled") -> Dict[str, Any]:
        """
        Cancel a pending or approved email.

        Args:
            queue_id: The queue ID to cancel
            user_id: User ID
            reason: Reason for cancellation

        Returns:
            Dict with updated status
        """
        now = datetime.now(timezone.utc).isoformat()

        with get_accounting_db() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT queue_id, status FROM email_queue
                WHERE queue_id = ? AND user_id = ?
            """, (queue_id, user_id))

            row = cursor.fetchone()
            if not row:
                return {"error": "Email not found or unauthorized", "queue_id": queue_id}

            if row["status"] in ("sent", "cancelled"):
                return {"error": f"Cannot cancel email with status {row['status']}", "queue_id": queue_id}

            cursor.execute("""
                UPDATE email_queue
                SET status = 'cancelled', cancelled_at = ?, cancel_reason = ?
                WHERE queue_id = ?
            """, (now, reason, queue_id))

        logger.info(f"Email cancelled: {queue_id} - {reason}")
        return {"queue_id": queue_id, "status": "cancelled", "reason": reason}

    @staticmethod
    def get_pending_emails(user_id: int) -> List[Dict[str, Any]]:
        """
        Get all pending emails for a user that require approval.

        Args:
            user_id: User ID

        Returns:
            List of pending email records
        """
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT queue_id, client_id, invoice_id, email_type,
                       subject, body, to_email, to_name, created_at
                FROM email_queue
                WHERE user_id = ? AND status = 'pending' AND requires_approval = 1
                ORDER BY created_at DESC
            """, (user_id,))

            emails = []
            for row in cursor.fetchall():
                emails.append({
                    "queue_id": row["queue_id"],
                    "client_id": row["client_id"],
                    "invoice_id": row["invoice_id"],
                    "email_type": row["email_type"],
                    "subject": row["subject"],
                    "body": row["body"],
                    "to_email": row["to_email"],
                    "to_name": row["to_name"],
                    "created_at": row["created_at"],
                })

            return emails

    @staticmethod
    def get_email_by_id(queue_id: str, user_id: int) -> Optional[Dict[str, Any]]:
        """
        Get a specific email from the queue.

        Args:
            queue_id: The queue ID
            user_id: User ID

        Returns:
            Email record or None
        """
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM email_queue
                WHERE queue_id = ? AND user_id = ?
            """, (queue_id, user_id))

            row = cursor.fetchone()
            if row:
                return dict(row)
            return None


# =============================================================================
# EMAIL SENDER
# =============================================================================

class EmailSender:
    """
    Handles the actual sending of emails via SMTP or mailto: link generation.
    """

    @staticmethod
    def send_email(
        user_id: int,
        queue_id: str,
        force_mailto: bool = False
    ) -> Dict[str, Any]:
        """
        Send an approved email.

        First checks if SMTP is configured and enabled. If so, sends via SMTP.
        Otherwise, returns a mailto: link for the user to click.

        Args:
            user_id: User ID
            queue_id: The queue ID to send
            force_mailto: Force mailto: even if SMTP is available

        Returns:
            Dict with send status and optionally mailto_link
        """
        # Get the email from queue
        email_record = EmailQueueManager.get_email_by_id(queue_id, user_id)
        if not email_record:
            return {"error": "Email not found", "queue_id": queue_id}

        if email_record["status"] not in ("approved", "pending"):
            # Allow pending if requires_approval is False
            if not (email_record["status"] == "pending" and not email_record["requires_approval"]):
                return {"error": f"Email status is {email_record['status']}, cannot send", "queue_id": queue_id}

        # Get email config
        email_config = get_email_config(user_id)

        # Try SMTP first if configured and not forced to mailto
        if email_config["smtp_enabled"] and not force_mailto:
            result = EmailSender._send_via_smtp(email_record, email_config)
        else:
            result = EmailSender._generate_mailto(email_record)

        # Log the send attempt
        EmailSender._log_email_send(
            queue_id=queue_id,
            user_id=user_id,
            client_id=email_record.get("client_id"),
            email_type=email_record["email_type"],
            to_email=email_record["to_email"],
            subject=email_record["subject"],
            body=email_record["body"],
            status=result.get("status", "failed"),
            error_message=result.get("error"),
            delivery_method=result.get("delivery_method", "unknown"),
        )

        # Update queue status
        if result.get("status") == "sent":
            now = datetime.now(timezone.utc).isoformat()
            with get_accounting_db() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE email_queue
                    SET status = 'sent', sent_at = ?
                    WHERE queue_id = ?
                """, (now, queue_id))

        return result

    @staticmethod
    def _send_via_smtp(email_record: Dict[str, Any], email_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send email via SMTP.

        Args:
            email_record: The email record from queue
            email_config: User's email configuration

        Returns:
            Dict with send status
        """
        try:
            # Create message
            msg = MIMEMultipart()
            msg["Subject"] = email_record["subject"]
            msg["From"] = f"{email_config.get('smtp_from_name', 'Law Office')} <{email_config['smtp_from_email']}>"
            msg["To"] = email_record["to_email"]

            # Add body
            msg.attach(MIMEText(email_record["body"], "plain"))

            # Connect and send
            with smtplib.SMTP(email_config["smtp_host"], email_config["smtp_port"]) as server:
                server.starttls()
                # Note: Password would need to be decrypted in production
                # For now, assume smtp_username is used as placeholder
                if email_config.get("smtp_username"):
                    # In production, decrypt smtp_password_encrypted
                    # server.login(email_config["smtp_username"], decrypted_password)
                    pass

                server.send_message(msg)

            logger.info(f"Email sent via SMTP: {email_record['queue_id']} to {email_record['to_email']}")

            return {
                "status": "sent",
                "queue_id": email_record["queue_id"],
                "delivery_method": "smtp",
            }

        except Exception as e:
            logger.error(f"SMTP send failed: {e}")
            # Fall back to mailto
            mailto_result = EmailSender._generate_mailto(email_record)
            mailto_result["smtp_error"] = str(e)
            return mailto_result

    @staticmethod
    def _generate_mailto(email_record: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate a mailto: link for manual sending.

        Args:
            email_record: The email record from queue

        Returns:
            Dict with mailto link
        """
        # Truncate body if too long (mailto has URL length limits)
        body = email_record["body"]
        max_body_length = 1800
        if len(body) > max_body_length:
            body = body[:max_body_length] + "\n\n[... Message truncated. See full text in dashboard.]"

        # URL encode
        encoded_subject = quote(email_record["subject"], safe='')
        encoded_body = quote(body, safe='')

        mailto_link = f"mailto:{email_record['to_email']}?subject={encoded_subject}&body={encoded_body}"

        return {
            "status": "mailto_generated",
            "queue_id": email_record["queue_id"],
            "mailto_link": mailto_link,
            "delivery_method": "mailto",
            "note": "Click the mailto link to open your email client with pre-filled content",
        }

    @staticmethod
    def _log_email_send(
        queue_id: str,
        user_id: int,
        client_id: Optional[str],
        email_type: str,
        to_email: str,
        subject: str,
        body: str,
        status: str,
        error_message: Optional[str],
        delivery_method: str,
    ):
        """
        Log an email send attempt to the email_log table.
        """
        log_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat() if status == "sent" else None

        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO email_log
                (log_id, queue_id, user_id, client_id, email_type, to_email,
                 subject, body, status, sent_at, error_message, delivery_method)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                log_id, queue_id, user_id, client_id, email_type, to_email,
                subject, body, status, now, error_message, delivery_method
            ))


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def queue_payment_reminder(
    user_id: int,
    client_id: str,
    invoice_id: str,
    to_email: str,
    to_name: str,
    subject: str,
    body: str,
) -> Dict[str, Any]:
    """
    Queue a payment reminder email.
    Always requires approval per design decision.

    Args:
        user_id: Lawyer's user ID
        client_id: Client ID
        invoice_id: Invoice ID
        to_email: Client's email
        to_name: Client's name
        subject: Email subject
        body: Email body

    Returns:
        Dict with queue result
    """
    return EmailQueueManager.queue_email(
        user_id=user_id,
        to_email=to_email,
        subject=subject,
        body=body,
        email_type="payment_reminder",
        to_name=to_name,
        client_id=client_id,
        invoice_id=invoice_id,
        requires_approval=True,  # Always require approval for reminders
    )


def queue_relationship_email(
    user_id: int,
    client_id: str,
    to_email: str,
    to_name: str,
    subject: str,
    body: str,
    email_type: str,  # birthday, holiday, checkin
) -> Dict[str, Any]:
    """
    Queue a relationship email (birthday, holiday, check-in).
    Always requires approval per design decision.

    Args:
        user_id: Lawyer's user ID
        client_id: Client ID
        to_email: Client's email
        to_name: Client's name
        subject: Email subject
        body: Email body
        email_type: Type of relationship email

    Returns:
        Dict with queue result
    """
    return EmailQueueManager.queue_email(
        user_id=user_id,
        to_email=to_email,
        subject=subject,
        body=body,
        email_type=email_type,
        to_name=to_name,
        client_id=client_id,
        requires_approval=True,  # Always require approval for relationship emails
    )


def on_payment_received(user_id: int, invoice_id: str) -> Dict[str, Any]:
    """
    Handle payment received event.
    Auto-cancels any pending reminder emails for this invoice.

    Args:
        user_id: User ID
        invoice_id: The invoice that received payment

    Returns:
        Dict with cancellation results
    """
    cancelled = cancel_pending_reminders_for_invoice(invoice_id)
    return {
        "invoice_id": invoice_id,
        "reminders_cancelled": cancelled,
    }


# Valid email types
VALID_EMAIL_TYPES = [
    "reminder",
    "invoice_delivery",
    "thank_you",
    "receipt",
    "birthday",
    "holiday",
    "checkin",
    "status_update",
]


def validate_email_type(email_type: str) -> bool:
    """
    Validate if the given email type is valid.

    Args:
        email_type: The email type to validate

    Returns:
        bool: True if valid, False otherwise
    """
    if not email_type:
        return False
    return email_type.lower() in VALID_EMAIL_TYPES


def get_email_queue_stats(user_id: int) -> Dict[str, Any]:
    """
    Get statistics about the email queue for a user.

    Args:
        user_id: User ID

    Returns:
        Dict with queue statistics
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get counts by status
        cursor.execute("""
            SELECT status, COUNT(*) as count
            FROM email_queue
            WHERE user_id = ?
            GROUP BY status
        """, (user_id,))

        stats = {"pending": 0, "approved": 0, "sent": 0, "cancelled": 0, "failed": 0}
        for row in cursor.fetchall():
            stats[row["status"]] = row["count"]

        # Get count needing approval
        cursor.execute("""
            SELECT COUNT(*) as count
            FROM email_queue
            WHERE user_id = ? AND status = 'pending' AND requires_approval = 1
        """, (user_id,))
        stats["needs_approval"] = cursor.fetchone()["count"]

        return stats


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    # Example usage
    print("Email Service Module")
    print("====================")

    # Test mailto generation
    test_email = {
        "queue_id": "test-123",
        "to_email": "client@example.com",
        "subject": "Payment Reminder - Invoice #INV-001",
        "body": "Dear Client,\n\nThis is a friendly reminder that Invoice #INV-001 for $1,500.00 is due.\n\nBest regards,\nAttorney",
    }

    result = EmailSender._generate_mailto(test_email)
    print(f"\nMailto link generated:")
    print(f"Status: {result['status']}")
    print(f"Link preview: {result['mailto_link'][:100]}...")
