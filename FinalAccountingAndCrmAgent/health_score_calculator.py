"""
health_score_calculator.py - Client Health Score Calculator
============================================================
Calculates and tracks client health scores for relationship monitoring.

Health Score Factors (0-100 total):
- Days Since Last Contact (30% weight)
- Payment Promptness (25% weight)
- Outstanding Balance (15% weight)
- Engagement Level (30% weight)

Design Decision: Skip scoring for clients with no invoices yet.
Design Decision: Separate "dormant client re-engagement" category for closed clients.

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

from accounting_db import get_accounting_db

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("HealthScoreCalculator")

# Health score thresholds
HEALTH_SCORE_LOW_THRESHOLD = 50  # Below this triggers alert
HEALTH_SCORE_CRITICAL_THRESHOLD = 30  # Critical alert

# Factor weights (must sum to 1.0)
WEIGHT_CONTACT_DAYS = 0.30
WEIGHT_PAYMENT_PROMPT = 0.25
WEIGHT_OUTSTANDING = 0.15
WEIGHT_ENGAGEMENT = 0.30


# =============================================================================
# SCORE CALCULATION FUNCTIONS
# =============================================================================

def calculate_contact_days_score(days_since_contact: int) -> int:
    """
    Calculate score based on days since last contact.

    Scoring:
    - 0-7 days: 100 pts
    - 8-14 days: 80 pts
    - 15-30 days: 60 pts
    - 31-60 days: 40 pts
    - 60+ days: 20 pts

    Args:
        days_since_contact: Number of days since last contact

    Returns:
        int: Score from 0-100
    """
    if days_since_contact is None or days_since_contact < 0:
        return 50  # Neutral if unknown

    if days_since_contact <= 7:
        return 100
    elif days_since_contact <= 14:
        return 80
    elif days_since_contact <= 30:
        return 60
    elif days_since_contact <= 60:
        return 40
    else:
        return 20


def calculate_payment_promptness_score(
    avg_days_to_pay: Optional[float],
    has_overdue: bool
) -> int:
    """
    Calculate score based on payment history.

    Scoring:
    - Pays early/on-time (≤0 days): 100 pts
    - 1-7 days late: 80 pts
    - 8-14 days late: 60 pts
    - 15+ days late: 40 pts
    - Has outstanding overdue: 20 pts

    Args:
        avg_days_to_pay: Average days past due date to pay (negative = early)
        has_overdue: Whether client currently has overdue invoices

    Returns:
        int: Score from 0-100
    """
    if has_overdue:
        return 20

    if avg_days_to_pay is None:
        return 70  # Neutral if no payment history

    if avg_days_to_pay <= 0:
        return 100
    elif avg_days_to_pay <= 7:
        return 80
    elif avg_days_to_pay <= 14:
        return 60
    else:
        return 40


def calculate_outstanding_balance_score(outstanding_amount: float) -> int:
    """
    Calculate score based on current outstanding balance.

    Scoring:
    - No outstanding: 100 pts
    - < $500: 80 pts
    - $500-$2000: 60 pts
    - > $2000: 40 pts

    Args:
        outstanding_amount: Total unpaid amount

    Returns:
        int: Score from 0-100
    """
    if outstanding_amount <= 0:
        return 100
    elif outstanding_amount < 500:
        return 80
    elif outstanding_amount <= 2000:
        return 60
    else:
        return 40


def calculate_engagement_score(
    has_active_matters: bool,
    follow_ups_completed_ratio: float,
    recent_response: bool
) -> int:
    """
    Calculate score based on client engagement.

    Scoring:
    - Has active matters: +50 pts
    - Responded to last contact: +25 pts
    - Follow-ups completed: +25 pts (proportional)

    Args:
        has_active_matters: Whether client has open/active cases
        follow_ups_completed_ratio: Ratio of completed follow-ups (0-1)
        recent_response: Whether client responded to last communication

    Returns:
        int: Score from 0-100
    """
    score = 0

    if has_active_matters:
        score += 50

    if recent_response:
        score += 25

    # Follow-up completion contribution (up to 25 pts)
    score += int(follow_ups_completed_ratio * 25)

    return min(score, 100)


# =============================================================================
# CLIENT DATA RETRIEVAL
# =============================================================================

def get_client_contact_data(client_id: str, user_id: int) -> Dict[str, Any]:
    """
    Get contact-related data for a client.

    Args:
        client_id: Client ID
        user_id: User ID

    Returns:
        Dict with days_since_contact, follow_up stats
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get most recent contact
        cursor.execute("""
            SELECT contact_date FROM contact_history
            WHERE client_id = ? AND user_id = ?
            ORDER BY contact_date DESC
            LIMIT 1
        """, (client_id, user_id))

        row = cursor.fetchone()
        days_since_contact = None
        if row and row["contact_date"]:
            try:
                contact_date = datetime.fromisoformat(row["contact_date"].replace("Z", "+00:00"))
                if contact_date.tzinfo is None:
                    contact_date = contact_date.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                days_since_contact = (now - contact_date).days
            except (ValueError, TypeError):
                pass

        # Get follow-up stats
        cursor.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN follow_up_completed = 1 THEN 1 ELSE 0 END) as completed
            FROM contact_history
            WHERE client_id = ? AND user_id = ? AND follow_up_date IS NOT NULL
        """, (client_id, user_id))

        follow_row = cursor.fetchone()
        total_followups = follow_row["total"] or 0
        completed_followups = follow_row["completed"] or 0
        followup_ratio = completed_followups / total_followups if total_followups > 0 else 1.0

        return {
            "days_since_contact": days_since_contact,
            "total_followups": total_followups,
            "completed_followups": completed_followups,
            "followup_completion_ratio": followup_ratio,
        }


def get_client_payment_data(client_id: str, user_id: int) -> Dict[str, Any]:
    """
    Get payment-related data for a client.

    Args:
        client_id: Client ID
        user_id: User ID

    Returns:
        Dict with payment stats, outstanding balance, overdue flag
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get all invoices for this client
        cursor.execute("""
            SELECT invoice_id, total, amount_paid, due_date, payment_status
            FROM invoices
            WHERE client_id = ? AND user_id = ?
        """, (client_id, user_id))

        invoices = cursor.fetchall()

        if not invoices:
            return {
                "has_invoices": False,
                "outstanding_amount": 0,
                "has_overdue": False,
                "avg_days_to_pay": None,
            }

        # Calculate outstanding
        outstanding = sum(
            (row["total"] or 0) - (row["amount_paid"] or 0)
            for row in invoices
            if row["payment_status"] != "paid"
        )

        # Check for overdue
        now = datetime.now(timezone.utc)
        has_overdue = False
        for row in invoices:
            if row["payment_status"] != "paid" and row["due_date"]:
                try:
                    due_date = datetime.fromisoformat(row["due_date"].replace("Z", "+00:00"))
                    if due_date.tzinfo is None:
                        due_date = due_date.replace(tzinfo=timezone.utc)
                    if now > due_date:
                        has_overdue = True
                        break
                except (ValueError, TypeError):
                    pass

        # Calculate average days to pay for paid invoices
        # (would need payment_log analysis for precise calculation)
        # For now, use a simplified approach
        avg_days_to_pay = None  # Would calculate from payment_log

        return {
            "has_invoices": True,
            "outstanding_amount": outstanding,
            "has_overdue": has_overdue,
            "avg_days_to_pay": avg_days_to_pay,
            "invoice_count": len(invoices),
        }


def get_client_engagement_data(client_id: str, user_id: int) -> Dict[str, Any]:
    """
    Get engagement-related data for a client.

    Args:
        client_id: Client ID
        user_id: User ID

    Returns:
        Dict with active matters flag, recent response flag
    """
    # Note: This would ideally query the BHR cases table
    # For now, we'll use a simplified approach

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Check for recent contact history as proxy for "response"
        two_weeks_ago = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
        cursor.execute("""
            SELECT COUNT(*) as count FROM contact_history
            WHERE client_id = ? AND user_id = ? AND contact_date > ?
        """, (client_id, user_id, two_weeks_ago))

        recent_contact = cursor.fetchone()["count"] > 0

        # Check for active matters via invoices (unpaid = potentially active)
        cursor.execute("""
            SELECT COUNT(*) as count FROM invoices
            WHERE client_id = ? AND user_id = ? AND payment_status != 'paid'
        """, (client_id, user_id))

        has_active = cursor.fetchone()["count"] > 0

        return {
            "has_active_matters": has_active,
            "recent_response": recent_contact,
        }


# =============================================================================
# MAIN CALCULATION FUNCTION
# =============================================================================

def calculate_client_health_score(client_id: str, user_id: int) -> Optional[Dict[str, Any]]:
    """
    Calculate the health score for a single client.

    Design Decision: Skip scoring for clients with no invoices.

    Args:
        client_id: Client ID
        user_id: User ID

    Returns:
        Dict with health score and factors, or None if not eligible
    """
    # Get payment data first to check eligibility
    payment_data = get_client_payment_data(client_id, user_id)

    # Design decision: Skip clients with no invoices
    if not payment_data["has_invoices"]:
        logger.debug(f"Skipping health score for client {client_id}: no invoices")
        return None

    # Get all the data
    contact_data = get_client_contact_data(client_id, user_id)
    engagement_data = get_client_engagement_data(client_id, user_id)

    # Calculate individual factor scores
    factor_contact = calculate_contact_days_score(contact_data["days_since_contact"])
    factor_payment = calculate_payment_promptness_score(
        payment_data["avg_days_to_pay"],
        payment_data["has_overdue"]
    )
    factor_outstanding = calculate_outstanding_balance_score(payment_data["outstanding_amount"])
    factor_engagement = calculate_engagement_score(
        engagement_data["has_active_matters"],
        contact_data["followup_completion_ratio"],
        engagement_data["recent_response"]
    )

    # Calculate weighted score
    health_score = int(
        factor_contact * WEIGHT_CONTACT_DAYS +
        factor_payment * WEIGHT_PAYMENT_PROMPT +
        factor_outstanding * WEIGHT_OUTSTANDING +
        factor_engagement * WEIGHT_ENGAGEMENT
    )

    return {
        "client_id": client_id,
        "user_id": user_id,
        "health_score": health_score,
        "factor_contact_days": factor_contact,
        "factor_payment_prompt": factor_payment,
        "factor_outstanding": factor_outstanding,
        "factor_engagement": factor_engagement,
        "days_since_contact": contact_data["days_since_contact"],
        "outstanding_amount": payment_data["outstanding_amount"],
        "has_overdue": payment_data["has_overdue"],
        "is_low": health_score < HEALTH_SCORE_LOW_THRESHOLD,
        "is_critical": health_score < HEALTH_SCORE_CRITICAL_THRESHOLD,
    }


def store_health_score(score_data: Dict[str, Any]) -> str:
    """
    Store a calculated health score in the database.

    Args:
        score_data: Health score data from calculate_client_health_score

    Returns:
        str: The score record ID
    """
    score_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Upsert: delete existing score for this client, insert new
        cursor.execute("""
            DELETE FROM client_health_scores
            WHERE client_id = ? AND user_id = ?
        """, (score_data["client_id"], score_data["user_id"]))

        cursor.execute("""
            INSERT INTO client_health_scores
            (id, client_id, user_id, health_score, factor_contact_days,
             factor_payment_prompt, factor_outstanding, factor_engagement, calculated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            score_id,
            score_data["client_id"],
            score_data["user_id"],
            score_data["health_score"],
            score_data["factor_contact_days"],
            score_data["factor_payment_prompt"],
            score_data["factor_outstanding"],
            score_data["factor_engagement"],
            now,
        ))

    logger.info(f"Stored health score {score_data['health_score']} for client {score_data['client_id']}")
    return score_id


# =============================================================================
# BATCH OPERATIONS
# =============================================================================

def calculate_all_client_health_scores(user_id: int) -> Dict[str, Any]:
    """
    Calculate health scores for all eligible clients of a user.

    Args:
        user_id: User ID

    Returns:
        Dict with summary statistics
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get all clients for this user
        cursor.execute("""
            SELECT client_id, client_name FROM clients
            WHERE user_id = ?
        """, (user_id,))

        clients = cursor.fetchall()

    calculated = 0
    skipped = 0
    low_health = []
    critical_health = []

    for client in clients:
        score_data = calculate_client_health_score(client["client_id"], user_id)

        if score_data is None:
            skipped += 1
            continue

        store_health_score(score_data)
        calculated += 1

        if score_data["is_critical"]:
            critical_health.append({
                "client_id": client["client_id"],
                "client_name": client["client_name"],
                "health_score": score_data["health_score"],
            })
        elif score_data["is_low"]:
            low_health.append({
                "client_id": client["client_id"],
                "client_name": client["client_name"],
                "health_score": score_data["health_score"],
            })

    logger.info(f"Calculated health scores for user {user_id}: {calculated} calculated, {skipped} skipped")

    return {
        "user_id": user_id,
        "total_clients": len(clients),
        "calculated": calculated,
        "skipped_no_invoices": skipped,
        "low_health_count": len(low_health),
        "critical_health_count": len(critical_health),
        "low_health_clients": low_health,
        "critical_health_clients": critical_health,
    }


def get_health_alerts(user_id: int, threshold: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Get clients with low health scores that need attention.

    Args:
        user_id: User ID
        threshold: Optional health score threshold (defaults to HEALTH_SCORE_LOW_THRESHOLD)

    Returns:
        List of clients needing attention, sorted by score ascending
    """
    # Use provided threshold or default constant
    alert_threshold = threshold if threshold is not None else HEALTH_SCORE_LOW_THRESHOLD

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT hs.*, c.client_name, c.email, c.phone
            FROM client_health_scores hs
            JOIN clients c ON hs.client_id = c.client_id
            WHERE hs.user_id = ? AND hs.health_score < ?
            ORDER BY hs.health_score ASC
        """, (user_id, alert_threshold))

        alerts = []
        for row in cursor.fetchall():
            alerts.append({
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "email": row["email"],
                "phone": row["phone"],
                "health_score": row["health_score"],
                "factor_contact_days": row["factor_contact_days"],
                "factor_payment_prompt": row["factor_payment_prompt"],
                "factor_outstanding": row["factor_outstanding"],
                "factor_engagement": row["factor_engagement"],
                "calculated_at": row["calculated_at"],
                "severity": "critical" if row["health_score"] < HEALTH_SCORE_CRITICAL_THRESHOLD else "low",
            })

        return alerts


def get_dormant_clients(user_id: int, days_inactive: int = 90) -> List[Dict[str, Any]]:
    """
    Get clients with no recent activity (dormant re-engagement opportunities).

    Design Decision: Separate category for closed/inactive clients.

    Args:
        user_id: User ID
        days_inactive: Days without contact to be considered dormant

    Returns:
        List of dormant clients
    """
    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=days_inactive)).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get clients with no recent contact
        cursor.execute("""
            SELECT c.client_id, c.client_name, c.email, c.phone,
                   MAX(ch.contact_date) as last_contact
            FROM clients c
            LEFT JOIN contact_history ch ON c.client_id = ch.client_id
            WHERE c.user_id = ?
            GROUP BY c.client_id
            HAVING MAX(ch.contact_date) IS NULL OR MAX(ch.contact_date) < ?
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


def get_client_health_score(client_id: str, user_id: int) -> Optional[Dict[str, Any]]:
    """
    Get the stored health score for a specific client.

    Args:
        client_id: Client ID
        user_id: User ID

    Returns:
        Health score record or None
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM client_health_scores
            WHERE client_id = ? AND user_id = ?
        """, (client_id, user_id))

        row = cursor.fetchone()
        if row:
            return dict(row)
        return None


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    print("Health Score Calculator Module")
    print("================================")
    print(f"Low threshold: {HEALTH_SCORE_LOW_THRESHOLD}")
    print(f"Critical threshold: {HEALTH_SCORE_CRITICAL_THRESHOLD}")
    print(f"\nWeights:")
    print(f"  Contact Days: {WEIGHT_CONTACT_DAYS * 100}%")
    print(f"  Payment Promptness: {WEIGHT_PAYMENT_PROMPT * 100}%")
    print(f"  Outstanding Balance: {WEIGHT_OUTSTANDING * 100}%")
    print(f"  Engagement: {WEIGHT_ENGAGEMENT * 100}%")

    # Test score calculations
    print("\n\nTest Calculations:")
    print("-" * 40)

    # Perfect client
    perfect_score = int(
        calculate_contact_days_score(3) * WEIGHT_CONTACT_DAYS +
        calculate_payment_promptness_score(-2, False) * WEIGHT_PAYMENT_PROMPT +
        calculate_outstanding_balance_score(0) * WEIGHT_OUTSTANDING +
        calculate_engagement_score(True, 1.0, True) * WEIGHT_ENGAGEMENT
    )
    print(f"Perfect client score: {perfect_score}")

    # Poor client
    poor_score = int(
        calculate_contact_days_score(90) * WEIGHT_CONTACT_DAYS +
        calculate_payment_promptness_score(30, True) * WEIGHT_PAYMENT_PROMPT +
        calculate_outstanding_balance_score(5000) * WEIGHT_OUTSTANDING +
        calculate_engagement_score(False, 0.2, False) * WEIGHT_ENGAGEMENT
    )
    print(f"Poor client score: {poor_score}")
