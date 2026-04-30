"""
crm_router.py - FastAPI Router for CRM (Client Relationship Management)
=========================================================================
Separate CRM module for client-related functionality.

Provides endpoints for:
- Client management (CRUD)
- Communication (send reminders, thank you)
- Client-only approval flow

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException, Depends

# Import shared components from accounting system
from accounting_db import get_accounting_db
from accounting_models import (
    ClientCreate, ClientUpdate, ClientResponse,
    PendingApprovalResponse, ApprovalActionRequest, ApprovalListResponse,
    # Retainer models
    RetainerCreate, RetainerUpdate, RetainerResponse,
    ApplyRetainerRequest, ApplyRetainerResponse,
    # Contact history models
    ContactHistoryCreate, ContactHistoryUpdate, ContactHistoryResponse,
    ContactHistoryListResponse, FollowUpListResponse,
)
from accounting_chromadb import store_client_record
from bhr_router import get_current_user

# Import health score and communication modules
from health_score_calculator import (
    calculate_client_health_score,
    calculate_all_client_health_scores,
    get_health_alerts,
    get_dormant_clients,
    get_client_health_score,
)
from communication_service import (
    get_all_communication_suggestions,
    get_clients_needing_checkin,
    get_upcoming_birthdays,
    get_dormant_clients_for_reengagement,
    queue_checkin_email_for_client,
    queue_birthday_email_for_client,
)
from accounting_models import (
    HealthScoreResponse,
    HealthAlertResponse,
    CommunicationSuggestion,
)

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("CRMRouter")

# =============================================================================
# ROUTER SETUP
# =============================================================================

crm_router = APIRouter(prefix="/crm", tags=["CRM"])


# =============================================================================
# CLIENT ENDPOINTS
# =============================================================================

@crm_router.post("/clients", response_model=PendingApprovalResponse)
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

    # Build proposed data (including address fields)
    proposed = {
        "client_id": client_id,
        "user_id": user_id,
        "client_name": client_data.client_name,
        "email": client_data.email,
        "phone": client_data.phone,
        "intake_date": client_data.intake_date or now[:10],
        "work_type": client_data.work_type,
        "payment_terms_days": client_data.payment_terms_days,
        # Address fields
        "street_address": client_data.street_address,
        "city": client_data.city,
        "state": client_data.state,
        "zip_code": client_data.zip_code,
        "use_separate_billing_address": client_data.use_separate_billing_address,
        "billing_street_address": client_data.billing_street_address,
        "billing_city": client_data.billing_city,
        "billing_state": client_data.billing_state,
        "billing_zip_code": client_data.billing_zip_code,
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


@crm_router.get("/clients", response_model=List[ClientResponse])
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
                # Address fields
                street_address=row["street_address"],
                city=row["city"],
                state=row["state"],
                zip_code=row["zip_code"],
                use_separate_billing_address=bool(row["use_separate_billing_address"]) if row["use_separate_billing_address"] is not None else False,
                billing_street_address=row["billing_street_address"],
                billing_city=row["billing_city"],
                billing_state=row["billing_state"],
                billing_zip_code=row["billing_zip_code"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

        return clients


@crm_router.get("/clients/{client_id}", response_model=ClientResponse)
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
            # Address fields
            street_address=row["street_address"],
            city=row["city"],
            state=row["state"],
            zip_code=row["zip_code"],
            use_separate_billing_address=bool(row["use_separate_billing_address"]) if row["use_separate_billing_address"] is not None else False,
            billing_street_address=row["billing_street_address"],
            billing_city=row["billing_city"],
            billing_state=row["billing_state"],
            billing_zip_code=row["billing_zip_code"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@crm_router.put("/clients/{client_id}", response_model=PendingApprovalResponse)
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
    # Address fields
    if client_data.street_address is not None:
        proposed["street_address"] = client_data.street_address
    if client_data.city is not None:
        proposed["city"] = client_data.city
    if client_data.state is not None:
        proposed["state"] = client_data.state
    if client_data.zip_code is not None:
        proposed["zip_code"] = client_data.zip_code
    if client_data.use_separate_billing_address is not None:
        proposed["use_separate_billing_address"] = 1 if client_data.use_separate_billing_address else 0
    if client_data.billing_street_address is not None:
        proposed["billing_street_address"] = client_data.billing_street_address
    if client_data.billing_city is not None:
        proposed["billing_city"] = client_data.billing_city
    if client_data.billing_state is not None:
        proposed["billing_state"] = client_data.billing_state
    if client_data.billing_zip_code is not None:
        proposed["billing_zip_code"] = client_data.billing_zip_code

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


@crm_router.delete("/clients/{client_id}", response_model=PendingApprovalResponse)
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
# CLIENT-ONLY APPROVAL ENDPOINTS
# =============================================================================

@crm_router.get("/approvals", response_model=ApprovalListResponse)
async def list_client_approvals(current_user: Dict = Depends(get_current_user)):
    """
    List pending approvals for clients only.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        # Filter to clients only
        cursor.execute("""
            SELECT * FROM pending_approvals
            WHERE user_id = ? AND status = 'pending' AND target_table = 'clients'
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


@crm_router.post("/approvals/{approval_id}/approve")
async def approve_client_change(
    approval_id: str,
    action: ApprovalActionRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Approve a pending client change.

    Only processes client-related approvals.
    """
    if not action.confirm:
        raise HTTPException(status_code=400, detail="Approval must be confirmed (confirm=True)")

    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get pending approval - only clients
        cursor.execute("""
            SELECT * FROM pending_approvals
            WHERE approval_id = ? AND user_id = ? AND status = 'pending' AND target_table = 'clients'
        """, (approval_id, user_id))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Pending client approval not found")

        action_type = row["action_type"]
        target_id = row["target_id"]
        proposed_data = json.loads(row["proposed_data"])

        # Execute the approved action for clients
        if action_type == "CREATE":
            cursor.execute("""
                INSERT INTO clients
                (client_id, user_id, client_name, email, phone, intake_date, work_type, payment_terms_days,
                 street_address, city, state, zip_code, use_separate_billing_address,
                 billing_street_address, billing_city, billing_state, billing_zip_code,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                proposed_data["client_id"],
                proposed_data["user_id"],
                proposed_data["client_name"],
                proposed_data.get("email"),
                proposed_data.get("phone"),
                proposed_data.get("intake_date"),
                proposed_data.get("work_type"),
                proposed_data.get("payment_terms_days", 30),
                # Address fields
                proposed_data.get("street_address"),
                proposed_data.get("city"),
                proposed_data.get("state"),
                proposed_data.get("zip_code"),
                1 if proposed_data.get("use_separate_billing_address") else 0,
                proposed_data.get("billing_street_address"),
                proposed_data.get("billing_city"),
                proposed_data.get("billing_state"),
                proposed_data.get("billing_zip_code"),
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

        # Mark approval as approved
        cursor.execute("""
            UPDATE pending_approvals SET status = 'approved' WHERE approval_id = ?
        """, (approval_id,))

    logger.info(f"Client approval {approval_id} approved: {action_type}")

    return {"status": "approved", "approval_id": approval_id, "action_type": action_type, "target_table": "clients"}


@crm_router.post("/approvals/{approval_id}/reject")
async def reject_client_change(
    approval_id: str,
    action: ApprovalActionRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Reject a pending client change.
    """
    if not action.confirm:
        raise HTTPException(status_code=400, detail="Rejection must be confirmed (confirm=True)")

    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        # Only reject client approvals
        cursor.execute("""
            UPDATE pending_approvals SET status = 'rejected'
            WHERE approval_id = ? AND user_id = ? AND status = 'pending' AND target_table = 'clients'
        """, (approval_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending client approval not found")

    logger.info(f"Client approval {approval_id} rejected")

    return {"status": "rejected", "approval_id": approval_id}


# =============================================================================
# RETAINER ENDPOINTS
# =============================================================================

@crm_router.post("/clients/{client_id}/retainers", response_model=RetainerResponse)
async def create_retainer(
    client_id: str,
    retainer_data: RetainerCreate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Create a retainer agreement for a client.
    """
    user_id = current_user["user_id"]

    # Verify client exists
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT client_id FROM clients WHERE client_id = ? AND user_id = ?", (client_id, user_id))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Client not found")

    retainer_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO retainers
            (retainer_id, client_id, user_id, retainer_date, retainer_amount, retainer_reference,
             retainer_status, balance_remaining, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
        """, (
            retainer_id,
            client_id,
            user_id,
            retainer_data.retainer_date,
            retainer_data.retainer_amount,
            retainer_data.retainer_reference,
            retainer_data.retainer_amount,  # balance_remaining starts as full amount
            retainer_data.notes,
            now,
            now,
        ))

    logger.info(f"Retainer created: {retainer_id} for client {client_id}")

    return RetainerResponse(
        retainer_id=retainer_id,
        client_id=client_id,
        user_id=user_id,
        retainer_date=retainer_data.retainer_date,
        retainer_amount=retainer_data.retainer_amount,
        retainer_reference=retainer_data.retainer_reference,
        retainer_status="active",
        balance_remaining=retainer_data.retainer_amount,
        notes=retainer_data.notes,
        created_at=now,
        updated_at=now,
    )


@crm_router.get("/clients/{client_id}/retainers", response_model=List[RetainerResponse])
async def list_client_retainers(
    client_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    List all retainers for a client.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM retainers WHERE client_id = ? AND user_id = ?
            ORDER BY created_at DESC
        """, (client_id, user_id))

        retainers = []
        for row in cursor.fetchall():
            retainers.append(RetainerResponse(
                retainer_id=row["retainer_id"],
                client_id=row["client_id"],
                user_id=row["user_id"],
                retainer_date=row["retainer_date"],
                retainer_amount=row["retainer_amount"],
                retainer_reference=row["retainer_reference"],
                retainer_status=row["retainer_status"],
                balance_remaining=row["balance_remaining"] or 0.0,
                notes=row["notes"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

        return retainers


@crm_router.post("/retainers/{retainer_id}/apply", response_model=ApplyRetainerResponse)
async def apply_retainer_to_invoice(
    retainer_id: str,
    request: ApplyRetainerRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Apply retainer funds to an invoice.

    Atomically updates retainer balance and invoice amount_paid.
    """
    if not request.confirm:
        raise HTTPException(status_code=400, detail="Must confirm with confirm=True")

    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Get retainer
        cursor.execute("""
            SELECT * FROM retainers WHERE retainer_id = ? AND user_id = ?
        """, (retainer_id, user_id))
        retainer = cursor.fetchone()
        if not retainer:
            raise HTTPException(status_code=404, detail="Retainer not found")

        if retainer["retainer_status"] == "depleted":
            raise HTTPException(status_code=400, detail="Retainer is depleted")

        balance = retainer["balance_remaining"] or 0.0
        if balance <= 0:
            raise HTTPException(status_code=400, detail="Retainer has no remaining balance")

        # Get invoice
        cursor.execute("""
            SELECT * FROM invoices WHERE invoice_id = ? AND user_id = ?
        """, (request.invoice_id, user_id))
        invoice = cursor.fetchone()
        if not invoice:
            raise HTTPException(status_code=404, detail="Invoice not found")

        invoice_balance = invoice["total"] - invoice["amount_paid"]
        if invoice_balance <= 0:
            raise HTTPException(status_code=400, detail="Invoice is already fully paid")

        # Determine amount to apply
        amount_to_apply = request.amount if request.amount else min(balance, invoice_balance)
        if amount_to_apply > balance:
            raise HTTPException(status_code=400, detail=f"Amount exceeds retainer balance (${balance:.2f})")
        if amount_to_apply > invoice_balance:
            amount_to_apply = invoice_balance

        # Apply payment
        new_retainer_balance = balance - amount_to_apply
        new_invoice_paid = invoice["amount_paid"] + amount_to_apply
        new_invoice_balance = invoice["total"] - new_invoice_paid

        # Update retainer
        new_status = "depleted" if new_retainer_balance <= 0 else retainer["retainer_status"]
        cursor.execute("""
            UPDATE retainers SET balance_remaining = ?, retainer_status = ?, updated_at = ?
            WHERE retainer_id = ?
        """, (new_retainer_balance, new_status, now, retainer_id))

        # Update invoice
        new_payment_status = "paid" if new_invoice_balance <= 0 else "partial"
        cursor.execute("""
            UPDATE invoices SET amount_paid = ?, payment_status = ?, updated_at = ?
            WHERE invoice_id = ?
        """, (new_invoice_paid, new_payment_status, now, request.invoice_id))

        # Create link record
        link_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO retainer_invoice_links (link_id, retainer_id, invoice_id, amount_applied, applied_at)
            VALUES (?, ?, ?, ?, ?)
        """, (link_id, retainer_id, request.invoice_id, amount_to_apply, now))

        # Create payment log entry
        payment_log_id = str(uuid.uuid4())
        cursor.execute("""
            INSERT INTO payment_log (log_id, invoice_id, user_id, action, amount, previous_status, new_status, timestamp, notes)
            VALUES (?, ?, ?, 'PAYMENT_RECEIVED', ?, ?, ?, ?, ?)
        """, (payment_log_id, request.invoice_id, user_id, amount_to_apply,
              invoice["payment_status"], new_payment_status, now, f"Applied from retainer {retainer_id}"))

    logger.info(f"Applied ${amount_to_apply:.2f} from retainer {retainer_id} to invoice {request.invoice_id}")

    return ApplyRetainerResponse(
        retainer_id=retainer_id,
        invoice_id=request.invoice_id,
        amount_applied=amount_to_apply,
        retainer_balance_remaining=new_retainer_balance,
        invoice_balance_remaining=new_invoice_balance,
        retainer_status=new_status,
    )


@crm_router.put("/retainers/{retainer_id}/status")
async def update_retainer_status(
    retainer_id: str,
    status: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update retainer status (e.g., mark as expired).
    """
    user_id = current_user["user_id"]
    valid_statuses = ["active", "expired", "depleted", "none"]

    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")

    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE retainers SET retainer_status = ?, updated_at = ?
            WHERE retainer_id = ? AND user_id = ?
        """, (status, now, retainer_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Retainer not found")

    return {"retainer_id": retainer_id, "status": status, "updated_at": now}


# =============================================================================
# CONTACT HISTORY ENDPOINTS
# =============================================================================

@crm_router.post("/clients/{client_id}/contacts", response_model=ContactHistoryResponse)
async def add_contact_history(
    client_id: str,
    contact_data: ContactHistoryCreate,
    current_user: Dict = Depends(get_current_user)
):
    """
    Log a communication with a client.
    """
    user_id = current_user["user_id"]

    # Verify client exists
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT client_id FROM clients WHERE client_id = ? AND user_id = ?", (client_id, user_id))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Client not found")

    contact_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    tags_json = json.dumps(contact_data.tags) if contact_data.tags else None

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO contact_history
            (contact_id, client_id, user_id, contact_type, contact_date, subject, notes, tags,
             follow_up_date, follow_up_completed, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """, (
            contact_id,
            client_id,
            user_id,
            contact_data.contact_type.value,
            contact_data.contact_date,
            contact_data.subject,
            contact_data.notes,
            tags_json,
            contact_data.follow_up_date,
            now,
            now,
        ))

    logger.info(f"Contact history added: {contact_id} for client {client_id}")

    return ContactHistoryResponse(
        contact_id=contact_id,
        client_id=client_id,
        user_id=user_id,
        contact_type=contact_data.contact_type.value,
        contact_date=contact_data.contact_date,
        subject=contact_data.subject,
        notes=contact_data.notes,
        tags=contact_data.tags,
        follow_up_date=contact_data.follow_up_date,
        follow_up_completed=False,
        created_at=now,
        updated_at=now,
    )


@crm_router.get("/clients/{client_id}/contacts", response_model=ContactHistoryListResponse)
async def list_contact_history(
    client_id: str,
    contact_type: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """
    List contact history for a client with optional filters.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        query = "SELECT * FROM contact_history WHERE client_id = ? AND user_id = ?"
        params = [client_id, user_id]

        if contact_type:
            query += " AND contact_type = ?"
            params.append(contact_type)
        if start_date:
            query += " AND contact_date >= ?"
            params.append(start_date)
        if end_date:
            query += " AND contact_date <= ?"
            params.append(end_date)

        query += " ORDER BY contact_date DESC"
        cursor.execute(query, params)

        contacts = []
        for row in cursor.fetchall():
            tags = json.loads(row["tags"]) if row["tags"] else None
            contacts.append(ContactHistoryResponse(
                contact_id=row["contact_id"],
                client_id=row["client_id"],
                user_id=row["user_id"],
                contact_type=row["contact_type"],
                contact_date=row["contact_date"],
                subject=row["subject"],
                notes=row["notes"],
                tags=tags,
                follow_up_date=row["follow_up_date"],
                follow_up_completed=bool(row["follow_up_completed"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

        return ContactHistoryListResponse(
            contacts=contacts,
            total_count=len(contacts),
        )


@crm_router.get("/contacts/follow-ups", response_model=FollowUpListResponse)
async def list_pending_follow_ups(current_user: Dict = Depends(get_current_user)):
    """
    List all pending follow-ups across all clients.
    """
    user_id = current_user["user_id"]

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM contact_history
            WHERE user_id = ? AND follow_up_date IS NOT NULL AND follow_up_completed = 0
            ORDER BY follow_up_date ASC
        """, (user_id,))

        follow_ups = []
        for row in cursor.fetchall():
            tags = json.loads(row["tags"]) if row["tags"] else None
            follow_ups.append(ContactHistoryResponse(
                contact_id=row["contact_id"],
                client_id=row["client_id"],
                user_id=row["user_id"],
                contact_type=row["contact_type"],
                contact_date=row["contact_date"],
                subject=row["subject"],
                notes=row["notes"],
                tags=tags,
                follow_up_date=row["follow_up_date"],
                follow_up_completed=bool(row["follow_up_completed"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            ))

        return FollowUpListResponse(
            follow_ups=follow_ups,
            total_count=len(follow_ups),
        )


@crm_router.post("/contacts/{contact_id}/complete-follow-up")
async def complete_follow_up(
    contact_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    Mark a follow-up as completed.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE contact_history SET follow_up_completed = 1, updated_at = ?
            WHERE contact_id = ? AND user_id = ?
        """, (now, contact_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Contact history entry not found")

    return {"contact_id": contact_id, "follow_up_completed": True, "updated_at": now}


# =============================================================================
# CLIENT HEALTH SCORE ENDPOINTS
# =============================================================================

@crm_router.get("/clients/{client_id}/health", response_model=HealthScoreResponse)
async def get_client_health(client_id: str, current_user: Dict = Depends(get_current_user)):
    """
    Get health score for a specific client.

    Health score is calculated based on:
    - Days since last contact (30% weight)
    - Payment promptness (25% weight)
    - Outstanding balance (15% weight)
    - Engagement level (30% weight)

    Returns score 0-100 and individual factor scores.
    """
    user_id = current_user["user_id"]

    # Verify client exists
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT client_name FROM clients WHERE client_id = ? AND user_id = ?", (client_id, user_id))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Client not found")
        client_name = row["client_name"]

    # Get or calculate health score
    health_data = get_client_health_score(client_id, user_id)

    if health_data:
        return HealthScoreResponse(
            client_id=client_id,
            client_name=client_name,
            health_score=health_data["health_score"],
            factor_contact_days=health_data["factor_contact_days"],
            factor_payment_prompt=health_data["factor_payment_prompt"],
            factor_outstanding=health_data["factor_outstanding"],
            factor_engagement=health_data["factor_engagement"],
            calculated_at=health_data["calculated_at"],
            status="healthy" if health_data["health_score"] >= 70 else "warning" if health_data["health_score"] >= 50 else "at_risk",
        )

    # Calculate if not stored
    score_data = calculate_client_health_score(client_id, user_id)

    if score_data.get("skipped"):
        return HealthScoreResponse(
            client_id=client_id,
            client_name=client_name,
            health_score=None,
            factor_contact_days=None,
            factor_payment_prompt=None,
            factor_outstanding=None,
            factor_engagement=None,
            calculated_at=None,
            status="new_client",
            message=score_data.get("reason", "Client has no invoices yet"),
        )

    return HealthScoreResponse(
        client_id=client_id,
        client_name=client_name,
        health_score=score_data["health_score"],
        factor_contact_days=score_data["factor_contact_days"],
        factor_payment_prompt=score_data["factor_payment_prompt"],
        factor_outstanding=score_data["factor_outstanding"],
        factor_engagement=score_data["factor_engagement"],
        calculated_at=score_data.get("calculated_at"),
        status="healthy" if score_data["health_score"] >= 70 else "warning" if score_data["health_score"] >= 50 else "at_risk",
    )


@crm_router.get("/health/alerts", response_model=List[HealthAlertResponse])
async def list_health_alerts(
    threshold: int = 50,
    current_user: Dict = Depends(get_current_user)
):
    """
    List clients with health scores below threshold.

    Default threshold is 50 (at-risk clients).
    Returns clients sorted by health score ascending (worst first).
    """
    user_id = current_user["user_id"]

    alerts = get_health_alerts(user_id, threshold)

    result = []
    for alert in alerts:
        result.append(HealthAlertResponse(
            client_id=alert["client_id"],
            client_name=alert["client_name"],
            health_score=alert["health_score"],
            primary_concern=alert.get("primary_concern", "Low overall health score"),
            last_contact=alert.get("last_contact"),
            outstanding_balance=alert.get("outstanding_balance", 0.0),
            suggested_action=alert.get("suggested_action", "Schedule a check-in call"),
        ))

    return result


@crm_router.post("/health/recalculate")
async def recalculate_all_health_scores(current_user: Dict = Depends(get_current_user)):
    """
    Recalculate health scores for all clients.

    This is typically run by a scheduler daily but can be triggered manually.
    Returns summary of calculations.
    """
    user_id = current_user["user_id"]

    result = calculate_all_client_health_scores(user_id)

    logger.info(f"Recalculated health scores: {result['calculated']} clients, {result['skipped']} skipped")

    return {
        "status": "completed",
        "clients_calculated": result["calculated"],
        "clients_skipped": result["skipped"],
        "alerts_generated": result.get("alerts", 0),
    }


@crm_router.get("/health/dormant")
async def list_dormant_clients(
    days_threshold: int = 90,
    current_user: Dict = Depends(get_current_user)
):
    """
    List dormant clients (no activity in X days).

    Default threshold is 90 days.
    These are candidates for re-engagement outreach.
    """
    user_id = current_user["user_id"]

    dormant = get_dormant_clients(user_id, days_threshold)

    return {
        "count": len(dormant),
        "threshold_days": days_threshold,
        "clients": dormant,
    }


# =============================================================================
# COMMUNICATION SUGGESTION ENDPOINTS
# =============================================================================

@crm_router.get("/communications/suggestions")
async def get_communication_suggestions(
    lawyer_name: str = "Attorney",
    current_user: Dict = Depends(get_current_user)
):
    """
    Get all communication suggestions for proactive client outreach.

    Returns categorized suggestions:
    - Active clients needing check-in (30+ days no contact)
    - Upcoming birthdays (within 7 days)
    - Upcoming holidays
    - Dormant clients for re-engagement

    Each suggestion includes a draft email that requires approval before sending.
    """
    user_id = current_user["user_id"]

    suggestions = get_all_communication_suggestions(user_id, lawyer_name)

    return suggestions


@crm_router.get("/communications/checkin-needed")
async def list_clients_needing_checkin(
    days_threshold: int = 30,
    current_user: Dict = Depends(get_current_user)
):
    """
    List active clients who haven't been contacted recently.

    Default threshold is 30 days.
    Only includes clients with open matters/invoices.
    """
    user_id = current_user["user_id"]

    clients = get_clients_needing_checkin(user_id, days_threshold)

    return {
        "count": len(clients),
        "threshold_days": days_threshold,
        "clients": clients,
    }


@crm_router.get("/communications/birthdays")
async def list_upcoming_birthdays(
    days_ahead: int = 7,
    current_user: Dict = Depends(get_current_user)
):
    """
    List clients with upcoming birthdays.

    Default lookahead is 7 days.
    Only includes clients with date_of_birth set and email_opt_out = false.
    """
    user_id = current_user["user_id"]

    birthdays = get_upcoming_birthdays(user_id, days_ahead)

    return {
        "count": len(birthdays),
        "days_ahead": days_ahead,
        "clients": birthdays,
    }


@crm_router.post("/communications/queue-checkin/{client_id}")
async def queue_checkin_email(
    client_id: str,
    lawyer_name: str = "Attorney",
    current_user: Dict = Depends(get_current_user)
):
    """
    Queue a check-in email for a specific client.

    The email will be added to the email queue and require approval
    before being sent.
    """
    user_id = current_user["user_id"]

    # Get client info
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT client_name, email FROM clients
            WHERE client_id = ? AND user_id = ? AND email_opt_out = 0
        """, (client_id, user_id))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Client not found or opted out of emails")

        if not row["email"]:
            raise HTTPException(status_code=400, detail="Client has no email address")

    result = queue_checkin_email_for_client(
        user_id=user_id,
        client_id=client_id,
        client_name=row["client_name"],
        client_email=row["email"],
        lawyer_name=lawyer_name,
    )

    return result


@crm_router.post("/communications/queue-birthday/{client_id}")
async def queue_birthday_email(
    client_id: str,
    lawyer_name: str = "Attorney",
    current_user: Dict = Depends(get_current_user)
):
    """
    Queue a birthday email for a specific client.

    The email will be added to the email queue and require approval
    before being sent.
    """
    user_id = current_user["user_id"]

    # Get client info
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT client_name, email FROM clients
            WHERE client_id = ? AND user_id = ? AND email_opt_out = 0
        """, (client_id, user_id))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Client not found or opted out of emails")

        if not row["email"]:
            raise HTTPException(status_code=400, detail="Client has no email address")

    result = queue_birthday_email_for_client(
        user_id=user_id,
        client_id=client_id,
        client_name=row["client_name"],
        client_email=row["email"],
        lawyer_name=lawyer_name,
    )

    return result


@crm_router.put("/clients/{client_id}/email-opt-out")
async def update_email_opt_out(
    client_id: str,
    opt_out: bool,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update client's email opt-out preference.

    When opt_out is True, client will not receive relationship emails
    (birthday, holiday, check-in). Payment reminders are unaffected.
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE clients SET email_opt_out = ?, updated_at = ?
            WHERE client_id = ? AND user_id = ?
        """, (1 if opt_out else 0, now, client_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Client not found")

    return {"client_id": client_id, "email_opt_out": opt_out, "updated_at": now}


@crm_router.put("/clients/{client_id}/date-of-birth")
async def update_client_birthday(
    client_id: str,
    date_of_birth: str,
    current_user: Dict = Depends(get_current_user)
):
    """
    Update client's date of birth for birthday emails.

    Accepts formats: YYYY-MM-DD or MM-DD (year optional).
    """
    user_id = current_user["user_id"]
    now = datetime.now(timezone.utc).isoformat()

    # Validate date format
    try:
        if len(date_of_birth) == 10:
            datetime.strptime(date_of_birth, "%Y-%m-%d")
        elif len(date_of_birth) == 5:
            datetime.strptime(date_of_birth, "%m-%d")
        else:
            raise ValueError("Invalid format")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD or MM-DD")

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE clients SET date_of_birth = ?, updated_at = ?
            WHERE client_id = ? AND user_id = ?
        """, (date_of_birth, now, client_id, user_id))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Client not found")

    return {"client_id": client_id, "date_of_birth": date_of_birth, "updated_at": now}
