# ChatGPT Lawyer Client Intake - Production Deployment Guide

Last updated: February 21, 2026  
Project path: `C:\Users\User\Desktop\chat GPT lawyer client intake`

## 1. What Was Delivered

This copy includes a launchable, end-to-end UI layer on top of your existing backend:

- Public Intake UI at `/`
  - Form-first intake (low friction)
  - Progress milestones with `Form 60% / Chat 40%`
  - Smooth transition into follow-up chat
  - Live captured-facts panel
  - Document upload flow and metadata chips
  - Post-intake optional details screen
  - Final triage summary card

- Internal Dashboard UI at `/dashboard`
  - KPI strip
  - Filterable/sortable lead table
  - Lead detail panel with score bars, memo sections, transcript, docs
  - Settings panel (thresholds, escalation toggles, follow-up cadence)

- API/UI routing integrated in `app/main.py`
  - `/` serves `app/static/index.html`
  - `/dashboard` serves `app/static/dashboard.html`
  - `/static/*` serves static assets

- Test coverage added
  - Frontend route/static smoke tests
  - Post-intake extra-details flow test
  - Full suite pass confirmed

## 2. Files Added/Changed

### New static frontend files

- `app/static/index.html`
- `app/static/intake.js`
- `app/static/dashboard.html`
- `app/static/dashboard.js`
- `app/static/styles.css`

### Backend integration changes

- `app/main.py` (static mount + UI routes)

### New tests

- `tests/test_frontend_assets.py`
- `tests/test_api_post_intake_details.py`

## 3. Verified Test Status

Executed in this copy:

- Targeted UI/API additions:
  - `python -m pytest tests/test_frontend_assets.py tests/test_api_post_intake_details.py -v`
  - Result: passed

- Full suite:
  - `python -m pytest tests -v`
  - Result: `208 passed`

- Python compile check:
  - `python -m py_compile app/main.py`
  - Result: passed

## 4. Local Run (Windows)

From `C:\Users\User\Desktop\chat GPT lawyer client intake`:

1. Create and activate virtual env:

```powershell
python -m venv venv
venv\Scripts\activate
```

2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Create env file:

```powershell
Copy-Item .env.example .env
```

4. Start app:

```powershell
python run.py
```

5. Open:

- Intake UI: `http://localhost:8000/`
- Dashboard UI: `http://localhost:8000/dashboard`
- API docs: `http://localhost:8000/docs`
- Health: `http://localhost:8000/health`

## 5. Launch-Ready Environment Variables

Set these in `.env` before production:

- `DEBUG=False`
- `INTAKE_DB_PATH=<production path>` (stable disk path)
- `UPLOAD_DIR=<production path>` (writable folder)
- `LLM_PROVIDER=placeholder` for safe deterministic launch  
  Or configure `openai` / `anthropic` / `local` after readiness testing.
- Optional dashboard auth:
  - `DASHBOARD_USERNAME=<internal username>`
  - `DASHBOARD_PASSWORD=<strong password>`
  - If both are set, `/dashboard` and `/api/dashboard/*` require HTTP Basic auth.

If you are not ready for live LLM risk today, keep placeholder mode for launch reliability.

## 6. Production Deployment - Recommended Fast Path

## Option A: Single VM / Server with Uvicorn + Reverse Proxy

1. Install Python 3.11+ and dependencies.
2. Deploy project folder to server.
3. Set `.env` production values.
4. Run:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

5. Put nginx in front with SSL.
6. Set `client_max_body_size 10M` in nginx to match upload cap.

## Option B: Docker

Use Dockerfile from your existing deployment guide or create one with:

- Python 3.11 slim base
- install requirements
- copy project
- expose 8000
- run uvicorn

Mount persistent volumes:

- DB location
- uploads directory

## 7. Immediate Pre-Launch Checklist (Weekend Go-Live)

1. `DEBUG=False`.
2. HTTPS enabled.
3. CORS restricted (replace `*` in `app/main.py` for production origins).
4. DB path and uploads path writable and backed up.
5. Health endpoint monitored.
6. Dashboard protected (at minimum: reverse-proxy auth gate).
7. At least 3 end-to-end scenario tests done manually:
   - qualified
   - borderline
   - reject

## 8. Manual Smoke Test Script (Must Run Before Launch)

## Public intake

1. Open `/`.
2. Select case type and proceed.
3. Confirm form progression and milestones update.
4. Confirm contact info step appears before chat transition.
5. Confirm chat starts with assistant question and counter.
6. Upload a valid PDF/JPG/PNG and verify chip appears.
7. Complete chat, confirm post-intake details screen appears.
8. Finalize and verify summary card shows:
   - score
   - bucket
   - recommended action
   - scheduling link when qualified

## Dashboard

1. Open `/dashboard`.
2. Confirm lead appears in table.
3. Confirm KPI strip updates.
4. Click lead row and verify detail panel:
   - score bars
   - memo section navigation
   - transcript
   - docs
5. Open settings panel and save one non-breaking change (then revert).

## 9. Security and Safety Notes

Current backend has open CORS and no built-in auth for dashboard endpoints.  
For launch, enforce one of:

- Cloudflare Access / reverse-proxy auth for `/dashboard` and `/api/dashboard/*`
- Basic Auth on reverse proxy for internal dashboard routes
- Or use app-level auth via:
  - `DASHBOARD_USERNAME`
  - `DASHBOARD_PASSWORD`

Do not expose dashboard routes publicly without at least one access gate.

## 10. Backups and Rollback

## Database backup (SQLite)

Schedule periodic copy:

- `intake.db`
- any WAL/SHM files if present

Prefer nightly + pre-deploy backup.

## Upload backup

Backup `UPLOAD_DIR` daily.

## Rollback plan

1. Keep previous deployed folder snapshot.
2. If failure occurs:
   - stop service
   - restore previous app folder
   - restore DB backup if schema/data issue
   - restart service

## 11. Debug Playbook

## App not starting

- Run `python run.py`
- Check env variables in `.env`
- Confirm dependencies installed

## UI loads but API fails

- Open browser dev tools, inspect failing API route and payload
- Verify health endpoint
- Verify DB file path and write permissions

## Upload failures

- Confirm file type and size
- Verify `UPLOAD_DIR` exists and writable
- Confirm nginx upload size is >= 10MB

## Missing dashboard data

- Check `firm_slug` value in toolbar
- Verify firm exists in `firms` table
- Confirm leads are being created in same DB path

## 12. Engineering Handoff Notes

Your engineer can launch this copy directly.  
Primary entry points:

- Intake UI: `app/static/index.html` + `app/static/intake.js`
- Dashboard UI: `app/static/dashboard.html` + `app/static/dashboard.js`
- Styles: `app/static/styles.css`

Backend integration contract remains your existing API:

- `POST /api/lead/start`
- `POST /api/lead/form`
- `POST /api/lead/message`
- `POST /api/lead/upload/{lead_id}`
- `POST /api/lead/{lead_id}/finish`
- `GET /api/dashboard/leads`
- `GET /api/dashboard/lead/{lead_id}`
- `GET/PUT /api/dashboard/config`

## 13. Recommended Tomorrow Launch Sequence

1. Deploy this copy to production host.
2. Run smoke tests in section 8.
3. Gate dashboard access.
4. Start with placeholder LLM for reliability.
5. Begin sales demos using 3 prepared lead scenarios.
6. After first live leads, monitor:
   - error rate
   - upload success
   - average completion flow
   - qualified/borderline distribution

This is now in a launchable state for your engineer to run tomorrow.
