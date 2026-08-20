from fastapi import APIRouter

from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.batch import router as batch_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes.portfolios import router as portfolios_router
from app.api.v1.routes.reports import router as reports_router
from app.api.v1.routes.simulation import router as simulation_router


api_router = APIRouter(
    prefix="/api/v1",
)

api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(batch_router, prefix="/batch")
api_router.include_router(portfolios_router, prefix="/portfolios")
api_router.include_router(reports_router, prefix="/reports")
api_router.include_router(simulation_router, prefix="/simulations")