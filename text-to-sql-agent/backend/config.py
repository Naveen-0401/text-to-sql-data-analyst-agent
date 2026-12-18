"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Tuple

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"
BUSINESS_METRICS_PATH = PROJECT_ROOT / "database" / "business_metrics.json"


class Settings(BaseSettings):
    """Runtime settings for the FastAPI application and LangGraph agent."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    GEMINI_API_KEY: str = Field(default="", description="Google Gemini API key.")
    GEMINI_MODEL: str = Field(
        default="gemini-3.5-flash-lite",
        description="Configurable Gemini model ID supporting structured output.",
    )
    GEMINI_TIMEOUT_SECONDS: int = Field(default=30, ge=5, le=120)

    # Read-only application PostgreSQL connection string (must use analyst_reader)
    DATABASE_URL: str = Field(
        default="postgresql://analyst_reader:analyst_ro_123@127.0.0.1:5432/ecommerce_analytics",
        description="Read-only PostgreSQL DSN for AI-generated analytical queries.",
    )

    QUERY_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=30)
    LOCK_TIMEOUT_SECONDS: int = Field(default=2, ge=1, le=10)
    MAX_RESULT_ROWS: int = Field(default=500, ge=1, le=500)
    MAX_SQL_RETRIES: int = Field(default=2, ge=0, le=5)

    BACKEND_URL: str = Field(default="http://127.0.0.1:8000")
    APP_ENV: str = Field(default="development")
    LOG_LEVEL: str = Field(default="INFO")

    APPROVED_SCHEMA: str = "analytics"
    APPROVED_TABLES: Tuple[str, ...] = (
        "customers",
        "products",
        "orders",
        "order_items",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
