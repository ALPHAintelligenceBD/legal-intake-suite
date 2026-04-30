# NY Legal RAG V1 - Context Handoff

Last updated: 2026-02-18

## Goal
Finalize pre-ingestion V1 readiness for NY legal RAG with minimum rework risk.

## Three Pre-Ingestion Blockers
1. Checker compatibility with source URLs.
2. Vision/table verification reliability (checker currently text-match oriented).
3. Departmental contradiction handling (NY Appellate Division splits).

## Current State (verified)
- `source_doc_id` and `source_url` are already required in metadata and checker flow.
  - `D:\scrapers\NY open legislation\ingestion\schema.py:296`
  - `D:\scrapers\NY open legislation\ingestion\schema.py:297`
  - `D:\scrapers\NY open legislation\ingestion\schema.py:351`
  - `D:\scrapers\NY open legislation\ingestion\checker.py:366`
  - `D:\scrapers\NY open legislation\ingestion\checker.py:370`
- Vision/table chunks exist and are split by `has_table`.
  - `D:\scrapers\NY open legislation\ingestion\split_corpus.py:42`
  - `D:\scrapers\NY open legislation\ingestion\caselaw\clean_caselaw.py:447`
  - `D:\scrapers\NY open legislation\ingestion\caselaw\clean_caselaw.py:448`
- Department metadata is not yet structured in authority payload.
  - `D:\scrapers\NY open legislation\ingestion\schema.py:301`
  - `D:\scrapers\NY open legislation\ingestion\schema.py:304`
  - `D:\scrapers\NY open legislation\ingestion\caselaw\clean_caselaw.py:413`
  - `D:\scrapers\NY open legislation\ingestion\caselaw\clean_caselaw.py:417`

## Agreed Strategy
Plan all three together, implement in sequence (not big-bang):
1. Blocker #1 (URL/checker contract)
2. Blocker #3 (departmental contradictions)
3. Blocker #2 (vision/table checker robustness)

Reason: isolates failures, avoids mixed debugging, reduces regression risk.

## Draft Metadata Contract Additions
Keep existing:
- `source_doc_id` (required)
- `source_url` (required)

Add:
- `official_source_url` (optional, preferred checker target)
- `source_url_kind` = `official|republisher|unknown`
- `authority.appellate_department` = `0|1|2|3|4` (`0` unknown/non-app-div)
- `verification_text` (for table/vision chunks; normalized checker-friendly text)

## Implementation Sequence (staged)
### Stage 1 - URL + Checker Contract
- Add optional URL fields.
- Checker fetch priority: `official_source_url` then `source_url`.
- Gate check: no missing fetch target on sampled citations.

### Stage 2 - Departmental Contradictions
- Extract and store `authority.appellate_department`.
- Add county/borough -> department mapping for query-time routing.
- Prompt/routing policy:
  - If venue known: apply correct department.
  - If venue unknown and split-risk: ask clarifying question.
  - Never present one department rule as statewide universal when split exists.

### Stage 3 - Vision/Table Verification
- Populate `verification_text` from `table_html`/table text.
- Checker highlight matching: `ctx.text` fallback to `metadata.verification_text`.
- Keep no-match warning, but add table-aware fuzzy matching before fail.

## Minimum Acceptance Gates Before Ingestion
1. URL/checker:
   - `source_doc_id`/URL consistency pass.
   - Checker fetches sources for sampled citations without missing URLs.
2. Department:
   - Non-zero `appellate_department` coverage on NY AppDiv chunks above threshold.
   - Category 6 sample answers correctly split by department or ask venue clarifier.
3. Vision/table:
   - High match rate on table-heavy sampled citations.
   - Reduced "No matches in document" rate for table chunks.

## Notes for New Terminal
- This is planning-only baseline; no department-field code changes committed yet.
- Use latest corpus paths already validated:
  - `C:\caselaw_runs\nylaw_completion_20260213\corpus\caselaw_ny.json`
  - `C:\caselaw_runs\nylaw_completion_20260213\corpus\caselaw_federal.json`
  - `D:\scrapers\NY open legislation\data\corpus_text.json`
  - `D:\scrapers\NY open legislation\data\corpus_vision.json`

