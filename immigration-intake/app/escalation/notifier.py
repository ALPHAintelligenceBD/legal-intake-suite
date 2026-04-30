"""
notifier.py - Escalation Notification (Placeholder)
=======================================================
Sends notifications when escalation triggers fire.

V1: Logs the notification. In production, this would send emails,
push notifications, Slack messages, etc.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, List

logger = logging.getLogger(__name__)


def send_escalation_notification(
    lead_id: int,
    lead_external_id: str,
    escalation_flags: List[Dict[str, Any]],
    notification_emails: List[str],
    firm_name: str = "",
) -> bool:
    """
    Send escalation notification to firm contacts.

    V1 PLACEHOLDER: Logs the notification. Replace with actual
    email/Slack/webhook integration.

    Args:
        lead_id: Internal lead ID.
        lead_external_id: External-facing lead ID.
        escalation_flags: List of triggered escalation dicts.
        notification_emails: List of email addresses to notify.
        firm_name: Firm name for the notification.

    Returns:
        True if notification was sent (or logged) successfully.
    """
    if not escalation_flags:
        return False

    # Build notification content
    categories = list(set(f["category"] for f in escalation_flags))
    descriptions = [f["description"] for f in escalation_flags]
    max_priority = max(f["priority"] for f in escalation_flags)

    notification = {
        "type": "escalation",
        "lead_id": lead_external_id,
        "firm": firm_name,
        "categories": categories,
        "triggers": descriptions,
        "priority": max_priority,
        "recipients": notification_emails,
    }

    # ===================================================================
    # PLACEHOLDER: Log the notification
    # Replace this block with actual notification delivery:
    #
    # Option A: Email via SMTP
    #   from app.followup.sender import send_email
    #   subject = f"[ESCALATION] New {', '.join(categories)} lead: {lead_external_id}"
    #   body = _build_email_body(notification)
    #   for email in notification_emails:
    #       send_email(email, subject, body)
    #
    # Option B: Slack webhook
    #   import httpx
    #   httpx.post(SLACK_WEBHOOK_URL, json={"text": _build_slack_message(notification)})
    #
    # Option C: Custom webhook
    #   import httpx
    #   httpx.post(WEBHOOK_URL, json=notification)
    # ===================================================================

    logger.warning(
        f"ESCALATION NOTIFICATION: Lead {lead_external_id} triggered "
        f"{categories} escalation(s). Priority: {max_priority}. "
        f"Would notify: {notification_emails}. "
        f"Triggers: {descriptions}"
    )

    return True
