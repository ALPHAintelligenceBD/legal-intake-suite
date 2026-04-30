# PI Intake Demo Pack (Source-Cited)

This folder contains a 100-case PI demo/testing pack built from public case-result pages plus cited template sources.

## What Is Inside
- `cases/pi_cases.jsonl`
- `cases/pi_cases.csv`
- `cases/pi_cases_readable.md`
- `cases/top_demo_cases.md`
- `documents/PI-XXXX/...`
- `references/source_index.md`
- `references/marker_dictionary.md`
- `tools/build_public_pi_pack.py`
- `tools/validate_pack.py`
- `tools/simulate_pi_intake.py`

## Sourcing Rules
- Core case facts are source-grounded from public snippets.
- Every scenario includes source URL + source locator + excerpt.
- Document files are structured rewrites for testing and include citations.

## Coverage Snapshot
- Total cases: `100`
- auto_accident: `34`
- slip_and_fall: `9`
- other_pi: `57`
- junk/high-risk: `25`
- 0-doc cases: `20`
- 5-doc cases: `60`
- 8+ doc cases: `20`

## Workflow Simulation (What You Asked For)
Use this command to simulate client intake end-to-end for all scenarios:

```powershell
python "C:\Users\User\Desktop\pi-intake-demo-pack\tools\simulate_pi_intake.py" --limit 100
```

This script replays each case through your actual intake workflow:
- `POST /api/lead/start`
- repeated `POST /api/lead/form`
- repeated `POST /api/lead/message`
- optional repeated `POST /api/lead/upload/{lead_id}`
- `POST /api/lead/{lead_id}/finish`

### Simulation Outputs
Each run creates:
- `simulation_runs/run_YYYYMMDD_HHMMSS/simulation_results.jsonl`
- `simulation_runs/run_YYYYMMDD_HHMMSS/simulation_results.csv`
- `simulation_runs/run_YYYYMMDD_HHMMSS/simulation_summary.md`
- `simulation_runs/run_YYYYMMDD_HHMMSS/sim_intake.db`

Use `simulation_summary.md` to review:
- who should be contacted immediately,
- bucket distribution (`qualified` / `borderline` / `reject`),
- escalation volume,
- failures by stage.

### Useful Flags
- Disable uploads: `--no-upload-docs`
- Cap uploads per case: `--max-docs-per-case 3`
- Custom sample size: `--limit 25`
- Custom DB path: `--db-path "C:\path\to\sim.db"`
