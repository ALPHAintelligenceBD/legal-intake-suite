"""
intake_engine.py - Intake Orchestrator
==========================================
The central orchestrator that ties together:
- State machine (form navigation)
- Question selector (chat question picking)
- Field extractor (LLM extraction from free text)
- Scoring engine (deterministic scoring)
- Eligibility engine (deterministic pathway assessment)
- Escalation engine (trigger evaluation)
- Memo generator (attorney memo)
- Follow-up scheduler (email cadence)
- Enrichment engine (web search intelligence)

This is the ONLY module that coordinates database writes with business logic.
The state machine, scoring engine, etc. are pure logic with no DB access.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

from app.config import settings
from app.db.connection import get_db
from app.models.enums import (
    LeadStatus, LeadPhase, FieldSource, MessageRole, EventType, ScoreBucket,
)
from app.templates.loader import load_template, load_chat_pool, get_template_for_case_type
from app.engine.state_machine import IntakeStateMachine, StepResult
from app.engine.question_selector import select_questions
from app.engine.field_extractor import extract_fields, extract_fields_from_buttons
from app.scoring.engine import calculate_score
from app.eligibility.engine import assess_eligibility
from app.escalation.engine import evaluate_escalations
from app.memo.generator import generate_memo
from app.followup.scheduler import schedule_followups, cancel_followups_for_lead
from app.llm.client import call_llm_safe
from app.llm.prompts import build_question_polish_prompt

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _gen_external_id() -> str:
    return f"lead_{uuid.uuid4().hex[:12]}"


def _gen_session_token() -> str:
    return uuid.uuid4().hex


# =====================================================================
# START INTAKE
# =====================================================================

def start_intake(
    firm_slug: str,
    case_type: str,
    source: str = None,
    utm_campaign: str = None,
    utm_medium: str = None,
    db_path: str = None,
) -> Dict[str, Any]:
    """
    Start a new intake session. Creates the lead record and returns
    the initial form step.

    Returns dict with: lead_id, session_token, template_id, initial_step, completion_pct
    """
    db = db_path or settings.intake_db_path
    now = _now_iso()

    # Look up firm
    with get_db(db) as conn:
        firm = conn.execute(
            "SELECT id FROM firms WHERE slug = ?", (firm_slug,)
        ).fetchone()
        if not firm:
            raise ValueError(f"Unknown firm: {firm_slug}")
        firm_id = firm[0]

    # Resolve template
    template_id = get_template_for_case_type(case_type)
    template = load_template(template_id)
    chat_pool = load_chat_pool()

    # Create state machine and get initial step
    sm = IntakeStateMachine(template, chat_pool)
    initial_step = sm.get_initial_step()

    # Create lead record
    external_id = _gen_external_id()
    session_token = _gen_session_token()

    with get_db(db) as conn:
        conn.execute("""
            INSERT INTO leads (
                firm_id, external_id, case_type, template_id,
                status, phase, current_step, session_token,
                source, utm_campaign, utm_medium,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            firm_id, external_id, case_type, template_id,
            LeadStatus.FORM_PHASE.value, LeadPhase.FORM.value,
            initial_step.step_id, session_token,
            source, utm_campaign, utm_medium,
            now, now,
        ))
        lead_id_internal = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Set initial field
        _set_field(conn, lead_id_internal, "case_type", case_type, FieldSource.FORM, now)

        # Log event
        _log_event(conn, lead_id_internal, firm_id, EventType.LEAD_CREATED, {
            "case_type": case_type, "template_id": template_id,
        }, now)

    completion_pct = sm.get_completion_percentage("form", initial_step.step_id, [], 0)

    return {
        "lead_id": external_id,
        "session_token": session_token,
        "template_id": template_id,
        "initial_step": {
            "step_id": initial_step.step_id,
            "step_definition": initial_step.step_definition,
        },
        "completion_pct": completion_pct,
    }


# =====================================================================
# PROCESS FORM SUBMISSION
# =====================================================================

def process_form_submit(
    session_token: str,
    step_id: str,
    submitted_fields: Dict[str, Any],
    db_path: str = None,
) -> Dict[str, Any]:
    """
    Process a form step submission.

    Returns dict with: action, step_id, step_definition, completion_pct, metadata
    """
    db = db_path or settings.intake_db_path
    now = _now_iso()

    # Look up lead by session token
    lead = _get_lead_by_token(session_token, db)
    if not lead:
        raise ValueError("Invalid session token")

    lead_id = lead["id"]
    firm_id = lead["firm_id"]

    # Load template and state machine
    template = load_template(lead["template_id"])
    chat_pool = load_chat_pool()
    sm = IntakeStateMachine(template, chat_pool)

    # Store submitted fields
    with get_db(db) as conn:
        for key, value in submitted_fields.items():
            if value is not None and value != "":
                _set_field(conn, lead_id, key, str(value), FieldSource.FORM, now, step_id)

    # Get all lead fields for state machine
    all_fields = _get_all_fields(lead_id, db)

    # Advance form
    result = sm.advance_form(step_id, submitted_fields, all_fields)

    # Handle template switch
    if result.action == "switch_template":
        target = result.metadata.get("target_template", "")
        new_template_id = get_template_for_case_type(target)
        new_template = load_template(new_template_id)
        new_sm = IntakeStateMachine(new_template, chat_pool)

        # Update lead with new template
        with get_db(db) as conn:
            conn.execute("""
                UPDATE leads SET template_id = ?, case_type = ?, updated_at = ?
                WHERE id = ?
            """, (new_template_id, target, now, lead_id))

        # Get first step of new template that isn't step_1
        # Find the target step
        target_step = result.metadata.get("target_step")
        if target_step:
            for s in new_template["steps"]:
                if s["id"] == target_step:
                    result = StepResult(
                        action="show_step",
                        step_id=target_step,
                        step_definition=s,
                    )
                    break
        else:
            result = new_sm.get_initial_step()

        template = new_template
        sm = new_sm

    # Handle transition to chat
    if result.action == "start_chat":
        return _start_chat_phase(lead_id, firm_id, all_fields, template, chat_pool, sm, db)

    # Update lead current step
    with get_db(db) as conn:
        conn.execute("""
            UPDATE leads SET current_step = ?, updated_at = ?
            WHERE id = ?
        """, (result.step_id, now, lead_id))

    completion_pct = sm.get_completion_percentage("form", result.step_id, [], 0)

    return {
        "action": result.action,
        "step_id": result.step_id,
        "step_definition": result.step_definition,
        "completion_pct": completion_pct,
        "metadata": result.metadata,
    }


# =====================================================================
# START CHAT PHASE (internal)
# =====================================================================

def _start_chat_phase(
    lead_id: int,
    firm_id: int,
    all_fields: Dict[str, Any],
    template: Dict[str, Any],
    chat_pool: Dict[str, Any],
    sm: IntakeStateMachine,
    db_path: str,
) -> Dict[str, Any]:
    """Transition from form to chat phase and return the first question."""
    now = _now_iso()

    # Select questions
    selected_questions = select_questions(chat_pool, all_fields, template)

    # Store selected question IDs
    selected_ids = [q["id"] for q in selected_questions]

    with get_db(db_path) as conn:
        conn.execute("""
            UPDATE leads
            SET status = ?, phase = ?, current_step = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            LeadStatus.CHAT_PHASE.value, LeadPhase.CHAT.value,
            json.dumps({"selected_questions": selected_ids, "current_index": 0}),
            now, lead_id,
        ))
        _log_event(conn, lead_id, firm_id, EventType.PHASE_CHANGED, {
            "from": "form", "to": "chat",
            "selected_questions": selected_ids,
        }, now)

    # Get first question
    first_q = selected_questions[0] if selected_questions else None

    if first_q:
        # LLM TOUCHPOINT #2: Polish the question
        polished = _polish_question(first_q, all_fields)

        # Store assistant message
        with get_db(db_path) as conn:
            conn.execute("""
                INSERT INTO messages (lead_id, role, content, phase, question_id, created_at)
                VALUES (?, ?, ?, 'chat', ?, ?)
            """, (lead_id, MessageRole.ASSISTANT.value, polished, first_q["id"], now))

        completion_pct = sm.get_completion_percentage("chat", None, [], len(selected_ids))

        return {
            "action": "start_chat",
            "step_id": None,
            "step_definition": None,
            "completion_pct": completion_pct,
            "metadata": {
                "assistant_message": polished,
                "question": first_q,
                "total_questions": len(selected_ids),
                "current_question": 1,
            },
        }

    # No questions selected — go straight to finish
    return {
        "action": "finish",
        "step_id": None,
        "step_definition": None,
        "completion_pct": 100,
        "metadata": {},
    }


# =====================================================================
# PROCESS CHAT MESSAGE
# =====================================================================

def process_chat_message(
    session_token: str,
    message: str,
    question_id: str = None,
    selected_value: str = None,
    selected_values: List[str] = None,
    db_path: str = None,
) -> Dict[str, Any]:
    """
    Process a user's chat message (response to a question).

    Returns dict with: assistant_message, question, extracted_fields,
                       completion_pct, is_complete
    """
    db = db_path or settings.intake_db_path
    now = _now_iso()

    lead = _get_lead_by_token(session_token, db)
    if not lead:
        raise ValueError("Invalid session token")

    lead_id = lead["id"]
    firm_id = lead["firm_id"]

    # Parse chat state
    chat_state = json.loads(lead["current_step"] or "{}")
    selected_ids = chat_state.get("selected_questions", [])
    current_index = chat_state.get("current_index", 0)

    # Load chat pool and template
    chat_pool = load_chat_pool()
    template = load_template(lead["template_id"])
    sm = IntakeStateMachine(template, chat_pool)

    # Find current question from pool
    questions_map = {q["id"]: q for q in chat_pool.get("questions", [])}
    current_q = questions_map.get(selected_ids[current_index]) if current_index < len(selected_ids) else None

    # Store user message
    with get_db(db) as conn:
        conn.execute("""
            INSERT INTO messages (lead_id, role, content, phase, question_id, created_at)
            VALUES (?, ?, ?, 'chat', ?, ?)
        """, (lead_id, MessageRole.USER.value, message, question_id, now))

    # Extract fields
    extracted = {}
    all_fields = _get_all_fields(lead_id, db)

    if current_q:
        target_fields = current_q.get("extract_fields", [])
        response_type = current_q.get("response_type", "free_text")

        if response_type == "free_text" and target_fields:
            extracted = extract_fields(
                user_text=message,
                target_fields=target_fields,
                case_type=lead["case_type"],
                existing_fields=all_fields,
            )
        elif response_type in ("buttons", "checkboxes") and selected_value:
            extracted = extract_fields_from_buttons(
                selected_value=selected_value,
                question_key=current_q.get("key", ""),
                extract_fields_config=target_fields,
            )
        elif response_type == "checkboxes" and selected_values:
            extracted = {target_fields[0]: json.dumps(selected_values)} if target_fields else {}

    # Store extracted fields
    with get_db(db) as conn:
        for key, value in extracted.items():
            if value is not None and value != "":
                _set_field(conn, lead_id, key, str(value), FieldSource.LLM_EXTRACT, now)

    # Handle sub-fields (e.g., additional detail after selecting a value)
    if current_q and selected_value:
        for sub in current_q.get("sub_fields", []):
            show_if = sub.get("show_if", {})
            if show_if.get("value") == selected_value and message and message != selected_value:
                _set_field_in_db(lead_id, sub["key"], message, FieldSource.CHAT, now, db)

    # Advance to next question
    answered_ids = selected_ids[:current_index + 1]
    next_index = current_index + 1

    if next_index >= len(selected_ids):
        # Chat complete
        with get_db(db) as conn:
            conn.execute("""
                UPDATE leads SET current_step = ?, updated_at = ?
                WHERE id = ?
            """, (json.dumps({"selected_questions": selected_ids, "current_index": next_index}), now, lead_id))

        return {
            "assistant_message": None,
            "question": None,
            "extracted_fields": extracted,
            "completion_pct": sm.get_completion_percentage("chat", None, answered_ids, len(selected_ids)),
            "is_complete": True,
        }

    # Get next question
    next_q = questions_map.get(selected_ids[next_index])
    all_fields_updated = _get_all_fields(lead_id, db)

    # Update chat state
    with get_db(db) as conn:
        conn.execute("""
            UPDATE leads SET current_step = ?, updated_at = ?
            WHERE id = ?
        """, (json.dumps({"selected_questions": selected_ids, "current_index": next_index}), now, lead_id))

    if next_q:
        polished = _polish_question(next_q, all_fields_updated)
        with get_db(db) as conn:
            conn.execute("""
                INSERT INTO messages (lead_id, role, content, phase, question_id, created_at)
                VALUES (?, ?, ?, 'chat', ?, ?)
            """, (lead_id, MessageRole.ASSISTANT.value, polished, next_q["id"], now))

        return {
            "assistant_message": polished,
            "question": next_q,
            "extracted_fields": extracted,
            "completion_pct": sm.get_completion_percentage("chat", None, answered_ids, len(selected_ids)),
            "is_complete": False,
        }

    return {
        "assistant_message": None,
        "question": None,
        "extracted_fields": extracted,
        "completion_pct": 100,
        "is_complete": True,
    }


# =====================================================================
# FINISH INTAKE
# =====================================================================

def finish_intake(
    session_token: str,
    db_path: str = None,
) -> Dict[str, Any]:
    """
    Finish the intake: score, assess eligibility, escalate, generate memo,
    schedule follow-ups, run enrichment.

    Returns dict with: lead_id, score_total, score_bucket,
                       recommended_next_action, scheduling_link,
                       escalation_flags, enrichment_status
    """
    db = db_path or settings.intake_db_path
    now = _now_iso()

    lead = _get_lead_by_token(session_token, db)
    if not lead:
        raise ValueError("Invalid session token")

    lead_id = lead["id"]
    firm_id = lead["firm_id"]

    # Get all data
    all_fields = _get_all_fields(lead_id, db)
    template = load_template(lead["template_id"])

    # Get firm config
    firm = _get_firm(firm_id, db)

    # 1. SCORE (5 immigration dimensions)
    score_result = calculate_score(
        all_fields=all_fields,
        essential_fields=template.get("essential_fields"),
        threshold_qualified=firm.get("score_threshold_qualified", 70),
        threshold_borderline=firm.get("score_threshold_borderline", 40),
    )

    # 2. ASSESS ELIGIBILITY (new — deterministic rules)
    case_type = all_fields.get("case_type", "")
    eligibility_results = assess_eligibility(case_type, all_fields)

    # 3. STORE ELIGIBILITY RESULTS
    with get_db(db) as conn:
        for er in eligibility_results:
            conn.execute("""
                INSERT INTO eligibility_assessments
                    (lead_id, case_type, pathway, qualification_status,
                     factors_json, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                lead_id, er.case_type, er.pathway,
                er.qualification_status,
                json.dumps(er.factors), er.notes, now,
            ))
        _log_event(conn, lead_id, firm_id, EventType.ELIGIBILITY_ASSESSED, {
            "pathways": [{"pathway": er.pathway, "status": er.qualification_status}
                         for er in eligibility_results],
        }, now)

    # 4. ESCALATE
    enabled_cats = json.loads(firm.get("active_escalation_categories", '["DEADLINE_CRITICAL", "DETENTION"]'))
    escalation_flags = evaluate_escalations(
        all_fields=all_fields,
        score_total=score_result.total,
        score_breakdown=score_result.breakdown,
        enabled_categories=enabled_cats,
    )

    # 5. GENERATE MEMO (with eligibility data)
    transcript = _get_transcript(lead_id, db)
    documents = _get_documents(lead_id, db)
    sm = IntakeStateMachine(template, load_chat_pool())
    missing = sm.get_missing_essentials(all_fields)
    scheduling_link = firm.get("scheduling_link", "")

    memo = generate_memo(
        lead_external_id=lead["external_id"],
        all_fields=all_fields,
        score_result=score_result,
        escalation_flags=escalation_flags,
        transcript=transcript,
        documents=documents,
        missing_essentials=missing,
        scheduling_link=scheduling_link if score_result.bucket == "qualified" else None,
        eligibility_results=eligibility_results,
    )

    recommended_action = memo["recommended_next_action"]

    # 6. UPDATE LEAD
    with get_db(db) as conn:
        conn.execute("""
            UPDATE leads SET
                status = ?, phase = ?,
                score_total = ?, score_bucket = ?,
                score_breakdown = ?, value_signals = ?,
                escalation_flags = ?, urgency_level = ?,
                memo_json = ?, recommended_next_action = ?,
                contact_email = ?, contact_phone = ?,
                completed_at = ?, updated_at = ?
            WHERE id = ?
        """, (
            LeadStatus.COMPLETED.value, LeadPhase.COMPLETE.value,
            score_result.total, score_result.bucket,
            json.dumps(score_result.breakdown),
            json.dumps(memo.get("value_dimensions", [])),
            json.dumps([f["category"] for f in escalation_flags]),
            memo["header"]["urgency"],
            json.dumps(memo), recommended_action,
            all_fields.get("contact_email", ""),
            all_fields.get("contact_phone", ""),
            now, now,
            lead_id,
        ))
        _log_event(conn, lead_id, firm_id, EventType.SCORE_CALCULATED, {
            "total": score_result.total, "bucket": score_result.bucket,
        }, now)
        _log_event(conn, lead_id, firm_id, EventType.MEMO_GENERATED, {}, now)

    # 7. SCHEDULE FOLLOW-UPS for borderline leads
    if score_result.bucket == ScoreBucket.BORDERLINE.value:
        cadence = json.loads(firm.get("followup_cadence_days", "[0, 3, 7]"))
        max_emails = firm.get("followup_max_emails", 3)
        schedule_followups(lead_id, firm_id, cadence, max_emails, db)

    # 8. SEND ESCALATION NOTIFICATIONS
    if escalation_flags:
        from app.escalation.notifier import send_escalation_notification
        notif_emails = json.loads(firm.get("notification_emails", "[]"))
        send_escalation_notification(
            lead_id=lead_id,
            lead_external_id=lead["external_id"],
            escalation_flags=escalation_flags,
            notification_emails=notif_emails,
            firm_name=firm.get("name", ""),
        )

    # 9. RUN ENRICHMENT (synchronous in V1)
    enrichment_status = "skipped"
    enrichment_enabled = bool(firm.get("enrichment_enabled", 1))
    if enrichment_enabled and settings.enrichment_enabled:
        try:
            from app.enrichment.engine import run_enrichment
            firm_weights_raw = firm.get("enrichment_weights", "{}")
            firm_weights = json.loads(firm_weights_raw) if isinstance(firm_weights_raw, str) else firm_weights_raw

            enrichment_result = run_enrichment(
                lead_id=lead["external_id"],
                all_fields=all_fields,
                case_type=case_type,
                firm_weights=firm_weights if firm_weights else None,
                db_path=db,
            )

            # Update memo with enrichment results
            memo["enrichment_intelligence"] = {
                "status": "completed",
                "total_score": enrichment_result.total_score,
                "max_total": enrichment_result.max_total,
                "dimensions": [
                    {
                        "dimension": d.dimension,
                        "score": d.score,
                        "max_score": d.max_score,
                        "confidence": d.confidence,
                        "summary": d.summary,
                        "key_findings": d.key_findings,
                        "status": d.status,
                    }
                    for d in enrichment_result.dimensions
                ],
            }

            # Update memo in DB with enrichment
            with get_db(db) as conn:
                conn.execute("""
                    UPDATE leads SET memo_json = ?, updated_at = ?
                    WHERE id = ?
                """, (json.dumps(memo), _now_iso(), lead_id))
                _log_event(conn, lead_id, firm_id, EventType.ENRICHMENT_COMPLETED, {
                    "total_score": enrichment_result.total_score,
                }, _now_iso())

            enrichment_status = "completed"
        except Exception as e:
            logger.error(f"Enrichment failed for lead {lead['external_id']}: {e}")
            enrichment_status = "failed"

    return {
        "lead_id": lead["external_id"],
        "score_total": score_result.total,
        "score_bucket": score_result.bucket,
        "recommended_next_action": recommended_action,
        "scheduling_link": scheduling_link if score_result.bucket == "qualified" else None,
        "escalation_flags": escalation_flags,
        "enrichment_status": enrichment_status,
    }


# =====================================================================
# QUERY FUNCTIONS
# =====================================================================

def get_lead_status(
    lead_external_id: str,
    db_path: str = None,
) -> Optional[Dict[str, Any]]:
    """Get lead status by external ID."""
    db = db_path or settings.intake_db_path
    with get_db(db) as conn:
        row = conn.execute("""
            SELECT l.external_id, l.case_type, l.status, l.phase,
                   l.score_total, l.score_bucket, l.recommended_next_action,
                   l.created_at, l.updated_at, l.firm_id
            FROM leads l
            WHERE l.external_id = ?
        """, (lead_external_id,)).fetchone()

    if not row:
        return None

    # Get scheduling link from firm if qualified
    scheduling_link = None
    if row[5] == "qualified":
        firm = _get_firm(row[9], db)
        scheduling_link = firm.get("scheduling_link")

    return {
        "lead_id": row[0],
        "case_type": row[1],
        "status": row[2],
        "phase": row[3],
        "score_total": row[4],
        "score_bucket": row[5],
        "recommended_next_action": row[6],
        "scheduling_link": scheduling_link,
        "created_at": row[7],
        "updated_at": row[8],
    }


def get_lead_memo(
    lead_external_id: str,
    db_path: str = None,
) -> Optional[Dict[str, Any]]:
    """Get lead memo by external ID."""
    db = db_path or settings.intake_db_path
    with get_db(db) as conn:
        row = conn.execute(
            "SELECT memo_json FROM leads WHERE external_id = ?",
            (lead_external_id,)
        ).fetchone()

    if not row or not row[0]:
        return None

    return json.loads(row[0])


# =====================================================================
# HELPER FUNCTIONS
# =====================================================================

def _get_lead_by_token(session_token: str, db_path: str) -> Optional[Dict[str, Any]]:
    """Look up a lead by session token."""
    with get_db(db_path) as conn:
        row = conn.execute("""
            SELECT id, firm_id, external_id, case_type, template_id,
                   status, phase, current_step
            FROM leads WHERE session_token = ?
        """, (session_token,)).fetchone()

    if not row:
        return None

    return {
        "id": row[0], "firm_id": row[1], "external_id": row[2],
        "case_type": row[3], "template_id": row[4],
        "status": row[5], "phase": row[6], "current_step": row[7],
    }


def _get_all_fields(lead_id: int, db_path: str) -> Dict[str, Any]:
    """Get all fields for a lead as a flat dict."""
    with get_db(db_path) as conn:
        rows = conn.execute(
            "SELECT field_key, field_value FROM lead_fields WHERE lead_id = ?",
            (lead_id,)
        ).fetchall()
    return {r[0]: r[1] for r in rows}


def _get_firm(firm_id: int, db_path: str) -> Dict[str, Any]:
    """Get firm config."""
    with get_db(db_path) as conn:
        row = conn.execute("""
            SELECT name, slug, contact_email, notification_emails,
                   scheduling_link, coverage_states, coverage_cities,
                   score_threshold_qualified, score_threshold_borderline,
                   retention_days, followup_max_emails, followup_cadence_days,
                   active_escalation_categories,
                   enrichment_enabled, enrichment_weights
            FROM firms WHERE id = ?
        """, (firm_id,)).fetchone()

    if not row:
        return {}

    return {
        "name": row[0], "slug": row[1], "contact_email": row[2],
        "notification_emails": row[3], "scheduling_link": row[4],
        "coverage_states": row[5], "coverage_cities": row[6],
        "score_threshold_qualified": row[7], "score_threshold_borderline": row[8],
        "retention_days": row[9], "followup_max_emails": row[10],
        "followup_cadence_days": row[11],
        "active_escalation_categories": row[12],
        "enrichment_enabled": row[13], "enrichment_weights": row[14],
    }


def _get_transcript(lead_id: int, db_path: str) -> List[Dict[str, str]]:
    """Get chat transcript for a lead."""
    with get_db(db_path) as conn:
        rows = conn.execute("""
            SELECT role, content FROM messages
            WHERE lead_id = ? ORDER BY created_at ASC
        """, (lead_id,)).fetchall()
    return [{"role": r[0], "content": r[1]} for r in rows]


def _get_documents(lead_id: int, db_path: str) -> List[Dict[str, Any]]:
    """Get documents for a lead."""
    with get_db(db_path) as conn:
        rows = conn.execute("""
            SELECT original_filename, doc_type_guess, summary
            FROM documents WHERE lead_id = ?
        """, (lead_id,)).fetchall()
    return [{"original_filename": r[0], "doc_type_guess": r[1], "summary": r[2]} for r in rows]


def _set_field(
    conn, lead_id: int, key: str, value: str,
    source: FieldSource, now: str, step_id: str = None,
):
    """Set a field value using an existing connection (within transaction)."""
    conn.execute("""
        INSERT INTO lead_fields (lead_id, field_key, field_value, source, step_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(lead_id, field_key) DO UPDATE SET
            field_value = excluded.field_value,
            source = excluded.source,
            updated_at = excluded.updated_at
    """, (lead_id, key, value, source.value, step_id, now, now))


def _set_field_in_db(
    lead_id: int, key: str, value: str,
    source: FieldSource, now: str, db_path: str,
):
    """Set a field value with its own connection."""
    with get_db(db_path) as conn:
        _set_field(conn, lead_id, key, value, source, now)


def _log_event(
    conn, lead_id: int, firm_id: int,
    event_type: EventType, data: Dict, now: str,
):
    """Log an audit event using an existing connection."""
    conn.execute("""
        INSERT INTO events (lead_id, firm_id, event_type, event_data, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (lead_id, firm_id, event_type.value, json.dumps(data), now))


def _polish_question(question: Dict[str, Any], all_fields: Dict[str, Any]) -> str:
    """
    LLM TOUCHPOINT #2: Polish a question for natural delivery.
    Fallback: return the raw question text.
    """
    raw_text = question.get("question_text", "")
    hint = question.get("llm_polish_hint", "")
    case_type = all_fields.get("case_type", "")

    prompt = build_question_polish_prompt(raw_text, case_type, all_fields, hint)

    polished = call_llm_safe(
        prompt=prompt,
        purpose="question_polish",
        fallback=raw_text,
    )

    return polished if polished else raw_text
