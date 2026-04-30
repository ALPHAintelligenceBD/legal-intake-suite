"""
voice_command_router.py - Voice Command API Router
===================================================
FastAPI router for handling voice commands in the accounting/CRM system.

Endpoints:
- POST /voice/command - Process a voice command (text or audio)
- POST /voice/confirm - Confirm a low-confidence command
- POST /voice/disambiguate - Select from disambiguation options
- GET /voice/history - Get voice command history

Design Decisions:
- Confidence threshold: 70% (ask for confirmation below)
- Financial operations require pending approval
- Show disambiguation list for multiple matches

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import os
import uuid
import json
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from accounting_db import get_accounting_db
from voice_intent_parser import (
    parse_intent_with_llm,
    parse_intent_fallback,
    find_matching_clients,
    find_matching_cases,
    create_disambiguation_response,
    check_confidence_threshold,
    intent_requires_approval,
    CONFIDENCE_THRESHOLD,
)

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("VoiceCommandRouter")

# Router setup
voice_router = APIRouter(prefix="/voice", tags=["Voice Commands"])


# =============================================================================
# PYDANTIC MODELS
# =============================================================================

class VoiceCommandRequest(BaseModel):
    """Request model for processing a voice command."""
    text: str
    user_id: int
    session_id: Optional[str] = None


class VoiceConfirmRequest(BaseModel):
    """Request model for confirming a low-confidence command."""
    log_id: str
    user_id: int
    confirmed: bool


class DisambiguateRequest(BaseModel):
    """Request model for selecting from disambiguation options."""
    log_id: str
    user_id: int
    selected_index: int


class VoiceCommandResponse(BaseModel):
    """Response model for voice commands."""
    success: bool
    log_id: str
    intent: str
    confidence: float
    requires_confirmation: bool = False
    confirmation_message: Optional[str] = None
    requires_disambiguation: bool = False
    disambiguation_options: Optional[List[Dict]] = None
    requires_approval: bool = False
    approval_id: Optional[str] = None
    result: Optional[Dict] = None
    message: Optional[str] = None
    error: Optional[str] = None


# =============================================================================
# VOICE COMMAND LOGGING
# =============================================================================

def log_voice_command(
    user_id: int,
    transcription: str,
    confidence: float,
    intent_type: str,
    entities: Dict[str, Any],
    action_taken: str,
    requires_approval: bool = False,
    approval_id: Optional[str] = None,
) -> str:
    """
    Log a voice command to the database for audit trail.

    Args:
        user_id: User ID
        transcription: The transcribed text
        confidence: Confidence score
        intent_type: Detected intent
        entities: Extracted entities
        action_taken: What action was taken
        requires_approval: Whether pending approval was created
        approval_id: The approval ID if created

    Returns:
        str: Log ID
    """
    log_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO voice_command_log
            (log_id, user_id, transcription, confidence, intent_type, entities,
             action_taken, requires_approval, approval_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            log_id, user_id, transcription, confidence, intent_type,
            json.dumps(entities), action_taken, 1 if requires_approval else 0,
            approval_id, now
        ))

    return log_id


def get_voice_command_log(log_id: str, user_id: int) -> Optional[Dict[str, Any]]:
    """
    Get a voice command log entry.

    Args:
        log_id: Log ID
        user_id: User ID

    Returns:
        Log entry or None
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM voice_command_log
            WHERE log_id = ? AND user_id = ?
        """, (log_id, user_id))

        row = cursor.fetchone()
        if row:
            return dict(row)
        return None


# =============================================================================
# INTENT HANDLERS
# =============================================================================

async def handle_generate_invoice(
    user_id: int,
    entities: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Handle the generate_invoice intent.
    Creates a pending approval for invoice generation.

    Args:
        user_id: User ID
        entities: Extracted entities (client_name, case_name, amount)

    Returns:
        Dict with result or disambiguation needed
    """
    client_name = entities.get("client_name")
    case_name = entities.get("case_name")

    # Find matching client
    if client_name:
        matches = find_matching_clients(client_name, user_id)
        disambig = create_disambiguation_response(matches, "client", client_name)

        if disambig.get("requires_disambiguation"):
            return {"requires_disambiguation": True, "disambiguation": disambig}

        if disambig.get("no_matches"):
            return {"error": disambig["message"]}

        client_data = disambig.get("match", {})
    else:
        return {"error": "Please specify a client name for the invoice"}

    # Create pending approval for invoice generation
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    proposed_data = {
        "action": "generate_invoice",
        "client_id": client_data.get("client_id"),
        "client_name": client_data.get("client_name"),
        "case_name": case_name,
        "amount": entities.get("amount"),
    }

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id,
             proposed_data, status, created_at)
            VALUES (?, ?, 'CREATE', 'invoices', NULL, ?, 'pending', ?)
        """, (approval_id, user_id, json.dumps(proposed_data), now))

    return {
        "success": True,
        "requires_approval": True,
        "approval_id": approval_id,
        "message": f"Invoice generation for {client_data.get('client_name')} queued for approval",
        "proposed_data": proposed_data,
    }


async def handle_send_reminder(
    user_id: int,
    entities: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Handle the send_reminder intent.
    Creates a pending approval for sending reminder.
    """
    invoice_number = entities.get("invoice_number")

    if not invoice_number:
        return {"error": "Please specify an invoice number for the reminder"}

    # Find the invoice
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Handle both "3" and "INV-003" formats
        if isinstance(invoice_number, str) and invoice_number.upper().startswith("INV-"):
            inv_num = int(invoice_number.replace("INV-", "").replace("inv-", ""))
        else:
            inv_num = int(invoice_number)

        cursor.execute("""
            SELECT i.*, c.email as client_email
            FROM invoices i
            LEFT JOIN clients c ON i.client_id = c.client_id
            WHERE i.user_id = ? AND i.invoice_number = ?
        """, (user_id, inv_num))

        invoice = cursor.fetchone()
        if not invoice:
            return {"error": f"Invoice #{invoice_number} not found"}

        if invoice["payment_status"] == "paid":
            return {"error": f"Invoice #{invoice_number} is already paid"}

    # Create pending approval
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    proposed_data = {
        "action": "send_reminder",
        "invoice_id": invoice["invoice_id"],
        "invoice_number": invoice["invoice_number"],
        "client_name": invoice["client_name"],
        "client_email": invoice["client_email"],
        "amount_due": invoice["total"] - invoice["amount_paid"],
    }

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id,
             proposed_data, status, created_at)
            VALUES (?, ?, 'CREATE', 'email_queue', NULL, ?, 'pending', ?)
        """, (approval_id, user_id, json.dumps(proposed_data), now))

    return {
        "success": True,
        "requires_approval": True,
        "approval_id": approval_id,
        "message": f"Reminder for Invoice #{inv_num} queued for approval",
        "proposed_data": proposed_data,
    }


async def handle_mark_paid(
    user_id: int,
    entities: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Handle the mark_paid intent.
    Creates a pending approval for recording payment.
    """
    invoice_number = entities.get("invoice_number")
    amount = entities.get("amount")

    if not invoice_number:
        return {"error": "Please specify an invoice number"}

    # Find the invoice
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        if isinstance(invoice_number, str) and invoice_number.upper().startswith("INV-"):
            inv_num = int(invoice_number.replace("INV-", "").replace("inv-", ""))
        else:
            inv_num = int(invoice_number)

        cursor.execute("""
            SELECT * FROM invoices
            WHERE user_id = ? AND invoice_number = ?
        """, (user_id, inv_num))

        invoice = cursor.fetchone()
        if not invoice:
            return {"error": f"Invoice #{invoice_number} not found"}

        if invoice["payment_status"] == "paid":
            return {"error": f"Invoice #{invoice_number} is already fully paid"}

    balance = invoice["total"] - invoice["amount_paid"]
    payment_amount = amount if amount else balance

    # Create pending approval
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    proposed_data = {
        "action": "mark_paid",
        "invoice_id": invoice["invoice_id"],
        "invoice_number": invoice["invoice_number"],
        "client_name": invoice["client_name"],
        "payment_amount": payment_amount,
        "is_full_payment": payment_amount >= balance,
    }

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO pending_approvals
            (approval_id, user_id, action_type, target_table, target_id,
             proposed_data, status, created_at)
            VALUES (?, ?, 'UPDATE', 'invoices', ?, ?, 'pending', ?)
        """, (approval_id, user_id, invoice["invoice_id"], json.dumps(proposed_data), now))

    return {
        "success": True,
        "requires_approval": True,
        "approval_id": approval_id,
        "message": f"Payment of ${payment_amount:.2f} for Invoice #{inv_num} queued for approval",
        "proposed_data": proposed_data,
    }


async def handle_log_contact(
    user_id: int,
    entities: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Handle the log_contact intent.
    Non-financial, executes directly without approval.
    """
    client_name = entities.get("client_name")
    contact_type = entities.get("contact_type", "other")
    notes = entities.get("notes", "")

    if not client_name:
        return {"error": "Please specify a client name"}

    # Find matching client
    matches = find_matching_clients(client_name, user_id)
    disambig = create_disambiguation_response(matches, "client", client_name)

    if disambig.get("requires_disambiguation"):
        return {"requires_disambiguation": True, "disambiguation": disambig}

    if disambig.get("no_matches"):
        return {"error": disambig["message"]}

    client_data = disambig.get("match", {})

    # Log the contact directly (no approval needed for non-financial)
    contact_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO contact_history
            (contact_id, client_id, user_id, contact_type, contact_date,
             subject, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            contact_id, client_data["client_id"], user_id, contact_type,
            now, f"Voice logged: {contact_type}", notes, now, now
        ))

    return {
        "success": True,
        "requires_approval": False,
        "message": f"Logged {contact_type} with {client_data['client_name']}",
        "contact_id": contact_id,
    }


async def handle_query_outstanding(user_id: int, entities: Dict[str, Any]) -> Dict[str, Any]:
    """Handle query for outstanding amounts."""
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                COUNT(*) as count,
                COALESCE(SUM(total - amount_paid), 0) as total
            FROM invoices
            WHERE user_id = ? AND payment_status IN ('unpaid', 'partial')
        """, (user_id,))

        row = cursor.fetchone()

        return {
            "success": True,
            "requires_approval": False,
            "result": {
                "outstanding_count": row["count"],
                "outstanding_total": row["total"],
            },
            "message": f"You have {row['count']} unpaid invoice(s) totaling ${row['total']:.2f}",
        }


async def handle_query_health(user_id: int, entities: Dict[str, Any]) -> Dict[str, Any]:
    """Handle query for client health scores."""
    client_name = entities.get("client_name")

    if client_name:
        # Query specific client
        matches = find_matching_clients(client_name, user_id)
        if not matches:
            return {"error": f"No client found matching '{client_name}'"}

        # Get health score for first match
        from health_score_calculator import get_client_health_score
        score_data = get_client_health_score(matches[0]["client_id"], user_id)

        if score_data:
            return {
                "success": True,
                "result": {
                    "client_name": matches[0]["client_name"],
                    "health_score": score_data["health_score"],
                    "factors": {
                        "contact": score_data["factor_contact_days"],
                        "payment": score_data["factor_payment_prompt"],
                        "outstanding": score_data["factor_outstanding"],
                        "engagement": score_data["factor_engagement"],
                    },
                },
                "message": f"{matches[0]['client_name']} has a health score of {score_data['health_score']}/100",
            }
        else:
            return {"message": f"No health score calculated for {matches[0]['client_name']} (may have no invoices yet)"}

    else:
        # Query all health alerts
        from health_score_calculator import get_health_alerts
        alerts = get_health_alerts(user_id)

        return {
            "success": True,
            "result": {"alerts": alerts[:5]},  # Top 5
            "message": f"You have {len(alerts)} client(s) with low health scores",
        }


# =============================================================================
# MAIN ENDPOINT
# =============================================================================

@voice_router.post("/command", response_model=VoiceCommandResponse)
async def process_voice_command(request: VoiceCommandRequest):
    """
    Process a voice command.

    Takes transcribed text and:
    1. Parses intent using LLM
    2. Checks confidence threshold
    3. Handles disambiguation if needed
    4. Routes to appropriate handler
    5. Creates pending approval if needed
    """
    try:
        # Parse intent
        parsed = await parse_intent_with_llm(request.text)

        intent = parsed.get("intent", "unknown")
        confidence = parsed.get("confidence", 0)
        entities = parsed.get("entities", {})

        # Check confidence threshold
        meets_threshold, confirm_msg = check_confidence_threshold(parsed)

        if not meets_threshold:
            # Log and request confirmation
            log_id = log_voice_command(
                user_id=request.user_id,
                transcription=request.text,
                confidence=confidence,
                intent_type=intent,
                entities=entities,
                action_taken="awaiting_confirmation",
            )

            return VoiceCommandResponse(
                success=True,
                log_id=log_id,
                intent=intent,
                confidence=confidence,
                requires_confirmation=True,
                confirmation_message=confirm_msg,
            )

        # Route to intent handler
        handler_map = {
            "generate_invoice": handle_generate_invoice,
            "send_reminder": handle_send_reminder,
            "mark_paid": handle_mark_paid,
            "log_contact": handle_log_contact,
            "query_outstanding": handle_query_outstanding,
            "query_health": handle_query_health,
            # Add more handlers as implemented
        }

        handler = handler_map.get(intent)
        if not handler:
            log_id = log_voice_command(
                user_id=request.user_id,
                transcription=request.text,
                confidence=confidence,
                intent_type=intent,
                entities=entities,
                action_taken="unknown_intent",
            )

            return VoiceCommandResponse(
                success=False,
                log_id=log_id,
                intent=intent,
                confidence=confidence,
                error=f"I understood '{intent}' but this command is not yet implemented",
            )

        # Execute handler
        result = await handler(request.user_id, entities)

        # Check for disambiguation
        if result.get("requires_disambiguation"):
            log_id = log_voice_command(
                user_id=request.user_id,
                transcription=request.text,
                confidence=confidence,
                intent_type=intent,
                entities=entities,
                action_taken="awaiting_disambiguation",
            )

            return VoiceCommandResponse(
                success=True,
                log_id=log_id,
                intent=intent,
                confidence=confidence,
                requires_disambiguation=True,
                disambiguation_options=result["disambiguation"]["options"],
                message=result["disambiguation"]["message"],
            )

        # Check for errors
        if result.get("error"):
            log_id = log_voice_command(
                user_id=request.user_id,
                transcription=request.text,
                confidence=confidence,
                intent_type=intent,
                entities=entities,
                action_taken=f"error: {result['error']}",
            )

            return VoiceCommandResponse(
                success=False,
                log_id=log_id,
                intent=intent,
                confidence=confidence,
                error=result["error"],
            )

        # Success
        log_id = log_voice_command(
            user_id=request.user_id,
            transcription=request.text,
            confidence=confidence,
            intent_type=intent,
            entities=entities,
            action_taken=result.get("message", "executed"),
            requires_approval=result.get("requires_approval", False),
            approval_id=result.get("approval_id"),
        )

        return VoiceCommandResponse(
            success=True,
            log_id=log_id,
            intent=intent,
            confidence=confidence,
            requires_approval=result.get("requires_approval", False),
            approval_id=result.get("approval_id"),
            result=result.get("result"),
            message=result.get("message"),
        )

    except Exception as e:
        logger.error(f"Voice command error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@voice_router.post("/confirm")
async def confirm_command(request: VoiceConfirmRequest):
    """
    Confirm or reject a low-confidence command.
    """
    log_entry = get_voice_command_log(request.log_id, request.user_id)
    if not log_entry:
        raise HTTPException(status_code=404, detail="Command log not found")

    if request.confirmed:
        # Re-process with forced execution
        # (In a full implementation, this would re-route to the handler)
        return {"status": "confirmed", "message": "Command confirmed and will be processed"}
    else:
        return {"status": "rejected", "message": "Command cancelled"}


@voice_router.post("/disambiguate")
async def disambiguate_command(request: DisambiguateRequest):
    """
    Select from disambiguation options and continue processing.
    """
    log_entry = get_voice_command_log(request.log_id, request.user_id)
    if not log_entry:
        raise HTTPException(status_code=404, detail="Command log not found")

    # In a full implementation, this would:
    # 1. Get the stored options
    # 2. Select the chosen option
    # 3. Re-process with the selected entity

    return {
        "status": "selected",
        "selected_index": request.selected_index,
        "message": f"Selected option {request.selected_index}",
    }


@voice_router.get("/history")
async def get_command_history(user_id: int, limit: int = 20):
    """
    Get recent voice command history for a user.
    """
    with get_accounting_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT log_id, transcription, intent_type, confidence, action_taken, created_at
            FROM voice_command_log
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (user_id, limit))

        history = []
        for row in cursor.fetchall():
            history.append({
                "log_id": row["log_id"],
                "transcription": row["transcription"],
                "intent": row["intent_type"],
                "confidence": row["confidence"],
                "action": row["action_taken"],
                "timestamp": row["created_at"],
            })

        return {"history": history}


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    print("Voice Command Router Module")
    print("============================")
    print(f"Confidence threshold: {CONFIDENCE_THRESHOLD * 100}%")
    print("\nEndpoints:")
    print("  POST /voice/command - Process voice command")
    print("  POST /voice/confirm - Confirm low-confidence command")
    print("  POST /voice/disambiguate - Select disambiguation option")
    print("  GET /voice/history - Get command history")
