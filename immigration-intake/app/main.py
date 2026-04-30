"""
main.py - FastAPI Application Factory
=========================================
Creates and configures the FastAPI application.

State-first architecture: the database is initialized on startup.
Everything else (LLM, email) is secondary and swappable.
No static file serving (frontend deferred).

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.connection import init_database, get_db
from app.templates.loader import init_templates
from app.middleware.audit import AuditMiddleware
from app.middleware.error_handler import global_exception_handler
from app.routers import intake, lead, dashboard


logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)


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
    logger.info(f"Search provider: {settings.search_api_provider}")
    logger.info(f"Enrichment enabled: {settings.enrichment_enabled}")
    logger.info("Immigration Intake System ready.")

    yield

    # Shutdown
    logger.info("Shutting down.")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Immigration Intake System",
        description="Legal intake system for immigration law firms. State-first architecture.",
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

    @app.get("/health")
    def health_check():
        return {
            "status": "ok",
            "llm_provider": settings.llm_provider,
            "search_provider": settings.search_api_provider,
            "enrichment_enabled": settings.enrichment_enabled,
        }

    return app


# Default app instance
app = create_app()
