from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CASES_JSONL = ROOT / "cases" / "pi_cases.jsonl"
DOCS_DIR = ROOT / "documents"


def load_rows():
    rows = []
    for line in CASES_JSONL.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def main():
    if not CASES_JSONL.exists():
        raise SystemExit(f"Missing file: {CASES_JSONL}")

    rows = load_rows()
    if len(rows) != 100:
        raise SystemExit(f"Expected 100 cases, found {len(rows)}")

    bad_citations = []
    bad_doc_refs = []
    junk = 0
    zero_docs = 0
    high_docs = 0

    for r in rows:
        sc = r.get("source_case", {})
        if not sc.get("source_url") or not sc.get("source_excerpt") or not sc.get("source_locator"):
            bad_citations.append(r.get("scenario_id", "unknown"))

        docs = r.get("mock_documents", [])
        if r.get("triage_labels", {}).get("is_junk_or_high_risk"):
            junk += 1
        if len(docs) == 0:
            zero_docs += 1
        if len(docs) >= 8:
            high_docs += 1

        for d in docs:
            rel = d.get("filename")
            if not rel:
                bad_doc_refs.append((r.get("scenario_id"), "missing filename"))
                continue
            p = ROOT / rel
            if not p.exists():
                bad_doc_refs.append((r.get("scenario_id"), rel))

    if bad_citations:
        raise SystemExit(f"Citation failures: {bad_citations[:10]}")
    if bad_doc_refs:
        raise SystemExit(f"Broken doc refs: {bad_doc_refs[:10]}")
    if junk < 25:
        raise SystemExit(f"Expected >=25 junk/high-risk rows, found {junk}")
    if zero_docs < 20:
        raise SystemExit(f"Expected >=20 zero-doc rows, found {zero_docs}")
    if high_docs < 20:
        raise SystemExit(f"Expected >=20 rows with >=8 docs, found {high_docs}")

    doc_folders = len([p for p in DOCS_DIR.iterdir() if p.is_dir()]) if DOCS_DIR.exists() else 0
    print("Validation passed")
    print(f"Cases: {len(rows)}")
    print(f"Junk/high-risk: {junk}")
    print(f"0-doc: {zero_docs}")
    print(f">=8-doc: {high_docs}")
    print(f"Document folders: {doc_folders}")


if __name__ == "__main__":
    main()

