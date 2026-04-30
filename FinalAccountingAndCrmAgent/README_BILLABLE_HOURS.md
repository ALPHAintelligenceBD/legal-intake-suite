# Billable Hours Tracker

**Smart Lawyer Software - Activity Tracking & Billing Justification System**

A production-grade Chrome extension with FastAPI backend for tracking lawyer activity across browser tabs and generating billable hour reports. Designed for European lawyers with GDPR-compliant local data storage.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Features](#features)
3. [Directory Structure](#directory-structure)
4. [Installation](#installation)
5. [Configuration](#configuration)
6. [API Reference](#api-reference)
7. [Chrome Extension Usage](#chrome-extension-usage)
8. [Database Schema](#database-schema)
9. [LLM Integration](#llm-integration)
10. [Testing](#testing)
11. [Deployment](#deployment)
12. [Security Considerations](#security-considerations)
13. [Troubleshooting](#troubleshooting)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        Chrome Extension (MV3)                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ background.js│  │  popup.html  │  │  content.js  │  │  options.js │ │
│  │ (Service     │  │  popup.js    │  │ (DOM extract)│  │ (Settings)  │ │
│  │  Worker)     │  │  popup.css   │  │              │  │             │ │
│  └──────┬───────┘  └──────────────┘  └──────────────┘  └─────────────┘ │
│         │                                                               │
│         │ 5-minute snapshots                                            │
│         ▼                                                               │
└─────────┼───────────────────────────────────────────────────────────────┘
          │
          │ HTTPS POST /api/extension/activity
          ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                          LG5.py (FastAPI Backend)                       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ Auth Module  │  │ Case Manager │  │ Activity     │  │ Report Gen  │ │
│  │ (JWT/bcrypt) │  │ (CRUD)       │  │ Snapshots    │  │ (Ollama)    │ │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘ │
│         │                                    │                │         │
│         ▼                                    ▼                ▼         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                    SQLite Database                                │  │
│  │  users | cases | activity_snapshots | user_blocklist | reports   │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                         │               │
│                                                         ▼               │
│                                              ┌──────────────────┐       │
│                                              │ Ollama (Local)   │       │
│                                              │ qwen3:14b        │       │
│                                              └──────────────────┘       │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Features

### Core Functionality
- **Automatic Activity Tracking**: Captures browser tab activity every 5 minutes
- **Case-Based Organization**: Link activity to specific legal cases
- **DOM Content Extraction**: Captures page headings, meta descriptions, and text snippets
- **Billable Report Generation**: LLM-powered summaries for client billing

### Privacy & Security
- **Local Data Storage**: All data stored in local SQLite database
- **JWT Authentication**: Secure, self-hosted authentication (no external providers)
- **Personal Site Blocklist**: Exclude non-work sites from tracking
- **No Screenshots/Keystrokes**: Only captures page metadata
- **No Incognito Tracking**: Respects private browsing

### User Experience
- **Minimal UI**: Simple toggle + case selector popup
- **Manual Control**: Start/stop tracking anytime
- **Blocklist Management**: Add/remove domains from exclusion list
- **Activity Reassignment**: Move unassigned activity to cases

---

## Directory Structure

```
RAG V3/
├── LG5.py                      # Main backend server
├── test_LG5.py                 # Unit tests (41 tests)
├── lg5_billable_tracker.db     # SQLite database (created on first run)
├── README_BILLABLE_HOURS.md    # This file
│
├── billable-hours-extension/   # Chrome Extension
│   ├── manifest.json           # Extension manifest (MV3)
│   ├── background.js           # Service worker (snapshot logic)
│   ├── content.js              # DOM extraction script
│   ├── popup.html              # Popup UI
│   ├── popup.js                # Popup logic
│   ├── popup.css               # Popup styles
│   ├── options.html            # Settings page
│   ├── options.js              # Settings logic
│   └── icons/                  # Extension icons
│       ├── icon16.png
│       ├── icon32.png
│       ├── icon48.png
│       ├── icon128.png
│       └── generate_icons.py   # Icon generator script
│
└── (existing RAG V3 files...)
    ├── appLG4.py               # Original RAG backend
    ├── ingestion_qwen3.py      # Document ingestion
    ├── query_refiner.py        # Query refinement
    ├── queryChecker.py         # Query validation
    └── history_manager.py      # Chat history
```

---

## Installation

### Prerequisites

- Python 3.10+
- Chrome browser (version 102+)
- Ollama (optional, for report generation)

### Backend Setup

```bash
# Navigate to project directory
cd "D:\rag (from other pc)\RAG V3"

# Install dependencies
pip install fastapi uvicorn pydantic "pyjwt>=2.0.0" bcrypt httpx python-multipart email-validator

# Run the server
python LG5.py
# OR with uvicorn directly:
uvicorn LG5:app --host 0.0.0.0 --port 8000 --reload
```

The server will start at `http://localhost:8000`. API docs available at `http://localhost:8000/docs`.

### Chrome Extension Setup

1. Open Chrome and navigate to `chrome://extensions/`
2. Enable "Developer mode" (toggle in top right)
3. Click "Load unpacked"
4. Select the `billable-hours-extension` folder
5. The extension icon should appear in your toolbar

### Ollama Setup (Optional)

```bash
# Install Ollama (see https://ollama.ai)
# Pull the model
ollama pull qwen3:14b

# Start Ollama server (runs on port 11434 by default)
ollama serve
```

---

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `JWT_SECRET_KEY` | Auto-generated | Secret key for JWT signing. **Set in production!** |
| `LG5_DATABASE_PATH` | `lg5_billable_tracker.db` | SQLite database file path |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | `qwen3:14b` | Ollama model to use |
| `API_PORT` | `8000` | Backend server port |

### Setting Environment Variables

**Windows (PowerShell):**
```powershell
$env:JWT_SECRET_KEY = "your-secure-secret-key-minimum-32-characters"
$env:OLLAMA_MODEL = "llama3"
python LG5.py
```

**Linux/Mac:**
```bash
export JWT_SECRET_KEY="your-secure-secret-key-minimum-32-characters"
export OLLAMA_MODEL="llama3"
python LG5.py
```

### Extension Configuration

Edit `billable-hours-extension/background.js` CONFIG object:

```javascript
const CONFIG = {
  API_BASE_URL: 'http://localhost:8000',      // Backend URL
  SNAPSHOT_INTERVAL_MINUTES: 5,                // Snapshot frequency
  MAX_TABS_TO_CAPTURE: 10,                     // Max tabs per snapshot
  MAX_HEADINGS_PER_PAGE: 10,                   // Max headings per page
  MAX_SNIPPET_LENGTH: 500,                     // Max text snippet length
};
```

---

## API Reference

### Authentication

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/auth/register` | POST | Register new user |
| `/auth/login` | POST | Login, returns JWT token |
| `/auth/logout` | POST | Logout (client discards token) |
| `/auth/me` | GET | Get current user info |

### Cases

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/cases` | GET | List all cases |
| `/api/cases` | POST | Create new case |
| `/api/cases/{case_id}` | GET | Get single case |
| `/api/cases/{case_id}` | PUT | Update case |
| `/api/cases/{case_id}` | DELETE | Archive case |
| `/api/extension/cases` | GET | Get active cases (for extension) |

### Activity

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/extension/activity` | POST | Record activity snapshot |
| `/api/activity` | GET | List activity snapshots |
| `/api/activity/{id}` | DELETE | Delete snapshot |
| `/api/activity/{id}/reassign` | PUT | Reassign to different case |

### Blocklist

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/user/blocklist` | GET | Get blocked domains |
| `/api/user/blocklist/add` | POST | Add domain |
| `/api/user/blocklist/remove` | POST | Remove domain |
| `/api/user/blocklist/reset` | POST | Reset to defaults |

### Reports

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/reports/generate` | POST | Generate billable report |
| `/api/reports` | GET | List reports |
| `/api/reports/{id}` | GET | Get specific report |

---

## Chrome Extension Usage

### First-Time Setup

1. Click the extension icon in Chrome toolbar
2. Click "Create an account" and register with email/password
3. After login, you'll see the main tracking interface

### Daily Usage

1. **Select a Case**: Use the dropdown to select the case you're working on
2. **Start Tracking**: Toggle the switch to ON
3. **Work Normally**: The extension captures snapshots every 5 minutes
4. **Stop Tracking**: Toggle OFF when taking breaks or personal browsing

### Managing Settings

Click the gear icon to access:
- **Blocklist Management**: Add/remove domains to exclude
- **API Configuration**: Change backend URL
- **Account**: View email, logout

---

## Database Schema

### Tables

- **users**: User accounts with bcrypt-hashed passwords
- **cases**: Legal cases with client info, jurisdiction, status
- **activity_snapshots**: Captured browser activity (JSON payload)
- **user_blocklist**: Personal domain exclusion list
- **billable_reports**: Generated billing reports

### Key Indexes

```sql
idx_cases_user_id ON cases(user_id)
idx_cases_status ON cases(status)
idx_snapshots_user_case ON activity_snapshots(user_id, case_id)
idx_snapshots_timestamp ON activity_snapshots(timestamp)
idx_blocklist_user ON user_blocklist(user_id)
```

---

## LLM Integration

The backend integrates with Ollama for generating human-readable billing summaries.

**Supported Models:**
- `qwen3:14b` (default, matches appLG4.py)
- `llama3`
- `mistral`
- `qwen2`

To change models, set the `OLLAMA_MODEL` environment variable.

---

## Testing

### Run All Tests

```bash
cd "D:\rag (from other pc)\RAG V3"
pip install pytest
python -m pytest test_LG5.py -v
```

### Expected Output

```
41 passed, 2 warnings
```

### Test Categories

- Password Hashing (3 tests)
- JWT Tokens (3 tests)
- Health Checks (2 tests)
- Authentication (8 tests)
- Case Management (8 tests)
- Activity Snapshots (6 tests)
- Blocklist Management (6 tests)
- Report Generation (3 tests)
- Database Schema (2 tests)

---

## Deployment

### Development (Local)

```bash
python LG5.py
```

### Production (Finland Server)

#### 1. Server Setup

```bash
# Install dependencies
sudo apt update
sudo apt install python3-pip python3-venv nginx certbot

# Create application directory
sudo mkdir -p /opt/billable-tracker
cd /opt/billable-tracker

# Clone/copy your code
# Create venv and install dependencies
python3 -m venv venv
source venv/bin/activate
pip install fastapi uvicorn pydantic pyjwt bcrypt httpx gunicorn email-validator
```

#### 2. Environment Configuration

Create `/opt/billable-tracker/.env`:
```bash
JWT_SECRET_KEY=your-production-secret-key-minimum-32-characters
LG5_DATABASE_PATH=/opt/billable-tracker/data/billable.db
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3:14b
API_PORT=8000
```

#### 3. Systemd Service

Create `/etc/systemd/system/billable-tracker.service`:
```ini
[Unit]
Description=Billable Hours Tracker API
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/opt/billable-tracker
Environment="PATH=/opt/billable-tracker/venv/bin"
EnvironmentFile=/opt/billable-tracker/.env
ExecStart=/opt/billable-tracker/venv/bin/gunicorn LG5:app -w 4 -k uvicorn.workers.UvicornWorker -b 127.0.0.1:8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable billable-tracker
sudo systemctl start billable-tracker
```

#### 4. Nginx Reverse Proxy

Create `/etc/nginx/sites-available/billable-tracker`:
```nginx
server {
    listen 80;
    server_name your-domain.eu;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/billable-tracker /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

#### 5. SSL Certificate

```bash
sudo certbot --nginx -d your-domain.eu
```

#### 6. Update Extension for Production

Edit `billable-hours-extension/background.js`:
```javascript
const CONFIG = {
  API_BASE_URL: 'https://your-domain.eu',
  // ...
};
```

---

## Security Considerations

### GDPR Compliance

- All data stored locally or on your server (no third-party cloud)
- Users can delete their data via API
- Blocklist ensures personal data isn't captured

### Authentication

- Passwords hashed with bcrypt
- JWT tokens expire in 24 hours
- Token validation on every request

### Production Recommendations

1. **Set `JWT_SECRET_KEY`**: Use a strong, random key (32+ characters)
2. **Use HTTPS**: Always use TLS in production
3. **Database Backups**: Backup SQLite file regularly
4. **Log Monitoring**: Monitor access logs

---

## Troubleshooting

### Extension Issues

**"Cannot connect to server"**
- Verify backend is running: `curl http://localhost:8000/health`
- Check API_BASE_URL in background.js

**"Authentication expired"**
- Token expires after 24 hours - log in again

### Backend Issues

**"Database locked"**
- Ensure only one backend instance is running

**"Ollama not responding"**
- Verify Ollama is running: `ollama list`
- Report generation will use fallback summary

---

## File Reference

| File | Purpose | Key Functions |
|------|---------|---------------|
| `LG5.py` | Backend API | All endpoints, auth, database |
| `background.js` | Extension core | Snapshot capture, API calls |
| `popup.js` | Extension UI | Login, tracking toggle |
| `content.js` | DOM extraction | Headings, snippets |
| `test_LG5.py` | Unit tests | 41 tests covering all features |

---

*Last updated: December 2025*
