import os
import secrets
from pathlib import Path
import tempfile
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent


def _normalize_origin(origin: str) -> str:
    cleaned = origin.strip().strip('"').strip("'").rstrip("/")
    if not cleaned or cleaned == "*":
        return ""
    if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
        return ""
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(BASE_DIR / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DOOM SENTINEL AI"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api"

    # Security
    JWT_SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Database
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'doom_sentinel_ai.db').as_posix()}"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        url = str(value).strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    FRONTEND_URL: str = ""
    PRODUCTION_FRONTEND_ORIGIN: str = ""

    # File upload & analysis limits
    MAX_FILE_SIZE_BYTES: int = 524288  # 512 KB
    MAX_PROJECT_FILES: int = 25
    MAX_ZIP_SIZE_BYTES: int = 5242880  # 5 MB
    ANALYSIS_TIMEOUT_SECONDS: int = 20

    # Git repository ingestion limits
    GIT_ALLOWED_HOSTS: str = "github.com"
    GIT_CLONE_TIMEOUT_SECONDS: int = 30
    MAX_GIT_REPO_BYTES: int = 26214400  # 25 MB

    # Sandbox execution limits
    SANDBOX_TIMEOUT_SECONDS: int = 15
    SANDBOX_MAX_OUTPUT_CHARS: int = 4000
    SANDBOX_USE_DOCKER: bool = False
    SANDBOX_DOCKER_IMAGE: str = "python:3.12-slim"

    # Storage paths
    REPORT_STORAGE_DIR: str = str(BASE_DIR / "storage" / "reports")

    # Provider-independent AI configuration (backend-only, never sent to client)
    AI_PROVIDER: str = "auto"  # auto | gemini | openai | anthropic | groq | ollama | offline
    AI_REQUEST_TIMEOUT_SECONDS: int = 30
    AI_MAX_INPUT_CHARS: int = 24000
    AI_MAX_TOKENS: int = 2048
    AI_RATE_LIMIT_PER_MINUTE: int = 20

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-latest"

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5-coder:7b"

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        if self.APP_ENV.strip().lower() == "production":
            self.DEBUG = False
        if os.environ.get("VERCEL"):
            # Serverless deployment root (/var/task) is read-only; route temp artifacts to /tmp
            if self.REPORT_STORAGE_DIR == str(BASE_DIR / "storage" / "reports"):
                self.REPORT_STORAGE_DIR = str(Path(tempfile.gettempdir()) / "doom_sentinel_reports")
            # Keep ZIP uploads within Vercel's 4.5 MB function request payload ceiling
            self.MAX_ZIP_SIZE_BYTES = min(self.MAX_ZIP_SIZE_BYTES, 4194304)
            # Accept Vercel Marketplace POSTGRES_URL when DATABASE_URL is not overridden
            pg_fallback = os.environ.get("POSTGRES_URL", "").strip()
            if self.DATABASE_URL.startswith("sqlite") and pg_fallback:
                self.DATABASE_URL = self._normalize_database_url(pg_fallback)
        return self

    @property
    def cors_origin_list(self) -> List[str]:
        origins: List[str] = []
        for raw in self.CORS_ORIGINS.split(","):
            normalized = _normalize_origin(raw)
            if normalized:
                origins.append(normalized)
        if self.FRONTEND_URL:
            normalized_fe = _normalize_origin(self.FRONTEND_URL)
            if normalized_fe:
                origins.append(normalized_fe)
        if self.APP_ENV.strip().lower() == "production":
            prod_origin = _normalize_origin(self.PRODUCTION_FRONTEND_ORIGIN)
            if prod_origin:
                origins.append(prod_origin)
        return list(dict.fromkeys(origins))


settings = Settings()
