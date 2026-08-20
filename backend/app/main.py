"""FastAPI application factory: CORS, routers, lifespan, error handlers."""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger, set_request_id

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    for directory in (settings.UPLOAD_DIR, settings.REPORT_DIR):
        Path(directory).mkdir(parents=True, exist_ok=True)
    logger.info("Starting %s (%s)", settings.PROJECT_NAME, settings.ENVIRONMENT)
    yield
    from app.db.session import engine

    await engine.dispose()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="1.0.0",
        description=(
            "Explainable, rule-based portfolio intelligence for wealth advisors. "
            "Deterministic analysis only: no regulated investment advice, no return "
            "forecasting, no trade execution."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        set_request_id(request_id)
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response.headers["x-request-id"] = request_id
        response.headers["x-response-time-ms"] = str(elapsed_ms)
        return response

    register_exception_handlers(app)

    @app.get("/health", tags=["meta"])
    async def health() -> dict:
        return {"status": "ok", "environment": settings.ENVIRONMENT}

    @app.get("/health/db", tags=["meta"])
    async def health_db() -> dict:
        """Proves the Neon connection, not just that the process is up."""
        from sqlalchemy import text

        from app.db.session import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as session:
                await session.execute(text("SELECT 1"))
            return {"status": "ok", "database": "reachable"}
        except Exception as exc:  # pragma: no cover - surfaced to the operator
            logger.exception("Database health check failed")
            return {"status": "degraded", "database": "unreachable", "detail": str(exc)}

    from app.api.v1.router import api_router

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
