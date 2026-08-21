from fastapi import APIRouter

from app.api.v1.routes.admin import (
    assumptions as admin_assumptions,
    rules as admin_rules,
    models as admin_models,
    scoring as admin_scoring,
    users as admin_users,
    audit as admin_audit,
)
from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes import (
    action_queue,
    batch,
    goals,
    triage_queue,
    analysis,
    ingestion,
    insights,
    instruments,
    investors,
    investor_dashboard,
    model_portfolio_mapping,
    portfolios,
    simulation,
)


api_router = APIRouter(
    prefix="/api/v1",
)

api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(instruments.router)
api_router.include_router(investors.router)
# Model portfolio mapping — sits under /investors/{id}/model-portfolio/
# Must be registered AFTER investors.router so path resolution is correct.
api_router.include_router(model_portfolio_mapping.router)
api_router.include_router(investor_dashboard.router)
api_router.include_router(ingestion.router)
api_router.include_router(portfolios.router)
api_router.include_router(analysis.router)
api_router.include_router(goals.router)
api_router.include_router(insights.router)
api_router.include_router(action_queue.router)
# Ranked by recoverable goal risk. Sits ALONGSIDE action_queue, which keeps
# the original severity ordering - comparing the two is the product's claim.
api_router.include_router(triage_queue.router)
api_router.include_router(batch.router)
api_router.include_router(admin_rules.router)
api_router.include_router(admin_models.router)
api_router.include_router(admin_scoring.router)
api_router.include_router(admin_users.router)
api_router.include_router(admin_assumptions.router)
api_router.include_router(admin_audit.router)
api_router.include_router(simulation.router)

