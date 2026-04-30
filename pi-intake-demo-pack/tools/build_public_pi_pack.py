from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"
DOCS_DIR = ROOT / "documents"
REFS_DIR = ROOT / "references"

TARGET_CASES = 100
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
    )
}

CASE_SOURCES = [
    ("Rosenberg & Rosenberg", "https://www.rosenbergandrosenberg.com/case-results/", "NY"),
    ("Canan Law", "https://www.cananlaw.com/case-results/", "NC"),
    ("USALaw Results", "https://www.usalaw.com/results/", "FL"),
    ("Mann Wyatt Tanksley", "https://www.mannwyatt.com/personal-injury-lawyers-case-results/", "FL"),
    ("Herrman & Herrman", "https://www.herreralaw.com/case-results/", "TX"),
]

TEMPLATE_SOURCES = {
    "incident_report": "https://eforms.com/incident-report/",
    "demand_letter": "https://eforms.com/demand-letter/personal-injury/",
    "nhtsa_mmucc": "https://www.nhtsa.gov/document/model-minimum-uniform-crash-criteria-mmucc-6th-edition",
    "cms_837": "https://www.cms.gov/medicare/coding-billing/electronic-billing/837-transactions",
    "medicare_eob": "https://www.medicare.gov/basics/costs/medicare-summary-notice",
}

DOC_TYPES = [
    ("incident_report_style", "01_incident_report_style.md"),
    ("insurance_claim_notice_style", "02_insurance_claim_notice_style.md"),
    ("medical_visit_summary_style", "03_medical_visit_summary_style.md"),
    ("witness_statement_style", "04_witness_statement_style.md"),
    ("photo_evidence_log_style", "05_photo_evidence_log_style.md"),
    ("police_report_style", "06_police_report_style.md"),
    ("wage_loss_note_style", "07_wage_loss_note_style.md"),
    ("followup_correspondence_style", "08_followup_correspondence_style.md"),
    ("billing_claim_form_style", "09_billing_claim_form_style.md"),
    ("demand_letter_style", "10_demand_letter_style.md"),
]

MONEY_RE = re.compile(
    r"\$\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>million|billion|thousand|k|m|b)?",
    re.IGNORECASE,
)
YEAR_RE = re.compile(r"\b(19[8-9]\d|20[0-3]\d)\b")


@dataclass(frozen=True)
class Rec:
    source_name: str
    source_url: str
    source_state: str
    idx: int
    amount_raw: str
    amount_usd: int
    outcome: str
    excerpt: str
    amount_line: str


def clean(text: str, max_len: int = 260) -> str:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text if len(text) <= max_len else text[: max_len - 3].rstrip() + "..."


def parse_money(text: str):
    m = MONEY_RE.search(text or "")
    if not m:
        return None, None
    raw = clean(m.group(0), 50)
    n = float(m.group("num").replace(",", ""))
    unit = (m.group("unit") or "").lower()
    mult = 1
    if unit in ("thousand", "k"):
        mult = 1_000
    elif unit in ("million", "m"):
        mult = 1_000_000
    elif unit in ("billion", "b"):
        mult = 1_000_000_000
    return raw, int(n * mult)


def outcome_of(text: str) -> str:
    t = text.lower()
    if "policy limit" in t:
        return "policy_limit_settlement"
    if "verdict" in t:
        return "verdict"
    if "settlement" in t:
        return "settlement"
    return "reported_result"


def pick_excerpt(nodes, i):
    win = nodes[i : i + 6]
    for c in win:
        c = clean(c)
        if len(c) >= 45 and not (MONEY_RE.search(c) and len(c) < 40):
            return c
    for c in win:
        c = clean(c)
        if len(c) >= 8:
            return c
    return ""


def fetch_records():
    out = []
    seen = set()
    for name, url, st in CASE_SOURCES:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        nodes = [clean(t) for t in soup.stripped_strings if clean(t)]
        for i, line in enumerate(nodes):
            if not MONEY_RE.search(line):
                continue
            raw, usd = parse_money(line)
            if not raw:
                continue
            ex = pick_excerpt(nodes, i) or clean(line, 220)
            key = f"{url}|{raw.lower()}|{ex.lower()}"
            if key in seen:
                continue
            seen.add(key)
            out.append(
                Rec(
                    source_name=name,
                    source_url=url,
                    source_state=st,
                    idx=i,
                    amount_raw=raw,
                    amount_usd=usd,
                    outcome=outcome_of(" ".join(nodes[i : i + 6])),
                    excerpt=ex,
                    amount_line=clean(line, 220),
                )
            )
    return out


def case_type(excerpt: str) -> str:
    t = excerpt.lower()
    if any(k in t for k in ["slip", "fall", "ladder", "wet floor", "premises"]):
        return "slip_and_fall"
    if any(k in t for k in ["car", "vehicle", "truck", "collision", "motorcycle", "pedestrian", "uber", "lyft"]):
        return "auto_accident"
    return "other_pi"


def accident_type(excerpt: str) -> str:
    t = excerpt.lower()
    if "rear-end" in t or "rear end" in t:
        return "rear_end"
    if "intersection" in t or "t-bone" in t:
        return "intersection"
    if "hit and run" in t:
        return "hit_and_run"
    if "pedestrian" in t:
        return "pedestrian"
    if "uber" in t or "lyft" in t or "rideshare" in t:
        return "rideshare"
    if "highway" in t or "truck" in t or "multi-vehicle" in t:
        return "highway"
    return "other"


def location_type(excerpt: str) -> str:
    t = excerpt.lower()
    if "store" in t or "retail" in t or "supermarket" in t:
        return "store"
    if "restaurant" in t:
        return "restaurant"
    if "office" in t:
        return "office"
    if "sidewalk" in t:
        return "sidewalk"
    if "apartment" in t or "home" in t or "residential" in t:
        return "apartment"
    return "other"


def injury_status(excerpt: str) -> str:
    t = excerpt.lower()
    return "no" if any(k in t for k in ["no injury", "property damage only", "minor damage only"]) else "yes"


def insurance_status(excerpt: str) -> str:
    t = excerpt.lower()
    if "uninsured" in t:
        return "no_uninsured"
    if any(k in t for k in ["policy limit", "carrier", "insurance"]):
        return "yes_with_info"
    return "dont_know"


def treatment_type(excerpt: str) -> str:
    t = excerpt.lower()
    if "surgery" in t:
        return "surgery"
    if ("er" in t or "emergency room" in t) and any(k in t for k in ["ongoing", "therapy", "treatment"]):
        return "er_ongoing"
    if "er" in t or "emergency room" in t:
        return "er_only"
    if any(k in t for k in ["doctor", "clinic", "medical"]):
        return "doctor"
    return "no_treatment_yet"


def liability_indicator(excerpt: str) -> str:
    t = excerpt.lower()
    if any(k in t for k in ["rear-end", "rear end", "hit by", "struck by", "ran red light"]):
        return "clear_fault"
    if any(k in t for k in ["slipped on", "hazard", "unsafe", "negligence"]):
        return "likely_fault"
    if any(k in t for k in ["dispute", "unclear", "conflicting"]):
        return "disputed"
    return "unknown"


def form_steps(ct: str, st: str, ex: str, email: str):
    yr = YEAR_RE.search(ex)
    date = f"{yr.group(1)}-06-15" if yr else ""
    inj = injury_status(ex)
    if ct == "auto_accident":
        return [
            {"step_id": "step_1", "fields": {"case_type": "auto_accident"}},
            {"step_id": "step_2a", "fields": {"accident_type": accident_type(ex)}},
            {"step_id": "step_3a", "fields": {"incident_date": date} if date else {"incident_date_unsure": True}},
            {"step_id": "step_4a", "fields": {"incident_state": st, "incident_city": ""}},
            {"step_id": "step_5a", "fields": {"injury_status": inj}},
            {"step_id": "step_6a", "fields": {"other_insurance_status": insurance_status(ex)}},
            {"step_id": "step_7a", "fields": {"contact_email": email, "contact_phone": ""}},
        ]
    if ct == "slip_and_fall":
        return [
            {"step_id": "step_1", "fields": {"case_type": "slip_and_fall"}},
            {"step_id": "step_2b", "fields": {"location_type": location_type(ex)}},
            {"step_id": "step_3b", "fields": {"business_name": "", "business_name_unsure": True}},
            {"step_id": "step_4b", "fields": {"incident_date": date} if date else {"incident_date_unsure": True}},
            {"step_id": "step_5b", "fields": {"incident_state": st, "incident_city": ""}},
            {"step_id": "step_6b", "fields": {"injury_status": inj}},
            {"step_id": "step_7b", "fields": {"reported_to_property": "not_sure"}},
            {"step_id": "step_8b", "fields": {"contact_email": email, "contact_phone": ""}},
        ]
    return [
        {"step_id": "step_1", "fields": {"case_type": "other_pi"}},
        {"step_id": "step_2c", "fields": {"description": clean(ex, 180)}},
        {
            "step_id": "step_3c",
            "fields": {"incident_date": date, "incident_state": st, "incident_city": ""}
            if date
            else {"incident_date_unsure": True, "incident_state": st, "incident_city": ""},
        },
        {"step_id": "step_4c", "fields": {"injury_status": inj}},
        {"step_id": "step_5c", "fields": {"contact_email": email, "contact_phone": ""}},
    ]


def labels(rec: Rec, junk: bool):
    ex = rec.excerpt.lower()
    if junk:
        return {"reach_out_priority": "low", "conversion_risk": "high", "evidence_strength": "weak", "likely_bucket": "reject"}
    if rec.amount_usd >= 1_000_000 or any(k in ex for k in ["fatal", "death", "surgery", "brain injury", "paralysis"]):
        p = "immediate"
    elif rec.amount_usd >= 300_000:
        p = "24h"
    else:
        p = "standard"
    c = "medium" if len(rec.excerpt) < 95 else "low"
    e = "strong" if len(rec.excerpt) >= 120 else "mixed"
    b = "qualified" if p in ("immediate", "24h") else "borderline"
    return {"reach_out_priority": p, "conversion_risk": c, "evidence_strength": e, "likely_bucket": b}


def write_docs(sid: str, rec: Rec, ct: str, n: int):
    if n <= 0:
        return []
    d = DOCS_DIR / sid
    d.mkdir(parents=True, exist_ok=True)
    suffix = abs(hash(rec.excerpt)) % 100000
    markers = {
        "case_type": ct,
        "treatment_type": treatment_type(rec.excerpt),
        "liability_indicator": liability_indicator(rec.excerpt),
        "claim_number": f"CLM-{suffix:05d}",
        "police_report_number": f"PR-{suffix:05d}",
    }
    out = []
    for doc_type, fname in DOC_TYPES[:n]:
        p = d / fname
        p.write_text(
            "\n".join(
                [
                    f"# {doc_type}",
                    f"- Scenario ID: `{sid}`",
                    f"- Source: {rec.source_url}",
                    f"- Source Locator: `text_index:{rec.idx}`",
                    f"- Source Excerpt: \"{rec.excerpt}\"",
                    "- Template Sources:",
                    *[f"  - {k}: {v}" for k, v in TEMPLATE_SOURCES.items()],
                    "- Markers:",
                    *[f"  - {k}: {v}" for k, v in markers.items()],
                    f"- Outcome Snapshot: {rec.amount_raw} {rec.outcome}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        out.append({"doc_type": doc_type, "filename": str((Path("documents") / sid / fname).as_posix())})
    return out


def main():
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    REFS_DIR.mkdir(parents=True, exist_ok=True)

    recs = fetch_records()
    detailed = sorted([r for r in recs if len(r.excerpt) >= 80], key=lambda x: (len(x.excerpt), x.amount_usd), reverse=True)
    sparse = sorted([r for r in recs if len(r.excerpt) < 80], key=lambda x: (len(x.excerpt), x.amount_usd), reverse=True)
    chosen = (detailed[:75] + sparse[:25])[:TARGET_CASES]
    seen = set()
    selected = []
    for r in chosen:
        key = f"{r.source_url}|{r.amount_raw.lower()}|{r.excerpt.lower()}"
        if key in seen:
            continue
        seen.add(key)
        selected.append(r)
    if len(selected) < TARGET_CASES:
        for r in detailed[75:] + sparse[25:]:
            key = f"{r.source_url}|{r.amount_raw.lower()}|{r.excerpt.lower()}"
            if key in seen:
                continue
            seen.add(key)
            selected.append(r)
            if len(selected) >= TARGET_CASES:
                break
    selected = sorted(selected[:TARGET_CASES], key=lambda x: (x.source_name, x.idx))

    sparse_rank = sorted(selected, key=lambda x: len(x.excerpt))
    junk_set = set(sparse_rank[:25])
    no_doc_set = set(sparse_rank[:20])
    high_doc_set = set(sorted([r for r in selected if r not in junk_set], key=lambda x: (len(x.excerpt), x.amount_usd), reverse=True)[:20])

    rows = []
    for i, r in enumerate(selected, start=1):
        sid = f"PI-{i:04d}"
        ct = case_type(r.excerpt)
        junk = r in junk_set
        doc_n = 0 if r in no_doc_set else (10 if (r in high_doc_set and i % 3 == 0) else (8 if r in high_doc_set else 5))
        email = f"{sid.lower()}@demo-intake.test"
        lbs = labels(r, junk)
        chat = [
            clean(r.excerpt, 220),
            f"Public source references {r.amount_raw} {r.outcome}.",
            "Can you just tell me what this might be worth right now?" if junk else "I can share records, photos, and follow-up documents.",
            "I am not ready to share more details yet." if junk else "Please let me know next steps for attorney review.",
        ]
        docs = write_docs(sid, r, ct, doc_n)
        rows.append(
            {
                "scenario_id": sid,
                "title": f"{ct.replace('_', ' ').title()} Source Snapshot #{i:03d} ({r.amount_raw})",
                "practice_area": "personal_injury",
                "case_type": ct,
                "persona_type": "high_risk_advice_fishing" if junk else "injured_claimant",
                "edge_tags": [ct, "high_conversion_risk" if junk else "source_grounded"],
                "source_case": {
                    "source_name": r.source_name,
                    "source_url": r.source_url,
                    "source_locator": f"text_index:{r.idx}",
                    "source_excerpt": r.excerpt,
                    "source_amount_line": r.amount_line,
                    "amount_raw": r.amount_raw,
                    "amount_usd_est": r.amount_usd,
                    "outcome_type": r.outcome,
                },
                "intake_flow": {
                    "start_payload": {
                        "firm_slug": "test-firm",
                        "case_type": ct,
                        "source": "demo_pack_public_sources",
                        "utm_campaign": "pi_demo_pack_v1",
                        "utm_medium": "internal_demo",
                    },
                    "form_steps": form_steps(ct, r.source_state, r.excerpt, email),
                    "chat_messages": chat,
                },
                "triage_labels": {
                    **lbs,
                    "is_junk_or_high_risk": junk,
                    "why_this_label": "Sparse factual detail and advice-seeking pattern." if junk else "Source snippet includes actionable injury/liability signals.",
                },
                "mock_documents": docs,
                "v2_gap_reminders": [
                    "Document text extraction confidence weighting",
                    "Advice-fishing behavior signal scoring",
                    "Cross-document contradiction detection",
                ],
            }
        )

    (CASES_DIR / "pi_cases.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    with (CASES_DIR / "pi_cases.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "scenario_id", "title", "case_type", "amount_raw", "amount_usd_est", "outcome_type",
                "reach_out_priority", "conversion_risk", "evidence_strength", "likely_bucket",
                "is_junk_or_high_risk", "doc_count", "source_name", "source_url", "source_locator", "source_excerpt",
            ]
        )
        for r in rows:
            w.writerow(
                [
                    r["scenario_id"], r["title"], r["case_type"], r["source_case"]["amount_raw"],
                    r["source_case"]["amount_usd_est"], r["source_case"]["outcome_type"], r["triage_labels"]["reach_out_priority"],
                    r["triage_labels"]["conversion_risk"], r["triage_labels"]["evidence_strength"], r["triage_labels"]["likely_bucket"],
                    r["triage_labels"]["is_junk_or_high_risk"], len(r["mock_documents"]), r["source_case"]["source_name"],
                    r["source_case"]["source_url"], r["source_case"]["source_locator"], r["source_case"]["source_excerpt"],
                ]
            )

    readable = ["# PI Scenarios (Readable Index)", ""]
    for r in rows:
        readable += [
            f"## {r['scenario_id']} - {r['title']}",
            f"- Case Type: `{r['case_type']}`",
            f"- Outcome: `{r['source_case']['amount_raw']}` `{r['source_case']['outcome_type']}`",
            f"- Triage: `{r['triage_labels']['reach_out_priority']}` / `{r['triage_labels']['conversion_risk']}` / `{r['triage_labels']['likely_bucket']}`",
            f"- Excerpt: \"{r['source_case']['source_excerpt']}\"",
            f"- Citation: {r['source_case']['source_url']} ({r['source_case']['source_locator']})",
            f"- Documents: `{len(r['mock_documents'])}`",
            "",
        ]
    (CASES_DIR / "pi_cases_readable.md").write_text("\n".join(readable), encoding="utf-8")

    top = sorted(rows, key=lambda x: (x["triage_labels"]["reach_out_priority"] != "immediate", x["source_case"]["amount_usd_est"] * -1))[:15]
    top_md = ["# Top Demo Cases", ""]
    for r in top:
        top_md += [
            f"## {r['scenario_id']} - {r['title']}",
            f"- Why demo: {r['triage_labels']['why_this_label']}",
            f"- Citation: {r['source_case']['source_url']}",
            "",
        ]
    (CASES_DIR / "top_demo_cases.md").write_text("\n".join(top_md), encoding="utf-8")

    now = datetime.now(timezone.utc).isoformat()
    src_idx = ["# Source Index", "", f"- Generated UTC: `{now}`", "", "## Public Case-Result Sources"]
    src_idx += [f"- {n}: {u}" for (n, u, _s) in CASE_SOURCES]
    src_idx += ["", "## Public Template/Form Sources"]
    src_idx += [f"- {k}: {v}" for k, v in TEMPLATE_SOURCES.items()]
    (REFS_DIR / "source_index.md").write_text("\n".join(src_idx) + "\n", encoding="utf-8")

    marker = [
        "# Marker Dictionary (PI Demo Pack)",
        "",
        "## Strong Value Markers",
        "- treatment_type=surgery",
        "- liability_indicator=clear_fault",
        "- high-value amounts and severe injury signals",
        "",
        "## Weak/Junk Markers",
        "- is_junk_or_high_risk=true",
        "- conversion_risk=high",
        "- sparse source excerpt",
        "",
        "## Notes",
        "- These markers are for triage simulation and V2 gap discovery.",
    ]
    (REFS_DIR / "marker_dictionary.md").write_text("\n".join(marker) + "\n", encoding="utf-8")

    doc_counts = [len(r["mock_documents"]) for r in rows]
    readme = [
        "# PI Intake Demo Pack (Source-Cited)",
        "",
        "This folder contains a 100-case PI demo/testing pack built from public case-result pages plus cited template sources.",
        "",
        "## What Is Inside",
        "- `cases/pi_cases.jsonl`",
        "- `cases/pi_cases.csv`",
        "- `cases/pi_cases_readable.md`",
        "- `cases/top_demo_cases.md`",
        "- `documents/PI-XXXX/...`",
        "- `references/source_index.md`",
        "- `references/marker_dictionary.md`",
        "- `tools/build_public_pi_pack.py`",
        "- `tools/validate_pack.py`",
        "",
        "## Sourcing Rules",
        "- Core case facts are source-grounded from public snippets.",
        "- Every scenario includes source URL + source locator + excerpt.",
        "- Document files are structured rewrites for testing and include citations.",
        "",
        "## Coverage Snapshot",
        f"- Total cases: `{len(rows)}`",
        f"- auto_accident: `{sum(1 for r in rows if r['case_type']=='auto_accident')}`",
        f"- slip_and_fall: `{sum(1 for r in rows if r['case_type']=='slip_and_fall')}`",
        f"- other_pi: `{sum(1 for r in rows if r['case_type']=='other_pi')}`",
        f"- junk/high-risk: `{sum(1 for r in rows if r['triage_labels']['is_junk_or_high_risk'])}`",
        f"- 0-doc cases: `{sum(1 for n in doc_counts if n==0)}`",
        f"- 5-doc cases: `{sum(1 for n in doc_counts if n==5)}`",
        f"- 8+ doc cases: `{sum(1 for n in doc_counts if n>=8)}`",
    ]
    (ROOT / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")

    print(f"Built PI demo pack at: {ROOT}")
    print(f"Cases: {len(rows)}")


if __name__ == "__main__":
    main()

