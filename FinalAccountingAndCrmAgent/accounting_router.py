"""
accounting_router.py - FastAPI Router for Accounting System
============================================================
Main API router for the BHR Receipt Agent accounting system.

Provides endpoints for:
- Client management (CRUD)
- Invoice management (CRUD + generation)
- Payment operations (mark paid, partial payment)
- Approval flow (human-in-the-loop)
- Communication (reminders, thanks, receipts)
- Accountant AI (natural language queries)
- Trend analysis
- Scheduler management
- Notifications

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import sys
import json
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException, Depends, status, Response, Request
from fastapi.responses import PlainTextResponse

# Add parent directory to path for imports when running standalone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from accounting_db import (
    init_accounting_database,
    get_accounting_db,
    get_bhr_db,
    get_next_invoice_number,
    format_invoice_id,
    get_user_tax_rate,
    check_invoice_exists_for_case,
    get_billable_reports_for_case,
    get_case_info,
    get_closed_cases_without_invoices,
    init_scheduler_jobs_for_user,
    init_tax_config_for_user,
    get_fee_disclosure_config,
    DEFAULT_NY_FEE_DISCLOSURE,
)

from accounting_models import (
    ClientCreate, ClientUpdate, ClientResponse,
    InvoiceGenerateRequest, InvoiceUpdateRequest, InvoiceResponse, InvoiceListResponse,
    LineItemCreate, LineItemResponse,
    MarkPaidRequest, PartialPaymentRequest, PaymentResponse,
    PendingApprovalResponse, ApprovalActionRequest, ApprovalListResponse,
    AccountantAskRequest, AccountantAskResponse,
    TrendAnalysisRequest, TrendAnalysisResponse, MonthlyRevenue, ClientRevenue,
    NotificationResponse, NotificationListResponse,
    ReminderResponse, ThanksResponse,
    SchedulerStatusResponse, SchedulerJobStatus,
    TaxConfigUpdate, TaxConfigResponse,
    HealthCheckResponse,
    BillingType, PaymentStatus,
    # New models for enhancements
    ReminderActionResponse, ThanksActionResponse, ReceiptActionResponse,
    FeeDisclosureConfigUpdate, FeeDisclosureConfigResponse,
)

from accounting_chromadb import (
    store_client_record,
    store_invoice_record,
    store_payment_record,
    update_invoice_status,
    search_accounting_info,
    get_pending_invoices_summary,
    get_collection_stats,
)

from receipt_generator import generate_receipt_from_data

from email_templates import (
    generate_payment_reminder,
    generate_thank_you,
    generate_receipt_email,
    format_email_for_display,
    EmailAction,
)

from accounting_scheduler import (
    check_and_run_scheduled_jobs,
    get_scheduler_status,
    trigger_reminder_check,
    trigger_daily_summary,
    trigger_weekly_trend,
)

# v2.0.0 imports - new modules
try:
    from email_service import (
        EmailQueueManager,
        EmailSender,
        queue_payment_reminder,
        on_payment_received,
    )
    EMAIL_SERVICE_AVAILABLE = True
except ImportError:
    EMAIL_SERVICE_AVAILABLE = False
    logger.warning("email_service module not available")

try:
    from voice_command_router import voice_router
    VOICE_ROUTER_AVAILABLE = True
except ImportError:
    VOICE_ROUTER_AVAILABLE = False
    logger.warning("voice_command_router module not available")

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("AccountingRouter")

# llama-server configuration (OpenAI-compatible API - same as bhr_router and SLSMAIN)
LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://localhost:8080/v1")

# =============================================================================
# ROUTER SETUP
# =============================================================================

accounting_router = APIRouter(prefix="/accounting", tags=["Accounting"])


# =============================================================================
# AUTHENTICATION DEPENDENCY
# =============================================================================
# Import real authentication from bhr_router (shared with BHR features)
# This ensures user_id matches between accounting and BHR databases

from bhr_router import get_current_user


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def calculate_invoice_total(line_items: List[Dict[str, Any]], tax_rate: float = 0.0) -> float:
    """
    Calculate the total amount for an invoice from line items.

    Args:
        line_items: List of line item dictionaries with 'amount' key
        tax_rate: Tax rate to apply (e.g., 0.08875 for 8.875%)

    Returns:
        float: Total amount including tax
    """
    subtotal = sum(item.get("amount", 0.0) for item in line_items)
    tax = subtotal * tax_rate
    return subtotal + tax


def get_reminder_tone(days_overdue: int) -> str:
    """
    Determine the tone for a payment reminder based on days overdue.

    Escalation:
    - 0-7 days: friendly
    - 8-21 days: firm
    - 22-45 days: urgent
    - 45+ days: final_notice

    Args:
        days_overdue: Number of days past due date

    Returns:
        str: Tone identifier
    """
    if days_overdue <= 7:
        return "friendly"
    elif days_overdue <= 21:
        return "firm"
    elif days_overdue <= 45:
        return "urgent"
    else:
        return "final_notice"


# =============================================================================
# LLAMA-SERVER LLM INTEGRATION (OpenAI-compatible API)
# =============================================================================

async def generate_with_llm(prompt: str, system_prompt: Optional[str] = None) -> str:
    """
    Generate text using llama-server OpenAI-compatible API.
    Used for Accountant AI responses and trend narratives.

    Args:
        prompt: User prompt
        system_prompt: System instructions

    Returns:
        str: Generated text
    """
    import httpx

    url = f"{LLAMA_SERVER_URL}/chat/completions"
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 2048
    }

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException:
        logger.error("LLM request timed out")
        return "Error: LLM request timed out"
    except Exception as e:
        logger.error(f"LLM request failed: {e}")
        return f"Error generating response: {str(e)}"


# =============================================================================
# MIDDLEWARE - Check Scheduler on Each Request
# =============================================================================
# NOTE: Middleware cannot be added to APIRouter, only to the main FastAPI app.
# This function should be registered on your main FastAPI app like this:
#   from accounting_router import scheduler_middleware
#   app.middleware("http")(scheduler_middleware)
# Or in the @app.middleware("http") decorator on your main app.
# =============================================================================

async def scheduler_middleware(request: Request, call_next):
    """
    Middleware to check scheduler on each request (database polling).

    USAGE: Register this on your main FastAPI app, not on the router.
    Example:
        app = FastAPI()
        app.middleware("http")(scheduler_middleware)
        app.include_router(accounting_router)
    """
    response = await call_next(request)

    # Check scheduler after handling request
    # This is non-blocking and runs in background
    try:
        # Get user_id from request state if available
        user_id = getattr(request.state, "user_id", None)
        if user_id:
            await check_and_run_scheduled_jobs(user_id)
    except Exception as e:
        logger.error(f"Scheduler check failed: {e}")

    return response


# =============================================================================
# HEALTH CHECK
# =============================================================================

@accounting_router.get("/health", response_model=HealthCheckResponse)
async def health_check():
    """
    Check health of accounting system.
    """
    from accounting_db import check_database_health
    return check_database_health()


# =============================================================================
# CLIENT ENDPOINTS
# =============================================================================

@accounting_router.post("/clients", response_model=PendingApprovalResponse)
async def create_client(
    client_data: ClientCreate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Create a new client.

    Goes through pending_approvals for human-in-the-loop confirmation.
    """
    user_id = current_user["user_id"]
    client_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    # Build proposed data
    proposed = {
        "client_id": client_id,
        "user_id": user_id,
        "client_name": client_data.client_name,
        "email": client_data.email,
        "phone": client_data.phone,
        "intake_date": client_data.intake_date or now[:10],
        "work_type": client_data.work_type,
        "payment_terms_days": client_data.payment_terms_days,
    }

    # Create pending approval
    approval_id = str(uuid.uuid4())

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id, proposed_data, status)
            VALUES (?, ?, 'CREATE', 'clients', ?, ?, 'pending')
        """, (approval_id, user_id, client_id, json.dumps(proposed)))

    logger.info(f"Client creation pending approval: {client_id}")

    return PendingApprovalResponse(
        approval_id=approval_id,
        user_id=user_id,
        action_type="CREATE",
        target_table="clients",
        target_id=client_id,
        proposed_data=proposed,
        status="pending",
        created_at=now,
    )


@accounting_router.get("/clients", response_model=List[ClientResponse])
async def list_clients(current_user: Dict = Depends(get_current_user)):
    """
    List all clients for the current user.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM clients WHERE user_id = ? ORDER BY created_at DESC
        """, (user_id,))

        clients = []
        for row in cursor.fetchall():
            clients.append(ClientResponse(
                client_id=row["client_id"],
                user_id=row["user_id"],
                client_name=row["client_name"],
                email=row["email"],
                phone=row["phone"],
                intake_date=row["intake_date"],
                work_type=row["work_type"],
                payment_terms_days=row["payment_terms_days"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

        return clients


@accounting_router.get("/clients/{client_id}", response_model=ClientResponse)
async def get_client(client_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Get a specific client by ID.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM clients WHERE client_id = ? AND user_id = ?
        """, (client_id, user_id))

        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Client not found")

        return ClientResponse(
            client_id=row["client_id"],
            user_id=row["user_id"],
            client_name=row["client_name"],
            email=row["email"],
            phone=row["phone"],
            intake_date=row["intake_date"],
            work_type=row["work_type"],
            payment_terms_days=row["payment_terms_days"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@accounting_router.put("/clients/{client_id}", response_model=PendingApprovalResponse)
async def update_client(
    client_id: str,
    client_data: ClientUpdate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update a client.

    Goes through pending_approvals for human-in-the-loop confirmation.
    """
    user_id = current_user["user_id"]

    # Verify client exists
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM clients WHERE client_id = ? AND user_id = ?", (client_id, user_id))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Client not found")

    # Build proposed changes (only non-None values)
    proposed = {"client_id": client_id}
    if client_data.client_name is not None:
        proposed["client_name"] = client_data.client_name
    if client_data.email is not None:
        proposed["email"] = client_data.email
    if client_data.phone is not None:
        proposed["phone"] = client_data.phone
    if client_data.work_type is not None:
        proposed["work_type"] = client_data.work_type
    if client_data.payment_terms_days is not None:
        proposed["payment_terms_days"] = client_data.payment_terms_days

    # Create pending approval
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id, proposed_data, status)
            VALUES (?, ?, 'UPDATE', 'clients', ?, ?, 'pending')
        """, (approval_id, user_id, client_id, json.dumps(proposed)))

    return PendingApprovalResponse(
        approval_id=approval_id,
        user_id=user_id,
        action_type="UPDATE",
        target_table="clients",
        target_id=client_id,
        proposed_data=proposed,
        status="pending",
        created_at=now,
    )


@accounting_router.delete("/clients/{client_id}", response_model=PendingApprovalResponse)
async def delete_client(client_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Delete a client.

    Goes through pending_approvals for human-in-the-loop confirmation.
    """
    user_id = current_user["user_id"]

    # Verify client exists
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM clients WHERE client_id = ? AND user_id = ?", (client_id, user_id))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Client not found")

    # Create pending approval
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id, proposed_data, status)
            VALUES (?, ?, 'DELETE', 'clients', ?, ?, 'pending')
        """, (approval_id, user_id, client_id, json.dumps({"client_id": client_id})))

    return PendingApprovalResponse(
        approval_id=approval_id,
        user_id=user_id,
        action_type="DELETE",
        target_table="clients",
        target_id=client_id,
        proposed_data={"client_id": client_id},
        status="pending",
        created_at=now,
    )


# =============================================================================
# INVOICE ENDPOINTS
# =============================================================================

@accounting_router.post("/invoices/generate", response_model=PendingApprovalResponse)
async def generate_invoice(
    invoice_data: InvoiceGenerateRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Generate a new invoice.

    - Requires case_id (even if case is empty in BHR system)
    - Auto-pulls work summary from billable_reports if auto_pull_summary=True
    - Goes through pending_approvals for human-in-the-loop confirmation
    - Blocks if invoice already exists for this case (prevents duplicates)
    """
    user_id = current_user["user_id"]
    case_id = invoice_data.case_id

    # Check for duplicate invoice
    if check_invoice_exists_for_case(user_id, case_id):
        raise HTTPException(
            status_code=400,
            detail=f"Invoice already exists for case {case_id}. Cannot create duplicate."
        )

    # Get case info from BHR database
    case_info = get_case_info(user_id, case_id)
    case_name = invoice_data.case_name or (case_info["case_title"] if case_info else "")

    # Determine client info
    client_id = invoice_data.client_id
    client_name = invoice_data.client_name
    client_email = invoice_data.client_email
    client_phone = invoice_data.client_phone

    if not client_id and case_info:
        # Try to find existing client by name from case
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT client_id FROM clients WHERE user_id = ? AND client_name = ?",
                (user_id, case_info["client_name"])
            )
            row = cursor.fetchone()
            if row:
                client_id = row["client_id"]
            else:
                client_name = case_info["client_name"]

    if not client_id and not client_name:
        raise HTTPException(
            status_code=400,
            detail="Either client_id or client_name must be provided"
        )

    # Auto-pull work summary from billable_reports
    work_summary = ""
    total_hours = 0.0

    if invoice_data.auto_pull_summary:
        reports = get_billable_reports_for_case(user_id, case_id)
        if reports:
            summaries = []
            for report in reports:
                try:
                    report_data = json.loads(report["report_json"])
                    period = f"{report['period_start'][:10]} to {report['period_end'][:10]}"
                    summary = report_data.get("activity_summary", "")
                    hours = report["total_hours"] or 0
                    total_hours += hours
                    summaries.append(f"[{period}] ({hours:.1f}h): {summary[:200]}")
                except:
                    pass
            work_summary = "\n".join(summaries)

    # Build line items
    line_items = []
    subtotal = 0.0

    if invoice_data.line_items:
        # Manual line items provided - use them directly
        for item in invoice_data.line_items:
            amount = item.calculate_amount()
            line_items.append({
                "description": item.description,
                "service_date": item.service_date,
                "billing_type": item.billing_type.value,
                "hours": item.hours,
                "hourly_rate": item.hourly_rate,
                "fixed_amount": item.fixed_amount,
                "amount": amount,
            })
            subtotal += amount
    elif invoice_data.billing_type.value == "FIXED" and invoice_data.fixed_amount:
        # Fixed fee billing - use the flat amount directly, no hour extraction
        line_items.append({
            "description": f"Legal services for {case_name or case_id}",
            "service_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "billing_type": "FIXED",
            "hours": None,
            "hourly_rate": None,
            "fixed_amount": invoice_data.fixed_amount,
            "amount": invoice_data.fixed_amount,
        })
        subtotal = invoice_data.fixed_amount
    elif total_hours > 0:
        # Create default line item from billable hours
        default_rate = 350.0  # Default hourly rate - TODO: make configurable
        amount = total_hours * default_rate
        line_items.append({
            "description": f"Legal services for {case_name or case_id}",
            "service_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "billing_type": "HOURLY",
            "hours": total_hours,
            "hourly_rate": default_rate,
            "fixed_amount": None,
            "amount": amount,
        })
        subtotal = amount

    if not line_items:
        raise HTTPException(
            status_code=400,
            detail="Invoice must have at least one line item. Add line items or ensure billable reports exist."
        )

    # Calculate totals
    tax_rate = get_user_tax_rate(user_id)
    tax_amount = round(subtotal * (tax_rate / 100), 2)
    total = round(subtotal + tax_amount, 2)

    # Get payment terms
    payment_terms_days = 30  # Default
    if client_id:
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT payment_terms_days FROM clients WHERE client_id = ?", (client_id,))
            row = cursor.fetchone()
            if row:
                payment_terms_days = row["payment_terms_days"]

    # Calculate due date
    invoice_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    due_date = (datetime.now(timezone.utc) + timedelta(days=payment_terms_days)).strftime("%Y-%m-%d")

    # Generate invoice ID
    invoice_number = get_next_invoice_number(user_id)
    invoice_id = format_invoice_id(invoice_number)

    # Build proposed invoice data
    proposed = {
        "invoice_id": invoice_id,
        "invoice_number": invoice_number,
        "client_id": client_id,
        "client_name": client_name,
        "client_email": client_email,
        "client_phone": client_phone,
        "case_id": case_id,
        "case_name": case_name,
        "user_id": user_id,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "billing_type": invoice_data.billing_type.value,
        "line_items": line_items,
        "subtotal": subtotal,
        "tax_rate": tax_rate,
        "tax_amount": tax_amount,
        "total": total,
        "payment_status": "unpaid",
        "amount_paid": 0.0,
        "work_summary": work_summary,
        "notes": invoice_data.notes,
        "payment_terms_days": payment_terms_days,
    }

    # Create pending approval
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id, proposed_data, status)
            VALUES (?, ?, 'CREATE', 'invoices', ?, ?, 'pending')
        """, (approval_id, user_id, invoice_id, json.dumps(proposed)))

    logger.info(f"Invoice generation pending approval: {invoice_id}")

    return PendingApprovalResponse(
        approval_id=approval_id,
        user_id=user_id,
        action_type="CREATE",
        target_table="invoices",
        target_id=invoice_id,
        proposed_data=proposed,
        status="pending",
        created_at=now,
    )


@accounting_router.get("/invoices", response_model=InvoiceListResponse)
async def list_invoices(
    status_filter: Optional[str] = None,
    client_id: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """
    List all invoices for the current user.

    Optional filters:
    - status_filter: 'unpaid', 'partial', 'paid'
    - client_id: Filter by client
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        query = "SELECT * FROM invoices WHERE user_id = ?"
        params = [user_id]

        if status_filter:
            query += " AND payment_status = ?"
            params.append(status_filter)

        if client_id:
            query += " AND client_id = ?"
            params.append(client_id)

        query += " ORDER BY created_at DESC"
        cursor.execute(query, params)

        invoices = []
        total_unpaid = 0.0
        total_partial = 0.0
        total_paid = 0.0

        for row in cursor.fetchall():
            # Get line items
            cursor.execute(
                "SELECT * FROM invoice_line_items WHERE invoice_id = ?",
                (row["invoice_id"],)
            )
            line_items = []
            for li_row in cursor.fetchall():
                line_items.append(LineItemResponse(
                    line_item_id=li_row["line_item_id"],
                    invoice_id=li_row["invoice_id"],
                    description=li_row["description"],
                    service_date=li_row["service_date"],
                    billing_type=li_row["billing_type"],
                    hours=li_row["hours"],
                    hourly_rate=li_row["hourly_rate"],
                    fixed_amount=li_row["fixed_amount"],
                    amount=li_row["amount"],
                ))

            # Get client name
            client_name = None
            if row["client_id"]:
                cursor.execute("SELECT client_name FROM clients WHERE client_id = ?", (row["client_id"],))
                client_row = cursor.fetchone()
                if client_row:
                    client_name = client_row["client_name"]

            invoices.append(InvoiceResponse(
                invoice_id=row["invoice_id"],
                invoice_number=row["invoice_number"],
                client_id=row["client_id"],
                client_name=client_name,
                case_id=row["case_id"],
                case_name=row["case_name"],
                user_id=row["user_id"],
                invoice_date=row["invoice_date"],
                due_date=row["due_date"],
                billing_type=row["billing_type"],
                subtotal=row["subtotal"],
                tax_rate=row["tax_rate"],
                tax_amount=row["tax_amount"],
                total=row["total"],
                payment_status=row["payment_status"],
                amount_paid=row["amount_paid"],
                work_summary=row["work_summary"],
                notes=row["notes"],
                line_items=line_items,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

            # Calculate totals
            balance = row["total"] - row["amount_paid"]
            if row["payment_status"] == "unpaid":
                total_unpaid += balance
            elif row["payment_status"] == "partial":
                total_partial += balance
            elif row["payment_status"] == "paid":
                total_paid += row["total"]

        return InvoiceListResponse(
            invoices=invoices,
            total_count=len(invoices),
            total_unpaid=total_unpaid,
            total_partial=total_partial,
            total_paid=total_paid,
        )


@accounting_router.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(invoice_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Get a specific invoice by ID.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Get line items
        cursor.execute(
            "SELECT * FROM invoice_line_items WHERE invoice_id = ?",
            (invoice_id,)
        )
        line_items = []
        for li_row in cursor.fetchall():
            line_items.append(LineItemResponse(
                line_item_id=li_row["line_item_id"],
                invoice_id=li_row["invoice_id"],
                description=li_row["description"],
                service_date=li_row["service_date"],
                billing_type=li_row["billing_type"],
                hours=li_row["hours"],
                hourly_rate=li_row["hourly_rate"],
                fixed_amount=li_row["fixed_amount"],
                amount=li_row["amount"],
            ))

        # Get client name
        client_name = None
        if row["client_id"]:
            cursor.execute("SELECT client_name FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]

        return InvoiceResponse(
            invoice_id=row["invoice_id"],
            invoice_number=row["invoice_number"],
            client_id=row["client_id"],
            client_name=client_name,
            case_id=row["case_id"],
            case_name=row["case_name"],
            user_id=row["user_id"],
            invoice_date=row["invoice_date"],
            due_date=row["due_date"],
            billing_type=row["billing_type"],
            subtotal=row["subtotal"],
            tax_rate=row["tax_rate"],
            tax_amount=row["tax_amount"],
            total=row["total"],
            payment_status=row["payment_status"],
            amount_paid=row["amount_paid"],
            work_summary=row["work_summary"],
            notes=row["notes"],
            line_items=line_items,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@accounting_router.get("/invoices/{invoice_id}/export")
async def export_invoice(
    invoice_id: str,
    format: str = "html",
    disposition: str = "attachment",
    current_user: Dict = Depends(get_current_user)
):
    """
    Export an invoice as HTML receipt (default) or XML data.

    Args:
        format: 'html' (professional receipt) or 'xml' (legacy data)
        disposition: 'attachment' (download) or 'inline' (view in browser)
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Get line items
        cursor.execute(
            "SELECT * FROM invoice_line_items WHERE invoice_id = ?",
            (invoice_id,)
        )
        line_items = []
        for li_row in cursor.fetchall():
            line_items.append({
                "description": li_row["description"],
                "service_date": li_row["service_date"],
                "billing_type": li_row["billing_type"],
                "hours": li_row["hours"],
                "hourly_rate": li_row["hourly_rate"],
                "fixed_amount": li_row["fixed_amount"],
                "amount": li_row["amount"],
            })

        # Get client info
        client_name = "Client"
        client_email = None
        client_phone = None
        client_address = None
        payment_terms_days = 30
        client_row = None  # Initialize to prevent UnboundLocalError

        if row["client_id"]:
            cursor.execute("SELECT * FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]
                client_email = client_row["email"]
                client_phone = client_row["phone"]
                # client_address = client_row["address"] # NOTE: Add to schema if needed
                payment_terms_days = client_row["payment_terms_days"]

        # Get fee disclosure configuration
        fee_disclosure_config = get_fee_disclosure_config(user_id)
        fee_disclosure_text = None
        if fee_disclosure_config and fee_disclosure_config.get("include_on_receipts", True):
            fee_disclosure_text = fee_disclosure_config.get("disclosure_text", DEFAULT_NY_FEE_DISCLOSURE)

        # Build client address from address fields if available
        if client_row:
            # Use billing address if separate, otherwise use primary address
            if client_row.get("use_separate_billing_address") and client_row.get("billing_street_address"):
                addr_parts = [client_row.get("billing_street_address", "")]
                city_state_zip = f"{client_row.get('billing_city', '')}, {client_row.get('billing_state', 'NY')} {client_row.get('billing_zip_code', '')}".strip()
                if city_state_zip != ", NY ":
                    addr_parts.append(city_state_zip)
                client_address = "\n".join([p for p in addr_parts if p])
            elif client_row.get("street_address"):
                addr_parts = [client_row.get("street_address", "")]
                city_state_zip = f"{client_row.get('city', '')}, {client_row.get('state', 'NY')} {client_row.get('zip_code', '')}".strip()
                if city_state_zip != ", NY ":
                    addr_parts.append(city_state_zip)
                client_address = "\n".join([p for p in addr_parts if p])

        # Build invoice data for receipt generator
        invoice_data = {
            "invoice_number": row["invoice_number"],
            "invoice_date": row["invoice_date"],
            "due_date": row["due_date"],
            "payment_terms_days": payment_terms_days,
            "lawyer_name": current_user.get("email", "Attorney"),  # TODO: Get from user profile
            "client_name": client_name,
            "client_email": client_email,
            "client_phone": client_phone,
            "client_address": client_address,
            "case_id": row["case_id"],
            "case_title": row["case_name"],
            "line_items": line_items,
            "subtotal": row["subtotal"],
            "tax_rate": row["tax_rate"],
            "tax_amount": row["tax_amount"],
            "total": row["total"],
            "amount_paid": row["amount_paid"],
            "payment_status": row["payment_status"],
            "work_summary": row["work_summary"],
            "notes": row["notes"],
        }

        content = generate_receipt_from_data(invoice_data, format=format, fee_disclosure_text=fee_disclosure_text)

        if format.lower() == 'xml':
            media_type = "application/xml"
            filename = f"Invoice-{row['invoice_number']}.xml"
        else:
            media_type = "text/html"
            filename = f"Invoice-{row['invoice_number']}.html"
        
        # Sanitize disposition to avoid injection
        safe_disposition = "inline" if disposition == "inline" else "attachment"

        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'{safe_disposition}; filename="{filename}"'
            }
        )


@accounting_router.delete("/invoices/{invoice_id}")
async def delete_invoice(
    invoice_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    Delete an invoice.

    NOTE: This is a hard delete. Payment logs are preserved for audit trail.
    Consider using soft delete in production.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Check invoice exists and belongs to user
        cursor.execute(
            "SELECT invoice_id, invoice_number FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        invoice_number = row["invoice_number"]

        # Delete line items first
        cursor.execute("DELETE FROM invoice_line_items WHERE invoice_id = ?", (invoice_id,))

        # Delete invoice
        cursor.execute("DELETE FROM invoices WHERE invoice_id = ?", (invoice_id,))

        logger.info(f"Deleted invoice {invoice_number} (ID: {invoice_id})")

    return {"status": "ok", "message": f"Invoice {invoice_number} deleted", "invoice_id": invoice_id}


# =============================================================================
# PAYMENT ENDPOINTS (NO LLM - Direct DB Operations)
# =============================================================================

@accounting_router.post("/invoices/{invoice_id}/mark-paid", response_model=PaymentResponse)
async def mark_invoice_paid(
    invoice_id: str,
    payment: MarkPaidRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Mark an invoice as fully paid.

    CRITICAL: This is a SEPARATE CLICK EVENT for money operations.
    NO LLM involved - direct database update.
    Creates immutable payment_log entry.
    """
    if not payment.confirm:
        raise HTTPException(status_code=400, detail="Payment must be confirmed (confirm=True)")

    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get invoice
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        previous_status = row["payment_status"]
        total = row["total"]

        # Check if already paid
        if previous_status == "paid":
            raise HTTPException(status_code=400, detail="Invoice is already marked as paid")

        # Update invoice - NO LLM, direct DB
        cursor.execute("""
            UPDATE invoices
            SET payment_status = 'paid', amount_paid = ?, updated_at = ?
            WHERE invoice_id = ?
        """, (total, now, invoice_id))

        # Create immutable payment log - NEVER DELETE
        payment_log_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO payment_log
            (log_id, invoice_id, user_id, action, amount, previous_status, new_status, timestamp, notes)
            VALUES (?, ?, ?, 'PAYMENT_RECEIVED', ?, ?, 'paid', ?, ?)
        """, (payment_log_id, invoice_id, user_id, total, previous_status, now, payment.notes))

        # Get client name for ChromaDB
        client_name = "Client"
        if row["client_id"]:
            cursor.execute("SELECT client_name FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]

    # Update ChromaDB
    update_invoice_status(invoice_id, "paid", total)
    store_payment_record(
        payment_log_id=payment_log_id,
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        user_id=user_id,
        client_name=client_name,
        amount=total,
        payment_date=now[:10],
    )

    logger.info(f"Invoice {invoice_id} marked as paid: ${total:.2f}")

    return PaymentResponse(
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        previous_status=previous_status,
        new_status="paid",
        amount_paid=total,
        total=total,
        balance_due=0.0,
        suggest_send_thanks=True,
        payment_log_id=payment_log_id,
    )


@accounting_router.post("/invoices/{invoice_id}/partial-payment", response_model=PaymentResponse)
async def record_partial_payment(
    invoice_id: str,
    payment: PartialPaymentRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Record a partial payment on an invoice.

    Updates invoice to 'partial' status (or 'paid' if fully paid).
    NO LLM involved - direct database update.
    Creates immutable payment_log entry.
    """
    if not payment.confirm:
        raise HTTPException(status_code=400, detail="Payment must be confirmed (confirm=True)")

    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get invoice
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        previous_status = row["payment_status"]
        total = row["total"]
        previous_amount_paid = row["amount_paid"]

        # Calculate new amount paid (cap at total)
        new_amount_paid = min(previous_amount_paid + payment.amount, total)
        balance_due = total - new_amount_paid

        # Determine new status
        if new_amount_paid >= total:
            new_status = "paid"
        elif new_amount_paid > 0:
            new_status = "partial"
        else:
            new_status = "unpaid"

        # Update invoice - NO LLM, direct DB
        cursor.execute("""
            UPDATE invoices
            SET payment_status = ?, amount_paid = ?, updated_at = ?
            WHERE invoice_id = ?
        """, (new_status, new_amount_paid, now, invoice_id))

        # Create immutable payment log - NEVER DELETE
        payment_log_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO payment_log
            (log_id, invoice_id, user_id, action, amount, previous_status, new_status, timestamp, notes)
            VALUES (?, ?, ?, 'PAYMENT_RECEIVED', ?, ?, ?, ?, ?)
        """, (payment_log_id, invoice_id, user_id, payment.amount, previous_status, new_status, now, payment.notes))

        # Get client name for ChromaDB
        client_name = "Client"
        if row["client_id"]:
            cursor.execute("SELECT client_name FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]

    # Update ChromaDB
    update_invoice_status(invoice_id, new_status, new_amount_paid)
    store_payment_record(
        payment_log_id=payment_log_id,
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        user_id=user_id,
        client_name=client_name,
        amount=payment.amount,
        payment_date=now[:10],
    )

    logger.info(f"Partial payment on {invoice_id}: ${payment.amount:.2f} (total paid: ${new_amount_paid:.2f})")

    return PaymentResponse(
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        previous_status=previous_status,
        new_status=new_status,
        amount_paid=new_amount_paid,
        total=total,
        balance_due=balance_due,
        suggest_send_thanks=(new_status == "paid"),
        payment_log_id=payment_log_id,
    )


# =============================================================================
# APPROVAL FLOW ENDPOINTS
# =============================================================================

@accounting_router.get("/approvals", response_model=ApprovalListResponse)
async def list_pending_approvals(current_user: Dict = Depends(get_current_user)):
    """
    List all pending approvals for the current user.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        # Filter to invoices only (clients moved to CRM module)
        cursor.execute("""
            SELECT * FROM pending_approvals
            WHERE user_id = ? AND status = 'pending' AND target_table = 'invoices'
            ORDER BY created_at DESC
        """, (user_id,))

        approvals = []
        for row in cursor.fetchall():
            approvals.append(PendingApprovalResponse(
                approval_id=row["approval_id"],
                user_id=row["user_id"],
                action_type=row["action_type"],
                target_table=row["target_table"],
                target_id=row["target_id"],
                proposed_data=json.loads(row["proposed_data"]),
                status=row["status"],
                created_at=row["created_at"],
            ))

        return ApprovalListResponse(
            approvals=approvals,
            count=len(approvals),
        )


@accounting_router.post("/approvals/{approval_id}/approve")
async def approve_pending_change(
    approval_id: str,
    action: ApprovalActionRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Approve a pending change.

    Commits the proposed change to the database.
    """
    if not action.confirm:
        raise HTTPException(status_code=400, detail="Approval must be confirmed (confirm=True)")

    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get pending approval
        cursor.execute("""
            SELECT * FROM pending_approvals
            WHERE approval_id = ? AND user_id = ? AND status = 'pending'
        """, (approval_id, user_id))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Pending approval not found")

        action_type = row["action_type"]
        target_table = row["target_table"]
        target_id = row["target_id"]
        proposed_data = json.loads(row["proposed_data"])

        # Execute the approved action
        if target_table == "clients":
            if action_type == "CREATE":
                cursor.execute("""
                    INSERT INTO clients
                    (client_id, user_id, client_name, email, phone, intake_date, work_type, payment_terms_days, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    proposed_data["client_id"],
                    proposed_data["user_id"],
                    proposed_data["client_name"],
                    proposed_data.get("email"),
                    proposed_data.get("phone"),
                    proposed_data.get("intake_date"),
                    proposed_data.get("work_type"),
                    proposed_data.get("payment_terms_days", 30),
                    now,
                    now,
                ))

                # Store in ChromaDB
                store_client_record(
                    client_id=proposed_data["client_id"],
                    user_id=proposed_data["user_id"],
                    client_name=proposed_data["client_name"],
                    intake_date=proposed_data.get("intake_date", now[:10]),
                    work_type=proposed_data.get("work_type"),
                    payment_terms_days=proposed_data.get("payment_terms_days", 30),
                )

            elif action_type == "UPDATE":
                updates = []
                params = []
                for key, value in proposed_data.items():
                    if key != "client_id" and value is not None:
                        updates.append(f"{key} = ?")
                        params.append(value)
                updates.append("updated_at = ?")
                params.append(now)
                params.append(target_id)
                params.append(user_id)

                cursor.execute(f"""
                    UPDATE clients SET {', '.join(updates)}
                    WHERE client_id = ? AND user_id = ?
                """, params)

            elif action_type == "DELETE":
                cursor.execute(
                    "DELETE FROM clients WHERE client_id = ? AND user_id = ?",
                    (target_id, user_id)
                )

        elif target_table == "invoices":
            if action_type == "CREATE":
                # Insert invoice
                cursor.execute("""
                    INSERT INTO invoices
                    (invoice_id, invoice_number, client_id, client_name, case_id, case_name, user_id,
                     invoice_date, due_date, billing_type, subtotal, tax_rate, tax_amount,
                     total, payment_status, amount_paid, work_summary, notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    proposed_data["invoice_id"],
                    proposed_data["invoice_number"],
                    proposed_data.get("client_id"),
                    proposed_data.get("client_name"),
                    proposed_data["case_id"],
                    proposed_data.get("case_name"),
                    proposed_data["user_id"],
                    proposed_data["invoice_date"],
                    proposed_data["due_date"],
                    proposed_data["billing_type"],
                    proposed_data["subtotal"],
                    proposed_data["tax_rate"],
                    proposed_data["tax_amount"],
                    proposed_data["total"],
                    proposed_data["payment_status"],
                    proposed_data["amount_paid"],
                    proposed_data.get("work_summary"),
                    proposed_data.get("notes"),
                    now,
                    now,
                ))

                # Insert line items
                for item in proposed_data.get("line_items", []):
                    line_item_id = str(uuid.uuid4())
                    cursor.execute("""
                        INSERT INTO invoice_line_items
                        (line_item_id, invoice_id, description, service_date, billing_type, hours, hourly_rate, fixed_amount, amount)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        line_item_id,
                        proposed_data["invoice_id"],
                        item["description"],
                        item.get("service_date"),
                        item["billing_type"],
                        item.get("hours"),
                        item.get("hourly_rate"),
                        item.get("fixed_amount"),
                        item["amount"],
                    ))

                # Create invoice log
                log_id = str(uuid.uuid4())
                cursor.execute("""
                    INSERT INTO invoice_log
                    (log_id, invoice_id, user_id, action, old_data, new_data, timestamp)
                    VALUES (?, ?, ?, 'CREATED', NULL, ?, ?)
                """, (log_id, proposed_data["invoice_id"], user_id, json.dumps(proposed_data), now))

                # Store in ChromaDB
                store_invoice_record(
                    invoice_id=proposed_data["invoice_id"],
                    invoice_number=proposed_data["invoice_number"],
                    user_id=proposed_data["user_id"],
                    client_id=proposed_data.get("client_id"),
                    client_name=proposed_data.get("client_name", "Client"),
                    case_id=proposed_data["case_id"],
                    case_title=proposed_data.get("case_name"),
                    amount=proposed_data["total"],
                    work_summary=proposed_data.get("work_summary"),
                    status="unpaid",
                    due_date=proposed_data["due_date"],
                )

        # Mark approval as approved
        cursor.execute("""
            UPDATE pending_approvals SET status = 'approved' WHERE approval_id = ?
        """, (approval_id,))

    logger.info(f"Approval {approval_id} approved: {action_type} on {target_table}")

    return {"status": "approved", "approval_id": approval_id, "action_type": action_type, "target_table": target_table}


@accounting_router.post("/approvals/{approval_id}/reject")
async def reject_pending_change(
    approval_id: str,
    action: ApprovalActionRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Reject a pending change.
    """
    if not action.confirm:
        raise HTTPException(status_code=400, detail="Rejection must be confirmed (confirm=True)")

    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE pending_approvals SET status = 'rejected'
            WHERE approval_id = ? AND user_id = ? AND status = 'pending'
        """, (approval_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending approval not found")

    logger.info(f"Approval {approval_id} rejected")

    return {"status": "rejected", "approval_id": approval_id}


# =============================================================================
# COMMUNICATION ENDPOINTS (Generate Only - CONNECTOR for auto-send)
# =============================================================================

@accounting_router.post("/invoices/{invoice_id}/send-reminder", response_model=ReminderActionResponse)
async def send_reminder(invoice_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Generate a payment reminder email for an invoice.

    Returns the email text and a mailto: link for one-click sending.
    The lawyer clicks the mailto link to open their email client with pre-filled content.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc)

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get invoice
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Get client info
        client_name = "Client"
        client_email = None
        if row["client_id"]:
            cursor.execute("SELECT * FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]
                client_email = client_row["email"]

        # Calculate days overdue
        # Handle both date-only strings ("2026-01-15") and full ISO timestamps
        if row["due_date"]:
            due_date_str = row["due_date"].replace("Z", "+00:00")
            try:
                due_date = datetime.fromisoformat(due_date_str)
            except ValueError:
                # Date-only string, parse and add UTC timezone
                due_date = datetime.strptime(due_date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            # Ensure timezone-aware
            if due_date.tzinfo is None:
                due_date = due_date.replace(tzinfo=timezone.utc)
        else:
            due_date = now
        days_overdue = max(0, (now - due_date).days)

        amount_due = row["total"] - row["amount_paid"]

        # Generate reminder
        reminder = generate_payment_reminder(
            client_name=client_name,
            client_email=client_email,
            invoice_number=row["invoice_number"],
            invoice_date=row["invoice_date"],
            due_date=row["due_date"],
            amount_due=amount_due,
            case_title=row["case_name"],
            lawyer_name=current_user.get("email", "Attorney"),
            days_overdue=days_overdue,
        )

        # Create EmailAction for mailto link generation
        email_action = EmailAction(
            subject=reminder.subject,
            body=reminder.body,
            to_email=client_email,
        )
        mailto_link = email_action.to_mailto_link()

        # Save to reminder_log
        reminder_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO reminder_log (reminder_id, invoice_id, user_id, email_text, sent_status)
            VALUES (?, ?, ?, ?, 'generated')
        """, (reminder_id, invoice_id, user_id, reminder.body))

    logger.info(f"Reminder generated for Invoice #{row['invoice_number']}")

    return ReminderActionResponse(
        reminder_id=reminder_id,
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        client_name=client_name,
        client_email=client_email,
        due_date=row["due_date"],
        amount_due=amount_due,
        days_overdue=days_overdue,
        email_subject=reminder.subject,
        email_text=reminder.body,
        mailto_link=mailto_link,
    )


@accounting_router.post("/invoices/{invoice_id}/send-thanks", response_model=ThanksActionResponse)
async def send_thanks(invoice_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Generate a thank-you email for an invoice.

    Returns the email text and a mailto: link for one-click sending.
    The lawyer clicks the mailto link to open their email client with pre-filled content.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get invoice
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Get client info
        client_name = "Client"
        client_email = None
        if row["client_id"]:
            cursor.execute("SELECT * FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]
                client_email = client_row["email"]

        # Generate thanks
        thanks = generate_thank_you(
            client_name=client_name,
            client_email=client_email,
            invoice_number=row["invoice_number"],
            amount_paid=row["amount_paid"],
            payment_date=now,
            case_title=row["case_name"],
            lawyer_name=current_user.get("email", "Attorney"),
            remaining_balance=row["total"] - row["amount_paid"],
        )

        # Create EmailAction for mailto link generation
        email_action = EmailAction(
            subject=thanks.subject,
            body=thanks.body,
            to_email=client_email,
        )
        mailto_link = email_action.to_mailto_link()

    logger.info(f"Thanks generated for Invoice #{row['invoice_number']}")

    return ThanksActionResponse(
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        client_name=client_name,
        client_email=client_email,
        amount_paid=row["amount_paid"],
        email_subject=thanks.subject,
        email_text=thanks.body,
        mailto_link=mailto_link,
    )


@accounting_router.post("/invoices/{invoice_id}/send-receipt", response_model=ReceiptActionResponse)
async def send_receipt_email(invoice_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Generate a receipt email for an invoice.

    Returns the email text and a mailto: link for one-click sending.
    The lawyer clicks the mailto link to open their email client with pre-filled content.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get invoice
        cursor.execute(
            "SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?",
            (invoice_id, user_id)
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Invoice not found")

        # Get client info
        client_name = "Client"
        client_email = None
        if row["client_id"]:
            cursor.execute("SELECT * FROM clients WHERE client_id = ?", (row["client_id"],))
            client_row = cursor.fetchone()
            if client_row:
                client_name = client_row["client_name"]
                client_email = client_row["email"]

        # Generate receipt email
        receipt_email = generate_receipt_email(
            client_name=client_name,
            client_email=client_email,
            invoice_number=row["invoice_number"],
            total_amount=row["total"],
            invoice_date=row["invoice_date"],
            case_title=row["case_name"],
            lawyer_name=current_user.get("email", "Attorney"),
        )

        # Create EmailAction for mailto link generation
        email_action = EmailAction(
            subject=receipt_email.subject,
            body=receipt_email.body,
            to_email=client_email,
        )
        mailto_link = email_action.to_mailto_link()

    logger.info(f"Receipt email generated for Invoice #{row['invoice_number']}")

    return ReceiptActionResponse(
        invoice_id=invoice_id,
        invoice_number=row["invoice_number"],
        client_name=client_name,
        client_email=client_email,
        total=row["total"],
        email_subject=receipt_email.subject,
        email_text=receipt_email.body,
        mailto_link=mailto_link,
    )


# =============================================================================
# ACCOUNTANT AI ENDPOINT
# =============================================================================

@accounting_router.post("/ask", response_model=AccountantAskResponse)
async def ask_accountant(
    request: AccountantAskRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Ask the Accountant AI a question.

    The AI uses context from:
    - accounting.db (pending invoices, payments, etc.)
    - semantic_accounting_info_db (ChromaDB semantic search)
    """
    user_id = current_user["user_id"]
    question = request.question

    # Build context from database
    context_parts = []

    # Get pending invoices summary
    pending_summary = get_pending_invoices_summary(user_id)
    context_parts.append(f"Pending Invoices: {pending_summary['unpaid_count']} unpaid, {pending_summary['partial_count']} partial, ${pending_summary['total_outstanding']:.2f} outstanding")

    # Get recent invoices from database
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Recent invoices
        cursor.execute("""
            SELECT invoice_number, case_name, total, payment_status, due_date
            FROM invoices WHERE user_id = ?
            ORDER BY created_at DESC LIMIT 5
        """, (user_id,))
        recent_invoices = cursor.fetchall()
        if recent_invoices:
            invoice_list = [f"#{r['invoice_number']}: {r['case_name']} - ${r['total']:.2f} ({r['payment_status']}, due {r['due_date']})"
                          for r in recent_invoices]
            context_parts.append("Recent Invoices:\n" + "\n".join(invoice_list))

        # Recent clients
        cursor.execute("""
            SELECT client_name, work_type FROM clients WHERE user_id = ?
            ORDER BY created_at DESC LIMIT 5
        """, (user_id,))
        recent_clients = cursor.fetchall()
        if recent_clients:
            client_list = [f"{c['client_name']} ({c['work_type'] or 'General'})" for c in recent_clients]
            context_parts.append("Recent Clients:\n" + "\n".join(client_list))

    # Search ChromaDB for relevant context
    semantic_results = search_accounting_info(question, user_id, n_results=3)
    if semantic_results:
        semantic_context = "\n".join([r["document"] for r in semantic_results])
        context_parts.append(f"Related History:\n{semantic_context}")

    # Build prompt
    context = "\n\n".join(context_parts)

    system_prompt = """You are an accountant assistant for a New York solo lawyer.
Answer questions based on the provided data. Be concise and professional.
If you don't have enough information, say so.
Focus on:
- Pending and overdue invoices
- Payment tracking
- Revenue analysis
- Client billing history

NOTE: This system is designed for New York lawyers. Extend jurisdiction consideration for other states/countries if needed."""

    user_prompt = f"""ACCOUNTING DATA:
{context}

QUESTION: {question}

Please provide a helpful, accurate answer based on the data above."""

    # Call LLM
    answer = await generate_with_llm(user_prompt, system_prompt)

    logger.info(f"Accountant AI answered question: {question[:50]}...")

    return AccountantAskResponse(
        question=question,
        answer=answer,
        context_used={
            "pending_summary": pending_summary,
            "recent_invoices_count": len(recent_invoices) if recent_invoices else 0,
            "semantic_results_count": len(semantic_results),
        },
    )


# =============================================================================
# DASHBOARD STATS ENDPOINT (Fast - No LLM)
# =============================================================================

@accounting_router.get("/stats")
async def get_dashboard_stats(
    period_months: int = 12,
    current_user: Dict = Depends(get_current_user)
):
    """
    Get dashboard stats and chart data (fast, no LLM).
    
    Returns total revenue, outstanding, collection rate, monthly revenue, and revenue by client.
    This is designed to be called frequently (on page load, after updates) without
    triggering expensive LLM calls.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    period_start = (now - timedelta(days=period_months * 30)).strftime("%Y-%m-%d")

    monthly_data = {}
    client_data = {}
    total_revenue = 0.0
    total_collected = 0.0
    total_outstanding = 0.0

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get all invoices in period
        cursor.execute("""
            SELECT i.*, COALESCE(i.client_name, c.client_name) as resolved_client_name
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.client_id
            WHERE i.user_id = ? AND i.invoice_date >= ?
            ORDER BY i.invoice_date
        """, (user_id, period_start))

        for row in cursor.fetchall():
            # Monthly aggregation
            month = row["invoice_date"][:7] if row["invoice_date"] else "Unknown"
            if month not in monthly_data:
                monthly_data[month] = {"revenue": 0, "invoice_count": 0, "paid_count": 0, "unpaid_count": 0}

            monthly_data[month]["revenue"] += row["total"]
            monthly_data[month]["invoice_count"] += 1
            if row["payment_status"] == "paid":
                monthly_data[month]["paid_count"] += 1
            else:
                monthly_data[month]["unpaid_count"] += 1

            # Client aggregation
            client_name = row["resolved_client_name"] or "Unknown"
            if client_name not in client_data:
                client_data[client_name] = {"client_id": row["client_id"], "total": 0, "paid": 0, "unpaid": 0, "count": 0}

            client_data[client_name]["total"] += row["total"]
            client_data[client_name]["count"] += 1
            if row["payment_status"] == "paid":
                client_data[client_name]["paid"] += row["amount_paid"]
            else:
                client_data[client_name]["unpaid"] += row["total"] - row["amount_paid"]

            # Totals
            total_revenue += row["total"]
            total_collected += row["amount_paid"]
            total_outstanding += (row["total"] - row["amount_paid"])

        # Get overdue invoices count and sum
        cursor.execute("""
            SELECT COUNT(*) as count, COALESCE(SUM(total - amount_paid), 0) as total
            FROM invoices
            WHERE user_id = ? AND payment_status IN ('unpaid', 'partial') AND due_date < ?
        """, (user_id, today))
        overdue = cursor.fetchone()
        overdue_count = overdue["count"]
        overdue_total = overdue["total"]

    # Format monthly revenue
    monthly_revenue = [
        {"month": month, "revenue": data["revenue"], "invoice_count": data["invoice_count"]}
        for month, data in sorted(monthly_data.items())
    ]

    # Format client revenue (top 10)
    revenue_by_client = [
        {"client_id": data["client_id"] or "", "client_name": name, "total_revenue": data["total"]}
        for name, data in sorted(client_data.items(), key=lambda x: x[1]["total"], reverse=True)[:10]
    ]

    # Calculate collection rate
    collection_rate = round((total_collected / total_revenue * 100), 1) if total_revenue > 0 else 0

    # Calculate month-over-month growth
    mom_growth = 0
    if len(monthly_revenue) >= 2:
        last_month = monthly_revenue[-1]["revenue"]
        prev_month = monthly_revenue[-2]["revenue"]
        if prev_month > 0:
            mom_growth = round((last_month - prev_month) / prev_month * 100, 1)

    return {
        "total_revenue": total_revenue,
        "total_collected": total_collected,
        "total_outstanding": total_outstanding,
        "collection_rate": collection_rate,
        "overdue_count": overdue_count,
        "overdue_total": overdue_total,
        "mom_growth": mom_growth,
        "monthly_revenue": monthly_revenue,
        "revenue_by_client": revenue_by_client,
    }


# =============================================================================
# TREND ANALYSIS ENDPOINT
# =============================================================================

@accounting_router.get("/trends", response_model=Optional[TrendAnalysisResponse])
async def get_trend_analysis(
    period_months: int = 12,
    force_refresh: bool = False,
    current_user: Dict = Depends(get_current_user)
):
    """
    Get trend analysis of revenue.
    
    Persistence logic:
    - Stores the latest analysis in the database per user.
    - If force_refresh=False (default), returns the stored report if available.
    - If no report exists and force_refresh=False, returns null (does NOT auto-generate).
    - If force_refresh=True, generates a new one and saves it (overwrite).
    """
    user_id = current_user["user_id"]
    
    # 1. Check for existing report if not forcing refresh
    if not force_refresh:
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM trend_reports WHERE user_id = ?
            """, (user_id,))
            row = cursor.fetchone()
            
            if row:
                logger.info(f"Returning cached trend report for user {user_id}")
                # Parse metrics json
                try:
                    metrics = json.loads(row["metrics_json"])
                    
                    # Reconstruct objects from JSON data
                    monthly_revenue = [MonthlyRevenue(**m) for m in metrics.get("monthly_revenue", [])]
                    revenue_by_client = [ClientRevenue(**c) for c in metrics.get("revenue_by_client", [])]
                    
                    return TrendAnalysisResponse(
                        monthly_revenue=monthly_revenue,
                        revenue_by_client=revenue_by_client,
                        total_revenue=metrics.get("total_revenue", 0),
                        total_collected=metrics.get("total_collected", 0),
                        total_outstanding=metrics.get("total_outstanding", 0),
                        month_over_month_growth=metrics.get("mom_growth"),
                        narrative=row["narrative"],
                        period_start=row["period_start"],
                        period_end=row["period_end"],
                        generated_at=row["generated_at"],
                    )
                except Exception as e:
                    logger.error(f"Failed to parse cached trend report: {e}")
                    # If parse fails, treat as not found
            
            # If we get here, either no row found or parse failed.
            # AND force_refresh is False. So we return None.
            return None
    
    # 2. Generate new report
    now = datetime.now(timezone.utc)
    period_start = (now - timedelta(days=period_months * 30)).strftime("%Y-%m-%d")
    period_end = now.strftime("%Y-%m-%d")

    monthly_data = {}
    client_data = {}
    total_revenue = 0.0
    total_collected = 0.0
    total_outstanding = 0.0

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get all invoices in period
        # Use COALESCE to prefer invoice's stored client_name, then fall back to joined clients table
        cursor.execute("""
            SELECT i.*, COALESCE(i.client_name, c.client_name) as resolved_client_name
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.client_id
            WHERE i.user_id = ? AND i.invoice_date >= ?
            ORDER BY i.invoice_date
        """, (user_id, period_start))

        for row in cursor.fetchall():
            # Monthly aggregation
            month = row["invoice_date"][:7] if row["invoice_date"] else "Unknown"
            if month not in monthly_data:
                monthly_data[month] = {"revenue": 0, "invoice_count": 0, "paid_count": 0, "unpaid_count": 0}

            monthly_data[month]["revenue"] += row["total"]
            monthly_data[month]["invoice_count"] += 1
            if row["payment_status"] == "paid":
                monthly_data[month]["paid_count"] += 1
            else:
                monthly_data[month]["unpaid_count"] += 1

            # Client aggregation - use resolved client name from COALESCE
            client_name = row["resolved_client_name"] or "Unknown"
            
            if client_name not in client_data:
                client_data[client_name] = {"client_id": row["client_id"], "total": 0, "paid": 0, "unpaid": 0, "count": 0}

            client_data[client_name]["total"] += row["total"]
            client_data[client_name]["count"] += 1
            if row["payment_status"] == "paid":
                client_data[client_name]["paid"] += row["amount_paid"]
            else:
                client_data[client_name]["unpaid"] += row["total"] - row["amount_paid"]

            # Totals
            total_revenue += row["total"]
            total_collected += row["amount_paid"]
            total_outstanding += (row["total"] - row["amount_paid"])

    # Format monthly revenue
    monthly_revenue = [
        MonthlyRevenue(
            month=month,
            revenue=data["revenue"],
            invoice_count=data["invoice_count"],
            paid_count=data["paid_count"],
            unpaid_count=data["unpaid_count"],
        )
        for month, data in sorted(monthly_data.items())
    ]

    # Format client revenue
    revenue_by_client = [
        ClientRevenue(
            client_id=data["client_id"] or "",
            client_name=name,
            total_revenue=data["total"],
            paid=data["paid"],
            unpaid=data["unpaid"],
            invoice_count=data["count"],
        )
        for name, data in sorted(client_data.items(), key=lambda x: x[1]["total"], reverse=True)[:10]
    ]

    # Calculate month-over-month growth
    mom_growth = None
    if len(monthly_revenue) >= 2:
        last_month = monthly_revenue[-1].revenue
        prev_month = monthly_revenue[-2].revenue
        if prev_month > 0:
            mom_growth = round((last_month - prev_month) / prev_month * 100, 1)

    # Generate LLM narrative
    narrative_prompt = f"""Analyze these revenue trends for a New York solo law practice:

Period: {period_start} to {period_end}
Total Revenue: ${total_revenue:.2f}
Total Collected: ${total_collected:.2f}
Total Outstanding: ${total_outstanding:.2f}
Collection Rate: {(total_collected/total_revenue*100) if total_revenue > 0 else 0:.1f}%
Month-over-Month Growth: {mom_growth}%

Monthly breakdown:
{json.dumps([{"month": m.month, "revenue": m.revenue} for m in monthly_revenue], indent=2)}

Top clients by revenue:
{json.dumps([{"client": c.client_name, "revenue": c.total_revenue} for c in revenue_by_client[:5]], indent=2)}

Provide a brief (2-3 paragraph) professional analysis of these trends, including:
1. Overall revenue health
2. Collection efficiency
3. Client concentration
4. Recommendations if any"""

    narrative = await generate_with_llm(
        narrative_prompt,
        "You are a financial analyst for a law firm. Provide concise, actionable insights."
    )

    logger.info(f"Trend analysis generated for user {user_id}")
    
    # 3. Save to database (Upsert)
    metrics_json = json.dumps({
        "total_revenue": total_revenue,
        "total_collected": total_collected,
        "total_outstanding": total_outstanding,
        "mom_growth": mom_growth,
        "monthly_revenue": [m.dict() for m in monthly_revenue],
        "revenue_by_client": [c.dict() for c in revenue_by_client]
    })
    
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO trend_reports (user_id, generated_at, period_start, period_end, metrics_json, narrative)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            user_id, 
            now.isoformat(), 
            period_start, 
            period_end, 
            metrics_json, 
            narrative
        ))

    return TrendAnalysisResponse(
        monthly_revenue=monthly_revenue,
        revenue_by_client=revenue_by_client,
        total_revenue=total_revenue,
        total_collected=total_collected,
        total_outstanding=total_outstanding,
        month_over_month_growth=mom_growth,
        narrative=narrative,
        period_start=period_start,
        period_end=period_end,
        generated_at=now.isoformat(),
    )


# =============================================================================
# NOTIFICATION ENDPOINTS
# =============================================================================

@accounting_router.get("/notifications", response_model=NotificationListResponse)
async def list_notifications(current_user: Dict = Depends(get_current_user)):
    """
    List all notifications for the current user.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM notification_log WHERE user_id = ?
            ORDER BY delivered_at DESC LIMIT 50
        """, (user_id,))

        notifications = []
        unread_count = 0
        for row in cursor.fetchall():
            notifications.append(NotificationResponse(
                notification_id=row["notification_id"],
                user_id=row["user_id"],
                notification_type=row["notification_type"],
                content=row["content"],
                delivery_method=row["delivery_method"],
                email_text=row["email_text"],
                delivered_at=row["delivered_at"],
                read_at=row["read_at"],
            ))
            if not row["read_at"]:
                unread_count += 1

        return NotificationListResponse(
            notifications=notifications,
            unread_count=unread_count,
            total_count=len(notifications),
        )


@accounting_router.post("/notifications/{notification_id}/mark-read")
async def mark_notification_read(
    notification_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    Mark a notification as read.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE notification_log SET read_at = ?
            WHERE notification_id = ? AND user_id = ?
        """, (now, notification_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Notification not found")

    return {"status": "ok", "notification_id": notification_id}


# =============================================================================
# SCHEDULER ENDPOINTS
# =============================================================================

@accounting_router.get("/scheduler/status", response_model=SchedulerStatusResponse)
async def get_scheduler_status_endpoint(current_user: Dict = Depends(get_current_user)):
    """
    Get the current status of scheduler jobs.
    """
    user_id = current_user["user_id"]
    status = get_scheduler_status(user_id)

    jobs = [
        SchedulerJobStatus(
            job_name=job["job_name"],
            user_id=job["user_id"],
            last_run=job["last_run"],
            next_run=job["next_run"],
            interval_hours=job["interval_hours"],
            enabled=job["enabled"],
        )
        for job in status["jobs"]
    ]

    return SchedulerStatusResponse(
        jobs=jobs,
        current_time=status["current_time"],
    )


@accounting_router.post("/scheduler/check")
async def trigger_scheduler_check(current_user: Dict = Depends(get_current_user)):
    """
    Manually trigger a scheduler check.
    """
    user_id = current_user["user_id"]
    results = await check_and_run_scheduled_jobs(user_id)
    return {"jobs_run": len(results), "results": results}


# =============================================================================
# TAX CONFIGURATION ENDPOINTS
# =============================================================================

@accounting_router.get("/config/tax", response_model=TaxConfigResponse)
async def get_tax_config(current_user: Dict = Depends(get_current_user)):
    """
    Get the current tax configuration.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tax_config WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()

        if not row:
            # Initialize default config
            init_tax_config_for_user(user_id)
            return TaxConfigResponse(
                user_id=user_id,
                tax_rate=0.0,
                tax_name="Sales Tax",
                updated_at=datetime.now(timezone.utc).isoformat(),
            )

        return TaxConfigResponse(
            user_id=row["user_id"],
            tax_rate=row["tax_rate"],
            tax_name=row["tax_name"],
            updated_at=row["updated_at"],
        )


@accounting_router.put("/config/tax", response_model=TaxConfigResponse)
async def update_tax_config(
    config: TaxConfigUpdate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update the tax configuration.

    NOTE: If frontend tax config functionality needed, this API is exposed.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Check if config exists
        cursor.execute("SELECT id FROM tax_config WHERE user_id = ?", (user_id,))
        if cursor.fetchone():
            cursor.execute("""
                UPDATE tax_config SET tax_rate = ?, tax_name = ?, updated_at = ?
                WHERE user_id = ?
            """, (config.tax_rate, config.tax_name or "Sales Tax", now, user_id))
        else:
            cursor.execute("""
                INSERT INTO tax_config (user_id, tax_rate, tax_name, updated_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, config.tax_rate, config.tax_name or "Sales Tax", now))

    logger.info(f"Tax config updated for user {user_id}: {config.tax_rate}%")

    return TaxConfigResponse(
        user_id=user_id,
        tax_rate=config.tax_rate,
        tax_name=config.tax_name or "Sales Tax",
        updated_at=now,
    )


# =============================================================================
# FEE DISCLOSURE CONFIGURATION ENDPOINTS
# =============================================================================

@accounting_router.get("/config/fee-disclosure", response_model=FeeDisclosureConfigResponse)
async def get_fee_disclosure(current_user: Dict = Depends(get_current_user)):
    """
    Get the current fee disclosure configuration.

    Returns the NY Part 1215 fee disclosure text that appears on receipts.
    Default text is provided if no custom configuration exists.
    """
    user_id = current_user["user_id"]
    config = get_fee_disclosure_config(user_id)

    if config:
        return FeeDisclosureConfigResponse(
            user_id=user_id,
            disclosure_text=config["disclosure_text"],
            include_on_receipts=bool(config["include_on_receipts"]),
            updated_at=config.get("updated_at"),
        )
    else:
        # Return default
        return FeeDisclosureConfigResponse(
            user_id=user_id,
            disclosure_text=DEFAULT_NY_FEE_DISCLOSURE,
            include_on_receipts=True,
            updated_at=None,
        )


@accounting_router.put("/config/fee-disclosure", response_model=FeeDisclosureConfigResponse)
async def update_fee_disclosure(
    config: FeeDisclosureConfigUpdate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update the fee disclosure configuration.

    Allows lawyers to customize the NY Part 1215 fee disclosure text
    that appears on exported receipts, or disable it entirely.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    # Use provided text or default
    disclosure_text = config.disclosure_text if config.disclosure_text is not None else DEFAULT_NY_FEE_DISCLOSURE
    include_on_receipts = config.include_on_receipts if config.include_on_receipts is not None else True

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Check if config exists
        cursor.execute("SELECT id FROM fee_disclosure_config WHERE user_id = ?", (user_id,))
        if cursor.fetchone():
            cursor.execute("""
                UPDATE fee_disclosure_config
                SET disclosure_text = ?, include_on_receipts = ?, updated_at = ?
                WHERE user_id = ?
            """, (disclosure_text, 1 if include_on_receipts else 0, now, user_id))
        else:
            cursor.execute("""
                INSERT INTO fee_disclosure_config (user_id, disclosure_text, include_on_receipts, updated_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, disclosure_text, 1 if include_on_receipts else 0, now))

    logger.info(f"Fee disclosure config updated for user {user_id}")

    return FeeDisclosureConfigResponse(
        user_id=user_id,
        disclosure_text=disclosure_text,
        include_on_receipts=include_on_receipts,
        updated_at=now,
    )


# =============================================================================
# UNBILLED WORK DETECTION (v2.0.0)
# =============================================================================

def check_unbilled_work(user_id: int, case_id: str, invoice_hours: float, billing_type: str) -> Dict[str, Any]:
    """
    Check for unbilled work by comparing BHR hours with invoice hours.

    Design Decisions:
    - For FIXED billing: Show info only (don't warn)
    - For HOURLY billing with diff > 0.5hr: Show warning
    - Track BHR sessions linked to invoice

    Args:
        user_id: User ID
        case_id: Case ID
        invoice_hours: Total hours on the invoice
        billing_type: HOURLY or FIXED

    Returns:
        Dict with unbilled work information
    """
    # Get all billable reports for this case
    reports = get_billable_reports_for_case(user_id, case_id)

    bhr_total_hours = 0.0
    bhr_sessions = []

    for report in reports:
        try:
            bhr_total_hours += report.get("total_hours", 0) or 0
            bhr_sessions.append({
                "report_id": report.get("id"),
                "period_start": report.get("period_start"),
                "period_end": report.get("period_end"),
                "hours": report.get("total_hours"),
            })
        except:
            pass

    # Check for already-claimed hours
    already_claimed = 0.0
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT SUM(hours_claimed) as total
            FROM bhr_invoice_links
            WHERE user_id = ? AND bhr_activity_id IN (
                SELECT id FROM (SELECT ? as id)
            )
        """, (user_id, case_id))
        row = cursor.fetchone()
        if row and row["total"]:
            already_claimed = row["total"]

    difference = bhr_total_hours - invoice_hours - already_claimed

    # Determine warning level
    if billing_type == "FIXED":
        # Design Decision: Show info only for FIXED billing
        warning_level = "info"
        message = f"FYI: {bhr_total_hours:.1f} hours tracked in BHR for reference."
    elif difference > 0.5:
        warning_level = "warning"
        message = f"Potential unbilled work: {difference:.1f} hours difference between BHR ({bhr_total_hours:.1f}h) and invoice ({invoice_hours:.1f}h)."
    elif difference < -0.5:
        warning_level = "info"
        message = f"Invoice hours ({invoice_hours:.1f}h) exceed BHR tracked hours ({bhr_total_hours:.1f}h). Please verify."
    else:
        warning_level = "ok"
        message = "Hours reconciled."

    return {
        "bhr_hours": bhr_total_hours,
        "invoice_hours": invoice_hours,
        "already_claimed_hours": already_claimed,
        "difference": difference,
        "billing_type": billing_type,
        "warning_level": warning_level,
        "message": message,
        "bhr_sessions": bhr_sessions,
        "has_unbilled": warning_level == "warning" and difference > 0.5,
    }


def link_bhr_to_invoice(
    user_id: int,
    invoice_id: str,
    bhr_activity_ids: List[str],
    hours_claimed: float,
    override_previous: bool = False
) -> List[str]:
    """
    Link BHR activities/sessions to an invoice to track claimed hours.

    Args:
        user_id: User ID
        invoice_id: Invoice ID
        bhr_activity_ids: List of BHR activity/report IDs
        hours_claimed: Total hours being claimed
        override_previous: Allow re-claiming already-linked hours

    Returns:
        List of created link IDs
    """
    link_ids = []
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        hours_per_activity = hours_claimed / len(bhr_activity_ids) if bhr_activity_ids else 0

        for activity_id in bhr_activity_ids:
            # Check if already linked
            cursor.execute("""
                SELECT link_id FROM bhr_invoice_links
                WHERE bhr_activity_id = ? AND user_id = ?
            """, (activity_id, user_id))

            existing = cursor.fetchone()
            if existing and not override_previous:
                logger.warning(f"BHR activity {activity_id} already linked to an invoice")
                continue

            link_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO bhr_invoice_links
                (link_id, bhr_activity_id, invoice_id, user_id, hours_claimed, override_previous, linked_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (link_id, activity_id, invoice_id, user_id, hours_per_activity, 1 if override_previous else 0, now))

            link_ids.append(link_id)

    logger.info(f"Linked {len(link_ids)} BHR activities to invoice {invoice_id}")
    return link_ids


@accounting_router.get("/invoices/unbilled-check/{case_id}")
async def check_unbilled_work_endpoint(
    case_id: str,
    invoice_hours: float = 0.0,
    billing_type: str = "HOURLY",
    current_user: Dict = Depends(get_current_user)
):
    """
    Check for unbilled work for a case before invoice generation.

    Returns information about:
    - Total BHR hours tracked
    - Hours already claimed by other invoices
    - Difference from proposed invoice hours
    - Warning level and message
    """
    user_id = current_user["user_id"]

    result = check_unbilled_work(user_id, case_id, invoice_hours, billing_type)

    return {
        "case_id": case_id,
        "unbilled_info": result,
    }


@accounting_router.get("/invoices/closed-cases-without-invoices")
async def get_unbilled_closed_cases(
    current_user: Dict = Depends(get_current_user)
):
    """
    Get all closed cases that don't have invoices yet.

    Used for unbilled work detection - suggests cases that may need invoicing.
    """
    user_id = current_user["user_id"]

    unbilled = get_closed_cases_without_invoices(user_id)

    # Enhance with hours info
    for case in unbilled:
        reports = get_billable_reports_for_case(user_id, case["case_id"])
        total_hours = sum(r.get("total_hours", 0) or 0 for r in reports)
        case["total_bhr_hours"] = total_hours
        case["has_billable_work"] = total_hours > 0

    return {
        "closed_cases_without_invoices": unbilled,
        "total_count": len(unbilled),
        "with_billable_work": sum(1 for c in unbilled if c["has_billable_work"]),
    }


# =============================================================================
# EMAIL QUEUE ENDPOINTS (v2.0.0)
# =============================================================================

@accounting_router.get("/email/queue")
async def get_email_queue(
    status: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """
    Get the email queue for the current user.

    Optional filter by status: pending, approved, sent, cancelled
    """
    from email_service import EmailQueueManager

    user_id = current_user["user_id"]

    if status == "pending":
        emails = EmailQueueManager.get_pending_emails(user_id)
    else:
        # Get all emails
        with get_accounting_db() as conn:
            cursor = conn.cursor()
            query = "SELECT * FROM email_queue WHERE user_id = ?"
            params = [user_id]
            if status:
                query += " AND status = ?"
                params.append(status)
            query += " ORDER BY created_at DESC LIMIT 100"
            cursor.execute(query, params)
            emails = [dict(row) for row in cursor.fetchall()]

    return {
        "emails": emails,
        "count": len(emails),
    }


@accounting_router.post("/email/queue/{queue_id}/approve")
async def approve_email(
    queue_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """Approve an email for sending."""
    from email_service import EmailQueueManager

    user_id = current_user["user_id"]
    result = EmailQueueManager.approve_email(queue_id, user_id)

    if result.get("error"):
        raise HTTPException(status_code=400, detail=result["error"])

    return result


@accounting_router.post("/email/queue/{queue_id}/cancel")
async def cancel_email(
    queue_id: str,
    reason: str = "User cancelled",
    current_user: Dict = Depends(get_current_user)
):
    """Cancel a pending email."""
    from email_service import EmailQueueManager

    user_id = current_user["user_id"]
    result = EmailQueueManager.cancel_email(queue_id, user_id, reason)

    if result.get("error"):
        raise HTTPException(status_code=400, detail=result["error"])

    return result


@accounting_router.post("/email/queue/{queue_id}/send")
async def send_email(
    queue_id: str,
    force_mailto: bool = False,
    current_user: Dict = Depends(get_current_user)
):
    """
    Send an approved email.

    If SMTP is configured, sends via SMTP.
    Otherwise (or if force_mailto=True), returns a mailto: link.
    """
    from email_service import EmailSender

    user_id = current_user["user_id"]
    result = EmailSender.send_email(user_id, queue_id, force_mailto)

    return result


@accounting_router.get("/email/stats")
async def get_email_stats(
    current_user: Dict = Depends(get_current_user)
):
    """Get email queue statistics."""
    from email_service import get_email_queue_stats

    user_id = current_user["user_id"]
    return get_email_queue_stats(user_id)


# =============================================================================
# DOCUMENT GENERATION ENDPOINTS (v2.0.0)
# =============================================================================

@accounting_router.post("/documents/generate")
async def generate_document(
    document_type: str,
    client_id: str,
    matter_description: Optional[str] = None,
    fee_arrangement: Optional[str] = None,
    hourly_rate: Optional[float] = None,
    fixed_fee: Optional[float] = None,
    retainer_amount: Optional[float] = None,
    scope_of_work: Optional[str] = None,
    outcome_summary: Optional[str] = None,
    status_update: Optional[str] = None,
    next_steps: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """
    Generate a legal document.

    Supported document types:
    - engagement_letter
    - closing_letter
    - fee_agreement
    - status_update
    """
    from document_templates import (
        generate_engagement_letter,
        generate_closing_letter,
        generate_fee_agreement,
        generate_status_update_letter,
    )

    user_id = current_user["user_id"]

    # Get client info
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT client_name, email, street_address, city, state, zip_code
            FROM clients WHERE client_id = ? AND user_id = ?
        """, (client_id, user_id))
        client = cursor.fetchone()

    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    client_name = client["client_name"]
    client_address = f"{client['street_address'] or ''}\n{client['city'] or ''}, {client['state'] or ''} {client['zip_code'] or ''}".strip()

    # Get lawyer info (placeholder - would come from user profile)
    lawyer_name = current_user.get("username", "Attorney")
    firm_name = f"Law Office of {lawyer_name}"
    firm_address = "123 Legal Street\nNew York, NY 10001"

    # Generate based on type
    if document_type == "engagement_letter":
        result = generate_engagement_letter(
            client_name=client_name,
            client_address=client_address,
            lawyer_name=lawyer_name,
            firm_name=firm_name,
            firm_address=firm_address,
            matter_description=matter_description or "Legal Services",
            fee_arrangement=fee_arrangement or "hourly",
            hourly_rate=hourly_rate,
            fixed_fee=fixed_fee,
            retainer_amount=retainer_amount,
            scope_of_work=scope_of_work,
        )
    elif document_type == "closing_letter":
        result = generate_closing_letter(
            client_name=client_name,
            client_address=client_address,
            lawyer_name=lawyer_name,
            firm_name=firm_name,
            firm_address=firm_address,
            matter_description=matter_description or "Legal Matter",
            outcome_summary=outcome_summary or "Matter concluded successfully.",
        )
    elif document_type == "fee_agreement":
        result = generate_fee_agreement(
            client_name=client_name,
            lawyer_name=lawyer_name,
            firm_name=firm_name,
            matter_description=matter_description or "Legal Services",
            fee_type=fee_arrangement or "hourly",
            hourly_rate=hourly_rate,
            fixed_fee=fixed_fee,
            retainer_amount=retainer_amount,
        )
    elif document_type == "status_update":
        result = generate_status_update_letter(
            client_name=client_name,
            client_address=client_address,
            lawyer_name=lawyer_name,
            firm_name=firm_name,
            firm_address=firm_address,
            matter_description=matter_description or "Legal Matter",
            status_update=status_update or "Work is progressing.",
            next_steps=next_steps or "We will continue to monitor.",
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown document type: {document_type}")

    return {
        "document_type": document_type,
        "client_name": client_name,
        "title": result["title"],
        "content": result["content"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@accounting_router.get("/documents/templates")
async def list_document_templates():
    """List available document templates."""
    from document_templates import get_available_templates

    return {"templates": get_available_templates()}


# =============================================================================
# INITIALIZATION
# =============================================================================

def init_accounting_system():
    """
    Initialize the accounting system.
    Call this on application startup.
    """
    init_accounting_database()
    logger.info("Accounting system initialized")


# Initialize on import
init_accounting_system()


# =============================================================================
# MAIN (For standalone testing)
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    from fastapi import FastAPI

    app = FastAPI(title="BHR Receipt Agent - Accounting API")
    
    # Register middleware on the main app (middleware cannot be added to APIRouter)
    app.middleware("http")(scheduler_middleware)
    
    app.include_router(accounting_router)

    @app.get("/")
    async def root():
        return {"message": "BHR Receipt Agent - Accounting API", "version": "1.0.0"}

    uvicorn.run(app, host="0.0.0.0", port=8001)
