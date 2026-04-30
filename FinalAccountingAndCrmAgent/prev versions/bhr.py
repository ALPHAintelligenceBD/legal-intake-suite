"""
LG5.py - Billable Hours Tracker Backend
========================================
Extension-enabled backend for tracking lawyer activity and generating billable hour reports.
Integrates with the existing RAG V3 system.

Features:
- JWT-based authentication (HS256, 24h tokens)
- User management with bcrypt password hashing
- Case management (CRUD)
- Activity snapshot storage
- Personal domain blocklist management
- Ollama LLM integration for report generation

Author: Smart Lawyer Software
Version: 1.0.0
"""

import os
import json
import sqlite3
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

from fastapi import FastAPI, HTTPException, Depends, status, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, EmailStr
import jwt
import bcrypt
import httpx

# =============================================================================
# CONFIGURATION
# =============================================================================

# JWT Configuration
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", secrets.token_hex(32))
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

# Database Configuration
DATABASE_PATH = os.getenv("LG5_DATABASE_PATH", "lg5_billable_tracker.db")

# Ollama Configuration (matches appLG4.py patterns)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
# Alternative models (uncomment to use):
# OLLAMA_MODEL = "llama3"
# OLLAMA_MODEL = "mistral"
# OLLAMA_MODEL = "qwen2"

# Server Configuration
API_PORT = int(os.getenv("API_PORT", "8000"))

# Default Personal/Non-Work Domain Blocklist
DEFAULT_BLOCKLIST = [
    "gmail.com",
    "outlook.com",
    "yahoo.com",
    "facebook.com",
    "twitter.com",
    "instagram.com",
    "youtube.com",
    "netflix.com",
    "spotify.com",
    "amazon.com",
    "ebay.com",
    "chase.com",
    "bankofamerica.com",
    "hotmail.com",
    "linkedin.com",
    "reddit.com",
    "tiktok.com",
    "twitch.tv",
    "pinterest.com",
    "whatsapp.com",
]

# Logging Configuration
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("LG5")

# =============================================================================
# DATABASE SETUP
# =============================================================================

def get_db_connection():
    """Create a database connection with row factory."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

@contextmanager
def get_db():
    """Context manager for database connections."""
    conn = get_db_connection()
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def init_database():
    """Initialize the SQLite database with all required tables."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Users table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT,
                firm_name TEXT,
                jurisdiction TEXT DEFAULT 'EU',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER DEFAULT 1
            )
        """)

        # Cases table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                client_name TEXT NOT NULL,
                case_title TEXT NOT NULL,
                jurisdiction TEXT,
                matter_type TEXT,
                status TEXT DEFAULT 'active' CHECK(status IN ('active', 'closed', 'archived')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_updated TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Activity snapshots table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS activity_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                case_id TEXT,
                timestamp TEXT NOT NULL,
                snapshot_interval_seconds INTEGER DEFAULT 300,
                payload_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # User blocklist table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_blocklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                domain TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, domain)
            )
        """)

        # Billable reports table (generated reports)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS billable_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                case_id TEXT NOT NULL,
                report_json TEXT NOT NULL,
                generated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                period_start TEXT,
                period_end TEXT,
                total_hours REAL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Create indexes for performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_cases_user_id ON cases(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_cases_status ON cases(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_user_case ON activity_snapshots(user_id, case_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_timestamp ON activity_snapshots(timestamp)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_blocklist_user ON user_blocklist(user_id)")

        logger.info("Database initialized successfully")

# =============================================================================
# PYDANTIC MODELS
# =============================================================================

# Auth Models
class UserRegister(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)
    full_name: Optional[str] = None
    firm_name: Optional[str] = None
    jurisdiction: Optional[str] = "EU"

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = JWT_EXPIRATION_HOURS * 3600

class UserResponse(BaseModel):
    id: int
    email: str
    full_name: Optional[str]
    firm_name: Optional[str]
    jurisdiction: Optional[str]
    created_at: str

# Case Models
class CaseCreate(BaseModel):
    case_id: str = Field(..., pattern=r"^[A-Za-z0-9\-_]+$")
    client_name: str
    case_title: str
    jurisdiction: Optional[str] = None
    matter_type: Optional[str] = None  # civil, tax, corporate, customs, employment, etc.
    status: Optional[str] = "active"

class CaseUpdate(BaseModel):
    client_name: Optional[str] = None
    case_title: Optional[str] = None
    jurisdiction: Optional[str] = None
    matter_type: Optional[str] = None
    status: Optional[str] = None

class CaseResponse(BaseModel):
    id: int
    case_id: str
    client_name: str
    case_title: str
    jurisdiction: Optional[str]
    matter_type: Optional[str]
    status: str
    created_at: str
    last_updated: str
    assigned_users: List[str] = []

# Activity Models
class TabData(BaseModel):
    url: str
    title: str
    main_headings: Optional[List[str]] = []
    meta_description: Optional[str] = None
    snippet: Optional[str] = None

class ActivitySnapshot(BaseModel):
    timestamp: str
    case_id: Optional[str] = None
    snapshot_interval_seconds: int = 300
    open_tabs: List[TabData]

class ActivityResponse(BaseModel):
    status: str
    db_record_id: int

# Blocklist Models
class BlocklistDomain(BaseModel):
    domain: str = Field(..., min_length=3)

class BlocklistResponse(BaseModel):
    domains: List[str]

# Report Models
class ReportRequest(BaseModel):
    case_id: str
    period_start: Optional[str] = None
    period_end: Optional[str] = None

class ReportResponse(BaseModel):
    case_id: str
    total_hours: float
    period_start: str
    period_end: str
    activity_summary: str
    detailed_breakdown: List[Dict[str, Any]]

# =============================================================================
# AUTHENTICATION UTILITIES
# =============================================================================

security = HTTPBearer()

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against a hash."""
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

def create_jwt_token(user_id: int, email: str) -> str:
    """Create a JWT token for a user."""
    expiration = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    payload = {
        "user_id": user_id,
        "email": email,
        "exp": expiration,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def decode_jwt_token(token: str) -> Dict[str, Any]:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired"
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    """Dependency to get the current authenticated user."""
    token = credentials.credentials
    payload = decode_jwt_token(token)

    # Verify user still exists and is active
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, email, is_active FROM users WHERE id = ?",
            (payload["user_id"],)
        )
        user = cursor.fetchone()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found"
            )
        if not user["is_active"]:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is deactivated"
            )

    return {"user_id": payload["user_id"], "email": payload["email"]}

# =============================================================================
# OLLAMA LLM INTEGRATION
# =============================================================================

async def generate_with_ollama(prompt: str, system_prompt: Optional[str] = None) -> str:
    """
    Generate text using local Ollama instance.
    Follows the same pattern as appLG4.py.
    """
    url = f"{OLLAMA_BASE_URL}/api/generate"

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.3,  #change later 
            "num_predict": 2048,
        }
    }

    if system_prompt:
        payload["system"] = system_prompt

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            result = response.json()
            return result.get("response", "")
    except httpx.TimeoutException:
        logger.error("Ollama request timed out")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="LLM request timed out"
        )
    except httpx.HTTPError as e:
        logger.error(f"Ollama request failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM service error: {str(e)}"
        )

# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

app = FastAPI(
    title="LG5 - Billable Hours Tracker API",
    description="Backend API for the Smart Lawyer Billable Hours Chrome Extension",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS Configuration - Allow Chrome Extension
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Chrome extensions use chrome-extension:// origin
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup."""
    init_database()
    logger.info(f"LG5 Backend started on port {API_PORT}")
    logger.info(f"Database: {DATABASE_PATH}")
    logger.info(f"Ollama endpoint: {OLLAMA_BASE_URL}")

# =============================================================================
# HEALTH CHECK ENDPOINTS
# =============================================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "LG5 Billable Hours Tracker",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

@app.get("/health/ollama")
async def ollama_health_check():
    """Check if Ollama is available."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                models = response.json().get("models", [])
                return {
                    "status": "healthy",
                    "ollama_url": OLLAMA_BASE_URL,
                    "available_models": [m.get("name") for m in models],
                    "configured_model": OLLAMA_MODEL,
                }
    except Exception as e:
        logger.warning(f"Ollama health check failed: {e}")

    return {
        "status": "unavailable",
        "ollama_url": OLLAMA_BASE_URL,
        "message": "Ollama is not reachable. LLM features will be disabled.",
    }

# =============================================================================
# AUTHENTICATION ENDPOINTS
# =============================================================================

@app.post("/auth/register", response_model=TokenResponse)
async def register_user(user_data: UserRegister):
    """Register a new user account."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Check if email already exists
        cursor.execute("SELECT id FROM users WHERE email = ?", (user_data.email,))
        if cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )

        # Create user
        password_hash = hash_password(user_data.password)
        cursor.execute(
            """
            INSERT INTO users (email, password_hash, full_name, firm_name, jurisdiction)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_data.email, password_hash, user_data.full_name,
             user_data.firm_name, user_data.jurisdiction)
        )
        user_id = cursor.lastrowid

        # Initialize default blocklist for new user
        for domain in DEFAULT_BLOCKLIST:
            cursor.execute(
                "INSERT OR IGNORE INTO user_blocklist (user_id, domain) VALUES (?, ?)",
                (user_id, domain)
            )

        logger.info(f"New user registered: {user_data.email}")

    # Generate token
    token = create_jwt_token(user_id, user_data.email)
    return TokenResponse(access_token=token)

@app.post("/auth/login", response_model=TokenResponse)
async def login_user(credentials: UserLogin):
    """Authenticate user and return JWT token."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, email, password_hash, is_active FROM users WHERE email = ?",
            (credentials.email,)
        )
        user = cursor.fetchone()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password"
            )

        if not user["is_active"]:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is deactivated"
            )

        if not verify_password(credentials.password, user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password"
            )

    token = create_jwt_token(user["id"], user["email"])
    logger.info(f"User logged in: {credentials.email}")
    return TokenResponse(access_token=token)

@app.post("/auth/logout")
async def logout_user(current_user: Dict = Depends(get_current_user)):
    """Logout endpoint (client should discard token)."""
    logger.info(f"User logged out: {current_user['email']}")
    return {"status": "ok", "message": "Logged out successfully"}

@app.get("/auth/me", response_model=UserResponse)
async def get_current_user_info(current_user: Dict = Depends(get_current_user)):
    """Get current authenticated user information."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, email, full_name, firm_name, jurisdiction, created_at
            FROM users WHERE id = ?
            """,
            (current_user["user_id"],)
        )
        user = cursor.fetchone()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )

        return UserResponse(
            id=user["id"],
            email=user["email"],
            full_name=user["full_name"],
            firm_name=user["firm_name"],
            jurisdiction=user["jurisdiction"],
            created_at=user["created_at"],
        )

# =============================================================================
# CASE MANAGEMENT ENDPOINTS
# =============================================================================

@app.post("/api/cases", response_model=CaseResponse)
async def create_case(case_data: CaseCreate, current_user: Dict = Depends(get_current_user)):
    """Create a new case for the authenticated user."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Check if case_id already exists for this user
        cursor.execute(
            "SELECT id FROM cases WHERE case_id = ? AND user_id = ?",
            (case_data.case_id, current_user["user_id"])
        )
        if cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Case ID already exists"
            )

        now = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            """
            INSERT INTO cases (case_id, user_id, client_name, case_title,
                             jurisdiction, matter_type, status, created_at, last_updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (case_data.case_id, current_user["user_id"], case_data.client_name,
             case_data.case_title, case_data.jurisdiction, case_data.matter_type,
             case_data.status, now, now)
        )
        case_id = cursor.lastrowid

        logger.info(f"Case created: {case_data.case_id} by user {current_user['email']}")

        return CaseResponse(
            id=case_id,
            case_id=case_data.case_id,
            client_name=case_data.client_name,
            case_title=case_data.case_title,
            jurisdiction=case_data.jurisdiction,
            matter_type=case_data.matter_type,
            status=case_data.status,
            created_at=now,
            last_updated=now,
            assigned_users=[current_user["email"]],
        )

@app.get("/api/cases", response_model=List[CaseResponse])
async def list_cases(
    status: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """List all cases for the authenticated user."""
    with get_db() as conn:
        cursor = conn.cursor()

        query = """
            SELECT id, case_id, client_name, case_title, jurisdiction,
                   matter_type, status, created_at, last_updated
            FROM cases WHERE user_id = ?
        """
        params = [current_user["user_id"]]

        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY last_updated DESC"

        cursor.execute(query, params)
        cases = cursor.fetchall()

        return [
            CaseResponse(
                id=c["id"],
                case_id=c["case_id"],
                client_name=c["client_name"],
                case_title=c["case_title"],
                jurisdiction=c["jurisdiction"],
                matter_type=c["matter_type"],
                status=c["status"],
                created_at=c["created_at"],
                last_updated=c["last_updated"],
                assigned_users=[current_user["email"]],
            )
            for c in cases
        ]

@app.get("/api/cases/{case_id}", response_model=CaseResponse)
async def get_case(case_id: str, current_user: Dict = Depends(get_current_user)):
    """Get a specific case by case_id."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, case_id, client_name, case_title, jurisdiction,
                   matter_type, status, created_at, last_updated
            FROM cases WHERE case_id = ? AND user_id = ?
            """,
            (case_id, current_user["user_id"])
        )
        case = cursor.fetchone()

        if not case:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Case not found"
            )

        return CaseResponse(
            id=case["id"],
            case_id=case["case_id"],
            client_name=case["client_name"],
            case_title=case["case_title"],
            jurisdiction=case["jurisdiction"],
            matter_type=case["matter_type"],
            status=case["status"],
            created_at=case["created_at"],
            last_updated=case["last_updated"],
            assigned_users=[current_user["email"]],
        )

@app.put("/api/cases/{case_id}", response_model=CaseResponse)
async def update_case(
    case_id: str,
    case_data: CaseUpdate,
    current_user: Dict = Depends(get_current_user)
):
    """Update a case."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Get existing case
        cursor.execute(
            "SELECT * FROM cases WHERE case_id = ? AND user_id = ?",
            (case_id, current_user["user_id"])
        )
        existing = cursor.fetchone()

        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Case not found"
            )

        # Build update query
        updates = []
        params = []

        if case_data.client_name is not None:
            updates.append("client_name = ?")
            params.append(case_data.client_name)
        if case_data.case_title is not None:
            updates.append("case_title = ?")
            params.append(case_data.case_title)
        if case_data.jurisdiction is not None:
            updates.append("jurisdiction = ?")
            params.append(case_data.jurisdiction)
        if case_data.matter_type is not None:
            updates.append("matter_type = ?")
            params.append(case_data.matter_type)
        if case_data.status is not None:
            if case_data.status not in ("active", "closed", "archived"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid status. Must be: active, closed, or archived"
                )
            updates.append("status = ?")
            params.append(case_data.status)

        if updates:
            updates.append("last_updated = ?")
            params.append(datetime.now(timezone.utc).isoformat())
            params.append(case_id)
            params.append(current_user["user_id"])

            cursor.execute(
                f"UPDATE cases SET {', '.join(updates)} WHERE case_id = ? AND user_id = ?",
                params
            )

    # Return updated case (outside context manager so commit happens first)
    return await get_case(case_id, current_user)

@app.delete("/api/cases/{case_id}")
async def delete_case(case_id: str, current_user: Dict = Depends(get_current_user)):
    """Delete a case (archives it instead of hard delete)."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE cases SET status = 'archived', last_updated = ? WHERE case_id = ? AND user_id = ?",
            (datetime.now(timezone.utc).isoformat(), case_id, current_user["user_id"])
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Case not found"
            )

        logger.info(f"Case archived: {case_id} by user {current_user['email']}")
        return {"status": "ok", "message": "Case archived successfully"}

# Extension-specific endpoint for case list
@app.get("/api/extension/cases", response_model=List[CaseResponse])
async def get_extension_cases(current_user: Dict = Depends(get_current_user)):
    """Get active cases for the Chrome extension dropdown."""
    return await list_cases(status="active", current_user=current_user)

# =============================================================================
# ACTIVITY SNAPSHOT ENDPOINTS
# =============================================================================

@app.post("/api/extension/activity", response_model=ActivityResponse)
async def record_activity(
    snapshot: ActivitySnapshot,
    current_user: Dict = Depends(get_current_user)
):
    """Record a 5-minute activity snapshot from the Chrome extension."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Validate case_id if provided
        if snapshot.case_id and snapshot.case_id != "UNASSIGNED":
            cursor.execute(
                "SELECT id FROM cases WHERE case_id = ? AND user_id = ?",
                (snapshot.case_id, current_user["user_id"])
            )
            if not cursor.fetchone():
                logger.warning(f"Activity recorded for unknown case: {snapshot.case_id}")

        # Serialize payload
        payload = {
            "open_tabs": [tab.model_dump() for tab in snapshot.open_tabs],
        }

        cursor.execute(
            """
            INSERT INTO activity_snapshots
            (user_id, case_id, timestamp, snapshot_interval_seconds, payload_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                current_user["user_id"],
                snapshot.case_id or "UNASSIGNED",
                snapshot.timestamp,
                snapshot.snapshot_interval_seconds,
                json.dumps(payload)
            )
        )
        record_id = cursor.lastrowid

        logger.info(
            f"Activity recorded: user={current_user['email']}, "
            f"case={snapshot.case_id}, tabs={len(snapshot.open_tabs)}"
        )

        return ActivityResponse(status="ok", db_record_id=record_id)

@app.get("/api/activity")
async def list_activity(
    case_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    current_user: Dict = Depends(get_current_user)
):
    """List activity snapshots for the authenticated user."""
    with get_db() as conn:
        cursor = conn.cursor()

        query = """
            SELECT id, case_id, timestamp, snapshot_interval_seconds, payload_json, created_at
            FROM activity_snapshots WHERE user_id = ?
        """
        params = [current_user["user_id"]]

        if case_id:
            query += " AND case_id = ?"
            params.append(case_id)
        if start_date:
            query += " AND timestamp >= ?"
            params.append(start_date)
        if end_date:
            query += " AND timestamp <= ?"
            params.append(end_date)

        query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor.execute(query, params)
        snapshots = cursor.fetchall()

        return {
            "snapshots": [
                {
                    "id": s["id"],
                    "case_id": s["case_id"],
                    "timestamp": s["timestamp"],
                    "snapshot_interval_seconds": s["snapshot_interval_seconds"],
                    "payload": json.loads(s["payload_json"]),
                    "created_at": s["created_at"],
                }
                for s in snapshots
            ],
            "count": len(snapshots),
            "limit": limit,
            "offset": offset,
        }

@app.delete("/api/activity/{activity_id}")
async def delete_activity(activity_id: int, current_user: Dict = Depends(get_current_user)):
    """Delete a specific activity snapshot."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM activity_snapshots WHERE id = ? AND user_id = ?",
            (activity_id, current_user["user_id"])
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Activity snapshot not found"
            )

        return {"status": "ok", "message": "Activity snapshot deleted"}

@app.put("/api/activity/{activity_id}/reassign")
async def reassign_activity(
    activity_id: int,
    case_id: str,
    current_user: Dict = Depends(get_current_user)
):
    """Reassign an activity snapshot to a different case."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Validate case exists
        if case_id != "UNASSIGNED":
            cursor.execute(
                "SELECT id FROM cases WHERE case_id = ? AND user_id = ?",
                (case_id, current_user["user_id"])
            )
            if not cursor.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Case not found"
                )

        cursor.execute(
            "UPDATE activity_snapshots SET case_id = ? WHERE id = ? AND user_id = ?",
            (case_id, activity_id, current_user["user_id"])
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Activity snapshot not found"
            )

        return {"status": "ok", "message": f"Activity reassigned to case {case_id}"}

# =============================================================================
# BLOCKLIST MANAGEMENT ENDPOINTS
# =============================================================================

@app.get("/api/user/blocklist", response_model=BlocklistResponse)
async def get_blocklist(current_user: Dict = Depends(get_current_user)):
    """Get the user's personal domain blocklist."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT domain FROM user_blocklist WHERE user_id = ? ORDER BY domain",
            (current_user["user_id"],)
        )
        domains = [row["domain"] for row in cursor.fetchall()]

        return BlocklistResponse(domains=domains)

@app.post("/api/user/blocklist/add")
async def add_to_blocklist(
    domain_data: BlocklistDomain,
    current_user: Dict = Depends(get_current_user)
):
    """Add a domain to the user's blocklist."""
    domain = domain_data.domain.lower().strip()

    # Remove protocol and path if present
    if "://" in domain:
        domain = domain.split("://")[1]
    if "/" in domain:
        domain = domain.split("/")[0]

    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO user_blocklist (user_id, domain) VALUES (?, ?)",
                (current_user["user_id"], domain)
            )
            logger.info(f"Domain added to blocklist: {domain} by {current_user['email']}")
            return {"status": "ok", "message": f"Domain '{domain}' added to blocklist"}
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Domain already in blocklist"
            )

@app.post("/api/user/blocklist/remove")
async def remove_from_blocklist(
    domain_data: BlocklistDomain,
    current_user: Dict = Depends(get_current_user)
):
    """Remove a domain from the user's blocklist."""
    domain = domain_data.domain.lower().strip()

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM user_blocklist WHERE user_id = ? AND domain = ?",
            (current_user["user_id"], domain)
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Domain not found in blocklist"
            )

        logger.info(f"Domain removed from blocklist: {domain} by {current_user['email']}")
        return {"status": "ok", "message": f"Domain '{domain}' removed from blocklist"}

@app.post("/api/user/blocklist/reset")
async def reset_blocklist(current_user: Dict = Depends(get_current_user)):
    """Reset blocklist to default domains."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Clear existing
        cursor.execute(
            "DELETE FROM user_blocklist WHERE user_id = ?",
            (current_user["user_id"],)
        )

        # Insert defaults
        for domain in DEFAULT_BLOCKLIST:
            cursor.execute(
                "INSERT INTO user_blocklist (user_id, domain) VALUES (?, ?)",
                (current_user["user_id"], domain)
            )

        logger.info(f"Blocklist reset to defaults for {current_user['email']}")
        return {"status": "ok", "message": "Blocklist reset to defaults"}

# =============================================================================
# BILLABLE REPORT GENERATION ENDPOINTS
# =============================================================================

@app.post("/api/reports/generate", response_model=ReportResponse)
async def generate_billable_report(
    request: ReportRequest,
    current_user: Dict = Depends(get_current_user)
):
    """
    Generate a billable hours report for a specific case.
    Uses Ollama LLM to create a human-readable summary.
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # Verify case exists
        cursor.execute(
            "SELECT * FROM cases WHERE case_id = ? AND user_id = ?",
            (request.case_id, current_user["user_id"])
        )
        case = cursor.fetchone()
        if not case:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Case not found"
            )

        # Build date range
        if request.period_start and request.period_end:
            start = request.period_start
            end = request.period_end
        else:
            # Default to last 30 days
            end_dt = datetime.now(timezone.utc)
            start_dt = end_dt - timedelta(days=30)
            start = start_dt.isoformat()
            end = end_dt.isoformat()

        # Fetch activity snapshots
        cursor.execute(
            """
            SELECT timestamp, snapshot_interval_seconds, payload_json
            FROM activity_snapshots
            WHERE user_id = ? AND case_id = ? AND timestamp >= ? AND timestamp <= ?
            ORDER BY timestamp ASC
            """,
            (current_user["user_id"], request.case_id, start, end)
        )
        snapshots = cursor.fetchall()

        if not snapshots:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No activity found for this case in the specified period"
            )

        # Calculate total time
        total_seconds = sum(s["snapshot_interval_seconds"] for s in snapshots)
        total_hours = round(total_seconds / 3600, 2)

        # Prepare activity data for LLM
        activities = []
        for s in snapshots:
            payload = json.loads(s["payload_json"])
            for tab in payload.get("open_tabs", []):
                activities.append({
                    "timestamp": s["timestamp"],
                    "url": tab.get("url", ""),
                    "title": tab.get("title", ""),
                    "headings": tab.get("main_headings", []),
                })

        # Generate LLM summary
        system_prompt = """You are a legal billing assistant. Generate a professional,
concise summary of work activities for a lawyer's billable hours report.
Focus on the legal work performed, categorize activities (research, drafting,
communication, review), and highlight key tasks. Be specific but professional.
Output should be suitable for client billing justification."""

        activity_summary_prompt = f"""
Case: {case['case_title']} ({request.case_id})
Client: {case['client_name']}
Period: {start} to {end}
Total Billable Hours: {total_hours}

Activities recorded:
{json.dumps(activities[:50], indent=2)}  # Limit to 50 most recent for context window

Generate a professional billing summary that:
1. Summarizes the main work categories
2. Lists key tasks performed
3. Provides a narrative suitable for client review
"""

        try:
            llm_summary = await generate_with_ollama(activity_summary_prompt, system_prompt)
        except HTTPException:
            # Fallback if Ollama is unavailable
            llm_summary = f"Activity summary for case {request.case_id}: {len(snapshots)} work sessions recorded totaling {total_hours} hours."

        # Build detailed breakdown by day
        daily_breakdown = {}
        for s in snapshots:
            date = s["timestamp"][:10]  # Extract YYYY-MM-DD
            if date not in daily_breakdown:
                daily_breakdown[date] = {"hours": 0, "sessions": 0}
            daily_breakdown[date]["hours"] += s["snapshot_interval_seconds"] / 3600
            daily_breakdown[date]["sessions"] += 1

        detailed_breakdown = [
            {
                "date": date,
                "hours": round(data["hours"], 2),
                "sessions": data["sessions"],
            }
            for date, data in sorted(daily_breakdown.items())
        ]

        # Save report
        report_data = {
            "case_id": request.case_id,
            "client_name": case["client_name"],
            "case_title": case["case_title"],
            "period_start": start,
            "period_end": end,
            "total_hours": total_hours,
            "total_snapshots": len(snapshots),
            "activity_summary": llm_summary,
            "detailed_breakdown": detailed_breakdown,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

        cursor.execute(
            """
            INSERT INTO billable_reports (user_id, case_id, report_json, period_start, period_end, total_hours)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (current_user["user_id"], request.case_id, json.dumps(report_data), start, end, total_hours)
        )

        logger.info(f"Report generated for case {request.case_id} by {current_user['email']}")

        return ReportResponse(
            case_id=request.case_id,
            total_hours=total_hours,
            period_start=start,
            period_end=end,
            activity_summary=llm_summary,
            detailed_breakdown=detailed_breakdown,
        )

@app.get("/api/reports")
async def list_reports(
    case_id: Optional[str] = None,
    current_user: Dict = Depends(get_current_user)
):
    """List all generated reports for the user."""
    with get_db() as conn:
        cursor = conn.cursor()

        query = """
            SELECT id, case_id, period_start, period_end, total_hours, generated_at
            FROM billable_reports WHERE user_id = ?
        """
        params = [current_user["user_id"]]

        if case_id:
            query += " AND case_id = ?"
            params.append(case_id)

        query += " ORDER BY generated_at DESC"

        cursor.execute(query, params)
        reports = cursor.fetchall()

        return {
            "reports": [
                {
                    "id": r["id"],
                    "case_id": r["case_id"],
                    "period_start": r["period_start"],
                    "period_end": r["period_end"],
                    "total_hours": r["total_hours"],
                    "generated_at": r["generated_at"],
                }
                for r in reports
            ]
        }

@app.get("/api/reports/{report_id}")
async def get_report(report_id: int, current_user: Dict = Depends(get_current_user)):
    """Get a specific report by ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT report_json FROM billable_reports WHERE id = ? AND user_id = ?",
            (report_id, current_user["user_id"])
        )
        report = cursor.fetchone()

        if not report:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report not found"
            )

        return json.loads(report["report_json"])

# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "LG5:app",
        host="0.0.0.0",
        port=API_PORT,
        reload=True,
        log_level="info",
    )
