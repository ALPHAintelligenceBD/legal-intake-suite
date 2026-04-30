"""
main.py - FastAPI Application Factory
=========================================
Creates and configures the FastAPI application.

State-first architecture: the database is initialized on startup.
Everything else (LLM, email) is secondary and swappable.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db.connection import init_database
from app.templates.loader import init_templates
from app.db.connection import get_db
from app.middleware.audit import AuditMiddleware
from app.middleware.error_handler import global_exception_handler
from app.routers import intake, lead, dashboard
from app.security.dashboard_auth import require_dashboard_auth


logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown."""
    # Startup
    logger.info("Initializing database...")
    init_database()

    logger.info("Registering templates...")
    with get_db() as conn:
        init_templates(conn)

    logger.info(f"LLM provider: {settings.llm_provider}")
    logger.info("Privacce Intake System ready.")

    yield

    # Shutdown
    logger.info("Shutting down.")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Privacce Intake System",
        description="Legal intake system for PI law firms. State-first architecture.",
        version="1.0.0",
        lifespan=lifespan,
    )

    # CORS (configure for production)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Restrict in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Audit logging
    app.add_middleware(AuditMiddleware)

    # Global error handler
    app.add_exception_handler(Exception, global_exception_handler)

    # Routers
    app.include_router(intake.router)
    app.include_router(lead.router)
    app.include_router(dashboard.router)

    # Frontend static assets + pages
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def intake_ui():
            return FileResponse(STATIC_DIR / "index.html")

        @app.get("/dashboard", include_in_schema=False, dependencies=[Depends(require_dashboard_auth)])
        def dashboard_ui():
            return FileResponse(STATIC_DIR / "dashboard.html")

    @app.get("/health")
    def health_check():
        return {"status": "ok", "llm_provider": settings.llm_provider}

    return app


# Default app instance
app = create_app()
