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
    case_type = lead_fields.get("case_type", "immigration")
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
    subject = f"Thank you for contacting {firm_name} about your immigration matter"
    body = (
        f"Thank you for starting your immigration intake with {firm_name}.\n\n"
        f"We noticed your intake session is not yet complete. "
        f"Having complete information helps us evaluate your {case_label} matter "
        f"more effectively and identify the best path forward.\n\n"
    )
    if resume_url:
        body += f"You can continue where you left off here:\n{resume_url}\n\n"
    body += (
        f"Immigration matters are often time-sensitive. We encourage you to "
        f"complete your intake at your earliest convenience so we can assess "
        f"any applicable deadlines.\n\n"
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
    subject = f"Following up on your {case_label} matter — {firm_name}"
    body = (
        f"We're following up regarding your {case_label} immigration matter.\n\n"
        f"We'd like to help, but we need a bit more information to properly "
        f"evaluate your situation and determine your eligibility for relief.\n\n"
    )
    if resume_url:
        body += f"Complete your intake here:\n{resume_url}\n\n"
    body += (
        f"Immigration cases often involve filing deadlines that, once missed, "
        f"can significantly impact your options. We recommend completing your "
        f"intake at your earliest convenience.\n\n"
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
    subject = f"Final follow-up: Your {case_label} matter — {firm_name}"
    body = (
        f"This is our final follow-up regarding your {case_label} immigration "
        f"matter with {firm_name}.\n\n"
    )
    if resume_url:
        body += f"If you'd still like to proceed, you can complete your intake here:\n{resume_url}\n\n"
    if scheduling_link:
        body += f"Or schedule a consultation directly:\n{scheduling_link}\n\n"
    body += (
        f"If you've decided not to pursue this matter at this time, no action "
        f"is needed. Please keep in mind that immigration deadlines may still "
        f"apply to your situation.\n\n"
        f"We wish you the best.\n\n"
        f"Best regards,\n{firm_name}"
    )
    return {"subject": subject, "body": body}
