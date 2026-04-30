"""
sender.py - Email Sender (Placeholder)
=========================================
Sends follow-up emails. V1 is a placeholder that logs instead of sending.

To enable real email sending:
1. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM in .env
2. Uncomment the smtplib section below.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


def send_email(
    to_address: str,
    subject: str,
    body: str,
    from_address: Optional[str] = None,
) -> bool:
    """
    Send an email.

    V1 PLACEHOLDER: Logs the email. Replace with actual SMTP/API delivery.

    Args:
        to_address: Recipient email.
        subject: Email subject line.
        body: Email body (plain text).
        from_address: Sender email. Defaults to settings.smtp_from.

    Returns:
        True if sent (or logged) successfully.
    """
    sender = from_address or settings.smtp_from or "noreply@intake.example.com"

    # ===================================================================
    # PLACEHOLDER: Log the email
    # Replace this block with actual email sending:
    #
    # import smtplib
    # from email.mime.text import MIMEText
    # from email.mime.multipart import MIMEMultipart
    #
    # msg = MIMEMultipart()
    # msg["From"] = sender
    # msg["To"] = to_address
    # msg["Subject"] = subject
    # msg.attach(MIMEText(body, "plain"))
    #
    # try:
    #     with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
    #         server.starttls()
    #         server.login(settings.smtp_user, settings.smtp_password)
    #         server.send_message(msg)
    #     logger.info(f"Email sent to {to_address}: {subject}")
    #     return True
    # except Exception as e:
    #     logger.error(f"Failed to send email to {to_address}: {e}")
    #     return False
    # ===================================================================

    logger.info(
        f"EMAIL PLACEHOLDER: To={to_address}, From={sender}, "
        f"Subject={subject}, Body length={len(body)} chars"
    )
    return True
