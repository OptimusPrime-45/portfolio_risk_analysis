"""Application settings loaded from the environment (pydantic-settings)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    PROJECT_NAME: str = "PS-03 Investor Portfolio Risk and Opportunity Engine"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    DATABASE_URL: str

    JWT_SECRET_KEY: str = "dev-secret-change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    UPLOAD_DIR: str = str(BACKEND_DIR / "storage" / "uploads")
    REPORT_DIR: str = str(BACKEND_DIR / "storage" / "reports")

    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10

    @computed_field
    @property
    def async_database_url(self) -> str:
        """Neon hands out libpq URLs; asyncpg needs its own dialect and rejects
        the libpq-only sslmode / channel_binding query args."""
        url = self.DATABASE_URL.strip()
        url = re.sub(r"^postgres(ql)?(\+psycopg2?)?://", "postgresql+asyncpg://", url)
        url = re.sub(r"[?&](sslmode|channel_binding)=[^&]*", "", url)
        url = re.sub(r"\?&", "?", url).rstrip("?&")
        return url

    @computed_field
    @property
    def sync_database_url(self) -> str:
        """Alembic runs migrations synchronously."""
        url = self.DATABASE_URL.strip()
        url = re.sub(r"^postgres(ql)?(\+asyncpg)?://", "postgresql+psycopg2://", url)
        return url

    @computed_field
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
