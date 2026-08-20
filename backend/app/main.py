from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.session import get_db


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)

# The Next.js app is client-only and calls this API directly with a bearer
# token, so cross-origin requests must be allowed explicitly. Origins are
# configured rather than wildcarded - "*" is incompatible with credentialed
# requests and would be the wrong default to leave lying around.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    await db.execute(text("SELECT 1"))

    return {
        "status": "ok",
        "database": "ok",
        "environment": settings.app_env,
    }


app.include_router(api_router)