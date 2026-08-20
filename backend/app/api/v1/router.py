from fastapi import APIRouter

from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes import (
    action_queue,
    analysis,
    ingestion,
    insights,
    investors,
    portfolios,
)


api_router = APIRouter(
    prefix="/api/v1",
)

api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(investors.router)
api_router.include_router(ingestion.router)
api_router.include_router(portfolios.router)
api_router.include_router(analysis.router)
api_router.include_router(insights.router)
api_router.include_router(action_queue.router)

