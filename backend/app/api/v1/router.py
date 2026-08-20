"""Aggregates every v1 router. The list mirrors README section 11.

Route modules each expose a module-level ``router = APIRouter()`` and own their
own paths; prefixes are applied here so the surface is readable in one place.

The ``admin/*`` modules are owned by the configuration agent. They declare their
full paths internally (``/rules``, ``/scoring``, ...), so they mount under a
single ``/admin`` prefix.
"""
from fastapi import APIRouter

from app.api.v1.routes import (
    action_queue,
    analysis,
    auth,
    batch,
    ingestion,
    insights,
    investors,
    portfolios,
    reports,
    simulation,
)
from app.api.v1.routes.admin import audit as admin_audit
from app.api.v1.routes.admin import models as admin_models
from app.api.v1.routes.admin import rules as admin_rules
from app.api.v1.routes.admin import scoring as admin_scoring
from app.api.v1.routes.admin import users as admin_users

api_router = APIRouter()

# -- advisor surface --------------------------------------------------------
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(investors.router, prefix="/investors", tags=["investors"])
# Ingestion owns two absolute paths (upload hangs off /investors, the report off
# /ingestion), so it mounts without a prefix.
api_router.include_router(ingestion.router, tags=["ingestion"])
api_router.include_router(portfolios.router, prefix="/portfolios", tags=["portfolios"])
api_router.include_router(analysis.router, prefix="/analysis-runs", tags=["analysis"])
api_router.include_router(insights.router, prefix="/insights", tags=["insights"])
api_router.include_router(
    action_queue.router, prefix="/action-queue", tags=["action-queue"]
)
api_router.include_router(simulation.router, prefix="/simulations", tags=["simulations"])
api_router.include_router(batch.router, prefix="/batch", tags=["batch"])
api_router.include_router(reports.router, prefix="/reports", tags=["reports"])

# -- admin surface (configuration agent) ------------------------------------
api_router.include_router(admin_rules.router, prefix="/admin")
api_router.include_router(admin_models.router, prefix="/admin")
api_router.include_router(admin_scoring.router, prefix="/admin")
api_router.include_router(admin_users.router, prefix="/admin")
api_router.include_router(admin_audit.router, prefix="/admin")
