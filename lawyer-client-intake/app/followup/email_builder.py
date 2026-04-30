"""
email_builder.py - Follow-up Email Content Builder
=====================================================
Builds personalized follow-up email content for borderline leads.

Author: Privacce Labs
Version: 1.0.0
"""

from typing import Dict, Any, List, Optional


def build_followup_email(
    lead_fields: Dict[str, Any],
    sequence_number: int,
    firm_name: str,
    resume_url: str = "",
    scheduling_link: str = "",
) -> Dict[str, str]:
    """
    Build the subject and body for a follow-up email.

    Args:
        lead_fields: All lead fields for personalization.
        sequence_number: Which email in the sequence (0, 1, 2, ...).
        firm_name: Firm name for the email.
        resume_url: URL for the client to resume their intake session.
        scheduling_link: Firm's external scheduling link.

    Returns:
        Dict with "subject" and "body" keys.
    """
    case_type = lead_fields.get("case_type", "personal injury")
    case_label = case_type.replace("_", " ").title()

    if sequence_number == 0:
        return _build_initial_followup(
            case_label, firm_name, resume_url, lead_fields,
        )
    elif sequence_number == 1:
        return _build_second_followup(
            case_label, firm_name, resume_url, lead_fields,
        )
    else:
        return _build_final_followup(
            case_label, firm_name, resume_url, scheduling_link, lead_fields,
        )


def _build_initial_followup(
    case_label: str,
    firm_name: str,
    resume_url: str,
    fields: Dict[str, Any],
) -> Dict[str, str]:
    subject = f"Thank you for contacting {firm_name} about your {case_label} case"
    body = (
        f"Thank you for starting your case intake with {firm_name}.\n\n"
        f"We noticed your intake session is not yet complete. "
        f"Having complete information helps us evaluate your case more effectively.\n\n"
    )
    if resume_url:
        body += f"You can continue where you left off here:\n{resume_url}\n\n"
    body += (
        f"If you have any questions, please don't hesitate to reach out.\n\n"
        f"Best regards,\n{firm_name}"
    )
    return {"subject": subject, "body": body}


def _build_second_followup(
    case_label: str,
    firm_name: str,
    resume_url: str,
    fields: Dict[str, Any],
) -> Dict[str, str]:
    subject = f"Following up on your {case_label} case — {firm_name}"
    body = (
        f"We're following up regarding your {case_label} case intake.\n\n"
        f"We'd like to help, but we need a bit more information to properly "
        f"evaluate your situation.\n\n"
    )
    if resume_url:
        body += f"Complete your intake here:\n{resume_url}\n\n"
    body += (
        f"Time-sensitive cases benefit from early action. "
        f"We recommend completing your intake at your earliest convenience.\n\n"
        f"Best regards,\n{firm_name}"
    )
    return {"subject": subject, "body": body}


def _build_final_followup(
    case_label: str,
    firm_name: str,
    resume_url: str,
    scheduling_link: str,
    fields: Dict[str, Any],
) -> Dict[str, str]:
    subject = f"Final follow-up: Your {case_label} case — {firm_name}"
    body = (
        f"This is our final follow-up regarding your {case_label} case intake "
        f"with {firm_name}.\n\n"
    )
    if resume_url:
        body += f"If you'd still like to proceed, you can complete your intake here:\n{resume_url}\n\n"
    if scheduling_link:
        body += f"Or schedule a consultation directly:\n{scheduling_link}\n\n"
    body += (
        f"If you've decided not to pursue this matter, no action is needed. "
        f"We wish you the best.\n\n"
        f"Best regards,\n{firm_name}"
    )
    return {"subject": subject, "body": body}
