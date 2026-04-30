"""
audit.py - Audit Middleware
==============================
Logs every API request for compliance.

Author: Privacce Labs
Version: 1.0.0
"""

import time
import logging
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger("audit")


class AuditMiddleware(BaseHTTPMiddleware):
    """Log every API request with timing."""

    async def dispatch(self, request: Request, call_next):
        start = time.time()
        response = await call_next(request)
        elapsed = time.time() - start

        logger.info(
            f"{request.method} {request.url.path} "
            f"status={response.status_code} "
            f"duration={elapsed:.3f}s"
        )

        return response
