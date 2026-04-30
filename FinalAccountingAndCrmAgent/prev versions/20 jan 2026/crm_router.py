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
)
from accounting_chromadb import store_client_record
from bhr_router import get_current_user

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
