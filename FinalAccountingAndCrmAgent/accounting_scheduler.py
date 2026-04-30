"""
accounting_scheduler.py - Database Polling Scheduler
=====================================================
Implements time-based scheduling using database polling.
On each API request, checks if scheduled jobs need to run.

Scheduled Jobs:
- reminder_check: Every 3 hours - scan for overdue invoices
- daily_summary: Every 24 hours (9 AM) - generate daily summary
- weekly_trend: Every 168 hours (Monday 9 AM) - generate trend report

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any
import json
import uuid

from accounting_db import (
    get_accounting_db,
    get_closed_cases_without_invoices,
    get_user_tax_rate,
)
from accounting_chromadb import get_pending_invoices_summary
from email_templates import (
    generate_payment_reminder,
    generate_daily_summary,
    generate_weekly_trend_email,
    generate_unbilled_warning,
)

# Import new modules for agentic features
from health_score_calculator import calculate_all_client_health_scores, get_health_alerts
from communication_service import (
    get_all_communication_suggestions,
    get_upcoming_birthdays,
    generate_birthday_email,
    generate_holiday_email,
)
from email_service import queue_relationship_email

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("AccountingScheduler")

# Scheduler job intervals (in hours)
REMINDER_CHECK_INTERVAL = 3.0      # Every 3 hours
DAILY_SUMMARY_INTERVAL = 24.0      # Every 24 hours
WEEKLY_TREND_INTERVAL = 168.0      # Every 168 hours (7 days)

# New agentic feature intervals
HEALTH_SCORE_INTERVAL = 24.0       # Every 24 hours
COMMUNICATION_SUGGESTIONS_INTERVAL = 24.0  # Every 24 hours
BIRTHDAY_HOLIDAY_CHECK_INTERVAL = 24.0     # Every 24 hours

# Target times for daily and weekly jobs (hour in 24h format, UTC)
DAILY_SUMMARY_TARGET_HOUR = 9      # 9 AM UTC
WEEKLY_TREND_TARGET_DAY = 0        # Monday (0=Monday, 6=Sunday)

# New target hours
HEALTH_SCORE_TARGET_HOUR = 0       # Midnight UTC
COMMUNICATION_SUGGESTIONS_TARGET_HOUR = 9  # 9 AM UTC
BIRTHDAY_HOLIDAY_TARGET_HOUR = 8   # 8 AM UTC


# =============================================================================
# SCHEDULER STATE MANAGEMENT
# =============================================================================

def get_scheduler_jobs(user_id: int) -> List[Dict[str, Any]]:
    """
    Get all scheduler jobs for a user.

    Args:
        user_id: User ID

    Returns:
        List of scheduler job records
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT job_name, user_id, last_run, next_run, interval_hours, enabled
            FROM scheduler_state
            WHERE user_id = ?
        """, (user_id,))

        jobs = []
        for row in cursor.fetchall():
            jobs.append({
                "job_name": row["job_name"],
                "user_id": row["user_id"],
                "last_run": row["last_run"],
                "next_run": row["next_run"],
                "interval_hours": row["interval_hours"],
                "enabled": bool(row["enabled"]),
            })
        return jobs


def update_job_next_run(job_name: str, user_id: int, next_run: str):
    """
    Update the next_run time for a job.

    Args:
        job_name: Name of the job
        user_id: User ID
        next_run: Next run time (ISO format)
    """
    now = datetime.now(timezone.utc).isoformat()
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE scheduler_state
            SET last_run = ?, next_run = ?
            WHERE job_name = ? AND user_id = ?
        """, (now, next_run, job_name, user_id))


def calculate_next_run(interval_hours: float, target_hour: Optional[int] = None) -> str:
    """
    Calculate the next run time.

    Args:
        interval_hours: Interval in hours
        target_hour: Optional target hour (for daily jobs)

    Returns:
        str: Next run time (ISO format)
    """
    now = datetime.now(timezone.utc)

    if target_hour is not None:
        # For daily jobs, target a specific hour
        next_run = now.replace(hour=target_hour, minute=0, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)
    else:
        # For interval-based jobs
        next_run = now + timedelta(hours=interval_hours)

    return next_run.isoformat()


def is_job_due(job: Dict[str, Any]) -> bool:
    """
    Check if a job is due to run.

    Args:
        job: Job record dict

    Returns:
        bool: True if job should run now
    """
    if not job.get("enabled", True):
        return False

    next_run_str = job.get("next_run")
    if not next_run_str:
        return True  # No next_run set, run now

    try:
        next_run = datetime.fromisoformat(next_run_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return now >= next_run
    except (ValueError, TypeError):
        return True  # Invalid date, run now


# =============================================================================
# SCHEDULER JOB IMPLEMENTATIONS
# =============================================================================

async def run_reminder_check(user_id: int) -> Dict[str, Any]:
    """
    Run the payment reminder check job.

    Scans for:
    - Unpaid invoices past due date
    - Unpaid invoices approaching due date (within reminder window)

    Generates reminder emails for each.

    Args:
        user_id: User ID to check reminders for

    Returns:
        Dict with results summary
    """
    logger.info(f"Running reminder check for user {user_id}")

    reminders_generated = []
    now = datetime.now(timezone.utc)

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get unpaid and partial invoices
        cursor.execute("""
            SELECT i.invoice_id, i.invoice_number, i.client_id, i.due_date,
                   i.total, i.amount_paid, i.case_id,
                   c.client_name, c.email as client_email, c.phone as client_phone
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.client_id
            WHERE i.user_id = ? AND i.payment_status IN ('unpaid', 'partial')
        """, (user_id,))

        invoices = cursor.fetchall()

        # Get lawyer info
        # NOTE: This would come from the bhr_router users table
        # For now, we'll use placeholder
        lawyer_name = "Attorney"
        lawyer_email = None
        lawyer_phone = None

        for invoice in invoices:
            due_date_str = invoice["due_date"]
            if not due_date_str:
                continue

            try:
                due_date = datetime.fromisoformat(due_date_str.replace("Z", "+00:00"))
                # Ensure timezone-aware for comparison with now
                if due_date.tzinfo is None:
                    due_date = due_date.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                # Try parsing as date-only string
                try:
                    due_date = datetime.strptime(due_date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                except:
                    continue

            # Calculate days until/since due
            days_diff = (now - due_date).days

            # Generate reminder if overdue or within 7 days of due
            if days_diff >= -100:  # Due within 7 days or already overdue
                amount_due = invoice["total"] - invoice["amount_paid"]

                # Get case title
                cursor.execute(
                    "SELECT case_name FROM invoices WHERE invoice_id = ?",
                    (invoice["invoice_id"],)
                )
                case_row = cursor.fetchone()
                case_title = case_row["case_name"] if case_row else None

                # Generate reminder email
                reminder = generate_payment_reminder(
                    client_name=invoice["client_name"] or "Client",
                    client_email=invoice["client_email"],
                    invoice_number=invoice["invoice_number"],
                    invoice_date=now.strftime("%Y-%m-%d"),  # Reminder date
                    due_date=due_date_str,
                    amount_due=amount_due,
                    case_title=case_title,
                    lawyer_name=lawyer_name,
                    days_overdue=max(0, days_diff),
                )

                # Save reminder to reminder_log
                reminder_id = str(uuid.uuid4())
                cursor.execute("""
                    INSERT INTO reminder_log (reminder_id, invoice_id, user_id, email_text, sent_status)
                    VALUES (?, ?, ?, ?, 'generated')
                """, (reminder_id, invoice["invoice_id"], user_id, reminder.body))

                # Create notification
                notification_id = str(uuid.uuid4())
                notification_content = f"Payment reminder generated for Invoice #{invoice['invoice_number']} (${amount_due:.2f})"

                cursor.execute("""
                    INSERT INTO notification_log
                    (notification_id, user_id, notification_type, content, delivery_method, email_text)
                    VALUES (?, ?, 'REMINDER', ?, 'BOTH', ?)
                """, (notification_id, user_id, notification_content, reminder.body))

                reminders_generated.append({
                    "invoice_id": invoice["invoice_id"],
                    "invoice_number": invoice["invoice_number"],
                    "client_name": invoice["client_name"],
                    "amount_due": amount_due,
                    "days_overdue": max(0, days_diff),
                    "reminder_id": reminder_id,
                })

                # =========================================================
                # CONNECTOR: EMAIL SENDING INTEGRATION POINT
                # =========================================================
                # Uncomment to send email automatically:
                # if invoice["client_email"]:
                #     await send_email(reminder)
                # =========================================================

    # Update next run time
    next_run = calculate_next_run(REMINDER_CHECK_INTERVAL)
    update_job_next_run(f"reminder_check_{user_id}", user_id, next_run)

    logger.info(f"Reminder check complete: {len(reminders_generated)} reminders generated")

    return {
        "job": "reminder_check",
        "user_id": user_id,
        "reminders_generated": len(reminders_generated),
        "details": reminders_generated,
        "next_run": next_run,
    }


async def run_daily_summary(user_id: int) -> Dict[str, Any]:
    """
    Run the daily summary job.

    Generates a summary of:
    - Pending invoices count and total
    - Overdue invoices count and total
    - Today's payments

    Args:
        user_id: User ID to generate summary for

    Returns:
        Dict with results summary
    """
    logger.info(f"Running daily summary for user {user_id}")

    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get pending invoices (unpaid + partial)
        cursor.execute("""
            SELECT COUNT(*) as count, COALESCE(SUM(total - amount_paid), 0) as total
            FROM invoices
            WHERE user_id = ? AND payment_status IN ('unpaid', 'partial')
        """, (user_id,))
        pending = cursor.fetchone()
        pending_count = pending["count"]
        pending_total = pending["total"]

        # Get overdue invoices
        cursor.execute("""
            SELECT COUNT(*) as count, COALESCE(SUM(total - amount_paid), 0) as total
            FROM invoices
            WHERE user_id = ? AND payment_status IN ('unpaid', 'partial')
            AND due_date < ?
        """, (user_id, today))
        overdue = cursor.fetchone()
        overdue_count = overdue["count"]
        overdue_total = overdue["total"]

        # Get today's payments
        cursor.execute("""
            SELECT COUNT(*) as count, COALESCE(SUM(amount), 0) as total
            FROM payment_log
            WHERE user_id = ? AND DATE(timestamp) = ?
        """, (user_id, today))
        payments = cursor.fetchone()
        payments_count = payments["count"]
        payments_total = payments["total"]

        # Get lawyer info (placeholder)
        lawyer_name = "Attorney"
        lawyer_email = None  # Would come from users table

        # Generate summary email
        summary = generate_daily_summary(
            lawyer_name=lawyer_name,
            lawyer_email=lawyer_email or "lawyer@example.com",
            pending_count=pending_count,
            pending_total=pending_total,
            overdue_count=overdue_count,
            overdue_total=overdue_total,
            payments_today=payments_count,
            payments_today_total=payments_total,
            summary_date=today,
        )

        # Create notification
        notification_id = str(uuid.uuid4())
        notification_content = f"Daily Summary: {pending_count} pending (${pending_total:.2f}), {overdue_count} overdue (${overdue_total:.2f})"

        cursor.execute("""
            INSERT INTO notification_log
            (notification_id, user_id, notification_type, content, delivery_method, email_text)
            VALUES (?, ?, 'DAILY_SUMMARY', ?, 'BOTH', ?)
        """, (notification_id, user_id, notification_content, summary.body))

    # =========================================================
    # CONNECTOR: EMAIL SENDING INTEGRATION POINT
    # =========================================================
    # Uncomment to send email automatically:
    # if lawyer_email:
    #     await send_email(summary)
    #
    # EMAIL NOTIFICATION: Comment out this section to disable
    # =========================================================

    # Update next run time (target 9 AM next day)
    next_run = calculate_next_run(DAILY_SUMMARY_INTERVAL, DAILY_SUMMARY_TARGET_HOUR)
    update_job_next_run(f"daily_summary_{user_id}", user_id, next_run)

    logger.info(f"Daily summary complete for user {user_id}")

    return {
        "job": "daily_summary",
        "user_id": user_id,
        "pending_count": pending_count,
        "pending_total": pending_total,
        "overdue_count": overdue_count,
        "overdue_total": overdue_total,
        "payments_today": payments_count,
        "payments_today_total": payments_total,
        "next_run": next_run,
    }


async def run_weekly_trend(user_id: int) -> Dict[str, Any]:
    """
    Run the weekly trend analysis job.

    Generates:
    - Revenue trend data
    - Unbilled case warnings

    Args:
        user_id: User ID to generate trend for

    Returns:
        Dict with results summary
    """
    logger.info(f"Running weekly trend for user {user_id}")

    now = datetime.now(timezone.utc)
    week_end = now.strftime("%Y-%m-%d")
    week_start = (now - timedelta(days=7)).strftime("%Y-%m-%d")

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get total revenue (all invoices)
        cursor.execute("""
            SELECT COALESCE(SUM(total), 0) as total
            FROM invoices
            WHERE user_id = ?
        """, (user_id,))
        total_revenue = cursor.fetchone()["total"]

        # Get total collected (paid invoices)
        cursor.execute("""
            SELECT COALESCE(SUM(amount_paid), 0) as total
            FROM invoices
            WHERE user_id = ?
        """, (user_id,))
        total_collected = cursor.fetchone()["total"]

        # Get total outstanding
        total_outstanding = total_revenue - total_collected

        # Check for unbilled cases
        unbilled_cases = get_closed_cases_without_invoices(user_id)

        # Generate trend narrative (placeholder - would use LLM in router)
        trend_narrative = f"""Revenue Summary for {week_start} to {week_end}:
- Total Billed: ${total_revenue:.2f}
- Total Collected: ${total_collected:.2f}
- Outstanding: ${total_outstanding:.2f}
- Collection Rate: {(total_collected/total_revenue*100) if total_revenue > 0 else 0:.1f}%
"""

        if unbilled_cases:
            trend_narrative += f"\nWARNING: {len(unbilled_cases)} closed case(s) without invoices."

        # Get lawyer info (placeholder)
        lawyer_name = "Attorney"
        lawyer_email = None

        # Generate weekly email
        weekly_email = generate_weekly_trend_email(
            lawyer_name=lawyer_name,
            lawyer_email=lawyer_email or "lawyer@example.com",
            trend_narrative=trend_narrative,
            total_revenue=total_revenue,
            total_collected=total_collected,
            total_outstanding=total_outstanding,
            unbilled_cases_count=len(unbilled_cases),
            week_start=week_start,
            week_end=week_end,
        )

        # Create notification
        notification_id = str(uuid.uuid4())
        notification_content = f"Weekly Trend: ${total_revenue:.2f} revenue, ${total_collected:.2f} collected"

        cursor.execute("""
            INSERT INTO notification_log
            (notification_id, user_id, notification_type, content, delivery_method, email_text)
            VALUES (?, ?, 'WEEKLY_TREND', ?, 'BOTH', ?)
        """, (notification_id, user_id, notification_content, weekly_email.body))

        # If there are unbilled cases, create warning notification
        if unbilled_cases:
            warning = generate_unbilled_warning(
                lawyer_name=lawyer_name,
                lawyer_email=lawyer_email or "lawyer@example.com",
                unbilled_cases=unbilled_cases,
            )

            warning_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO notification_log
                (notification_id, user_id, notification_type, content, delivery_method, email_text)
                VALUES (?, ?, 'UNBILLED_WARNING', ?, 'BOTH', ?)
            """, (warning_id, user_id, f"{len(unbilled_cases)} unbilled cases", warning.body))

    # =========================================================
    # CONNECTOR: EMAIL SENDING INTEGRATION POINT
    # =========================================================
    # Uncomment to send emails automatically:
    # if lawyer_email:
    #     await send_email(weekly_email)
    #     if unbilled_cases:
    #         await send_email(warning)
    #
    # EMAIL NOTIFICATION: Comment out this section to disable
    # =========================================================

    # Update next run time (target Monday 9 AM)
    next_run = calculate_next_run(WEEKLY_TREND_INTERVAL, DAILY_SUMMARY_TARGET_HOUR)
    update_job_next_run(f"weekly_trend_{user_id}", user_id, next_run)

    logger.info(f"Weekly trend complete for user {user_id}")

    return {
        "job": "weekly_trend",
        "user_id": user_id,
        "total_revenue": total_revenue,
        "total_collected": total_collected,
        "total_outstanding": total_outstanding,
        "unbilled_cases": len(unbilled_cases),
        "next_run": next_run,
    }


# =============================================================================
# NEW AGENTIC FEATURE JOBS
# =============================================================================

async def run_health_score_calculation(user_id: int) -> Dict[str, Any]:
    """
    Run the client health score calculation job.

    Calculates health scores for all clients with at least one invoice.
    Generates alerts for clients below threshold.

    Args:
        user_id: User ID to calculate scores for

    Returns:
        Dict with results summary
    """
    logger.info(f"Running health score calculation for user {user_id}")

    # Calculate all client health scores
    result = calculate_all_client_health_scores(user_id)

    # Get alerts for low-health clients
    alerts = get_health_alerts(user_id, threshold=50)

    # Create notification if there are alerts
    if alerts:
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            notification_id = str(uuid.uuid4())

            alert_names = [a["client_name"] for a in alerts[:3]]
            more_count = len(alerts) - 3 if len(alerts) > 3 else 0
            alert_summary = ", ".join(alert_names)
            if more_count > 0:
                alert_summary += f" and {more_count} more"

            notification_content = f"Health Score Alert: {len(alerts)} client(s) at risk - {alert_summary}"

            cursor.execute("""
                INSERT INTO notification_log
                (notification_id, user_id, notification_type, content, delivery_method)
                VALUES (?, ?, 'HEALTH_ALERT', ?, 'BOTH')
            """, (notification_id, user_id, notification_content))

    # Update next run time
    next_run = calculate_next_run(HEALTH_SCORE_INTERVAL, HEALTH_SCORE_TARGET_HOUR)
    update_job_next_run(f"health_score_{user_id}", user_id, next_run)

    logger.info(f"Health score calculation complete: {result['calculated']} calculated, {result['skipped_no_invoices']} skipped, {len(alerts)} alerts")

    return {
        "job": "health_score_calculation",
        "user_id": user_id,
        "clients_calculated": result["calculated"],
        "clients_skipped": result["skipped_no_invoices"],
        "alerts_generated": len(alerts),
        "next_run": next_run,
    }


async def run_communication_suggestions(user_id: int, lawyer_name: str = "Attorney") -> Dict[str, Any]:
    """
    Run the communication suggestions job.

    Detects:
    - Active clients needing check-in (30+ days no contact)
    - Dormant clients for re-engagement (90+ days)

    Generates notification with suggested outreach.

    Args:
        user_id: User ID to generate suggestions for
        lawyer_name: Lawyer's name for email drafts

    Returns:
        Dict with results summary
    """
    logger.info(f"Running communication suggestions for user {user_id}")

    # Get all suggestions
    suggestions = get_all_communication_suggestions(user_id, lawyer_name)

    active_count = suggestions["active_clients_needing_checkin"]["count"]
    dormant_count = suggestions["dormant_re_engagement"]["count"]
    total = suggestions["total_suggestions"]

    # Create notification if there are suggestions
    if total > 0:
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            notification_id = str(uuid.uuid4())

            parts = []
            if active_count > 0:
                parts.append(f"{active_count} active client(s) need check-in")
            if dormant_count > 0:
                parts.append(f"{dormant_count} dormant client(s) for re-engagement")

            notification_content = f"Communication Suggestions: {' | '.join(parts)}"

            cursor.execute("""
                INSERT INTO notification_log
                (notification_id, user_id, notification_type, content, delivery_method)
                VALUES (?, ?, 'COMMUNICATION_SUGGESTION', ?, 'BOTH')
            """, (notification_id, user_id, notification_content))

    # Update next run time
    next_run = calculate_next_run(COMMUNICATION_SUGGESTIONS_INTERVAL, COMMUNICATION_SUGGESTIONS_TARGET_HOUR)
    update_job_next_run(f"communication_suggestions_{user_id}", user_id, next_run)

    logger.info(f"Communication suggestions complete: {total} total suggestions")

    return {
        "job": "communication_suggestions",
        "user_id": user_id,
        "active_checkin_needed": active_count,
        "dormant_reengagement": dormant_count,
        "total_suggestions": total,
        "next_run": next_run,
    }


async def run_birthday_holiday_check(user_id: int, lawyer_name: str = "Attorney") -> Dict[str, Any]:
    """
    Run the birthday and holiday email check job.

    Detects:
    - Clients with birthdays in the next 7 days
    - Upcoming holidays

    Queues relationship emails for approval.

    Args:
        user_id: User ID to check for
        lawyer_name: Lawyer's name for email drafts

    Returns:
        Dict with results summary
    """
    logger.info(f"Running birthday/holiday check for user {user_id}")

    birthday_emails_queued = 0
    holiday_emails_queued = 0

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Check for upcoming birthdays
        birthdays = get_upcoming_birthdays(user_id, days_ahead=7)

        for client in birthdays:
            # Only queue if birthday is today or tomorrow (to avoid duplicates)
            if client["days_until"] <= 1:
                if client.get("email"):
                    draft = generate_birthday_email(client["client_name"], lawyer_name)

                    # Queue the email for approval
                    queue_relationship_email(
                        user_id=user_id,
                        client_id=client["client_id"],
                        to_email=client["email"],
                        to_name=client["client_name"],
                        subject=draft["subject"],
                        body=draft["body"],
                        email_type="birthday",
                    )
                    birthday_emails_queued += 1

        # Check for upcoming holidays
        from accounting_db import get_upcoming_holidays
        holidays = get_upcoming_holidays(days_ahead=1)  # Only check holidays happening today/tomorrow

        for holiday in holidays:
            # Get all clients who haven't opted out
            cursor.execute("""
                SELECT client_id, client_name, email
                FROM clients
                WHERE user_id = ? AND email_opt_out = 0 AND email IS NOT NULL
            """, (user_id,))

            clients = cursor.fetchall()

            for client in clients:
                draft = generate_holiday_email(client["client_name"], lawyer_name, holiday["holiday_name"])

                # Queue the email for approval
                queue_relationship_email(
                    user_id=user_id,
                    client_id=client["client_id"],
                    to_email=client["email"],
                    to_name=client["client_name"],
                    subject=draft["subject"],
                    body=draft["body"],
                    email_type="holiday",
                )
                holiday_emails_queued += 1

        # Create notification if any emails were queued
        total_queued = birthday_emails_queued + holiday_emails_queued
        if total_queued > 0:
            notification_id = str(uuid.uuid4())

            parts = []
            if birthday_emails_queued > 0:
                parts.append(f"{birthday_emails_queued} birthday email(s)")
            if holiday_emails_queued > 0:
                parts.append(f"{holiday_emails_queued} holiday email(s)")

            notification_content = f"Relationship Emails Pending: {' | '.join(parts)} queued for approval"

            cursor.execute("""
                INSERT INTO notification_log
                (notification_id, user_id, notification_type, content, delivery_method)
                VALUES (?, ?, 'RELATIONSHIP_EMAIL', ?, 'BOTH')
            """, (notification_id, user_id, notification_content))

    # Update next run time
    next_run = calculate_next_run(BIRTHDAY_HOLIDAY_CHECK_INTERVAL, BIRTHDAY_HOLIDAY_TARGET_HOUR)
    update_job_next_run(f"birthday_holiday_{user_id}", user_id, next_run)

    logger.info(f"Birthday/holiday check complete: {birthday_emails_queued} birthday, {holiday_emails_queued} holiday emails queued")

    return {
        "job": "birthday_holiday_check",
        "user_id": user_id,
        "birthday_emails_queued": birthday_emails_queued,
        "holiday_emails_queued": holiday_emails_queued,
        "total_queued": total_queued,
        "next_run": next_run,
    }


# =============================================================================
# MAIN SCHEDULER CHECK (Called on each API request)
# =============================================================================

async def check_and_run_scheduled_jobs(user_id: int) -> List[Dict[str, Any]]:
    """
    Check and run any scheduled jobs that are due.

    This is the main entry point, called on each API request.
    Uses database polling to check if jobs need to run.

    Args:
        user_id: User ID to check jobs for

    Returns:
        List of job results for any jobs that ran
    """
    results = []

    # Get all jobs for this user
    jobs = get_scheduler_jobs(user_id)

    # If no jobs exist, initialize them
    if not jobs:
        from accounting_db import init_scheduler_jobs_for_user
        init_scheduler_jobs_for_user(user_id)
        jobs = get_scheduler_jobs(user_id)

    # Check each job
    for job in jobs:
        if not is_job_due(job):
            continue

        job_name = job["job_name"]

        try:
            if "reminder_check" in job_name:
                result = await run_reminder_check(user_id)
                results.append(result)
            elif "daily_summary" in job_name:
                result = await run_daily_summary(user_id)
                results.append(result)
            elif "weekly_trend" in job_name:
                result = await run_weekly_trend(user_id)
                results.append(result)
            elif "health_score" in job_name:
                result = await run_health_score_calculation(user_id)
                results.append(result)
            elif "communication_suggestions" in job_name:
                result = await run_communication_suggestions(user_id)
                results.append(result)
            elif "birthday_holiday" in job_name:
                result = await run_birthday_holiday_check(user_id)
                results.append(result)
        except Exception as e:
            logger.error(f"Error running job {job_name}: {e}")
            results.append({
                "job": job_name,
                "error": str(e),
            })

    return results


def get_scheduler_status(user_id: int) -> Dict[str, Any]:
    """
    Get the current status of all scheduler jobs.

    Args:
        user_id: User ID

    Returns:
        Dict with scheduler status
    """
    jobs = get_scheduler_jobs(user_id)

    # If no jobs exist, initialize them (ensure they show up in UI on first load)
    if not jobs:
        from accounting_db import init_scheduler_jobs_for_user
        init_scheduler_jobs_for_user(user_id)
        jobs = get_scheduler_jobs(user_id)
    now = datetime.now(timezone.utc).isoformat()

    return {
        "jobs": jobs,
        "current_time": now,
        "user_id": user_id,
    }


# =============================================================================
# MANUAL JOB TRIGGERS
# =============================================================================

async def trigger_reminder_check(user_id: int) -> Dict[str, Any]:
    """Manually trigger reminder check."""
    return await run_reminder_check(user_id)


async def trigger_daily_summary(user_id: int) -> Dict[str, Any]:
    """Manually trigger daily summary."""
    return await run_daily_summary(user_id)


async def trigger_weekly_trend(user_id: int) -> Dict[str, Any]:
    """Manually trigger weekly trend."""
    return await run_weekly_trend(user_id)


async def trigger_health_score_calculation(user_id: int) -> Dict[str, Any]:
    """Manually trigger health score calculation."""
    return await run_health_score_calculation(user_id)


async def trigger_communication_suggestions(user_id: int, lawyer_name: str = "Attorney") -> Dict[str, Any]:
    """Manually trigger communication suggestions."""
    return await run_communication_suggestions(user_id, lawyer_name)


async def trigger_birthday_holiday_check(user_id: int, lawyer_name: str = "Attorney") -> Dict[str, Any]:
    """Manually trigger birthday/holiday check."""
    return await run_birthday_holiday_check(user_id, lawyer_name)


if __name__ == "__main__":
    # Test scheduler
    import asyncio

    async def test():
        user_id = 1
        print("Scheduler Status:")
        print(get_scheduler_status(user_id))

    asyncio.run(test())
