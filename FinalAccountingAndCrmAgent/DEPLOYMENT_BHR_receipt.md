# BHR Receipt Agent - Deployment Guide

## Overview

The BHR Receipt Agent is an accounting system for New York solo lawyers. It provides:

- Client management
- Invoice generation with itemized billing (NY legal standards)
- Payment tracking (unpaid, partial, paid)
- XML receipt export
- Payment reminders
- Trend analysis
- Accountant AI assistant

**Target Users:** New York Solo Lawyers
**NOTE:** Extend jurisdiction here for other states/countries

---

## Prerequisites

### Required

1. **Python 3.10+**
   ```bash
   python --version  # Should be 3.10 or higher
   ```

2. **Ollama** (for LLM features)
   - Download from: https://ollama.ai
   - Run:
   ```bash
   ollama serve
   ollama pull llama3.1:8b
   ```

3. **ChromaDB** (installed via requirements.txt)

### Optional

- SMTP server (for email automation - see CONNECTOR sections in code)
- Twilio account (for SMS - see CONNECTOR sections in code)

---

## Installation

### Step 1: Navigate to the project directory

```bash
cd C:\Users\User\Desktop\bhrReceiptAgnt
```

### Step 2: Create a virtual environment (recommended)

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Initialize the database

The database is automatically initialized when the router is imported.
To manually initialize:

```bash
python accounting_db.py
```

This creates `accounting.db` in the project directory.

---

## Configuration

### Environment Variables

Create a `.env` file or set these environment variables:

```bash
# Database path (optional - defaults to ./accounting.db)
ACCOUNTING_DB_PATH=./accounting.db

# Path to existing BHR database (for reading cases/reports)
LG5_DATABASE_PATH=./lg5_billable_tracker.db

# ChromaDB path (optional - defaults to ./chroma_accounting)
ACCOUNTING_CHROMA_PATH=./chroma_accounting

# Ollama configuration
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:8b
```

### Tax Configuration

Default tax rate is 0%. To change:

1. Via API: `PUT /accounting/config/tax`
2. Or directly in database: `tax_config` table

---

## Running the Server

### Standalone Mode (for testing)

```bash
python accounting_router.py
```

This runs the accounting API on `http://localhost:8001`

### Integrated with SLSMAIN.py

Add to your `SLSMAIN.py`:

```python
from accounting_router import accounting_router

# Add after other router includes
app.include_router(accounting_router)
```

Then run your main server:

```bash
uvicorn SLSMAIN:app --host 0.0.0.0 --port 8000
```

Accounting endpoints will be available at `/accounting/*`

---

## Testing

### Run all tests

```bash
cd C:\Users\User\Desktop\bhrReceiptAgnt
pytest tests/ -v
```

### Run specific test files

```bash
# CRUD tests
pytest tests/test_accounting_crud.py -v

# Payment flow tests
pytest tests/test_payment_flow.py -v

# Full lawyer simulation
pytest tests/test_lawyer_simulation.py -v
```

### Expected results

All tests should pass. If any fail:

1. Check that Ollama is running (for LLM tests)
2. Ensure database permissions are correct
3. Check the error message for specific issues

---

## API Endpoints Summary

### Clients
- `POST /accounting/clients` - Create client
- `GET /accounting/clients` - List clients
- `GET /accounting/clients/{id}` - Get client
- `PUT /accounting/clients/{id}` - Update client
- `DELETE /accounting/clients/{id}` - Delete client

### Invoices
- `POST /accounting/invoices/generate` - Generate invoice
- `GET /accounting/invoices` - List invoices
- `GET /accounting/invoices/{id}` - Get invoice
- `GET /accounting/invoices/{id}/export` - Export XML receipt

### Payments
- `POST /accounting/invoices/{id}/mark-paid` - Mark as paid
- `POST /accounting/invoices/{id}/partial-payment` - Partial payment

### Approvals
- `GET /accounting/approvals` - List pending
- `POST /accounting/approvals/{id}/approve` - Approve
- `POST /accounting/approvals/{id}/reject` - Reject

### Communication
- `POST /accounting/invoices/{id}/send-reminder` - Generate reminder
- `POST /accounting/invoices/{id}/send-thanks` - Generate thanks

### AI & Analytics
- `POST /accounting/ask` - Ask Accountant AI
- `GET /accounting/trends` - Trend analysis

### Scheduler
- `GET /accounting/scheduler/status` - Get status
- `POST /accounting/scheduler/check` - Trigger check

### Configuration
- `GET /accounting/config/tax` - Get tax rate
- `PUT /accounting/config/tax` - Update tax rate

---

## Database Schema

The system uses SQLite with these main tables:

| Table | Purpose |
|-------|---------|
| `clients` | Client information |
| `invoices` | Invoice records |
| `invoice_line_items` | Itemized billing |
| `pending_approvals` | Human-in-the-loop queue |
| `payment_log` | Payment audit trail (IMMUTABLE) |
| `invoice_log` | Invoice change audit trail (IMMUTABLE) |
| `notification_log` | Notification history |
| `reminder_log` | Reminder tracking |
| `scheduler_state` | Scheduler job state |
| `tax_config` | Tax settings |

---

## Scheduler Configuration

The system uses database polling for scheduling. Jobs run when:

1. An API request is made
2. Time since last run exceeds interval

| Job | Default Interval | Purpose |
|-----|-----------------|---------|
| `reminder_check` | 3 hours | Check for overdue invoices |
| `daily_summary` | 24 hours (9 AM) | Daily summary notification |
| `weekly_trend` | 168 hours (Monday 9 AM) | Weekly trend report |

---

## Extending the System

### Adding Email Automation

Look for `# CONNECTOR: EMAIL SENDING INTEGRATION POINT` comments in:
- `email_templates.py`
- `accounting_scheduler.py`
- `accounting_router.py`

Uncomment and configure SMTP settings.

### Adding SMS

Look for `# CONNECTOR: SMS INTEGRATION POINT` comments.

### Adding CRM Integration

Look for `# CONNECTOR: CRM INTEGRATION POINT` comments.

### Extending Jurisdiction

Look for `# NOTE: Extend jurisdiction here` comments throughout the code.

---

## Production Checklist

- [ ] Set strong JWT secret (if integrating with auth)
- [ ] Configure HTTPS
- [ ] Set up database backups
- [ ] Configure log rotation
- [ ] Review and set tax rate
- [ ] Test all payment flows
- [ ] Configure email sending (optional)
- [ ] Set up monitoring/alerting

---

## Troubleshooting

### Database Issues

```bash
# Reset database (WARNING: deletes all data)
rm accounting.db
python accounting_db.py
```

### Ollama Not Available

If Ollama is not running, the Accountant AI and trend narrative features will return errors. Ensure:

```bash
ollama serve
ollama list  # Should show llama3.1:8b
```

### ChromaDB Issues

```bash
# Reset ChromaDB (WARNING: deletes semantic search data)
rm -rf chroma_accounting/
python accounting_chromadb.py
```

### Test Failures

1. Ensure no leftover test databases:
   ```bash
   rm tests/test_*.db
   ```

2. Run tests again:
   ```bash
   pytest tests/ -v --tb=short
   ```

---

## File Structure

```
bhrReceiptAgnt/
├── accounting_router.py      # Main API router
├── accounting_db.py          # Database setup
├── accounting_models.py      # Pydantic models
├── accounting_chromadb.py    # ChromaDB integration
├── accounting_scheduler.py   # Scheduler
├── receipt_generator.py      # XML receipt generation
├── email_templates.py        # Email templates
├── requirements.txt          # Dependencies
├── DEPLOYMENT.md             # This file
├── accounting.db             # SQLite database (created on init)
├── chroma_accounting/        # ChromaDB data (created on init)
└── tests/
    ├── test_accounting_crud.py
    ├── test_payment_flow.py
    └── test_lawyer_simulation.py
```

---

## Support

For issues or questions:
1. Check the CONNECTOR comments in code for extension points
2. Review test files for usage examples
3. Refer to the original plan document

---

## Version

- Version: 1.0.0
- Target: New York Solo Lawyers
- Author: BHR Receipt Agent
