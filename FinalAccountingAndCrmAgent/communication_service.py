"""
communication_service.py - Proactive Communication Service
============================================================
Handles proactive communication suggestions for client outreach.

Features:
- Detect clients needing check-in (30+ days no contact)
- Upcoming birthday detection
- Holiday email suggestions
- LLM-generated email drafts
- Separate category for dormant client re-engagement

Design Decisions:
- Closed/inactive clients shown as "dormant re-engagement" category
- All relationship emails require lawyer approval

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import os
import uuid
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

from accounting_db import get_accounting_db, get_upcoming_holidays
from email_service import queue_relationship_email

# Try to import httpx for LLM calls
try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("CommunicationService")

# Ollama configuration for email drafting
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")

# Thresholds
CHECKIN_DAYS_THRESHOLD = 30  # Days without contact to suggest check-in
DORMANT_DAYS_THRESHOLD = 90  # Days to be considered dormant
BIRTHDAY_LOOKAHEAD_DAYS = 7  # Days ahead to look for birthdays


# =============================================================================
# CLIENT CONTACT ANALYSIS
# =============================================================================

def get_clients_needing_checkin(user_id: int, days_threshold: int = CHECKIN_DAYS_THRESHOLD) -> List[Dict[str, Any]]:
    """
    Get active clients who haven't been contacted recently.

    Design Decision: Only active clients (with open/recent matters).

    Args:
        user_id: User ID
        days_threshold: Days without contact to trigger suggestion

    Returns:
        List of clients needing check-in
    """
    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=days_threshold)).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get clients with their last contact date
        # Filter to "active" clients (have unpaid invoices or recent invoices)
        cursor.execute("""
            SELECT
                c.client_id,
                c.client_name,
                c.email,
                c.phone,
                MAX(ch.contact_date) as last_contact,
                (SELECT COUNT(*) FROM invoices i
                 WHERE i.client_id = c.client_id
                 AND i.payment_status != 'paid') as open_invoices
            FROM clients c
            LEFT JOIN contact_history ch ON c.client_id = ch.client_id
            WHERE c.user_id = ?
            AND c.email_opt_out = 0
            GROUP BY c.client_id
            HAVING (MAX(ch.contact_date) IS NULL OR MAX(ch.contact_date) < ?)
            AND open_invoices > 0
            ORDER BY last_contact ASC
        """, (user_id, cutoff_date))

        needing_checkin = []
        for row in cursor.fetchall():
            days_since = None
            if row["last_contact"]:
                try:
                    last = datetime.fromisoformat(row["last_contact"].replace("Z", "+00:00"))
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    days_since = (datetime.now(timezone.utc) - last).days
                except (ValueError, TypeError):
                    pass

            needing_checkin.append({
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "email": row["email"],
                "phone": row["phone"],
                "last_contact": row["last_contact"],
                "days_since_contact": days_since,
                "open_invoices": row["open_invoices"],
                "category": "active_needs_checkin",
            })

        return needing_checkin


def get_dormant_clients_for_reengagement(user_id: int, days_threshold: int = DORMANT_DAYS_THRESHOLD) -> List[Dict[str, Any]]:
    """
    Get dormant clients for re-engagement outreach.

    Design Decision: Separate category for closed/inactive clients.

    Args:
        user_id: User ID
        days_threshold: Days to be considered dormant

    Returns:
        List of dormant clients
    """
    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=days_threshold)).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get clients with no recent activity and no open matters
        cursor.execute("""
            SELECT
                c.client_id,
                c.client_name,
                c.email,
                c.phone,
                MAX(ch.contact_date) as last_contact,
                (SELECT COUNT(*) FROM invoices i
                 WHERE i.client_id = c.client_id
                 AND i.payment_status != 'paid') as open_invoices
            FROM clients c
            LEFT JOIN contact_history ch ON c.client_id = ch.client_id
            WHERE c.user_id = ?
            AND c.email_opt_out = 0
            GROUP BY c.client_id
            HAVING (MAX(ch.contact_date) IS NULL OR MAX(ch.contact_date) < ?)
            AND open_invoices = 0
            ORDER BY last_contact ASC
        """, (user_id, cutoff_date))

        dormant = []
        for row in cursor.fetchall():
            days_since = None
            if row["last_contact"]:
                try:
                    last = datetime.fromisoformat(row["last_contact"].replace("Z", "+00:00"))
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    days_since = (datetime.now(timezone.utc) - last).days
                except (ValueError, TypeError):
                    pass

            dormant.append({
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "email": row["email"],
                "phone": row["phone"],
                "last_contact": row["last_contact"],
                "days_since_contact": days_since,
                "category": "dormant_re_engagement",
            })

        return dormant


# =============================================================================
# BIRTHDAY DETECTION
# =============================================================================

def get_upcoming_birthdays(user_id: int, days_ahead: int = BIRTHDAY_LOOKAHEAD_DAYS) -> List[Dict[str, Any]]:
    """
    Get clients with birthdays in the upcoming days.

    Args:
        user_id: User ID
        days_ahead: Days ahead to look

    Returns:
        List of clients with upcoming birthdays
    """
    now = datetime.now()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get clients with date_of_birth set
        cursor.execute("""
            SELECT client_id, client_name, email, date_of_birth
            FROM clients
            WHERE user_id = ? AND date_of_birth IS NOT NULL AND email_opt_out = 0
        """, (user_id,))

        upcoming = []
        for row in cursor.fetchall():
            if not row["date_of_birth"]:
                continue

            try:
                # Parse birthday (various formats)
                dob_str = row["date_of_birth"]
                if len(dob_str) == 10:  # YYYY-MM-DD
                    dob = datetime.strptime(dob_str, "%Y-%m-%d")
                elif len(dob_str) == 5:  # MM-DD
                    dob = datetime.strptime(f"2000-{dob_str}", "%Y-%m-%d")
                else:
                    continue

                # This year's birthday
                birthday_this_year = dob.replace(year=now.year)
                if birthday_this_year < now:
                    birthday_this_year = birthday_this_year.replace(year=now.year + 1)

                days_until = (birthday_this_year - now).days

                if 0 <= days_until <= days_ahead:
                    upcoming.append({
                        "client_id": row["client_id"],
                        "client_name": row["client_name"],
                        "email": row["email"],
                        "date_of_birth": row["date_of_birth"],
                        "birthday_date": birthday_this_year.strftime("%Y-%m-%d"),
                        "days_until": days_until,
                    })

            except (ValueError, TypeError):
                continue

        return sorted(upcoming, key=lambda x: x["days_until"])


# =============================================================================
# LLM EMAIL DRAFTING
# =============================================================================

async def generate_checkin_email_via_llm(
    client_name: str,
    lawyer_name: str,
    days_since_contact: int,
    context: Optional[str] = None
) -> Dict[str, str]:
    """
    Generate a check-in email draft using LLM.

    Args:
        client_name: Client's name
        lawyer_name: Lawyer's name
        days_since_contact: Days since last contact
        context: Optional additional context

    Returns:
        Dict with subject and body
    """
    prompt = f"""Write a brief, professional check-in email from a lawyer to their client.

Client name: {client_name}
Lawyer name: {lawyer_name}
Days since last contact: {days_since_contact}
Additional context: {context or "General check-in"}

Requirements:
- Keep it warm but professional
- Should be 3-4 short paragraphs
- Offer to help with any legal needs
- Don't mention specific case details
- End with an invitation to call or schedule a meeting

Output format (exactly):
SUBJECT: <email subject>
BODY:
<email body>"""

    if not HTTPX_AVAILABLE:
        return generate_checkin_email_fallback(client_name, lawyer_name)

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{OLLAMA_HOST}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.7, "num_predict": 500}
                }
            )

            if response.status_code == 200:
                result = response.json()
                text = result.get("response", "")
                return parse_email_from_llm_response(text, client_name, lawyer_name)

    except Exception as e:
        logger.error(f"LLM email generation error: {e}")

    return generate_checkin_email_fallback(client_name, lawyer_name)


def generate_checkin_email_fallback(client_name: str, lawyer_name: str) -> Dict[str, str]:
    """Fallback check-in email template."""
    return {
        "subject": f"Checking In - {lawyer_name}",
        "body": f"""Dear {client_name},

I hope this message finds you well. It's been a while since we last spoke, and I wanted to reach out to see how you're doing.

If there's anything I can help you with or any legal matters you'd like to discuss, please don't hesitate to let me know. I'm always here to assist.

I'd be happy to schedule a call or meeting at your convenience. Feel free to reach out whenever works best for you.

Best regards,

{lawyer_name}"""
    }


def generate_birthday_email(client_name: str, lawyer_name: str) -> Dict[str, str]:
    """Generate a birthday email."""
    return {
        "subject": f"Happy Birthday, {client_name.split()[0]}!",
        "body": f"""Dear {client_name},

Wishing you a very happy birthday! I hope your special day is filled with joy and celebration.

Thank you for allowing me to be of service. It's truly a pleasure working with you.

Best wishes for a wonderful year ahead!

Warm regards,

{lawyer_name}"""
    }


def generate_holiday_email(client_name: str, lawyer_name: str, holiday_name: str) -> Dict[str, str]:
    """Generate a holiday email."""
    return {
        "subject": f"Happy {holiday_name}!",
        "body": f"""Dear {client_name},

I wanted to take a moment to wish you a happy {holiday_name}! I hope you enjoy this special time with family and friends.

Thank you for your continued trust in my services. I look forward to assisting you in the coming year.

Warm regards,

{lawyer_name}"""
    }


def parse_email_from_llm_response(text: str, client_name: str, lawyer_name: str) -> Dict[str, str]:
    """Parse subject and body from LLM response."""
    lines = text.strip().split("\n")

    subject = f"Checking In - {lawyer_name}"
    body = ""

    for i, line in enumerate(lines):
        if line.upper().startswith("SUBJECT:"):
            subject = line.replace("SUBJECT:", "").strip()
        elif line.upper().startswith("BODY:"):
            body = "\n".join(lines[i+1:]).strip()
            break

    if not body:
        body = text

    return {"subject": subject, "body": body}


# =============================================================================
# SUGGESTION AGGREGATION
# =============================================================================

def get_all_communication_suggestions(user_id: int, lawyer_name: str = "Attorney") -> Dict[str, Any]:
    """
    Get all communication suggestions for a user.

    Returns categorized suggestions:
    - Active clients needing check-in
    - Upcoming birthdays
    - Upcoming holidays
    - Dormant clients for re-engagement

    Args:
        user_id: User ID
        lawyer_name: Lawyer's name for email templates

    Returns:
        Dict with categorized suggestions
    """
    # Get all suggestions
    active_checkin = get_clients_needing_checkin(user_id)
    dormant = get_dormant_clients_for_reengagement(user_id)
    birthdays = get_upcoming_birthdays(user_id)
    holidays = get_upcoming_holidays(days_ahead=7)

    # Generate draft emails for top suggestions
    for client in active_checkin[:5]:
        draft = generate_checkin_email_fallback(client["client_name"], lawyer_name)
        client["draft_email"] = draft

    for client in birthdays[:5]:
        draft = generate_birthday_email(client["client_name"], lawyer_name)
        client["draft_email"] = draft

    for client in dormant[:5]:
        draft = generate_checkin_email_fallback(client["client_name"], lawyer_name)
        draft["subject"] = f"It's Been a While - {lawyer_name}"
        client["draft_email"] = draft

    # Holiday emails would be sent to all clients
    holiday_drafts = []
    for holiday in holidays:
        draft = generate_holiday_email("[Client Name]", lawyer_name, holiday["holiday_name"])
        holiday_drafts.append({
            "holiday": holiday,
            "draft_email": draft,
        })

    return {
        "active_clients_needing_checkin": {
            "count": len(active_checkin),
            "clients": active_checkin[:10],
        },
        "upcoming_birthdays": {
            "count": len(birthdays),
            "clients": birthdays,
        },
        "upcoming_holidays": {
            "count": len(holidays),
            "holidays": holiday_drafts,
        },
        "dormant_re_engagement": {
            "count": len(dormant),
            "clients": dormant[:10],
        },
        "total_suggestions": len(active_checkin) + len(birthdays) + len(holidays) + len(dormant),
    }


# =============================================================================
# QUEUE SUGGESTIONS AS EMAILS
# =============================================================================

def queue_checkin_email_for_client(
    user_id: int,
    client_id: str,
    client_name: str,
    client_email: str,
    lawyer_name: str
) -> Dict[str, Any]:
    """
    Queue a check-in email for a specific client.

    Args:
        user_id: User ID
        client_id: Client ID
        client_name: Client name
        client_email: Client email
        lawyer_name: Lawyer's name

    Returns:
        Queue result
    """
    draft = generate_checkin_email_fallback(client_name, lawyer_name)

    return queue_relationship_email(
        user_id=user_id,
        client_id=client_id,
        to_email=client_email,
        to_name=client_name,
        subject=draft["subject"],
        body=draft["body"],
        email_type="checkin",
    )


def queue_birthday_email_for_client(
    user_id: int,
    client_id: str,
    client_name: str,
    client_email: str,
    lawyer_name: str
) -> Dict[str, Any]:
    """
    Queue a birthday email for a specific client.
    """
    draft = generate_birthday_email(client_name, lawyer_name)

    return queue_relationship_email(
        user_id=user_id,
        client_id=client_id,
        to_email=client_email,
        to_name=client_name,
        subject=draft["subject"],
        body=draft["body"],
        email_type="birthday",
    )


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    print("Communication Service Module")
    print("=============================")
    print(f"Check-in threshold: {CHECKIN_DAYS_THRESHOLD} days")
    print(f"Dormant threshold: {DORMANT_DAYS_THRESHOLD} days")
    print(f"Birthday lookahead: {BIRTHDAY_LOOKAHEAD_DAYS} days")

    # Test email generation
    print("\n\nTest Check-in Email:")
    print("-" * 40)
    draft = generate_checkin_email_fallback("John Smith", "Jane Doe, Esq.")
    print(f"Subject: {draft['subject']}")
    print(f"Body:\n{draft['body']}")

    print("\n\nTest Birthday Email:")
    print("-" * 40)
    draft = generate_birthday_email("John Smith", "Jane Doe, Esq.")
    print(f"Subject: {draft['subject']}")
    print(f"Body:\n{draft['body']}")
