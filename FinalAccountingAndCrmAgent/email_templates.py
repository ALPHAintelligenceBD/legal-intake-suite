"""
email_templates.py - Email Text Generation Templates
=====================================================
Generates professional email text for payment reminders,
thank-you messages, and receipt delivery.

IMPORTANT: This module generates email TEXT only.
Actual email sending is NOT implemented - see CONNECTOR comments.

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from urllib.parse import quote
import logging

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("EmailTemplates")


# =============================================================================
# EMAIL DATA CLASSES
# =============================================================================

class EmailContent:
    """
    Container for generated email content.

    Attributes:
        subject: Email subject line
        body: Email body text
        to_email: Recipient email address
        to_name: Recipient name
    """

    def __init__(
        self,
        subject: str,
        body: str,
        to_email: Optional[str] = None,
        to_name: Optional[str] = None,
    ):
        self.subject = subject
        self.body = body
        self.to_email = to_email
        self.to_name = to_name

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "subject": self.subject,
            "body": self.body,
            "to_email": self.to_email,
            "to_name": self.to_name,
        }


class EmailAction:
    """
    Container for email with actionable mailto: link.

    This class enables "agentic" email functionality where the lawyer
    clicks a single button to open their email client with pre-filled
    To, Subject, and Body fields.

    Attributes:
        subject: Email subject line
        body: Email body text
        to_email: Recipient email address
        to_name: Recipient name
        cc: CC recipients (comma-separated)
        bcc: BCC recipients (comma-separated)
    """

    # Maximum body length to avoid mailto URL truncation issues
    MAX_BODY_LENGTH = 1800

    def __init__(
        self,
        subject: str,
        body: str,
        to_email: Optional[str] = None,
        to_name: Optional[str] = None,
        cc: Optional[str] = None,
        bcc: Optional[str] = None,
    ):
        self.subject = subject
        self.body = body
        self.to_email = to_email
        self.to_name = to_name
        self.cc = cc
        self.bcc = bcc

    def to_mailto_link(self) -> Optional[str]:
        """
        Generate a mailto: URL that opens the user's email client
        with pre-filled To, Subject, and Body.

        Returns:
            mailto: URL string, or None if no recipient email

        Note:
            Very long email bodies may be truncated by some email clients.
            This method truncates body to MAX_BODY_LENGTH characters.
        """
        if not self.to_email:
            return None

        # Truncate body if too long (prevents URL issues)
        body_text = self.body
        if len(body_text) > self.MAX_BODY_LENGTH:
            body_text = body_text[:self.MAX_BODY_LENGTH] + "\n\n[... Message truncated. See full invoice for details.]"

        # URL-encode the subject and body
        encoded_subject = quote(self.subject, safe='')
        encoded_body = quote(body_text, safe='')

        # Build mailto URL
        mailto = f"mailto:{self.to_email}?subject={encoded_subject}&body={encoded_body}"

        # Add CC if present
        if self.cc:
            mailto += f"&cc={quote(self.cc, safe='@,')}"

        # Add BCC if present
        if self.bcc:
            mailto += f"&bcc={quote(self.bcc, safe='@,')}"

        return mailto

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary with mailto link included."""
        return {
            "subject": self.subject,
            "body": self.body,
            "to_email": self.to_email,
            "to_name": self.to_name,
            "mailto_link": self.to_mailto_link(),
            "cc": self.cc,
            "bcc": self.bcc,
        }

    @classmethod
    def from_email_content(cls, email: EmailContent, cc: Optional[str] = None, bcc: Optional[str] = None) -> "EmailAction":
        """
        Create an EmailAction from an existing EmailContent.

        Args:
            email: EmailContent object
            cc: Optional CC recipients
            bcc: Optional BCC recipients

        Returns:
            EmailAction with mailto link capability
        """
        return cls(
            subject=email.subject,
            body=email.body,
            to_email=email.to_email,
            to_name=email.to_name,
            cc=cc,
            bcc=bcc,
        )


# =============================================================================
# PAYMENT REMINDER EMAIL
# =============================================================================

def generate_payment_reminder(
    client_name: str,
    client_email: Optional[str],
    invoice_number: int,
    invoice_date: str,
    due_date: str,
    amount_due: float,
    case_title: Optional[str],
    lawyer_name: str,
    firm_name: Optional[str] = None,
    lawyer_email: Optional[str] = None,
    lawyer_phone: Optional[str] = None,
    days_overdue: int = 0,
) -> EmailContent:
    """
    Generate a payment reminder email.

    Args:
        client_name: Client's name
        client_email: Client's email address
        invoice_number: Invoice number
        invoice_date: Date invoice was issued
        due_date: Payment due date
        amount_due: Amount still owed
        case_title: Case/matter title
        lawyer_name: Lawyer's name
        firm_name: Law firm name (optional)
        lawyer_email: Lawyer's email (optional)
        lawyer_phone: Lawyer's phone (optional)
        days_overdue: Number of days past due (0 if not yet due)

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point
    # =========================================================================
    # To enable automatic email sending, implement the following:
    #
    # 1. Add SMTP configuration to environment variables:
    #    SMTP_HOST=smtp.example.com
    #    SMTP_PORT=587
    #    SMTP_USER=your-email@example.com
    #    SMTP_PASSWORD=your-password
    #    SMTP_FROM=noreply@lawfirm.com
    #
    # 2. Create send_email() function:
    #    async def send_email(to_email: str, subject: str, body: str) -> bool:
    #        import smtplib
    #        from email.mime.text import MIMEText
    #        # ... implementation ...
    #
    # 3. Call send_email() after generating content:
    #    email = generate_payment_reminder(...)
    #    await send_email(email.to_email, email.subject, email.body)
    # =========================================================================
    """
    # Determine urgency based on days overdue
    if days_overdue > 30:
        urgency = "URGENT: "
        tone = "We kindly request your immediate attention to"
    elif days_overdue > 0:
        urgency = ""
        tone = "This is a friendly reminder that"
    else:
        urgency = ""
        tone = "This is a friendly reminder that"

    # Build subject line
    if days_overdue > 0:
        subject = f"{urgency}Payment Reminder - Invoice #INV-{invoice_number:03d} ({days_overdue} days overdue)"
    else:
        subject = f"Payment Reminder - Invoice #INV-{invoice_number:03d} Due {due_date}"

    # Build matter reference
    matter_ref = f"\nMatter: {case_title}" if case_title else ""

    # Build contact info
    contact_lines = []
    if lawyer_email:
        contact_lines.append(lawyer_email)
    if lawyer_phone:
        contact_lines.append(lawyer_phone)
    contact_info = "\n".join(contact_lines) if contact_lines else ""

    # Build firm signature
    if firm_name:
        signature = f"{lawyer_name}\n{firm_name}"
    else:
        signature = lawyer_name

    if contact_info:
        signature += f"\n{contact_info}"

    # Generate email body
    body = f"""Dear {client_name},

{tone} Invoice #INV-{invoice_number:03d} for ${amount_due:.2f} is due on {due_date}.
{matter_ref}
Invoice Date: {invoice_date}
Due Date: {due_date}
Amount Due: ${amount_due:.2f}

Please remit payment at your earliest convenience.

If you have already sent payment, please disregard this reminder. If you have any questions regarding this invoice, please don't hesitate to contact us.

Thank you for your business.

Best regards,

{signature}

---
This is an automated payment reminder.
"""

    logger.info(f"Generated payment reminder for Invoice #{invoice_number}")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=client_email,
        to_name=client_name,
    )


# =============================================================================
# THANK YOU EMAIL
# =============================================================================

def generate_thank_you(
    client_name: str,
    client_email: Optional[str],
    invoice_number: int,
    amount_paid: float,
    payment_date: str,
    case_title: Optional[str],
    lawyer_name: str,
    firm_name: Optional[str] = None,
    lawyer_email: Optional[str] = None,
    lawyer_phone: Optional[str] = None,
    remaining_balance: float = 0.0,
) -> EmailContent:
    """
    Generate a thank-you email after payment.

    Args:
        client_name: Client's name
        client_email: Client's email address
        invoice_number: Invoice number
        amount_paid: Amount that was paid
        payment_date: Date of payment
        case_title: Case/matter title
        lawyer_name: Lawyer's name
        firm_name: Law firm name (optional)
        lawyer_email: Lawyer's email (optional)
        lawyer_phone: Lawyer's phone (optional)
        remaining_balance: Remaining balance if partial payment

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point
    # =========================================================================
    # See generate_payment_reminder() for SMTP integration instructions.
    # =========================================================================
    """
    # Build subject line
    subject = f"Thank You for Your Payment - Invoice #INV-{invoice_number:03d}"

    # Build matter reference
    matter_ref = f"\nMatter: {case_title}" if case_title else ""

    # Build remaining balance note
    if remaining_balance > 0:
        balance_note = f"\n\nNote: Your remaining balance is ${remaining_balance:.2f}."
    else:
        balance_note = ""

    # Build contact info
    contact_lines = []
    if lawyer_email:
        contact_lines.append(lawyer_email)
    if lawyer_phone:
        contact_lines.append(lawyer_phone)
    contact_info = "\n".join(contact_lines) if contact_lines else ""

    # Build firm signature
    if firm_name:
        signature = f"{lawyer_name}\n{firm_name}"
    else:
        signature = lawyer_name

    if contact_info:
        signature += f"\n{contact_info}"

    # Generate email body
    body = f"""Dear {client_name},

Thank you for your payment of ${amount_paid:.2f} for Invoice #INV-{invoice_number:03d}.
{matter_ref}
Payment Received: {payment_date}
Amount Received: ${amount_paid:.2f}{balance_note}

We appreciate your prompt payment and look forward to continuing to serve you.

If you have any questions, please don't hesitate to contact us.

Best regards,

{signature}

---
This is an automated payment confirmation.
"""

    logger.info(f"Generated thank you email for Invoice #{invoice_number}")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=client_email,
        to_name=client_name,
    )


# =============================================================================
# RECEIPT EMAIL
# =============================================================================

def generate_receipt_email(
    client_name: str,
    client_email: Optional[str],
    invoice_number: int,
    total_amount: float,
    invoice_date: str,
    case_title: Optional[str],
    lawyer_name: str,
    firm_name: Optional[str] = None,
    lawyer_email: Optional[str] = None,
    lawyer_phone: Optional[str] = None,
) -> EmailContent:
    """
    Generate an email for sending an invoice/receipt.

    Args:
        client_name: Client's name
        client_email: Client's email address
        invoice_number: Invoice number
        total_amount: Total invoice amount
        invoice_date: Date of invoice
        case_title: Case/matter title
        lawyer_name: Lawyer's name
        firm_name: Law firm name (optional)
        lawyer_email: Lawyer's email (optional)
        lawyer_phone: Lawyer's phone (optional)

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point + Attachment
    # =========================================================================
    # To send receipt as attachment:
    #
    # 1. Generate XML receipt using receipt_generator.py
    # 2. Attach to email using email.mime.application.MIMEApplication
    #
    # Example:
    #    from email.mime.multipart import MIMEMultipart
    #    from email.mime.application import MIMEApplication
    #
    #    msg = MIMEMultipart()
    #    msg['Subject'] = email.subject
    #    msg['To'] = email.to_email
    #    msg.attach(MIMEText(email.body, 'plain'))
    #
    #    xml_attachment = MIMEApplication(xml_receipt, Name=f"Invoice-{invoice_number}.xml")
    #    xml_attachment['Content-Disposition'] = f'attachment; filename="Invoice-{invoice_number}.xml"'
    #    msg.attach(xml_attachment)
    # =========================================================================
    """
    # Build subject line
    subject = f"Invoice #INV-{invoice_number:03d} - ${total_amount:.2f}"

    # Build matter reference
    matter_ref = f"\nMatter: {case_title}" if case_title else ""

    # Build contact info
    contact_lines = []
    if lawyer_email:
        contact_lines.append(lawyer_email)
    if lawyer_phone:
        contact_lines.append(lawyer_phone)
    contact_info = "\n".join(contact_lines) if contact_lines else ""

    # Build firm signature
    if firm_name:
        signature = f"{lawyer_name}\n{firm_name}"
    else:
        signature = lawyer_name

    if contact_info:
        signature += f"\n{contact_info}"

    # Generate email body
    body = f"""Dear {client_name},

Please find attached Invoice #INV-{invoice_number:03d} for your records.
{matter_ref}
Invoice Date: {invoice_date}
Total Amount: ${total_amount:.2f}

If you have any questions regarding this invoice, please don't hesitate to contact us.

Thank you for your business.

Best regards,

{signature}

---
This invoice was generated by BHR Receipt Agent.
"""

    logger.info(f"Generated receipt email for Invoice #{invoice_number}")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=client_email,
        to_name=client_name,
    )


# =============================================================================
# DAILY SUMMARY EMAIL (FOR LAWYER)
# =============================================================================

def generate_daily_summary(
    lawyer_name: str,
    lawyer_email: str,
    pending_count: int,
    pending_total: float,
    overdue_count: int,
    overdue_total: float,
    payments_today: int = 0,
    payments_today_total: float = 0.0,
    summary_date: Optional[str] = None,
) -> EmailContent:
    """
    Generate a daily summary email for the lawyer.

    Args:
        lawyer_name: Lawyer's name
        lawyer_email: Lawyer's email
        pending_count: Number of pending invoices
        pending_total: Total pending amount
        overdue_count: Number of overdue invoices
        overdue_total: Total overdue amount
        payments_today: Number of payments received today
        payments_today_total: Total of today's payments
        summary_date: Date of summary (defaults to today)

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point
    # =========================================================================
    # See generate_payment_reminder() for SMTP integration instructions.
    #
    # EMAIL NOTIFICATION: Comment out this section to disable email notifications
    # =========================================================================
    """
    if summary_date is None:
        summary_date = datetime.utcnow().strftime("%Y-%m-%d")

    # Build subject line
    subject = f"Daily Accounting Summary - {summary_date}"

    # Build summary sections
    pending_section = f"""PENDING INVOICES
----------------
Count: {pending_count}
Total: ${pending_total:.2f}
"""

    overdue_section = f"""OVERDUE INVOICES
-----------------
Count: {overdue_count}
Total: ${overdue_total:.2f}
"""

    payments_section = f"""TODAY'S PAYMENTS
-----------------
Count: {payments_today}
Total: ${payments_today_total:.2f}
"""

    # Alert if there are overdue invoices
    if overdue_count > 0:
        alert = f"\n*** ATTENTION: You have {overdue_count} overdue invoice(s) totaling ${overdue_total:.2f} ***\n"
    else:
        alert = ""

    # Generate email body
    body = f"""Good morning {lawyer_name},

Here is your daily accounting summary for {summary_date}:
{alert}
{pending_section}
{overdue_section}
{payments_section}
---
Log in to your dashboard to view details and take action.

This is an automated daily summary from BHR Receipt Agent.
"""

    # NOTIFICATION TIER: Remove this section to reduce notification tiers
    logger.info(f"Generated daily summary for {summary_date}")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=lawyer_email,
        to_name=lawyer_name,
    )


# =============================================================================
# WEEKLY TREND REPORT EMAIL (FOR LAWYER)
# =============================================================================

def generate_weekly_trend_email(
    lawyer_name: str,
    lawyer_email: str,
    trend_narrative: str,
    total_revenue: float,
    total_collected: float,
    total_outstanding: float,
    unbilled_cases_count: int = 0,
    week_start: Optional[str] = None,
    week_end: Optional[str] = None,
) -> EmailContent:
    """
    Generate a weekly trend report email for the lawyer.

    Args:
        lawyer_name: Lawyer's name
        lawyer_email: Lawyer's email
        trend_narrative: LLM-generated narrative analysis
        total_revenue: Total revenue
        total_collected: Total collected
        total_outstanding: Total outstanding
        unbilled_cases_count: Number of closed cases without invoices
        week_start: Start of week
        week_end: End of week

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point
    # =========================================================================
    # See generate_payment_reminder() for SMTP integration instructions.
    #
    # EMAIL NOTIFICATION: Comment out this section to disable email notifications
    # =========================================================================
    """
    if week_start is None:
        week_start = (datetime.utcnow() - timedelta(days=7)).strftime("%Y-%m-%d")
    if week_end is None:
        week_end = datetime.utcnow().strftime("%Y-%m-%d")

    # Build subject line
    subject = f"Weekly Revenue Trend Report - {week_start} to {week_end}"

    # Build unbilled warning
    if unbilled_cases_count > 0:
        unbilled_warning = f"""
*** WARNING: UNBILLED CASES ***
You have {unbilled_cases_count} closed case(s) without invoices.
Please review and generate invoices for these cases to prevent lost revenue.
"""
    else:
        unbilled_warning = ""

    # Generate email body
    body = f"""Good morning {lawyer_name},

Here is your weekly revenue trend report for {week_start} to {week_end}:

FINANCIAL SUMMARY
-----------------
Total Revenue: ${total_revenue:.2f}
Total Collected: ${total_collected:.2f}
Total Outstanding: ${total_outstanding:.2f}
{unbilled_warning}
TREND ANALYSIS
--------------
{trend_narrative}

---
Log in to your dashboard to view detailed charts and take action.

This is an automated weekly report from BHR Receipt Agent.
"""

    # NOTIFICATION TIER: Remove this section to reduce notification tiers
    logger.info(f"Generated weekly trend report for {week_start} to {week_end}")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=lawyer_email,
        to_name=lawyer_name,
    )


# =============================================================================
# UNBILLED CASE WARNING EMAIL (FOR LAWYER)
# =============================================================================

def generate_unbilled_warning(
    lawyer_name: str,
    lawyer_email: str,
    unbilled_cases: list,
) -> EmailContent:
    """
    Generate an unbilled case warning email for the lawyer.

    Args:
        lawyer_name: Lawyer's name
        lawyer_email: Lawyer's email
        unbilled_cases: List of dicts with case_id, case_title, client_name

    Returns:
        EmailContent: Generated email content

    # =========================================================================
    # CONNECTOR: SMTP Integration Point
    # =========================================================================
    # See generate_payment_reminder() for SMTP integration instructions.
    # =========================================================================
    """
    # Build subject line
    subject = f"Warning: {len(unbilled_cases)} Closed Case(s) Without Invoice"

    # Build case list
    case_list = ""
    for case in unbilled_cases:
        case_list += f"  - {case.get('case_id', 'Unknown')}: {case.get('case_title', 'Untitled')} ({case.get('client_name', 'Unknown client')})\n"

    # Generate email body
    body = f"""Dear {lawyer_name},

*** UNBILLED WORK ALERT ***

The following {len(unbilled_cases)} case(s) have been marked as closed but have no associated invoice:

{case_list}
This may represent lost revenue. Please review these cases and generate invoices as appropriate.

---
Log in to your dashboard to take action.

This is an automated alert from BHR Receipt Agent.
"""

    logger.info(f"Generated unbilled warning for {len(unbilled_cases)} cases")

    return EmailContent(
        subject=subject,
        body=body,
        to_email=lawyer_email,
        to_name=lawyer_name,
    )


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def format_email_for_display(email: EmailContent) -> str:
    """
    Format an email for display (e.g., in API response).

    Args:
        email: EmailContent object

    Returns:
        str: Formatted email text
    """
    return f"""To: {email.to_name} <{email.to_email}>
Subject: {email.subject}

{email.body}"""


# =============================================================================
# CONNECTOR PLACEHOLDER
# =============================================================================

# =========================================================================
# CONNECTOR: EMAIL SENDING IMPLEMENTATION
# =========================================================================
#
# When ready to implement automatic email sending, add the following:
#
# import smtplib
# from email.mime.text import MIMEText
# from email.mime.multipart import MIMEMultipart
#
# SMTP_CONFIG = {
#     "host": os.getenv("SMTP_HOST", "smtp.example.com"),
#     "port": int(os.getenv("SMTP_PORT", "587")),
#     "user": os.getenv("SMTP_USER"),
#     "password": os.getenv("SMTP_PASSWORD"),
#     "from_email": os.getenv("SMTP_FROM", "noreply@lawfirm.com"),
# }
#
# async def send_email(email: EmailContent) -> bool:
#     """Send an email via SMTP."""
#     try:
#         msg = MIMEText(email.body, "plain")
#         msg["Subject"] = email.subject
#         msg["From"] = SMTP_CONFIG["from_email"]
#         msg["To"] = email.to_email
#
#         with smtplib.SMTP(SMTP_CONFIG["host"], SMTP_CONFIG["port"]) as server:
#             server.starttls()
#             server.login(SMTP_CONFIG["user"], SMTP_CONFIG["password"])
#             server.send_message(msg)
#
#         logger.info(f"Email sent to {email.to_email}")
#         return True
#     except Exception as e:
#         logger.error(f"Failed to send email: {e}")
#         return False
#
# =========================================================================
# CONNECTOR: SMS INTEGRATION POINT
# =========================================================================
#
# For SMS integration (future), add:
#
# from twilio.rest import Client  # or other SMS provider
#
# SMS_CONFIG = {
#     "account_sid": os.getenv("TWILIO_ACCOUNT_SID"),
#     "auth_token": os.getenv("TWILIO_AUTH_TOKEN"),
#     "from_phone": os.getenv("TWILIO_FROM_PHONE"),
# }
#
# async def send_sms(to_phone: str, message: str) -> bool:
#     """Send an SMS via Twilio."""
#     try:
#         client = Client(SMS_CONFIG["account_sid"], SMS_CONFIG["auth_token"])
#         client.messages.create(
#             body=message,
#             from_=SMS_CONFIG["from_phone"],
#             to=to_phone,
#         )
#         return True
#     except Exception as e:
#         logger.error(f"Failed to send SMS: {e}")
#         return False
#
# =========================================================================
# CONNECTOR: CRM INTEGRATION POINT
# =========================================================================
#
# For CRM integration (future), add callbacks for:
# - Client created: sync to CRM
# - Payment received: update CRM record
# - Invoice sent: log in CRM activity
#
# Example:
#
# async def sync_to_crm(event_type: str, data: dict) -> bool:
#     """Sync event to CRM system."""
#     CRM_API_URL = os.getenv("CRM_API_URL")
#     CRM_API_KEY = os.getenv("CRM_API_KEY")
#     # ... implementation ...
#
# =========================================================================


if __name__ == "__main__":
    # Example usage
    reminder = generate_payment_reminder(
        client_name="John Doe",
        client_email="john@example.com",
        invoice_number=1,
        invoice_date="2024-01-15",
        due_date="2024-02-14",
        amount_due=1500.00,
        case_title="Contract Review",
        lawyer_name="Jane Smith, Esq.",
        firm_name="Smith Law Office",
        lawyer_email="jane@smithlaw.com",
        lawyer_phone="(212) 555-0100",
        days_overdue=5,
    )

    print(format_email_for_display(reminder))
