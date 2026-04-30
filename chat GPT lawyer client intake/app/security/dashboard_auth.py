"""
dashboard_auth.py
=================
Optional HTTP Basic auth guard for dashboard routes.

Behavior:
- If dashboard_username/dashboard_password are not set, auth is disabled.
- If both are set, /dashboard and /api/dashboard/* require valid credentials.
"""

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.config import settings


security = HTTPBasic(auto_error=False)


def dashboard_auth_enabled() -> bool:
    """Auth becomes active only when both credentials are configured."""
    return bool(settings.dashboard_username and settings.dashboard_password)


def require_dashboard_auth(
    credentials: HTTPBasicCredentials = Depends(security),
) -> None:
    """Guard dashboard endpoints/pages with optional HTTP Basic auth."""
    if not dashboard_auth_enabled():
        return

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Dashboard authentication required",
            headers={"WWW-Authenticate": "Basic"},
        )

    username_ok = secrets.compare_digest(
        credentials.username or "",
        settings.dashboard_username,
    )
    password_ok = secrets.compare_digest(
        credentials.password or "",
        settings.dashboard_password,
    )

    if not (username_ok and password_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid dashboard credentials",
            headers={"WWW-Authenticate": "Basic"},
        )

