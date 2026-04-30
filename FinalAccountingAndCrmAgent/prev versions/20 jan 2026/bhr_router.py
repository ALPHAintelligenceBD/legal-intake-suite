"""
bhr_router.py - Billable Hours Tracker Routes (APIRouter Version)
==================================================================
Refactored from bhr.py to use FastAPI's APIRouter pattern for integration
with SLSMAIN.py.

Routes Structure:
- auth_router: /auth/* (root level auth for website + extension)
- bhr_router: /bhr/* (billable hours features)

Both routers share:
- Same database (lg5_billable_tracker.db)
- Same JWT utilities
- Same user model

Author: Smart Lawyer Software
Version: 2.0.0
"""

import os
import json
import sqlite3
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Depends, status, Response, Request, Cookie
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, EmailStr
import jwt
import bcrypt
import httpx

# =============================================================================
# CONFIGURATION
# =============================================================================

# JWT Configuration - Use environment variable in production!
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", secrets.token_hex(32))
JWT_ALGORITHM = "HS256"
JWT_ACCESS_TOKEN_HOURS = 1       # Short-lived access token
JWT_REFRESH_TOKEN_DAYS = 7      # Long-lived refresh token

# Database Configuration
DATABASE_PATH = os.getenv("LG5_DATABASE_PATH", "lg5_billable_tracker.db")

# LLM Configuration (for report generation via llama-server)
LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://localhost:8080/v1")

# Cookie settings
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"  # Set True in production
COOKIE_DOMAIN = os.getenv("COOKIE_DOMAIN", None)  # e.g., ".yourdomain.com"

# Default Personal/Non-Work Domain Blocklist
DEFAULT_BLOCKLIST = [
    "gmail.com", "outlook.com", "yahoo.com", "facebook.com", "twitter.com",
    "instagram.com", "youtube.com", "netflix.com", "spotify.com", "amazon.com",
    "ebay.com", "chase.com", "bankofamerica.com", "hotmail.com", "linkedin.com",
    "reddit.com", "tiktok.com", "twitch.tv", "pinterest.com", "whatsapp.com",
]

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("BHR")

# =============================================================================
# DATABASE UTILITIES
# =============================================================================

def get_db_connection():
    """Create a database connection with row factory."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

@contextmanager
def get_db():
    """Context manager for database connections with auto-commit/rollback."""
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
    """
    Initialize the SQLite database with all required tables.
    Call this on application startup.
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # Users table - stores lawyer accounts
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

        # Cases table - client matters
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

        # Activity snapshots - 5-minute tracking intervals from extension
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

        # User blocklist - domains to exclude from tracking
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

        # Billable reports - generated LLM summaries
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

        # Refresh tokens - for token refresh flow
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS refresh_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                revoked INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Create indexes for performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_cases_user_id ON cases(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_cases_status ON cases(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_user_case ON activity_snapshots(user_id, case_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_timestamp ON activity_snapshots(timestamp)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_blocklist_user ON user_blocklist(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens(user_id)")

        logger.info("BHR Database initialized successfully")

# =============================================================================
# PYDANTIC MODELS
# =============================================================================

# --- Auth Models ---
class UserRegister(BaseModel):
    """User registration request."""
    email: EmailStr
    password: str = Field(..., min_length=8, description="Minimum 8 characters")
    full_name: Optional[str] = None
    firm_name: Optional[str] = None
    jurisdiction: Optional[str] = "EU"

class UserLogin(BaseModel):
    """User login request."""
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    """JWT token response (for extension backward compatibility)."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int = JWT_ACCESS_TOKEN_HOURS * 3600

class UserResponse(BaseModel):
    """User profile response."""
    id: int
    email: str
    full_name: Optional[str]
    firm_name: Optional[str]
    jurisdiction: Optional[str]
    created_at: str

# --- Case Models ---
class CaseCreate(BaseModel):
    """Create new case request."""
    case_id: str = Field(..., pattern=r"^[A-Za-z0-9\-_]+$", description="Alphanumeric with dashes/underscores")
    client_name: str
    case_title: str
    jurisdiction: Optional[str] = None
    matter_type: Optional[str] = None  # e.g., civil, tax, corporate, customs
    status: Optional[str] = "active"

class CaseUpdate(BaseModel):
    """Update case request."""
    client_name: Optional[str] = None
    case_title: Optional[str] = None
    jurisdiction: Optional[str] = None
    matter_type: Optional[str] = None
    status: Optional[str] = None

class CaseResponse(BaseModel):
    """Case details response."""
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

# --- Activity Models ---
class TabData(BaseModel):
    """Single browser tab data from extension snapshot."""
    url: str
    title: str
    main_headings: Optional[List[str]] = []
    meta_description: Optional[str] = None
    snippet: Optional[str] = None

class ActivitySnapshot(BaseModel):
    """Activity snapshot from extension (every 5 minutes)."""
    timestamp: str
    case_id: Optional[str] = None
    snapshot_interval_seconds: int = 300
    open_tabs: List[TabData]

class ActivityResponse(BaseModel):
    """Activity snapshot creation response."""
    status: str
    db_record_id: int

# --- Blocklist Models ---
class BlocklistDomain(BaseModel):
    """Domain to add/remove from blocklist."""
    domain: str = Field(..., min_length=3)

class BlocklistResponse(BaseModel):
    """User's blocklist response."""
    domains: List[str]

# --- Report Models ---
class ReportRequest(BaseModel):
    """Generate billable report request."""
    case_id: str
    period_start: Optional[str] = None  # ISO format
    period_end: Optional[str] = None    # ISO format

class ReportResponse(BaseModel):
    """Generated report response."""
    case_id: str
    total_hours: float
    period_start: str
    period_end: str
    activity_summary: str
    detailed_breakdown: List[Dict[str, Any]]

# =============================================================================
# AUTHENTICATION UTILITIES
# =============================================================================

security = HTTPBearer(auto_error=False)

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against its hash."""
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

def create_access_token(user_id: int, email: str) -> str:
    """
    Create a short-lived JWT access token.
    Contains user_id and email for API authorization.
    """
    expiration = datetime.now(timezone.utc) + timedelta(hours=JWT_ACCESS_TOKEN_HOURS)
    payload = {
        "user_id": user_id,
        "email": email,
        "type": "access",
        "exp": expiration,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def create_refresh_token(user_id: int) -> str:
    """
    Create a long-lived refresh token.
    Stored in database and HTTP-only cookie.
    """
    expiration = datetime.now(timezone.utc) + timedelta(days=JWT_REFRESH_TOKEN_DAYS)
    payload = {
        "user_id": user_id,
        "type": "refresh",
        "exp": expiration,
        "iat": datetime.now(timezone.utc),
        "jti": secrets.token_hex(16),  # Unique token ID
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def decode_token(token: str) -> Dict[str, Any]:
    """
    Decode and validate a JWT token.
    Raises HTTPException on invalid/expired token.
    """
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> Dict[str, Any]:
    """
    Extract current user from JWT token.
    Checks: Authorization header (Bearer token) OR access_token cookie.
    
    Returns: {"user_id": int, "email": str}
    """
    token = None
    
    # Priority 1: Authorization header (for extension/API clients)
    if credentials:
        token = credentials.credentials
    
    # Priority 2: HTTP-only cookie (for web frontend)
    if not token:
        token = request.cookies.get("access_token")
    
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    
    # Decode and validate token
    payload = decode_token(token)
    
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
    
    # Verify user still exists and is active
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, email, is_active FROM users WHERE id = ?", (payload["user_id"],))
        user = cursor.fetchone()
        
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        if not user["is_active"]:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account deactivated")
    
    return {"user_id": payload["user_id"], "email": payload["email"]}

async def get_optional_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> Optional[Dict[str, Any]]:
    """
    Try to get current user, return None if not authenticated.
    Useful for endpoints that work with or without auth.
    """
    try:
        return await get_current_user(request, credentials)
    except HTTPException:
        return None

def set_auth_cookies(response: Response, access_token: str, refresh_token: str):
    """
    Set HTTP-only cookies for both tokens.
    Called after successful login/register.
    """
    # Access token - short lived, used for API calls
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_ACCESS_TOKEN_HOURS * 3600,
        path="/",
        domain=COOKIE_DOMAIN,
    )
    
    # Refresh token - long lived, used to get new access token
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_REFRESH_TOKEN_DAYS * 24 * 3600,
        path="/auth",  # Only sent to auth endpoints
        domain=COOKIE_DOMAIN,
    )

def clear_auth_cookies(response: Response):
    """
    Clear auth cookies on logout.
    Must match EXACT same parameters used when setting cookies.
    Using set_cookie with max_age=0 to expire them (more reliable than delete_cookie).
    """
    # Clear access token - expire it
    response.set_cookie(
        key="access_token",
        value="",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=0,  # Expire immediately
        path="/",
        domain=COOKIE_DOMAIN,
    )
    
    # Clear refresh token - expire it
    response.set_cookie(
        key="refresh_token",
        value="",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=0,  # Expire immediately
        path="/auth",
        domain=COOKIE_DOMAIN,
    )
    
    logger.info("Auth cookies cleared")

# =============================================================================
# LLM INTEGRATION (llama-server OpenAI-compatible API)
# =============================================================================

async def generate_with_llm(prompt: str, system_prompt: Optional[str] = None) -> str:
    """
    Generate text using llama-server OpenAI-compatible API.
    Used for creating professional billing summaries.
    """
    url = f"{LLAMA_SERVER_URL}/chat/completions"
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})
    
    payload = {
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 2048
    }

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException:
        logger.error("LLM request timed out")
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="LLM request timed out")
    except httpx.HTTPError as e:
        logger.error(f"LLM request failed: {e}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"LLM service error: {str(e)}")

# =============================================================================
# AUTH ROUTER (Root Level - /auth/*)
# =============================================================================

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])

@auth_router.post("/register", response_model=TokenResponse)
async def register_user(user_data: UserRegister, response: Response):
    """
    Register a new user account.
    Sets HTTP-only cookies and returns token for extension compatibility.
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # Check if email already exists
        cursor.execute("SELECT id FROM users WHERE email = ?", (user_data.email,))
        if cursor.fetchone():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

        # Create user with hashed password
        password_hash = hash_password(user_data.password)
        cursor.execute(
            """INSERT INTO users (email, password_hash, full_name, firm_name, jurisdiction)
               VALUES (?, ?, ?, ?, ?)""",
            (user_data.email, password_hash, user_data.full_name, user_data.firm_name, user_data.jurisdiction)
        )
        user_id = cursor.lastrowid

        # Initialize default blocklist for new user
        for domain in DEFAULT_BLOCKLIST:
            cursor.execute("INSERT OR IGNORE INTO user_blocklist (user_id, domain) VALUES (?, ?)", (user_id, domain))

        logger.info(f"New user registered: {user_data.email}")

    # Generate tokens
    access_token = create_access_token(user_id, user_data.email)
    refresh_token = create_refresh_token(user_id)
    
    # Set HTTP-only cookies for web frontend
    set_auth_cookies(response, access_token, refresh_token)
    
    # Return token for extension/API clients
    return TokenResponse(access_token=access_token)

@auth_router.post("/login", response_model=TokenResponse)
async def login_user(credentials: UserLogin, response: Response):
    """
    Authenticate user and return JWT token.
    Sets HTTP-only cookies and returns token for extension compatibility.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, email, password_hash, is_active FROM users WHERE email = ?",
            (credentials.email,)
        )
        user = cursor.fetchone()

        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
        if not user["is_active"]:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is deactivated")
        if not verify_password(credentials.password, user["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    # Generate tokens
    access_token = create_access_token(user["id"], user["email"])
    refresh_token = create_refresh_token(user["id"])
    
    # Set HTTP-only cookies
    set_auth_cookies(response, access_token, refresh_token)
    
    logger.info(f"User logged in: {credentials.email}")
    return TokenResponse(access_token=access_token)

@auth_router.post("/logout")
async def logout_user(response: Response, current_user: Optional[Dict] = Depends(get_optional_user)):
    """
    Logout user by clearing cookies.
    Works even if token is already expired/cleared - just clears cookies.
    """
    clear_auth_cookies(response)
    email = current_user['email'] if current_user else 'unknown'
    logger.info(f"User logged out: {email}")
    return {"status": "ok", "message": "Logged out successfully"}

@auth_router.post("/refresh", response_model=TokenResponse)
async def refresh_access_token(request: Request, response: Response):
    """
    Refresh expired access token using refresh token cookie.
    """
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")
    
    # Decode refresh token
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
    
    # Get user info
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, email, is_active FROM users WHERE id = ?", (payload["user_id"],))
        user = cursor.fetchone()
        
        if not user or not user["is_active"]:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    
    # Issue new access token
    new_access_token = create_access_token(user["id"], user["email"])
    
    # Update cookie
    response.set_cookie(
        key="access_token",
        value=new_access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_ACCESS_TOKEN_HOURS * 3600,
        path="/",
        domain=COOKIE_DOMAIN,
    )
    
    logger.info(f"Token refreshed for: {user['email']}")
    return TokenResponse(access_token=new_access_token)

@auth_router.get("/me", response_model=UserResponse)
async def get_current_user_info(current_user: Dict = Depends(get_current_user)):
    """Get current authenticated user profile."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, email, full_name, firm_name, jurisdiction, created_at FROM users WHERE id = ?",
            (current_user["user_id"],)
        )
        user = cursor.fetchone()
        
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        return UserResponse(
            id=user["id"],
            email=user["email"],
            full_name=user["full_name"],
            firm_name=user["firm_name"],
            jurisdiction=user["jurisdiction"],
            created_at=user["created_at"],
        )

@auth_router.get("/check")
async def check_auth_status(request: Request, current_user: Optional[Dict] = Depends(get_optional_user)):
    """
    Check if user is authenticated.
    Returns user info if logged in, or authenticated: false.
    """
    if current_user:
        return {"authenticated": True, "user_id": current_user["user_id"], "email": current_user["email"]}
    return {"authenticated": False}

# =============================================================================
# BHR ROUTER (/bhr/*)
# =============================================================================

bhr_router = APIRouter(prefix="/bhr", tags=["Billable Hours"])

# -----------------------------------------------------------------------------
# Health Check
# -----------------------------------------------------------------------------

@bhr_router.get("/health")
async def bhr_health_check():
    """BHR module health check."""
    return {
        "status": "healthy",
        "service": "Billable Hours Tracker",
        "version": "2.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

# -----------------------------------------------------------------------------
# Case Management
# -----------------------------------------------------------------------------

@bhr_router.post("/cases", response_model=CaseResponse)
async def create_case(case_data: CaseCreate, current_user: Dict = Depends(get_current_user)):
    """Create a new case for the authenticated user."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Check if case_id already exists for this user
        cursor.execute("SELECT id FROM cases WHERE case_id = ? AND user_id = ?", (case_data.case_id, current_user["user_id"]))
        if cursor.fetchone():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Case ID already exists")

        now = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            """INSERT INTO cases (case_id, user_id, client_name, case_title, jurisdiction, matter_type, status, created_at, last_updated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (case_data.case_id, current_user["user_id"], case_data.client_name, case_data.case_title,
             case_data.jurisdiction, case_data.matter_type, case_data.status, now, now)
        )
        db_id = cursor.lastrowid

        logger.info(f"Case created: {case_data.case_id} by {current_user['email']}")
        
        return CaseResponse(
            id=db_id, case_id=case_data.case_id, client_name=case_data.client_name,
            case_title=case_data.case_title, jurisdiction=case_data.jurisdiction,
            matter_type=case_data.matter_type, status=case_data.status,
            created_at=now, last_updated=now, assigned_users=[current_user["email"]]
        )

@bhr_router.get("/cases", response_model=List[CaseResponse])
async def list_cases(status_filter: Optional[str] = None, current_user: Dict = Depends(get_current_user)):
    """List all cases for the authenticated user."""
    with get_db() as conn:
        cursor = conn.cursor()
        query = "SELECT * FROM cases WHERE user_id = ?"
        params = [current_user["user_id"]]
        
        if status_filter:
            query += " AND status = ?"
            params.append(status_filter)
        
        query += " ORDER BY last_updated DESC"
        cursor.execute(query, params)
        
        return [
            CaseResponse(
                id=c["id"], case_id=c["case_id"], client_name=c["client_name"],
                case_title=c["case_title"], jurisdiction=c["jurisdiction"],
                matter_type=c["matter_type"], status=c["status"],
                created_at=c["created_at"], last_updated=c["last_updated"],
                assigned_users=[current_user["email"]]
            )
            for c in cursor.fetchall()
        ]

@bhr_router.get("/cases/{case_id}", response_model=CaseResponse)
async def get_case(case_id: str, current_user: Dict = Depends(get_current_user)):
    """Get a specific case by case_id."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM cases WHERE case_id = ? AND user_id = ?", (case_id, current_user["user_id"]))
        case = cursor.fetchone()
        
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        
        return CaseResponse(
            id=case["id"], case_id=case["case_id"], client_name=case["client_name"],
            case_title=case["case_title"], jurisdiction=case["jurisdiction"],
            matter_type=case["matter_type"], status=case["status"],
            created_at=case["created_at"], last_updated=case["last_updated"],
            assigned_users=[current_user["email"]]
        )

@bhr_router.put("/cases/{case_id}", response_model=CaseResponse)
async def update_case(case_id: str, case_data: CaseUpdate, current_user: Dict = Depends(get_current_user)):
    """Update a case."""
    with get_db() as conn:
        cursor = conn.cursor()
        
        # Build dynamic update
        updates, params = [], []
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
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid status")
            updates.append("status = ?")
            params.append(case_data.status)
        
        if updates:
            updates.append("last_updated = ?")
            params.append(datetime.now(timezone.utc).isoformat())
            params.extend([case_id, current_user["user_id"]])
            
            cursor.execute(f"UPDATE cases SET {', '.join(updates)} WHERE case_id = ? AND user_id = ?", params)
            if cursor.rowcount == 0:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    
    return await get_case(case_id, current_user)

@bhr_router.delete("/cases/{case_id}")
async def archive_case(case_id: str, current_user: Dict = Depends(get_current_user)):
    """Archive a case (soft delete)."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE cases SET status = 'archived', last_updated = ? WHERE case_id = ? AND user_id = ?",
            (datetime.now(timezone.utc).isoformat(), case_id, current_user["user_id"])
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    
    logger.info(f"Case archived: {case_id}")
    return {"status": "ok", "message": "Case archived"}

# Extension-specific endpoint for active cases dropdown
@bhr_router.get("/extension/cases", response_model=List[CaseResponse])
async def get_extension_cases(current_user: Dict = Depends(get_current_user)):
    """Get active cases for extension dropdown."""
    return await list_cases(status_filter="active", current_user=current_user)

# -----------------------------------------------------------------------------
# Activity Snapshots
# -----------------------------------------------------------------------------

@bhr_router.post("/activity", response_model=ActivityResponse)
async def record_activity(snapshot: ActivitySnapshot, current_user: Dict = Depends(get_current_user)):
    """
    Record a 5-minute activity snapshot from the Chrome extension.
    Extension sends this automatically when tracking is enabled.
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # Validate case_id if provided
        if snapshot.case_id and snapshot.case_id != "UNASSIGNED":
            cursor.execute("SELECT id FROM cases WHERE case_id = ? AND user_id = ?", (snapshot.case_id, current_user["user_id"]))
            if not cursor.fetchone():
                logger.warning(f"Activity recorded for unknown case: {snapshot.case_id}")

        payload = {"open_tabs": [tab.model_dump() for tab in snapshot.open_tabs]}
        cursor.execute(
            """INSERT INTO activity_snapshots (user_id, case_id, timestamp, snapshot_interval_seconds, payload_json)
               VALUES (?, ?, ?, ?, ?)""",
            (current_user["user_id"], snapshot.case_id or "UNASSIGNED", snapshot.timestamp,
             snapshot.snapshot_interval_seconds, json.dumps(payload))
        )
        record_id = cursor.lastrowid

        logger.info(f"Activity recorded: user={current_user['email']}, case={snapshot.case_id}, tabs={len(snapshot.open_tabs)}")
        return ActivityResponse(status="ok", db_record_id=record_id)

@bhr_router.get("/activity")
async def list_activity(
    case_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    current_user: Dict = Depends(get_current_user)
):
    """List activity snapshots with optional filters."""
    with get_db() as conn:
        cursor = conn.cursor()
        query = "SELECT id, case_id, timestamp, snapshot_interval_seconds, payload_json, created_at FROM activity_snapshots WHERE user_id = ?"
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

@bhr_router.delete("/activity/{activity_id}")
async def delete_activity(activity_id: int, current_user: Dict = Depends(get_current_user)):
    """Delete a specific activity snapshot."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM activity_snapshots WHERE id = ? AND user_id = ?", (activity_id, current_user["user_id"]))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    return {"status": "ok"}

@bhr_router.put("/activity/{activity_id}/reassign")
async def reassign_activity(activity_id: int, case_id: str, current_user: Dict = Depends(get_current_user)):
    """Reassign an activity snapshot to a different case."""
    with get_db() as conn:
        cursor = conn.cursor()
        
        # Validate target case exists (unless UNASSIGNED)
        if case_id != "UNASSIGNED":
            cursor.execute("SELECT id FROM cases WHERE case_id = ? AND user_id = ?", (case_id, current_user["user_id"]))
            if not cursor.fetchone():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target case not found")
        
        cursor.execute("UPDATE activity_snapshots SET case_id = ? WHERE id = ? AND user_id = ?", (case_id, activity_id, current_user["user_id"]))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    
    return {"status": "ok", "message": f"Reassigned to {case_id}"}

# -----------------------------------------------------------------------------
# Blocklist Management
# -----------------------------------------------------------------------------

@bhr_router.get("/blocklist", response_model=BlocklistResponse)
async def get_blocklist(current_user: Dict = Depends(get_current_user)):
    """Get user's domain blocklist."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT domain FROM user_blocklist WHERE user_id = ? ORDER BY domain", (current_user["user_id"],))
        return BlocklistResponse(domains=[row["domain"] for row in cursor.fetchall()])

@bhr_router.post("/blocklist/add")
async def add_to_blocklist(domain_data: BlocklistDomain, current_user: Dict = Depends(get_current_user)):
    """Add a domain to blocklist."""
    domain = domain_data.domain.lower().strip()
    if "://" in domain:
        domain = domain.split("://")[1]
    if "/" in domain:
        domain = domain.split("/")[0]
    
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO user_blocklist (user_id, domain) VALUES (?, ?)", (current_user["user_id"], domain))
            return {"status": "ok", "message": f"Added {domain}"}
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Domain already in blocklist")

@bhr_router.post("/blocklist/remove")
async def remove_from_blocklist(domain_data: BlocklistDomain, current_user: Dict = Depends(get_current_user)):
    """Remove a domain from blocklist."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user_blocklist WHERE user_id = ? AND domain = ?", (current_user["user_id"], domain_data.domain.lower()))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not in blocklist")
    return {"status": "ok"}

@bhr_router.post("/blocklist/reset")
async def reset_blocklist(current_user: Dict = Depends(get_current_user)):
    """Reset blocklist to default domains."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user_blocklist WHERE user_id = ?", (current_user["user_id"],))
        for domain in DEFAULT_BLOCKLIST:
            cursor.execute("INSERT INTO user_blocklist (user_id, domain) VALUES (?, ?)", (current_user["user_id"], domain))
    return {"status": "ok", "message": "Reset to defaults"}

# -----------------------------------------------------------------------------
# Report Generation
# -----------------------------------------------------------------------------

@bhr_router.post("/reports/generate", response_model=ReportResponse)
async def generate_report(request: ReportRequest, current_user: Dict = Depends(get_current_user)):
    """
    Generate a billable hours report for a specific case.
    Uses Ollama LLM to create a professional summary.
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # Verify case exists
        cursor.execute("SELECT * FROM cases WHERE case_id = ? AND user_id = ?", (request.case_id, current_user["user_id"]))
        case = cursor.fetchone()
        if not case:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

        # Date range (default: last 30 days)
        if request.period_start and request.period_end:
            start, end = request.period_start, request.period_end
        else:
            end_dt = datetime.now(timezone.utc)
            start_dt = end_dt - timedelta(days=30)
            start, end = start_dt.isoformat(), end_dt.isoformat()

        # Fetch activity snapshots
        cursor.execute(
            """SELECT timestamp, snapshot_interval_seconds, payload_json
               FROM activity_snapshots
               WHERE user_id = ? AND case_id = ? AND timestamp >= ? AND timestamp <= ?
               ORDER BY timestamp ASC""",
            (current_user["user_id"], request.case_id, start, end)
        )
        snapshots = cursor.fetchall()

        if not snapshots:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No activity found for this period")

        # Calculate total hours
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
Focus on the legal work performed, categorize activities, and highlight key tasks.
Output should be suitable for client billing justification."""

        activity_prompt = f"""
Case: {case['case_title']} ({request.case_id})
Client: {case['client_name']}
Period: {start} to {end}
Total Billable Hours: {total_hours}

Activities recorded:
{json.dumps(activities[:50], indent=2)}

Generate a professional billing summary with:
1. Main work categories
2. Key tasks performed
3. Narrative suitable for client review
"""

        try:
            llm_summary = await generate_with_llm(activity_prompt, system_prompt)
        except HTTPException:
            llm_summary = f"Activity summary: {len(snapshots)} sessions totaling {total_hours} hours."

        # Daily breakdown
        daily_breakdown = {}
        for s in snapshots:
            date = s["timestamp"][:10]
            if date not in daily_breakdown:
                daily_breakdown[date] = {"hours": 0, "sessions": 0}
            daily_breakdown[date]["hours"] += s["snapshot_interval_seconds"] / 3600
            daily_breakdown[date]["sessions"] += 1

        detailed_breakdown = [
            {"date": d, "hours": round(data["hours"], 2), "sessions": data["sessions"]}
            for d, data in sorted(daily_breakdown.items())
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
            """INSERT INTO billable_reports (user_id, case_id, report_json, period_start, period_end, total_hours)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (current_user["user_id"], request.case_id, json.dumps(report_data), start, end, total_hours)
        )

        logger.info(f"Report generated: {request.case_id} ({total_hours}h)")
        
        return ReportResponse(
            case_id=request.case_id,
            total_hours=total_hours,
            period_start=start,
            period_end=end,
            activity_summary=llm_summary,
            detailed_breakdown=detailed_breakdown,
        )

@bhr_router.get("/reports")
async def list_reports(case_id: Optional[str] = None, current_user: Dict = Depends(get_current_user)):
    """List all generated reports."""
    with get_db() as conn:
        cursor = conn.cursor()
        query = "SELECT id, case_id, period_start, period_end, total_hours, generated_at FROM billable_reports WHERE user_id = ?"
        params = [current_user["user_id"]]
        
        if case_id:
            query += " AND case_id = ?"
            params.append(case_id)
        
        query += " ORDER BY generated_at DESC"
        cursor.execute(query, params)
        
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
                for r in cursor.fetchall()
            ]
        }

@bhr_router.get("/reports/{report_id}")
async def get_report(report_id: int, current_user: Dict = Depends(get_current_user)):
    """Get a specific report by ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT report_json FROM billable_reports WHERE id = ? AND user_id = ?", (report_id, current_user["user_id"]))
        report = cursor.fetchone()
        
        if not report:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
        
        return json.loads(report["report_json"])
