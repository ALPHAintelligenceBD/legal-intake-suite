"""
populate_test_data.py - Test Data Population Script
====================================================
Populates the accounting database with realistic test data
for UI development and testing.

Generates:
- 6 clients with different payment behaviors
- 15 invoices spread over 6 months
- ~45 itemized line items (no block billing per NY standards)
- Payment logs, invoice logs, notifications, reminders
- ChromaDB semantic search records

Usage:
    python populate_test_data.py

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import sys
import json
import uuid
import random
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Tuple

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from accounting_db import (
    init_accounting_database,
    get_accounting_db,
    init_scheduler_jobs_for_user,
    init_tax_config_for_user,
    format_invoice_id,
    ACCOUNTING_DB_PATH,
)
from accounting_chromadb import (
    store_client_record,
    store_invoice_record,
    store_payment_record,
    store_case_summary,
    get_collection_stats,
)

# =============================================================================
# CONFIGURATION
# =============================================================================

# Fixed seed for deterministic (reproducible) output
RANDOM_SEED = 42
random.seed(RANDOM_SEED)

# Simulated lawyer's user ID
USER_ID = 1

# Base date for historical data (6 months ago)
BASE_DATE = datetime.now(timezone.utc) - timedelta(days=180)

# Paths to template files
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "test_datasets")

# =============================================================================
# LOAD TEMPLATES
# =============================================================================

def load_templates() -> Tuple[Dict, Dict, Dict]:
    """Load JSON template files."""
    with open(os.path.join(TEMPLATES_DIR, "clients.json"), "r") as f:
        clients_data = json.load(f)

    with open(os.path.join(TEMPLATES_DIR, "cases.json"), "r") as f:
        cases_data = json.load(f)

    with open(os.path.join(TEMPLATES_DIR, "line_item_templates.json"), "r") as f:
        templates_data = json.load(f)

    return clients_data, cases_data, templates_data


# =============================================================================
# DATE HELPERS
# =============================================================================

def get_date_for_month_offset(month_offset: int) -> datetime:
    """Get a date based on month offset from base date."""
    target_date = BASE_DATE + timedelta(days=month_offset * 30)
    # Add some random days within the month for variety
    target_date += timedelta(days=random.randint(1, 20))
    return target_date


def format_date(dt: datetime) -> str:
    """Format datetime to ISO date string."""
    return dt.strftime("%Y-%m-%d")


def format_timestamp(dt: datetime) -> str:
    """Format datetime to ISO timestamp string."""
    return dt.isoformat()


# =============================================================================
# CLIENT GENERATION
# =============================================================================

def create_clients(clients_data: Dict) -> List[Dict[str, Any]]:
    """Create client records in the database and ChromaDB."""
    created_clients = []

    for i, client_info in enumerate(clients_data["clients"]):
        client_id = str(uuid.uuid4())
        intake_date = format_date(BASE_DATE - timedelta(days=random.randint(30, 180)))

        # Insert into database
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO clients
                (client_id, user_id, client_name, email, phone, intake_date, work_type, payment_terms_days)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                client_id, USER_ID, client_info["name"], client_info["email"],
                client_info["phone"], intake_date, client_info["work_type"],
                client_info["payment_terms_days"]
            ))

        # Store in ChromaDB
        store_client_record(
            client_id=client_id,
            user_id=USER_ID,
            client_name=client_info["name"],
            intake_date=intake_date,
            work_type=client_info["work_type"],
            payment_terms_days=client_info["payment_terms_days"],
        )

        created_clients.append({
            "client_id": client_id,
            "name": client_info["name"],
            "email": client_info["email"],
            "work_type": client_info["work_type"],
            "payment_terms_days": client_info["payment_terms_days"],
            "behavior": client_info["behavior"],
        })

        print(f"  Created client: {client_info['name']}")

    return created_clients


# =============================================================================
# LINE ITEM GENERATION
# =============================================================================

def generate_line_items(
    invoice_id: str,
    work_type: str,
    count: int,
    target_total: float,
    base_date: datetime,
    templates_data: Dict
) -> Tuple[List[Dict], float]:
    """Generate itemized line items for an invoice."""
    line_items = []

    hourly_rate = templates_data["hourly_rates"].get(work_type, 350)
    topics = templates_data["topics"].get(work_type, ["general matters"])
    documents = templates_data["document_types"].get(work_type, ["document"])
    parties = templates_data["parties"].get(work_type, ["client"])

    # Calculate approximate hours needed to reach target
    approx_hours_per_item = (target_total / hourly_rate) / count

    total = 0.0

    for i in range(count):
        line_item_id = str(uuid.uuid4())

        # Choose task type (80% hourly, 20% fixed for variety)
        if random.random() < 0.8 or i == 0:
            # Hourly task
            task_template = random.choice(templates_data["hourly_tasks"])
            template_str = task_template["template"]

            # Fill in template
            description = template_str.format(
                topic=random.choice(topics),
                document_type=random.choice(documents),
                party=random.choice(parties),
                name=f"Witness {i+1}" if "{name}" in template_str else "",
                matter=random.choice(topics),
                court="NY Supreme Court"
            )

            # Calculate hours to approach target total
            min_h = task_template["min_hours"]
            max_h = min(task_template["max_hours"], approx_hours_per_item * 1.5)
            hours = round(random.uniform(min_h, max(min_h, max_h)), 2)

            # Round to quarter hours for realism
            hours = round(hours * 4) / 4
            if hours < 0.25:
                hours = 0.25

            amount = round(hours * hourly_rate, 2)

            line_item = {
                "line_item_id": line_item_id,
                "invoice_id": invoice_id,
                "description": description,
                "service_date": format_date(base_date + timedelta(days=random.randint(0, 14))),
                "billing_type": "HOURLY",
                "hours": hours,
                "hourly_rate": hourly_rate,
                "fixed_amount": None,
                "amount": amount,
            }
        else:
            # Fixed fee item
            fee_template = random.choice(templates_data["fixed_fee_items"])
            description = fee_template["template"].format(
                court="NY Supreme Court"
            )
            amount = round(random.uniform(fee_template["min_amount"], fee_template["max_amount"]), 2)

            line_item = {
                "line_item_id": line_item_id,
                "invoice_id": invoice_id,
                "description": description,
                "service_date": format_date(base_date + timedelta(days=random.randint(0, 14))),
                "billing_type": "FIXED",
                "hours": None,
                "hourly_rate": None,
                "fixed_amount": amount,
                "amount": amount,
            }

        line_items.append(line_item)
        total += line_item["amount"]

    return line_items, total


# =============================================================================
# INVOICE GENERATION
# =============================================================================

def create_invoices(
    clients: List[Dict],
    cases_data: Dict,
    templates_data: Dict
) -> List[Dict[str, Any]]:
    """Create invoice records with line items."""
    created_invoices = []
    invoice_number = 1

    for case_info in cases_data["cases"]:
        client = clients[case_info["client_index"]]
        client_id = client["client_id"]
        work_type = client["work_type"]

        # Generate case ID
        case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"

        # Calculate dates
        invoice_date = get_date_for_month_offset(case_info["month_offset"])
        due_date = invoice_date + timedelta(days=client["payment_terms_days"])

        # Generate invoice ID
        invoice_id = format_invoice_id(invoice_number)

        # Calculate target amount
        target_amount = random.uniform(
            case_info["amount_range"][0],
            case_info["amount_range"][1]
        )

        # Generate line items
        line_items, subtotal = generate_line_items(
            invoice_id=invoice_id,
            work_type=work_type,
            count=case_info["line_item_count"],
            target_total=target_amount,
            base_date=invoice_date - timedelta(days=14),  # Work done before invoice
            templates_data=templates_data,
        )

        # Calculate totals (no tax for simplicity)
        tax_rate = 0.0
        tax_amount = 0.0
        total = round(subtotal, 2)

        # Determine payment status and amount paid
        status = case_info["status"]
        if status == "paid":
            payment_status = "paid"
            amount_paid = total
        elif status == "partial":
            payment_status = "partial"
            percent = case_info.get("partial_percent", 50)
            amount_paid = round(total * (percent / 100), 2)
        elif status == "overdue":
            payment_status = "unpaid"
            amount_paid = 0.0
        else:  # unpaid
            payment_status = "unpaid"
            amount_paid = 0.0

        # Generate work summary
        work_summary = f"Legal services for {case_info['case_title']}. " + \
                      f"Performed {len(line_items)} billable activities including " + \
                      f"{line_items[0]['description'].lower()}."

        notes = case_info.get("notes", "")

        # Insert invoice into database
        with get_accounting_db() as conn:
            cursor = conn.cursor()

            # Insert invoice header
            cursor.execute("""
                INSERT INTO invoices
                (invoice_id, invoice_number, client_id, case_id, case_name, user_id,
                 invoice_date, due_date, billing_type, subtotal, tax_rate, tax_amount,
                 total, payment_status, amount_paid, work_summary, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                invoice_id, invoice_number, client_id, case_id, case_info["case_title"],
                USER_ID, format_date(invoice_date), format_date(due_date), "HOURLY",
                subtotal, tax_rate, tax_amount, total, payment_status, amount_paid,
                work_summary, notes
            ))

            # Insert line items
            for li in line_items:
                cursor.execute("""
                    INSERT INTO invoice_line_items
                    (line_item_id, invoice_id, description, service_date, billing_type,
                     hours, hourly_rate, fixed_amount, amount)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    li["line_item_id"], li["invoice_id"], li["description"],
                    li["service_date"], li["billing_type"], li["hours"],
                    li["hourly_rate"], li["fixed_amount"], li["amount"]
                ))

            # Create invoice log
            cursor.execute("""
                INSERT INTO invoice_log
                (log_id, invoice_id, user_id, action, new_data, timestamp)
                VALUES (?, ?, ?, 'CREATED', ?, ?)
            """, (
                str(uuid.uuid4()), invoice_id, USER_ID,
                json.dumps({"total": total, "case": case_info["case_title"]}),
                format_timestamp(invoice_date)
            ))

        # Store in ChromaDB
        store_invoice_record(
            invoice_id=invoice_id,
            invoice_number=invoice_number,
            user_id=USER_ID,
            client_id=client_id,
            client_name=client["name"],
            case_id=case_id,
            case_title=case_info["case_title"],
            amount=total,
            work_summary=work_summary,
            status=payment_status,
            due_date=format_date(due_date),
        )

        # Store case summary
        store_case_summary(
            case_id=case_id,
            user_id=USER_ID,
            case_title=case_info["case_title"],
            client_name=client["name"],
            status="closed" if status == "paid" else "active",
            total_billed=total,
        )

        created_invoices.append({
            "invoice_id": invoice_id,
            "invoice_number": invoice_number,
            "client_id": client_id,
            "client_name": client["name"],
            "case_id": case_id,
            "case_title": case_info["case_title"],
            "total": total,
            "status": status,
            "payment_status": payment_status,
            "amount_paid": amount_paid,
            "invoice_date": format_date(invoice_date),
            "due_date": format_date(due_date),
            "is_overdue": status == "overdue",
            "line_item_count": len(line_items),
        })

        invoice_number += 1
        print(f"  Created invoice: {invoice_id} for {client['name']} - {case_info['case_title']} (${total:.2f}, {status})")

    return created_invoices


# =============================================================================
# PAYMENT GENERATION
# =============================================================================

def create_payments(invoices: List[Dict]) -> List[Dict[str, Any]]:
    """Create payment log records for paid/partial invoices."""
    created_payments = []

    for inv in invoices:
        if inv["payment_status"] == "unpaid":
            continue

        # Determine payment date (after invoice date, before due date for paid)
        invoice_date = datetime.fromisoformat(inv["invoice_date"])
        due_date = datetime.fromisoformat(inv["due_date"])

        if inv["status"] == "paid":
            # Paid on time
            payment_date = invoice_date + timedelta(days=random.randint(5, 20))
        elif inv["status"] == "partial":
            # Partial payment made
            payment_date = invoice_date + timedelta(days=random.randint(10, 30))
        else:
            continue

        payment_log_id = str(uuid.uuid4())

        if inv["payment_status"] == "partial":
            prev_status = "unpaid"
            new_status = "partial"
            amount = inv["amount_paid"]
        else:
            prev_status = "unpaid"
            new_status = "paid"
            amount = inv["total"]

        # Insert payment log
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO payment_log
                (log_id, invoice_id, user_id, action, amount, previous_status, new_status, timestamp, notes)
                VALUES (?, ?, ?, 'PAYMENT_RECEIVED', ?, ?, ?, ?, ?)
            """, (
                payment_log_id, inv["invoice_id"], USER_ID, amount,
                prev_status, new_status, format_timestamp(payment_date),
                f"Payment for {inv['case_title']}"
            ))

        # Store in ChromaDB
        store_payment_record(
            payment_log_id=payment_log_id,
            invoice_id=inv["invoice_id"],
            invoice_number=inv["invoice_number"],
            user_id=USER_ID,
            client_name=inv["client_name"],
            amount=amount,
            payment_date=format_date(payment_date),
        )

        created_payments.append({
            "payment_log_id": payment_log_id,
            "invoice_id": inv["invoice_id"],
            "client_name": inv["client_name"],
            "amount": amount,
            "status": new_status,
            "payment_date": format_date(payment_date),
        })

        print(f"  Created payment: ${amount:.2f} for {inv['invoice_id']} ({new_status})")

    return created_payments


# =============================================================================
# NOTIFICATION & REMINDER GENERATION
# =============================================================================

def create_notifications_and_reminders(invoices: List[Dict]) -> Tuple[int, int]:
    """Create sample notifications and reminders."""
    notification_count = 0
    reminder_count = 0

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        for inv in invoices:
            # Create INVOICE_CREATED notification for each invoice
            cursor.execute("""
                INSERT INTO notification_log
                (notification_id, user_id, notification_type, content, delivery_method, delivered_at, read_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid.uuid4()), USER_ID, "INVOICE_CREATED",
                f"Invoice {inv['invoice_id']} created for {inv['client_name']} - ${inv['total']:.2f}",
                "IN_APP", inv["invoice_date"],
                inv["invoice_date"] if random.random() > 0.3 else None  # 70% read
            ))
            notification_count += 1

            # Create PAYMENT_RECEIVED notification for paid/partial
            if inv["payment_status"] in ["paid", "partial"]:
                cursor.execute("""
                    INSERT INTO notification_log
                    (notification_id, user_id, notification_type, content, delivery_method, delivered_at, read_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    str(uuid.uuid4()), USER_ID, "PAYMENT_RECEIVED",
                    f"Payment received for {inv['invoice_id']} - ${inv['amount_paid']:.2f}",
                    "IN_APP", inv["due_date"],
                    inv["due_date"]  # All payment notifications are read
                ))
                notification_count += 1

            # Create reminder for overdue invoices
            if inv["is_overdue"]:
                due_date = datetime.fromisoformat(inv["due_date"])
                reminder_date = due_date + timedelta(days=7)

                reminder_email = f"""Subject: Payment Reminder - Invoice {inv['invoice_id']} Overdue

Dear {inv['client_name']},

This is a friendly reminder that Invoice {inv['invoice_id']} for ${inv['total']:.2f} was due on {inv['due_date']}.

Matter: {inv['case_title']}
Invoice Date: {inv['invoice_date']}
Due Date: {inv['due_date']}
Amount Due: ${inv['total']:.2f}

Please remit payment at your earliest convenience.

Thank you for your business.

Law Office
"""

                cursor.execute("""
                    INSERT INTO reminder_log
                    (reminder_id, invoice_id, user_id, generated_at, email_text, sent_status)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    str(uuid.uuid4()), inv["invoice_id"], USER_ID,
                    format_timestamp(reminder_date), reminder_email, "generated"
                ))
                reminder_count += 1

                # Also create reminder notification
                cursor.execute("""
                    INSERT INTO notification_log
                    (notification_id, user_id, notification_type, content, delivery_method, delivered_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    str(uuid.uuid4()), USER_ID, "REMINDER",
                    f"Reminder generated for overdue invoice {inv['invoice_id']} - {inv['client_name']}",
                    "IN_APP", format_timestamp(reminder_date)
                ))
                notification_count += 1

    print(f"  Created {notification_count} notifications and {reminder_count} reminders")
    return notification_count, reminder_count


# =============================================================================
# SUMMARY STATISTICS
# =============================================================================

def print_summary(invoices: List[Dict], payments: List[Dict]):
    """Print summary statistics."""
    total_revenue = sum(inv["total"] for inv in invoices)
    total_collected = sum(inv["amount_paid"] for inv in invoices)
    total_outstanding = total_revenue - total_collected

    paid_count = sum(1 for inv in invoices if inv["payment_status"] == "paid")
    partial_count = sum(1 for inv in invoices if inv["payment_status"] == "partial")
    unpaid_count = sum(1 for inv in invoices if inv["payment_status"] == "unpaid")
    overdue_count = sum(1 for inv in invoices if inv["is_overdue"])

    overdue_amount = sum(inv["total"] - inv["amount_paid"] for inv in invoices if inv["is_overdue"])

    print("\n" + "=" * 60)
    print("SUMMARY STATISTICS")
    print("=" * 60)
    print(f"Total Revenue:      ${total_revenue:,.2f}")
    print(f"Total Collected:    ${total_collected:,.2f} ({total_collected/total_revenue*100:.1f}%)")
    print(f"Outstanding:        ${total_outstanding:,.2f} ({total_outstanding/total_revenue*100:.1f}%)")
    print(f"Overdue Amount:     ${overdue_amount:,.2f}")
    print("-" * 60)
    print(f"Total Invoices:     {len(invoices)}")
    print(f"  - Paid:           {paid_count}")
    print(f"  - Partial:        {partial_count}")
    print(f"  - Unpaid:         {unpaid_count}")
    print(f"  - Overdue:        {overdue_count}")
    print("-" * 60)
    print(f"Total Payments:     {len(payments)}")
    print("=" * 60)


def verify_database():
    """Verify database contents after population."""
    print("\n" + "=" * 60)
    print("DATABASE VERIFICATION")
    print("=" * 60)

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        tables = [
            "clients", "invoices", "invoice_line_items", "payment_log",
            "invoice_log", "notification_log", "reminder_log",
            "scheduler_state", "tax_config"
        ]

        for table in tables:
            cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
            count = cursor.fetchone()["count"]
            print(f"  {table}: {count} records")

    # Check ChromaDB
    try:
        stats = get_collection_stats()
        print(f"\nChromaDB collection: {stats.get('total_documents', 'N/A')} documents")
    except Exception as e:
        print(f"\nChromaDB: Error - {e}")

    print("=" * 60)


# =============================================================================
# MAIN EXECUTION
# =============================================================================

def main():
    """Main execution function."""
    print("=" * 60)
    print("BHR Receipt Agent - Test Data Population")
    print("=" * 60)
    print(f"Database: {ACCOUNTING_DB_PATH}")
    print(f"User ID: {USER_ID}")
    print(f"Random Seed: {RANDOM_SEED}")
    print("=" * 60)

    # Initialize database
    print("\n1. Initializing database...")
    init_accounting_database()
    init_scheduler_jobs_for_user(USER_ID)
    init_tax_config_for_user(USER_ID, tax_rate=0.0)
    print("   Database initialized")

    # Load templates
    print("\n2. Loading templates...")
    clients_data, cases_data, templates_data = load_templates()
    print(f"   Loaded {len(clients_data['clients'])} clients, {len(cases_data['cases'])} cases")

    # Create clients
    print("\n3. Creating clients...")
    clients = create_clients(clients_data)

    # Create invoices
    print("\n4. Creating invoices and line items...")
    invoices = create_invoices(clients, cases_data, templates_data)

    # Create payments
    print("\n5. Creating payment records...")
    payments = create_payments(invoices)

    # Create notifications and reminders
    print("\n6. Creating notifications and reminders...")
    create_notifications_and_reminders(invoices)

    # Print summary
    print_summary(invoices, payments)

    # Verify database
    verify_database()

    print("\nTest data population complete!")
    print("Run 'python accounting_router.py' to start the server.")


if __name__ == "__main__":
    main()
