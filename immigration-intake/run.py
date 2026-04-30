"""
run.py - Application Entry Point
====================================
Start the Immigration Intake System.

Usage:
    python run.py

The server starts on http://localhost:8000 by default.
Configure host/port via environment variables or .env file.

Author: Privacce Labs
Version: 1.0.0
"""

import uvicorn
from app.config import settings


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
