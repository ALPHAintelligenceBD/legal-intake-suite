# Deployment Guide: Accounting & CRM Agent for NY Solo Lawyers

**Version:** 2.0.0
**Target Users:** New York Solo Lawyers
**Author:** BHR Receipt Agent

---

## Table of Contents

1. [Overview](#overview)
2. [System Requirements](#system-requirements)
3. [Installation](#installation)
4. [Configuration](#configuration)
5. [Database Setup](#database-setup)
6. [Running the Application](#running-the-application)
7. [API Endpoints Reference](#api-endpoints-reference)
8. [Scheduled Jobs](#scheduled-jobs)
9. [Feature Guide](#feature-guide)
10. [Testing](#testing)
11. [Troubleshooting](#troubleshooting)
12. [Security Considerations](#security-considerations)

---

## Overview

This system provides an agentic AI-powered accounting and CRM solution designed specifically for New York solo lawyers. Key features include:

### Accounting Features
- **Invoice Management**: Create, approve, and track invoices with human-in-the-loop approval
- **Payment Recording**: Full and partial payments with automatic status updates
- **Payment Reminders**: Auto-generated reminders with tone escalation
- **Unbilled Work Detection**: Alerts for BHR hours not yet invoiced
- **Document Generation**: Engagement letters, closing letters, fee agreements (NY Part 1215 compliant)

### CRM Features
- **Client Health Monitoring**: Automated health score calculation with alerts
- **Proactive Communication**: Suggestions for client check-ins
- **Birthday/Holiday Emails**: Automated relationship email suggestions
- **Contact History**: Complete communication logging
- **Retainer Management**: Track and apply retainer funds

### Voice Commands
- Natural language voice command processing
- LLM-based intent parsing with fallback
- 70% confidence threshold with confirmation flow
- Client name disambiguation

---

## System Requirements

### Software Requirements
- Python 3.10 or higher
- SQLite 3
- Ollama (for LLM features)

### Python Dependencies
```bash
pip install -r requirements.txt
```

**Core Dependencies:**
```
fastapi>=0.104.0
uvicorn>=0.24.0
pydantic>=2.5.0
httpx>=0.25.0
chromadb>=0.4.0
python-multipart>=0.0.6
python-jose>=3.3.0
passlib>=1.7.4
bcrypt>=4.0.0
```

### Optional Dependencies
- SMTP server (for email sending)
- Whisper ASR (for voice command transcription)

---

## Installation

### Step 1: Clone/Copy Project

```bash
# Copy the project files to your server
cp -r FinalAccountingAndCrmAgent /opt/accounting-crm/
cd /opt/accounting-crm/
```

### Step 2: Create Virtual Environment

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
venv\Scripts\activate     # Windows
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Install Ollama (for LLM features)

```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull the required model
ollama pull llama3.1:8b
```

---

## Configuration

### Environment Variables

Create a `.env` file in the project root:

```env
# Database
ACCOUNTING_DB_PATH=./accounting.db

# Ollama LLM
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.1:8b

# Email (Optional)
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=your-email@example.com
SMTP_PASSWORD=your-password
SMTP_FROM_EMAIL=noreply@yourfirm.com

# Security
SECRET_KEY=your-secret-key-here
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30

# Voice Commands
VOICE_CONFIDENCE_THRESHOLD=0.70
```

### Health Score Configuration

Health scores are calculated using weighted factors:

| Factor | Weight | Description |
|--------|--------|-------------|
| Contact Days | 30% | Days since last client contact |
| Payment Promptness | 25% | Historical payment timing |
| Outstanding Balance | 15% | Current amount owed |
| Engagement | 30% | Active matters, responses, follow-ups |

### Scheduler Configuration

Default job schedules (configurable in `accounting_scheduler.py`):

| Job | Interval | Default Time |
|-----|----------|--------------|
| Reminder Check | 3 hours | Rolling |
| Daily Summary | 24 hours | 9:00 AM UTC |
| Weekly Trend | 168 hours | Monday 9:00 AM UTC |
| Health Score Calculation | 24 hours | Midnight UTC |
| Communication Suggestions | 24 hours | 9:00 AM UTC |
| Birthday/Holiday Check | 24 hours | 8:00 AM UTC |

---

## Database Setup

### Initialize Database

The database is automatically initialized on first run. To manually initialize:

```python
from accounting_db import init_accounting_db
init_accounting_db()
```

### Database Tables

**Core Tables:**
- `clients` - Client information
- `invoices` - Invoice records
- `retainers` - Retainer agreements
- `payment_log` - Payment audit trail
- `pending_approvals` - Human-in-the-loop approval queue
- `notification_log` - System notifications

**New Tables (v2.0):**
- `client_health_scores` - Health score history
- `email_queue` - Email approval queue
- `email_config` - Per-user email settings
- `email_log` - Email audit trail
- `holiday_calendar` - Holiday definitions
- `voice_command_log` - Voice command audit
- `bhr_invoice_links` - BHR to invoice tracking

### Database Migrations

For existing installations, run migrations:

```python
from accounting_db import run_migrations
run_migrations()
```

---

## Running the Application

### Development Mode

```bash
uvicorn SLSMAIN:app --reload --host 0.0.0.0 --port 8000
```

### Production Mode

```bash
uvicorn SLSMAIN:app --host 0.0.0.0 --port 8000 --workers 4
```

### With Gunicorn (Recommended for Production)

```bash
gunicorn SLSMAIN:app -w 4 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000
```

### Verify Installation

```bash
curl http://localhost:8000/health
# Expected: {"status": "healthy"}
```

---

## API Endpoints Reference

### Accounting Router (`/accounting`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/invoices` | Create invoice (pending approval) |
| GET | `/invoices` | List invoices |
| GET | `/invoices/{id}` | Get invoice details |
| POST | `/invoices/{id}/mark-paid` | Record payment |
| GET | `/invoices/unbilled-check/{case_id}` | Check for unbilled work |
| GET | `/approvals` | List pending approvals |
| POST | `/approvals/{id}/approve` | Approve action |
| POST | `/approvals/{id}/reject` | Reject action |
| GET | `/email/queue` | List pending emails |
| POST | `/email/queue/{id}/approve` | Approve email |
| POST | `/documents/generate` | Generate legal document |

### CRM Router (`/crm`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/clients` | Create client (pending approval) |
| GET | `/clients` | List clients |
| GET | `/clients/{id}` | Get client details |
| PUT | `/clients/{id}` | Update client |
| GET | `/clients/{id}/health` | Get client health score |
| POST | `/clients/{id}/contacts` | Log contact |
| GET | `/health/alerts` | List health alerts |
| POST | `/health/recalculate` | Recalculate all health scores |
| GET | `/communications/suggestions` | Get communication suggestions |
| POST | `/communications/queue-checkin/{id}` | Queue check-in email |
| POST | `/communications/queue-birthday/{id}` | Queue birthday email |

### Voice Router (`/voice`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/command` | Process voice command |
| POST | `/confirm` | Confirm low-confidence command |
| POST | `/disambiguate` | Select from client matches |
| GET | `/history` | Get voice command history |

---

## Scheduled Jobs

### Enabling Scheduler

The scheduler runs automatically via database polling on each API request. For standalone operation:

```python
import asyncio
from accounting_scheduler import check_and_run_scheduled_jobs

async def run_scheduler():
    while True:
        await check_and_run_scheduled_jobs(user_id=1)
        await asyncio.sleep(60)  # Check every minute

asyncio.run(run_scheduler())
```

### Manual Job Triggers

```python
from accounting_scheduler import (
    trigger_reminder_check,
    trigger_daily_summary,
    trigger_weekly_trend,
    trigger_health_score_calculation,
    trigger_communication_suggestions,
    trigger_birthday_holiday_check,
)

# Example: Manually trigger health score recalculation
await trigger_health_score_calculation(user_id=1)
```

---

## Feature Guide

### Human-in-the-Loop Approval

All write operations (create, update, delete) go through the approval system:

1. **Action Requested** → Creates `pending_approval` record
2. **Lawyer Reviews** → Views in dashboard or API
3. **Approve/Reject** → Executes or discards action
4. **Audit Trail** → All actions logged

### Voice Commands

Supported command patterns:

```
"Generate an invoice for [client] for [description]"
"Send a reminder to [client]"
"Mark invoice [number] as paid"
"Add a new client named [name]"
"Schedule a follow-up with [client] for [date]"
"Log a phone call with [client] about [subject]"
"What invoices are outstanding?"
"What is the health score for [client]?"
```

### Email Queue System

All emails go through the queue:

1. **Queue Email** → Added with `requires_approval` flag
2. **Review Draft** → Lawyer can edit subject/body
3. **Approve** → Email marked for sending
4. **Send** → Via SMTP or mailto: link
5. **Log** → Recorded in email_log

### Document Templates

Available templates:

1. **Engagement Letter** - NY Part 1215 compliant
2. **Closing Letter** - Matter conclusion
3. **Fee Agreement** - Hourly, fixed, or contingency
4. **Status Update Letter** - Case progress

---

## Testing

### Run All Tests

```bash
cd tests
pytest -v
```

### Run Specific Test File

```bash
pytest test_health_calculator.py -v
```

### Run with Coverage

```bash
pytest --cov=. --cov-report=html
```

### Test Categories

| File | Coverage |
|------|----------|
| `test_accounting_router.py` | Invoice, payment, approval workflows |
| `test_crm_router.py` | Client, health score, communication |
| `test_voice_commands.py` | Voice parsing, handlers |
| `test_email_service.py` | Email queue, sending |
| `test_health_calculator.py` | Health score calculation |
| `test_scheduler_jobs.py` | Background jobs |
| `test_document_templates.py` | Legal document generation |
| `test_integration.py` | End-to-end workflows |

---

## Troubleshooting

### Common Issues

**Database locked:**
```bash
# Ensure only one instance is running
ps aux | grep uvicorn
```

**Ollama not responding:**
```bash
# Check Ollama status
curl http://localhost:11434/api/tags

# Restart Ollama
systemctl restart ollama
```

**Health scores not calculating:**
```python
# Check if clients have invoices (required for scoring)
# New clients without invoices are skipped
```

**Voice commands not parsing:**
```bash
# Check LLM availability
curl http://localhost:11434/api/generate -d '{"model":"llama3.1:8b","prompt":"test"}'
```

### Logs

```bash
# View application logs
tail -f /var/log/accounting-crm/app.log

# View scheduler logs
tail -f /var/log/accounting-crm/scheduler.log
```

---

## Security Considerations

### Authentication

- JWT-based authentication
- Tokens expire after 30 minutes (configurable)
- Refresh tokens available

### Data Protection

- All sensitive data encrypted at rest
- HTTPS required in production
- SMTP passwords encrypted in database

### OWASP Compliance

- Input validation on all endpoints
- SQL injection prevention via parameterized queries
- XSS prevention via output encoding
- CSRF protection via tokens

### NY Bar Compliance

- Part 1215 fee disclosures in engagement letters
- Client communication audit trail
- Document retention policies enforced

---

## Support

For issues or feature requests:
1. Check the troubleshooting section
2. Review application logs
3. Contact development team

**Version History:**
- v2.0.0 - Added voice commands, health scores, email queue
- v1.0.0 - Initial release with basic accounting/CRM

---

*This deployment guide is maintained by the BHR Receipt Agent development team.*
