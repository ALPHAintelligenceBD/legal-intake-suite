# Immigration Intake System - Deployment Guide

## 1. Prerequisites

- Python 3.11 or higher
- pip (Python package manager)
- Git (for version control)
- 512 MB RAM minimum (SQLite is lightweight)
- Stable internet connection (only needed for real LLM/search providers)

## 2. Installation

```bash
# Clone or copy the project
cd immigration-intake

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## 3. Environment Configuration

Copy `.env.example` to `.env` and configure:

```bash
cp .env.example .env
```

### Required Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_PATH` | `intake.db` | SQLite database file path |
| `UPLOAD_DIR` | `uploads` | Directory for document uploads |

### LLM Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `placeholder` | LLM provider: `placeholder`, `openai`, `anthropic`, `local` |
| `LLM_API_KEY` | (empty) | API key for LLM provider |
| `LLM_MODEL` | (empty) | Model name (e.g., `gpt-4o`, `claude-sonnet-4-20250514`) |
| `LLM_TIMEOUT` | `30` | LLM call timeout in seconds |

### Search / Enrichment Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SEARCH_API_PROVIDER` | `placeholder` | Search provider: `placeholder`, `google`, `bing` |
| `SEARCH_API_KEY` | (empty) | API key for search provider |
| `SEARCH_MAX_RESULTS` | `5` | Max results per search query |
| `ENRICHMENT_ENABLED` | `true` | Enable/disable enrichment crawler |

### Server Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SERVER_HOST` | `0.0.0.0` | Server bind address |
| `SERVER_PORT` | `8000` | Server port |

### Dashboard Authentication

| Variable | Default | Description |
|----------|---------|-------------|
| `DASHBOARD_USERNAME` | (empty) | Dashboard username (empty = auth disabled) |
| `DASHBOARD_PASSWORD` | (empty) | Dashboard password |

### Email Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `EMAIL_PROVIDER` | `placeholder` | Email provider: `placeholder`, `smtp` |
| `SMTP_HOST` | (empty) | SMTP server hostname |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_USERNAME` | (empty) | SMTP username |
| `SMTP_PASSWORD` | (empty) | SMTP password |
| `EMAIL_FROM` | (empty) | From email address |

## 4. Database Initialization

The database initializes automatically on first startup. To initialize manually:

```python
from app.db.connection import get_db
from app.db.schema import init_db
from app.templates.loader import init_templates
from app.config import settings

with get_db(settings.db_path) as conn:
    init_db(conn)
    init_templates(conn)
```

### Creating a Firm

Every intake requires a firm. Create one in the database:

```python
from app.db.connection import get_db
from app.config import settings

with get_db(settings.db_path) as conn:
    conn.execute("""
        INSERT INTO firms (name, slug, contact_email, notification_emails,
            scheduling_link, score_threshold_qualified, score_threshold_borderline,
            active_escalation_categories, enrichment_enabled, enrichment_weights,
            created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
    """, (
        "My Law Firm",           # name
        "my-firm",               # slug (used in API URLs)
        "admin@myfirm.com",      # contact email
        '["admin@myfirm.com"]',  # notification emails (JSON array)
        "",                      # scheduling link (e.g., Calendly URL)
        70,                      # score threshold for "qualified"
        40,                      # score threshold for "borderline"
        '["DEADLINE_CRITICAL", "DETENTION"]',  # active escalation categories
        1,                       # enrichment enabled (1=yes, 0=no)
        '{}',                    # enrichment weights (JSON object)
    ))
```

Or via the dashboard API after starting the server.

## 5. Running in Development

```bash
python run.py
```

Server starts at `http://localhost:8000`. Verify:

```bash
curl http://localhost:8000/health
# {"status": "ok", "llm_provider": "placeholder", "search_provider": "placeholder", "enrichment_enabled": true}
```

## 6. Running in Production

### Using uvicorn directly

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Using gunicorn (Linux/Mac)

```bash
gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

### Reverse Proxy (nginx)

```nginx
server {
    listen 80;
    server_name intake.yourfirm.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    client_max_body_size 20M;  # For document uploads
}
```

### Process Management (systemd)

```ini
[Unit]
Description=Immigration Intake System
After=network.target

[Service]
User=www-data
WorkingDirectory=/opt/immigration-intake
ExecStart=/opt/immigration-intake/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4
Restart=always
Environment="DATABASE_PATH=/opt/immigration-intake/intake.db"

[Install]
WantedBy=multi-user.target
```

## 7. Connecting a Real LLM Provider

### OpenAI

1. Get an API key from https://platform.openai.com
2. Set environment variables:
   ```
   LLM_PROVIDER=openai
   LLM_API_KEY=sk-...
   LLM_MODEL=gpt-4o
   ```
3. Install the OpenAI package: `pip install openai`
4. In `app/llm/client.py`, uncomment the OpenAI provider section (lines ~115-129)
5. Restart the server

### Anthropic

1. Get an API key from https://console.anthropic.com
2. Set environment variables:
   ```
   LLM_PROVIDER=anthropic
   LLM_API_KEY=sk-ant-...
   LLM_MODEL=claude-sonnet-4-20250514
   ```
3. Install the Anthropic package: `pip install anthropic`
4. In `app/llm/client.py`, uncomment the Anthropic provider section (lines ~136-148)
5. Restart the server

### Local LLM (Ollama)

1. Install Ollama from https://ollama.ai
2. Pull a model: `ollama pull llama3`
3. Set environment variables:
   ```
   LLM_PROVIDER=local
   LLM_API_URL=http://localhost:11434/api/generate
   LLM_MODEL=llama3
   ```
4. Install httpx: `pip install httpx`
5. In `app/llm/client.py`, uncomment the local provider section (lines ~155-171)
6. Restart the server

## 8. Connecting a Real Search API

### Google Custom Search

1. Create a Custom Search Engine at https://programmablesearchengine.google.com
2. Get an API key from https://console.cloud.google.com
3. Set environment variables:
   ```
   SEARCH_API_PROVIDER=google
   SEARCH_API_KEY=AIza...
   ```
4. In `app/enrichment/crawler.py`, uncomment and implement the Google provider class
5. Restart the server

### Bing Web Search

1. Create a Bing Search resource in Azure Portal
2. Get the API key
3. Set environment variables:
   ```
   SEARCH_API_PROVIDER=bing
   SEARCH_API_KEY=...
   ```
4. In `app/enrichment/crawler.py`, uncomment and implement the Bing provider class
5. Restart the server

## 9. Enabling Email Sending

1. Configure SMTP settings:
   ```
   EMAIL_PROVIDER=smtp
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=your-email@gmail.com
   SMTP_PASSWORD=your-app-password
   EMAIL_FROM=noreply@yourfirm.com
   ```
2. In `app/followup/sender.py`, uncomment and implement the SMTP sending logic
3. Restart the server

For Gmail: Use an App Password (not your regular password). Enable 2FA first, then generate an App Password at https://myaccount.google.com/apppasswords.

## 10. Dashboard Authentication Setup

Set both variables to enable HTTP Basic Auth on dashboard endpoints:

```
DASHBOARD_USERNAME=admin
DASHBOARD_PASSWORD=your-secure-password
```

When both are empty (default), dashboard endpoints are accessible without authentication.

Intake endpoints (`/api/lead/*`, `/api/intake/*`) are never auth-protected — they are meant to be public-facing.

## 11. Adding a New Case Category

To add a new immigration case type (e.g., "U-Visa"):

1. **Create the template JSON** at `app/templates/u_visa.json` following the structure of existing templates. Include:
   - `id`: unique slug (e.g., `"u_visa"`)
   - `steps`: array of form steps with fields
   - `essential_fields`: array of required field keys
   - Last step must have `"next": "__phase:chat"`

2. **Register in loader.py**: Add `"u_visa": "u_visa.json"` to the `TEMPLATE_FILES` dict

3. **Add to step_1 routing**: In every template's `step_1`, add the new case type to the options and routing

4. **Add CaseType enum**: Add `U_VISA = "u_visa"` to `app/models/enums.py`

5. **Add eligibility rules**: Create `assess_u_visa()` in `app/eligibility/rules.py` and register it in `app/eligibility/engine.py`

6. **Add scoring fallback**: Add a `case_type == "u_visa"` branch in `score_eligibility_strength()` fallback section

7. **Add memo detail**: Add a `case_type == "u_visa"` branch in `_build_immigration_detail()` and `_build_template_summary()`

8. **Write tests**: Add E2E test file `tests/test_e2e_u_visa.py`

9. **Re-initialize templates**: Restart the server or call `init_templates()` to register the new template in the database

## 12. Customizing Scoring Thresholds Per Firm

Each firm has two score thresholds stored in the `firms` table:

- `score_threshold_qualified` (default: 70) — scores at or above this are "qualified"
- `score_threshold_borderline` (default: 40) — scores at or above this (but below qualified) are "borderline"
- Below borderline = "reject"

Update via dashboard API:

```bash
curl -X PUT http://localhost:8000/api/dashboard/config \
  -H "Content-Type: application/json" \
  -d '{"firm_slug": "my-firm", "score_threshold_qualified": 75, "score_threshold_borderline": 45}'
```

Or directly in the database:

```sql
UPDATE firms SET score_threshold_qualified = 75, score_threshold_borderline = 45
WHERE slug = 'my-firm';
```

## 13. Customizing Enrichment Weights Per Firm

Enrichment dimensions are scored 0-25 each. Firm weights (0-100) adjust how each dimension is weighted:

- Weight 50 = neutral (1x multiplier, default)
- Weight 100 = double importance (2x, capped at 25)
- Weight 0 = dimension ignored

Update via dashboard API:

```bash
curl -X PUT http://localhost:8000/api/dashboard/enrichment-config \
  -H "Content-Type: application/json" \
  -d '{
    "firm_slug": "my-firm",
    "enrichment_enabled": true,
    "enrichment_weights": {
      "country_conditions": 80,
      "occupation_analysis": 30,
      "financial_profile": 50,
      "case_success_likelihood": 70
    }
  }'
```

## 14. Troubleshooting

### Database locked

SQLite uses file-level locking. If you see "database is locked":
- Ensure only one writer at a time (WAL mode helps with concurrent reads)
- Check for orphaned connections
- Restart the server
- If persistent, check if another process has the `.db` file open

### LLM timeout

- Increase `LLM_TIMEOUT` in `.env`
- Check your API key is valid
- Check the provider's status page for outages
- The system falls back to placeholder responses on timeout — no data is lost

### Search quota exceeded

- Reduce `SEARCH_MAX_RESULTS` in `.env`
- Google Custom Search: 100 free queries/day
- Bing: varies by tier
- The enrichment module will log a warning and skip enrichment (intake still completes)

### Upload failures

- Check `UPLOAD_DIR` exists and is writable
- Default max file size is 10 MB
- Supported formats: PDF, JPG, JPEG, PNG, TIFF, HEIC, DOCX

### Tests failing

```bash
# Run all tests
python -m pytest tests/ -v

# Run a specific test file
python -m pytest tests/test_eligibility.py -v

# Run with debug output
python -m pytest tests/ -v --tb=long -s
```

## 15. Log Format and Debugging

The application uses Python's standard `logging` module. Key loggers:

| Logger Name | What It Logs |
|-------------|-------------|
| `app.engine.intake_engine` | Intake flow: start, form submit, chat, finish |
| `app.llm.client` | LLM calls: purpose, provider, response |
| `app.enrichment.*` | Enrichment crawling, analysis, scoring |
| `app.eligibility.engine` | Eligibility assessments |
| `app.escalation.engine` | Escalation triggers |
| `app.memo.generator` | Memo generation |

Enable debug logging:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Audit Trail

Every state change is logged in the `events` table:

```sql
SELECT event_type, detail, created_at
FROM events
WHERE lead_id = ?
ORDER BY created_at;
```

Event types: `INTAKE_STARTED`, `FORM_SUBMITTED`, `CHAT_MESSAGE_SENT`, `INTAKE_FINISHED`, `SCORE_CALCULATED`, `ESCALATION_TRIGGERED`, `MEMO_GENERATED`, `FOLLOWUP_SCHEDULED`, `ENRICHMENT_COMPLETED`, `ELIGIBILITY_ASSESSED`, `DOCUMENT_UPLOADED`

## 16. Database Schema Reference

### 12 Tables

| Table | Purpose |
|-------|---------|
| `firms` | Law firm configuration (slug, thresholds, escalation, enrichment) |
| `templates` | Registered intake templates (JSON config) |
| `leads` | Client intake leads (status, phase, scores, memo) |
| `lead_fields` | Key-value field storage per lead |
| `messages` | Chat transcript (role, content, metadata) |
| `events` | Audit trail of all state changes |
| `documents` | Uploaded document metadata |
| `escalation_configs` | Per-firm escalation category toggles |
| `followups` | Scheduled follow-up emails |
| `consents` | Client consent records |
| `enrichment_results` | Web search enrichment data per dimension |
| `eligibility_assessments` | Eligibility pathway assessments |

### Key Relationships

- `leads.firm_id` -> `firms.id`
- `lead_fields.lead_id` -> `leads.id`
- `messages.lead_id` -> `leads.id`
- `events.lead_id` -> `leads.id`
- `documents.lead_id` -> `leads.id`
- `enrichment_results.lead_id` -> `leads.id`
- `eligibility_assessments.lead_id` -> `leads.id`
- `followups.lead_id` -> `leads.id`

## 17. API Endpoint Reference

### Intake Endpoints (Public)

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/lead/start` | Start a new intake session |
| `POST` | `/api/lead/form-submit` | Submit a form step |
| `POST` | `/api/lead/chat-message` | Send a chat message |
| `POST` | `/api/lead/{id}/finish` | Complete the intake |
| `GET` | `/api/lead/{id}/eligibility` | Get eligibility assessment |
| `GET` | `/api/lead/{id}/enrichment` | Get enrichment results |
| `POST` | `/api/lead/{id}/upload` | Upload a document |
| `GET` | `/health` | Health check |

### Dashboard Endpoints (Auth-protected when configured)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/dashboard/leads` | List leads (paginated, filterable) |
| `GET` | `/api/dashboard/lead/{id}` | Get lead detail with memo |
| `GET` | `/api/dashboard/config` | Get firm configuration |
| `PUT` | `/api/dashboard/config` | Update firm configuration |
| `PUT` | `/api/dashboard/enrichment-config` | Update enrichment settings |

### Example: Full Intake Flow

```bash
# 1. Start intake
curl -X POST http://localhost:8000/api/lead/start \
  -H "Content-Type: application/json" \
  -d '{"firm_slug": "my-firm", "case_type": "family_based"}'
# Returns: {"lead_id": 1, "session_token": "abc123", "step": {...}}

# 2. Submit form steps (repeat for each step)
curl -X POST http://localhost:8000/api/lead/form-submit \
  -H "Content-Type: application/json" \
  -d '{"session_token": "abc123", "fields": {"case_type": "family_based"}}'

# 3. Send chat messages (when phase transitions to chat)
curl -X POST http://localhost:8000/api/lead/chat-message \
  -H "Content-Type: application/json" \
  -d '{"session_token": "abc123", "message": "My spouse and I married in 2020..."}'

# 4. Finish intake
curl -X POST http://localhost:8000/api/lead/1/finish \
  -H "Content-Type: application/json" \
  -d '{"session_token": "abc123"}'
# Returns: {"score_total": 75, "score_bucket": "qualified", "memo": {...}, ...}

# 5. Check eligibility
curl http://localhost:8000/api/lead/1/eligibility
# Returns: {"assessments": [...]}

# 6. Check enrichment
curl http://localhost:8000/api/lead/1/enrichment
# Returns: {"dimensions": [...], "total_weighted_score": ...}
```
