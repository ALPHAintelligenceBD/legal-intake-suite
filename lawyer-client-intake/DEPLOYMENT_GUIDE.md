# Privacce Intake System - Deployment Guide

> **Audience:** Junior engineers deploying the system for the first time.
> **Last updated:** February 2026

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Project Overview](#2-project-overview)
3. [Local Development Setup](#3-local-development-setup)
4. [Configuration](#4-configuration)
5. [Database](#5-database)
6. [Running the Server](#6-running-the-server)
7. [Running Tests](#7-running-tests)
8. [API Quick Reference](#8-api-quick-reference)
9. [LLM Integration](#9-llm-integration)
10. [Production Deployment](#10-production-deployment)
11. [Adding a New Practice Area Template](#11-adding-a-new-practice-area-template)
12. [Monitoring & Troubleshooting](#12-monitoring--troubleshooting)
13. [Architecture Overview](#13-architecture-overview)

---

## 1. Prerequisites

You need:

| Tool | Version | Check |
|------|---------|-------|
| Python | 3.11+ | `python --version` |
| pip | latest | `pip --version` |
| Git | any | `git --version` |

Optional for production:
- Docker (for containerized deployment)
- nginx (for reverse proxy)
- systemd or supervisor (for process management)

---

## 2. Project Overview

This is a **legal intake system** for Personal Injury law firms. It captures leads through a two-phase process:

1. **Phase 1 - Decision Tree Form:** Step-by-step form that adapts based on answers
2. **Phase 2 - Short Chat:** 3-5 targeted follow-up questions

After intake, the system:
- **Scores** the lead deterministically (0-100 points, no LLM)
- **Generates** an attorney-ready memo (11 sections)
- **Escalates** high-value cases via configurable triggers
- **Schedules** follow-up emails for borderline leads

**Key architecture principle:** The database is the master, the LLM is a tool. If the LLM fails, the system still works.

### Directory Structure

```
lawyer-client-intake/
├── run.py                    # Start the server
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variables template
├── app/
│   ├── main.py               # FastAPI app factory
│   ├── config.py             # Settings (from env vars)
│   ├── db/                   # Database connection + schema
│   ├── models/               # Pydantic request/response models
│   ├── templates/            # JSON form templates + chat pool
│   ├── engine/               # State machine, question selector, orchestrator
│   ├── scoring/              # Deterministic scoring rules
│   ├── escalation/           # Escalation triggers
│   ├── memo/                 # Attorney memo generator
│   ├── followup/             # Email follow-up scheduler
│   ├── documents/            # File upload + extraction
│   ├── llm/                  # LLM client (placeholder)
│   ├── routers/              # API endpoints
│   └── middleware/            # Audit logging, error handling
├── uploads/                  # Uploaded files (gitignored)
└── tests/                    # 202 tests
```

---

## 3. Local Development Setup

### Step 1: Clone the repository

```bash
git clone <repo-url> lawyer-client-intake
cd lawyer-client-intake
```

### Step 2: Create a virtual environment

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS / Linux
python3 -m venv venv
source venv/bin/activate
```

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

Dependencies installed:
- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `pydantic` + `pydantic-settings` - Data validation + config
- `email-validator` - Email validation
- `python-multipart` - File upload support
- `httpx` - HTTP client (for LLM calls)
- `pytest` + `pytest-asyncio` - Testing

### Step 4: Create environment file

```bash
cp .env.example .env
```

Edit `.env` if needed (defaults work for local development).

### Step 5: Verify everything works

```bash
python -m pytest tests/ -v
```

You should see **202 tests passing**.

---

## 4. Configuration

All settings are in `app/config.py` and can be overridden via environment variables or `.env` file.

### Core Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `INTAKE_DB_PATH` | `./intake.db` | Path to SQLite database |
| `UPLOAD_DIR` | `./uploads` | Where uploaded files go |
| `HOST` | `0.0.0.0` | Server bind address |
| `PORT` | `8000` | Server port |
| `DEBUG` | `True` | Enable debug mode (set `False` in production) |

### LLM Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `placeholder` | `placeholder`, `openai`, `anthropic`, or `local` |
| `LLM_API_URL` | `http://localhost:11434/api/generate` | URL for local LLM |
| `LLM_API_KEY` | `` | API key for OpenAI/Anthropic |
| `LLM_MODEL` | `` | Model name (e.g., `gpt-4o`, `claude-sonnet-4-20250514`) |
| `LLM_TIMEOUT` | `30` | Timeout in seconds |

### Email Settings (Placeholder)

| Variable | Default | Description |
|----------|---------|-------------|
| `SMTP_HOST` | `` | SMTP server host |
| `SMTP_PORT` | `587` | SMTP server port |
| `SMTP_USER` | `` | SMTP username |
| `SMTP_PASSWORD` | `` | SMTP password |
| `SMTP_FROM` | `` | Sender email address |

---

## 5. Database

### Auto-initialization

The database is **automatically created** when the server starts. No manual migration needed.

```bash
python run.py
# Database created at ./intake.db
```

### Schema

10 tables:
- `firms` - Law firm configuration
- `leads` - Core lead records
- `lead_fields` - Key-value field storage (template-agnostic)
- `messages` - Chat transcript
- `documents` - Uploaded files
- `events` - Audit trail (every action logged)
- `consents` - GDPR consent tracking
- `escalation_configs` - Per-firm escalation toggles
- `follow_ups` - Scheduled follow-up emails
- `templates` - Template metadata

### Manual Database Inspection

```bash
# View all tables
sqlite3 intake.db ".tables"

# View lead count
sqlite3 intake.db "SELECT COUNT(*) FROM leads"

# View recent leads
sqlite3 intake.db "SELECT external_id, case_type, status, score_bucket FROM leads ORDER BY created_at DESC LIMIT 10"

# View audit trail
sqlite3 intake.db "SELECT event_type, event_data, created_at FROM events ORDER BY created_at DESC LIMIT 20"
```

### Database Backup

```bash
# Simple file copy (SQLite is a single file)
cp intake.db intake.db.backup

# While server is running (WAL mode handles this safely)
sqlite3 intake.db ".backup intake.db.backup"
```

---

## 6. Running the Server

### Development

```bash
python run.py
```

Server starts at `http://localhost:8000`. Hot-reload is enabled in debug mode.

### Production

```bash
DEBUG=False python run.py
```

Or with uvicorn directly (more control):

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Health Check

```bash
curl http://localhost:8000/health
# {"status": "ok", "llm_provider": "placeholder"}
```

### API Documentation

FastAPI auto-generates interactive API docs:
- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

---

## 7. Running Tests

### Full Suite

```bash
python -m pytest tests/ -v
```

### Specific Test Files

```bash
# Unit tests only
python -m pytest tests/test_scoring.py tests/test_escalation.py tests/test_question_selector.py -v

# API integration tests
python -m pytest tests/test_api_intake.py tests/test_api_dashboard.py -v

# End-to-end pipeline tests
python -m pytest tests/test_e2e_auto_accident.py tests/test_e2e_slip_and_fall.py tests/test_e2e_other_pi.py -v
```

### Test Categories

| File | Tests | What it covers |
|------|-------|----------------|
| `test_db_schema.py` | 9 | Tables, FKs, indexes |
| `test_templates.py` | 13 | Template loading + validation |
| `test_state_machine.py` | 19 | All form paths + conditions |
| `test_question_selector.py` | 13 | Chat question selection |
| `test_scoring.py` | 32 | Every scoring ladder rung |
| `test_escalation.py` | 13 | Escalation triggers |
| `test_llm_client.py` | 8 | LLM placeholder |
| `test_memo_generator.py` | 21 | All memo sections |
| `test_followup.py` | 12 | Follow-up scheduling |
| `test_document_upload.py` | 14 | File upload + extraction |
| `test_api_intake.py` | 16 | Intake API flow |
| `test_api_dashboard.py` | 11 | Dashboard API |
| `test_e2e_auto_accident.py` | 1 | Full auto accident pipeline |
| `test_e2e_slip_and_fall.py` | 1 | Full slip & fall pipeline |
| `test_e2e_other_pi.py` | 1 | Full other PI pipeline |

---

## 8. API Quick Reference

### Intake Flow

```
POST /api/lead/start         →  Start new intake, get first form step
POST /api/lead/form          →  Submit form step, get next step
POST /api/lead/message       →  Send chat message, get next question
POST /api/lead/upload/{id}   →  Upload a document
POST /api/lead/{id}/finish   →  Finish intake, get score + memo
```

### Lead Queries

```
GET /api/lead/{id}/status    →  Lead status, score, scheduling link
GET /api/lead/{id}/memo      →  Full attorney memo
```

### Dashboard

```
GET  /api/dashboard/leads        →  List all leads (paginated, filterable)
GET  /api/dashboard/lead/{id}    →  Detailed lead view
GET  /api/dashboard/config       →  Firm configuration
PUT  /api/dashboard/config       →  Update firm configuration
```

### Example: Complete Auto Accident Intake

```bash
# 1. Start
RESP=$(curl -s -X POST http://localhost:8000/api/lead/start \
  -H "Content-Type: application/json" \
  -d '{"firm_slug": "test-firm", "case_type": "auto_accident"}')
TOKEN=$(echo $RESP | python -c "import sys,json; print(json.load(sys.stdin)['session_token'])")
LEAD_ID=$(echo $RESP | python -c "import sys,json; print(json.load(sys.stdin)['lead_id'])")

# 2. Submit form steps
curl -s -X POST http://localhost:8000/api/lead/form \
  -H "Content-Type: application/json" \
  -d "{\"session_token\": \"$TOKEN\", \"step_id\": \"step_1\", \"fields\": {\"case_type\": \"auto_accident\"}}"

curl -s -X POST http://localhost:8000/api/lead/form \
  -H "Content-Type: application/json" \
  -d "{\"session_token\": \"$TOKEN\", \"step_id\": \"step_2a\", \"fields\": {\"accident_type\": \"rear_end\"}}"

# ... continue for steps 3a through 7a ...

# 3. Chat messages (after form reaches chat phase)
curl -s -X POST http://localhost:8000/api/lead/message \
  -H "Content-Type: application/json" \
  -d "{\"session_token\": \"$TOKEN\", \"message\": \"The other driver ran a red light.\"}"

# 4. Finish
curl -s -X POST http://localhost:8000/api/lead/$LEAD_ID/finish \
  -H "Content-Type: application/json" \
  -d "{\"session_token\": \"$TOKEN\"}"

# 5. Get memo
curl -s http://localhost:8000/api/lead/$LEAD_ID/memo | python -m json.tool
```

---

## 9. LLM Integration

The system ships in **placeholder mode** — all LLM calls return deterministic test responses. This means:
- The full pipeline works without any LLM dependency
- All tests pass without external API calls
- You can demo the system immediately

### Where LLM is Used (5 Touchpoints)

| # | File | Purpose | Fallback |
|---|------|---------|----------|
| 1 | `engine/field_extractor.py` | Extract structured fields from free text | Store raw text |
| 2 | `engine/intake_engine.py` | Polish question phrasing | Use raw template text |
| 3 | `memo/summary_writer.py` | Generate memo summary paragraph | Template-based summary |
| 4 | `documents/extractor.py` | Extract document metadata | Guess from filename |
| 5 | `engine/question_selector.py` | Detect already-answered questions | Ask anyway |

### Switching to a Real LLM

#### Option A: OpenAI

```bash
# .env
LLM_PROVIDER=openai
LLM_API_KEY=sk-your-key-here
LLM_MODEL=gpt-4o
```

Then uncomment the OpenAI section in `app/llm/client.py` (lines ~85-100).

Install: `pip install openai`

#### Option B: Anthropic (Claude)

```bash
# .env
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-your-key-here
LLM_MODEL=claude-sonnet-4-20250514
```

Uncomment the Anthropic section in `app/llm/client.py` (lines ~105-120).

Install: `pip install anthropic`

#### Option C: Local (Ollama)

```bash
# .env
LLM_PROVIDER=local
LLM_API_URL=http://localhost:11434/api/generate
LLM_MODEL=llama3
```

Uncomment the Local section in `app/llm/client.py` (lines ~125-140).

Requires: Ollama running locally with a model pulled.

### Important: LLM is Never the Master

The system is designed so that **LLM failure never breaks the pipeline**:
- Scoring is 100% deterministic (no LLM)
- If field extraction fails, raw text is preserved
- If question polish fails, raw template text is used
- If memo summary fails, a template-based summary is generated

---

## 10. Production Deployment

### Option A: Bare Metal / VM

```bash
# 1. Clone and setup
git clone <repo-url> /opt/intake
cd /opt/intake
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Edit .env: set DEBUG=False, configure LLM/SMTP if needed

# 3. Create systemd service
sudo tee /etc/systemd/system/intake.service << 'EOF'
[Unit]
Description=Privacce Intake System
After=network.target

[Service]
Type=simple
User=intake
WorkingDirectory=/opt/intake
Environment=PATH=/opt/intake/venv/bin
ExecStart=/opt/intake/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable intake
sudo systemctl start intake

# 4. Check status
sudo systemctl status intake
curl http://localhost:8000/health
```

### Option B: Docker

Create a `Dockerfile`:

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create upload directory
RUN mkdir -p /app/uploads

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```

Create a `.dockerignore`:

```
venv/
__pycache__/
*.pyc
*.db
uploads/
.env
.pytest_cache/
```

Build and run:

```bash
docker build -t intake .
docker run -d \
  --name intake \
  -p 8000:8000 \
  -v intake-data:/app/data \
  -v intake-uploads:/app/uploads \
  -e INTAKE_DB_PATH=/app/data/intake.db \
  -e UPLOAD_DIR=/app/uploads \
  -e DEBUG=False \
  intake
```

### nginx Reverse Proxy

```nginx
server {
    listen 80;
    server_name intake.yourdomain.com;

    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### SSL with Let's Encrypt

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d intake.yourdomain.com
```

### Production Checklist

- [ ] Set `DEBUG=False` in `.env`
- [ ] Set up proper CORS origins in `app/main.py` (replace `allow_origins=["*"]`)
- [ ] Configure LLM provider and API key
- [ ] Configure SMTP for follow-up emails
- [ ] Set up nginx reverse proxy with SSL
- [ ] Set up log rotation (logs go to stdout)
- [ ] Set up database backups (cron job copying the SQLite file)
- [ ] Set up monitoring (health check endpoint: `/health`)
- [ ] Review upload directory permissions
- [ ] Set unique `scheduling_link` per firm via dashboard API

---

## 11. Adding a New Practice Area Template

One of the key design decisions: adding a new practice area requires **only a JSON file**. No code changes.

### Step 1: Create the Template JSON

Create `app/templates/medical_malpractice.json`:

```json
{
    "id": "medical_malpractice",
    "name": "Medical Malpractice",
    "practice_area": "personal_injury",
    "version": 1,
    "steps": [
        {
            "id": "step_1",
            "title": "Case Type",
            "fields": [
                {
                    "key": "case_type",
                    "type": "buttons",
                    "label": "What type of case?",
                    "options": [
                        {"value": "auto_accident", "label": "Auto Accident"},
                        {"value": "slip_and_fall", "label": "Slip & Fall"},
                        {"value": "medical_malpractice", "label": "Medical Malpractice"},
                        {"value": "other_pi", "label": "Other"}
                    ]
                }
            ],
            "routing": {
                "field": "case_type",
                "routes": {
                    "medical_malpractice": "step_2mm",
                    "auto_accident": "__template:auto_accident:step_2a",
                    "slip_and_fall": "__template:slip_and_fall:step_2b",
                    "other_pi": "__template:other_pi:step_2c"
                }
            }
        },
        {
            "id": "step_2mm",
            "title": "Provider Type",
            "fields": [
                {
                    "key": "provider_type",
                    "type": "buttons",
                    "label": "What type of medical provider?",
                    "options": [
                        {"value": "hospital", "label": "Hospital"},
                        {"value": "doctor", "label": "Doctor/Surgeon"},
                        {"value": "dentist", "label": "Dentist"},
                        {"value": "other", "label": "Other"}
                    ]
                }
            ],
            "routing": {"field": "provider_type", "default": "step_3mm"}
        }
        // ... more steps ...
    ],
    "essential_fields": ["case_type", "provider_type", "incident_date", "injury_status", "contact_email"],
    "chat_transition": "__phase:chat"
}
```

### Step 2: Register the Template

In `app/templates/loader.py`, add to the `TEMPLATE_FILES` dict:

```python
TEMPLATE_FILES = {
    "auto_accident": "auto_accident.json",
    "slip_and_fall": "slip_and_fall.json",
    "other_pi": "other_pi.json",
    "medical_malpractice": "medical_malpractice.json",  # New!
}
```

### Step 3: Add to Case Type enum

In `app/models/enums.py`:

```python
class CaseType(str, Enum):
    AUTO_ACCIDENT = "auto_accident"
    SLIP_AND_FALL = "slip_and_fall"
    OTHER_PI = "other_pi"
    MEDICAL_MALPRACTICE = "medical_malpractice"  # New!
```

### Step 4: Update existing templates' step_1

Add the new case type option to step_1 routing in all existing templates.

### Step 5: Write tests

```bash
python -m pytest tests/ -v  # Existing tests still pass
# Write test_e2e_medical_malpractice.py following the same pattern
```

---

## 12. Monitoring & Troubleshooting

### Health Check

```bash
curl http://localhost:8000/health
```

### Logs

All logs go to stdout/stderr. In production with systemd:

```bash
journalctl -u intake -f
```

Key log prefixes:
- `audit` - Every API request with timing
- `app.engine.intake_engine` - Intake flow events
- `app.scoring.engine` - Score calculations
- `app.escalation.engine` - Escalation triggers
- `app.llm.client` - LLM calls (or placeholder mode)

### Common Issues

**"Unknown firm: xxx"**
The firm doesn't exist in the database. Create it via SQL or the dashboard API seed script.

**"Invalid session token"**
The session token is wrong or the lead doesn't exist. Tokens are generated at `/api/lead/start`.

**Tests fail with "database is locked"**
SQLite WAL mode should handle this, but if tests run in parallel, they may conflict. Run with `-p no:xdist`.

**LLM timeout errors**
Increase `LLM_TIMEOUT` in `.env`. Or switch to `LLM_PROVIDER=placeholder` to bypass LLM entirely.

**File upload fails**
Check that `UPLOAD_DIR` exists and is writable. Check that the file type is in the allowed list (pdf, jpg, jpeg, png).

### Database Recovery

The SQLite database uses WAL mode for crash safety. If the database gets corrupted:

```bash
sqlite3 intake.db ".recover" | sqlite3 intake-recovered.db
```

---

## 13. Architecture Overview

### Data Flow

```
Client → API Router → Intake Engine → State Machine (pure logic)
                          ↓
                    Database (SQLite)
                          ↓
                    Scoring Engine (deterministic)
                          ↓
                    Escalation Engine
                          ↓
                    Memo Generator ← LLM (optional, with fallback)
                          ↓
                    Follow-up Scheduler
```

### Key Design Decisions

| Decision | Why |
|----------|-----|
| SQLite (not Postgres) | Single-file, zero-config, WAL handles concurrent reads. Perfect for V1. |
| Deterministic scoring | Same inputs = same score. Lawyers must trust it. No LLM in scoring. |
| Template-agnostic state machine | Adding a new practice area = adding a JSON file. |
| LLM as a tool, not master | If LLM fails, raw text is preserved, scoring works, system continues. |
| Key-value `lead_fields` | Different templates have different fields. No schema migration needed. |
| `scheduling_link` is just a URL | No calendar integration. Firm provides their Calendly/Bookings link. |

### Scoring Rubric

| Dimension | Max | What it measures |
|-----------|-----|------------------|
| Injury | 25 | Treatment level (surgery=25, none=0) |
| Liability | 25 | Fault clarity (clear=25, unknown=0) |
| Timeliness | 20 | Time since incident (<6mo=20, >3yr=0) |
| Insurance | 15 | Coverage status (known+claim#=15, none=0) |
| Completeness | 15 | Data completeness (all=15, minimal=0) |

**Buckets:** 70-100 = Qualified, 40-69 = Borderline, 0-39 = Reject

### Escalation Categories

| Category | Default | Triggers |
|----------|---------|----------|
| HIGH_VALUE | Active | Surgery + clear liability, commercial vehicle, score >= 85 |
| SEVERITY | Inactive | Surgery, ER + ongoing treatment |
| TIME_CRITICAL | Inactive | Near statute of limitations |

---

## Quick Start Summary

```bash
# 1. Setup
python -m venv venv && venv/Scripts/activate  # Windows
pip install -r requirements.txt
cp .env.example .env

# 2. Test
python -m pytest tests/ -v  # 202 tests pass

# 3. Run
python run.py  # http://localhost:8000

# 4. Verify
curl http://localhost:8000/health
curl http://localhost:8000/docs  # Interactive API docs
```

That's it. You're deployed.
