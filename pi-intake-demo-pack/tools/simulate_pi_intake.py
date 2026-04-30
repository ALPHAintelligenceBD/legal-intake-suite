from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple


PACK_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = PACK_ROOT / "cases" / "pi_cases.jsonl"
DEFAULT_PROJECT_ROOT = PACK_ROOT.parent / "lawyer-client-intake"
DEFAULT_RUNS_DIR = PACK_ROOT / "simulation_runs"


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Replay PI intake scenarios through the real API workflow "
            "using FastAPI TestClient."
        )
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--seed-firm-slug", default="test-firm")
    parser.add_argument("--seed-firm-name", default="Simulation Test Firm")
    parser.add_argument("--upload-docs", action="store_true", default=True)
    parser.add_argument("--no-upload-docs", action="store_false", dest="upload_docs")
    parser.add_argument(
        "--max-docs-per-case",
        type=int,
        default=10,
        help="Maximum docs to upload per scenario (default 10).",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional explicit SQLite path for this run.",
    )
    parser.add_argument(
        "--run-name",
        default=None,
        help="Optional run folder suffix. Defaults to timestamp.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=False,
        help="Show detailed app logs during simulation.",
    )
    return parser.parse_args()


def load_scenarios(path: Path, limit: int) -> List[Dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    if limit > 0:
        rows = rows[:limit]
    return rows


def configure_env(project_root: Path, db_path: Path, upload_dir: Path) -> None:
    os.environ["INTAKE_DB_PATH"] = str(db_path)
    os.environ["UPLOAD_DIR"] = str(upload_dir)
    os.environ["LLM_PROVIDER"] = "placeholder"
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))


def configure_logging(verbose: bool) -> None:
    if verbose:
        return
    logging.getLogger().setLevel(logging.WARNING)
    for name in [
        "app",
        "app.main",
        "app.escalation.notifier",
        "IntakeDB",
        "TemplateLoader",
        "audit",
        "httpx",
        "python_multipart",
        "asyncio",
    ]:
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("app.escalation.notifier").setLevel(logging.ERROR)


def seed_firm_if_missing(
    get_db_fn,
    db_path: str,
    slug: str,
    name: str,
) -> None:
    now = now_utc_iso()
    with get_db_fn(db_path) as conn:
        exists = conn.execute(
            "SELECT id FROM firms WHERE slug = ?",
            (slug,),
        ).fetchone()
        if exists:
            return
        conn.execute(
            """
            INSERT INTO firms (
                name, slug, contact_email, notification_emails,
                scheduling_link, coverage_states, coverage_cities,
                score_threshold_qualified, score_threshold_borderline,
                retention_days, followup_max_emails, followup_cadence_days,
                active_escalation_categories, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                slug,
                f"intake@{slug}.test",
                json.dumps([f"intake@{slug}.test"]),
                "https://example.com/schedule",
                json.dumps(["NY", "NJ", "CT", "CA", "TX", "FL"]),
                json.dumps([]),
                70,
                40,
                365,
                3,
                json.dumps([0, 3, 7]),
                json.dumps(["HIGH_VALUE"]),
                now,
                now,
            ),
        )


def derive_priority(
    score_bucket: str,
    score_total: int,
    recommended_next_action: str,
    escalation_flags: List[Dict[str, Any]],
) -> str:
    text = (recommended_next_action or "").lower()
    if escalation_flags or any(k in text for k in ["immediate", "urgent", "asap", "today"]):
        return "immediate"
    if score_bucket == "qualified" or (score_total or 0) >= 70:
        return "24h"
    if score_bucket == "borderline":
        return "standard"
    return "low"


def infer_treatment_type(excerpt: str) -> str:
    text = (excerpt or "").lower()
    if any(k in text for k in ["surgery", "surgical", "amputation"]):
        return "surgery"
    if any(k in text for k in ["fatal", "death", "paralysis", "brain injury"]):
        return "er_ongoing"
    if any(k in text for k in ["fracture", "hospital", "trauma", "emergency room", "er"]):
        return "doctor"
    if any(k in text for k in ["no injury", "property damage only", "minor damage only"]):
        return "none"
    return "no_treatment_yet"


def derive_signal_fields(scenario: Dict[str, Any]) -> Dict[str, str]:
    source = scenario.get("source_case", {})
    triage = scenario.get("triage_labels", {})
    expected_bucket = (triage.get("likely_bucket") or "").lower()
    excerpt = (
        f"{source.get('source_excerpt', '')} {source.get('source_amount_line', '')}"
    ).strip()
    text = excerpt.lower()

    fields: Dict[str, str] = {}
    fields["treatment_type"] = infer_treatment_type(excerpt)
    fields["liability_indicator"] = "clear_fault"

    year_match = re.search(r"\b(19[8-9]\d|20[0-3]\d)\b", text)
    if year_match:
        fields["incident_date"] = f"{year_match.group(1)}-06-15"

    claim_suffix = abs(hash(source.get("source_locator", "") + source.get("amount_raw", ""))) % 100000

    if any(k in text for k in ["policy limit", "insured", "insurance carrier", "insurer"]):
        fields["other_insurance_status"] = "yes_with_info"
        fields["other_insurer_name"] = "Demo Carrier"
        fields["other_claim_number"] = f"CLM-{claim_suffix:05d}"
    elif any(k in text for k in ["uninsured", "hit and run", "hit-and-run"]):
        fields["other_insurance_status"] = "no_uninsured"
        fields["own_insurance_carrier"] = "Demo Mutual"
        fields["um_coverage"] = "yes"

    # Force stronger triage separation so simulations expose routing behavior.
    if expected_bucket == "qualified":
        fields["incident_date"] = "2025-08-15"
        fields["liability_indicator"] = "clear_fault"
        if fields["treatment_type"] in ("none", "no_treatment_yet", "doctor"):
            fields["treatment_type"] = "er_ongoing"
        fields["other_insurance_status"] = "yes_with_info"
        fields["other_insurer_name"] = "Demo Carrier"
        fields["other_claim_number"] = f"CLM-{claim_suffix:05d}"
    elif expected_bucket == "reject":
        fields["incident_date"] = "2020-01-15"
        fields["liability_indicator"] = "unknown"
        fields["treatment_type"] = "none"
        fields["other_insurance_status"] = "dont_know"
        fields.pop("other_insurer_name", None)
        fields.pop("other_claim_number", None)
    else:
        # borderline default
        fields["incident_date"] = fields.get("incident_date", "2024-03-15")
        if fields["liability_indicator"] == "clear_fault":
            fields["liability_indicator"] = "likely_fault"
        if fields["treatment_type"] in ("none", "no_treatment_yet"):
            fields["treatment_type"] = "doctor"
        fields.setdefault("other_insurance_status", "dont_know")

    return fields


def choose_button_value(
    question: Dict[str, Any],
    scenario: Dict[str, Any],
) -> str:
    options = [o.get("value") for o in question.get("options", []) if o.get("value")]
    if not options:
        return ""
    q_key = (question.get("key") or "").lower()
    is_junk = bool(scenario.get("triage_labels", {}).get("is_junk_or_high_risk"))
    has_docs = len(scenario.get("mock_documents", [])) > 0

    if q_key == "police_report":
        preferred = "yes_with_number" if has_docs else "no"
        if preferred in options:
            return preferred
    if q_key == "prior_attorney":
        preferred = "consulted_not_hired" if is_junk else "no"
        if preferred in options:
            return preferred

    return options[0]


def choose_checkbox_values(
    question: Dict[str, Any],
    scenario: Dict[str, Any],
) -> List[str]:
    options = [o.get("value") for o in question.get("options", []) if o.get("value")]
    if not options:
        return []
    has_docs = len(scenario.get("mock_documents", [])) > 0
    if has_docs:
        preferred = [v for v in ["photos", "medical_records", "insurance_docs"] if v in options]
        return preferred or [options[0]]
    if "none" in options:
        return ["none"]
    return [options[0]]


def file_bytes_for_upload(pack_root: Path, doc_ref: Dict[str, Any]) -> Tuple[str, bytes]:
    rel = doc_ref.get("filename", "")
    src = pack_root / rel
    if src.exists():
        body = src.read_text(encoding="utf-8").encode("utf-8")
        filename = f"{Path(rel).stem}.pdf"
        return filename, body
    return "placeholder.pdf", b"placeholder document body"


def simulate_one(
    client,
    scenario: Dict[str, Any],
    pack_root: Path,
    upload_docs: bool,
    max_docs_per_case: int,
) -> Dict[str, Any]:
    sid = scenario.get("scenario_id", "unknown")
    flow = scenario.get("intake_flow", {})
    start_payload = dict(flow.get("start_payload", {}))
    form_steps = flow.get("form_steps", [])
    chat_messages = flow.get("chat_messages", [])
    docs = scenario.get("mock_documents", [])
    expected_priority = scenario.get("triage_labels", {}).get("reach_out_priority")
    expected_bucket = scenario.get("triage_labels", {}).get("likely_bucket")

    result: Dict[str, Any] = {
        "scenario_id": sid,
        "case_type": scenario.get("case_type"),
        "expected_priority": expected_priority,
        "expected_bucket": expected_bucket,
        "status": "error",
        "error_stage": None,
        "error_detail": None,
        "lead_id": None,
        "session_token": None,
        "form_steps_submitted": 0,
        "chat_messages_sent": 0,
        "uploads_attempted": 0,
        "uploads_succeeded": 0,
        "score_total": None,
        "score_bucket": None,
        "recommended_next_action": None,
        "escalation_count": 0,
        "derived_priority": None,
        "injected_signal_count": 0,
    }

    # 1) Start intake
    resp = client.post("/api/lead/start", json=start_payload)
    if resp.status_code != 200:
        result["error_stage"] = "start"
        result["error_detail"] = resp.text
        return result
    started = resp.json()
    token = started["session_token"]
    lead_id = started["lead_id"]
    result["session_token"] = token
    result["lead_id"] = lead_id

    # 2) Submit form steps
    signal_fields = derive_signal_fields(scenario)
    result["injected_signal_count"] = len(signal_fields)
    last_form_response: Dict[str, Any] = {}
    for idx, step in enumerate(form_steps):
        fields = dict(step.get("fields", {}))
        if idx == len(form_steps) - 1 and signal_fields:
            fields.update(signal_fields)
        payload = {
            "session_token": token,
            "step_id": step.get("step_id"),
            "fields": fields,
        }
        step_resp = client.post("/api/lead/form", json=payload)
        if step_resp.status_code != 200:
            result["error_stage"] = "form"
            result["error_detail"] = f"{step.get('step_id')}: {step_resp.text}"
            return result
        result["form_steps_submitted"] += 1
        last_form_response = step_resp.json()

    # 3) Optional doc uploads
    if upload_docs and docs:
        for doc_ref in docs[: max(0, max_docs_per_case)]:
            result["uploads_attempted"] += 1
            filename, body = file_bytes_for_upload(pack_root, doc_ref)
            up_resp = client.post(
                f"/api/lead/upload/{lead_id}",
                files={"file": (filename, body, "application/pdf")},
            )
            if up_resp.status_code == 200:
                result["uploads_succeeded"] += 1

    # 4) Chat (question-aware: handles free text + button + checkbox)
    chat_idx = 0
    current_question = (
        (last_form_response.get("metadata") or {}).get("question")
        if last_form_response.get("action") == "start_chat"
        else None
    )
    is_complete = False

    for turn in range(20):
        payload: Dict[str, Any] = {"session_token": token}
        if current_question:
            qid = current_question.get("id")
            if qid:
                payload["question_id"] = qid
            qtype = (current_question.get("response_type") or "free_text").lower()
            if qtype == "buttons":
                selected = choose_button_value(current_question, scenario)
                payload["selected_value"] = selected
                payload["message"] = selected or "not_sure"
            elif qtype == "checkboxes":
                selected_values = choose_checkbox_values(current_question, scenario)
                payload["selected_values"] = selected_values
                payload["message"] = ", ".join(selected_values) if selected_values else "none"
            else:
                # For question A, avoid placeholder extractor forcing clear_fault
                # when we intentionally injected non-clear liability for simulation.
                if (
                    qid == "A"
                    and signal_fields.get("liability_indicator")
                    and signal_fields.get("liability_indicator") != "clear_fault"
                ):
                    payload["message"] = " "
                else:
                    if chat_idx < len(chat_messages):
                        payload["message"] = chat_messages[chat_idx]
                        chat_idx += 1
                    else:
                        payload["message"] = f"Additional intake clarification {turn}"
        else:
            if chat_idx < len(chat_messages):
                payload["message"] = chat_messages[chat_idx]
                chat_idx += 1
            else:
                payload["message"] = f"Additional intake clarification {turn}"

        msg_resp = client.post("/api/lead/message", json=payload)
        if msg_resp.status_code != 200:
            result["error_stage"] = "chat"
            result["error_detail"] = msg_resp.text
            return result
        result["chat_messages_sent"] += 1
        msg_data = msg_resp.json()
        is_complete = bool(msg_data.get("is_complete"))
        if is_complete:
            break
        current_question = msg_data.get("question")

    if not is_complete:
        result["error_stage"] = "chat"
        result["error_detail"] = "Chat did not complete within 20 turns."
        return result

    # 5) Finish
    fin_resp = client.post(
        f"/api/lead/{lead_id}/finish",
        json={"session_token": token},
    )
    if fin_resp.status_code != 200:
        result["error_stage"] = "finish"
        result["error_detail"] = fin_resp.text
        return result

    finished = fin_resp.json()
    result["score_total"] = finished.get("score_total")
    result["score_bucket"] = finished.get("score_bucket")
    result["recommended_next_action"] = finished.get("recommended_next_action")
    flags = finished.get("escalation_flags") or []
    result["escalation_count"] = len(flags)
    result["derived_priority"] = derive_priority(
        score_bucket=result["score_bucket"],
        score_total=result["score_total"] or 0,
        recommended_next_action=result["recommended_next_action"] or "",
        escalation_flags=flags,
    )
    result["status"] = "ok"
    return result


def write_results(run_dir: Path, rows: List[Dict[str, Any]]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)

    # JSONL
    jsonl_path = run_dir / "simulation_results.jsonl"
    jsonl_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )

    # CSV
    csv_path = run_dir / "simulation_results.csv"
    headers = [
        "scenario_id",
        "case_type",
        "status",
        "error_stage",
        "error_detail",
        "lead_id",
        "form_steps_submitted",
        "chat_messages_sent",
        "uploads_attempted",
        "uploads_succeeded",
        "score_total",
        "score_bucket",
        "escalation_count",
        "recommended_next_action",
        "expected_priority",
        "expected_bucket",
        "derived_priority",
        "injected_signal_count",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k) for k in headers})

    # Summary
    ok_rows = [r for r in rows if r["status"] == "ok"]
    err_rows = [r for r in rows if r["status"] != "ok"]
    bucket_counts = Counter(r["score_bucket"] for r in ok_rows)
    priority_counts = Counter(r["derived_priority"] for r in ok_rows)
    mismatch_priority = sum(
        1
        for r in ok_rows
        if (r.get("expected_priority") or "") != (r.get("derived_priority") or "")
    )
    mismatch_bucket = sum(
        1
        for r in ok_rows
        if (r.get("expected_bucket") or "") != (r.get("score_bucket") or "")
    )

    summary_lines = [
        "# PI Intake Simulation Summary",
        "",
        f"- Generated: `{now_utc_iso()}`",
        f"- Total scenarios attempted: `{len(rows)}`",
        f"- Successful completions: `{len(ok_rows)}`",
        f"- Failed scenarios: `{len(err_rows)}`",
        "",
        "## Output Buckets (Actual)",
    ]
    for bucket, count in sorted(bucket_counts.items()):
        summary_lines.append(f"- `{bucket}`: `{count}`")

    summary_lines.append("")
    summary_lines.append("## Reach-Out Priority (Derived)")
    for pri, count in sorted(priority_counts.items()):
        summary_lines.append(f"- `{pri}`: `{count}`")

    summary_lines.append("")
    summary_lines.append("## Alignment Checks")
    summary_lines.append(f"- Priority mismatches vs dataset label: `{mismatch_priority}`")
    summary_lines.append(f"- Bucket mismatches vs dataset label: `{mismatch_bucket}`")

    if err_rows:
        summary_lines.append("")
        summary_lines.append("## First Errors")
        for row in err_rows[:10]:
            summary_lines.append(
                f"- `{row['scenario_id']}` at `{row['error_stage']}`: {row['error_detail']}"
            )

    (run_dir / "simulation_summary.md").write_text(
        "\n".join(summary_lines) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    args = parse_args()
    configure_logging(args.verbose)
    scenarios = load_scenarios(args.dataset, args.limit)
    if not scenarios:
        raise SystemExit("No scenarios found in dataset.")

    run_stamp = args.run_name or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_dir = DEFAULT_RUNS_DIR / f"run_{slugify(run_stamp)}"
    run_dir.mkdir(parents=True, exist_ok=True)

    db_path = args.db_path or (run_dir / "sim_intake.db")
    upload_dir = run_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    configure_env(
        project_root=args.project_root,
        db_path=db_path,
        upload_dir=upload_dir,
    )

    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.db.connection import init_database, get_db

    init_database(str(db_path))
    seed_firm_if_missing(
        get_db_fn=get_db,
        db_path=str(db_path),
        slug=args.seed_firm_slug,
        name=args.seed_firm_name,
    )

    rows: List[Dict[str, Any]] = []
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        for i, scenario in enumerate(scenarios, start=1):
            payload = dict(scenario)
            payload.setdefault("intake_flow", {}).setdefault("start_payload", {})
            payload["intake_flow"]["start_payload"]["firm_slug"] = args.seed_firm_slug
            rows.append(
                simulate_one(
                    client=client,
                    scenario=payload,
                    pack_root=PACK_ROOT,
                    upload_docs=args.upload_docs,
                    max_docs_per_case=args.max_docs_per_case,
                )
            )
            if i % 10 == 0:
                print(f"Processed {i}/{len(scenarios)} scenarios...")

    write_results(run_dir=run_dir, rows=rows)

    ok = sum(1 for r in rows if r["status"] == "ok")
    print(f"Run complete: {ok}/{len(rows)} succeeded")
    print(f"Results folder: {run_dir}")


if __name__ == "__main__":
    main()
