from contextlib import asynccontextmanager
import logging
from pathlib import Path
import tempfile

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import settings
from app.database.session import Base, engine
import app.models  # noqa: F401
from app.services.sandbox_runner import get_sandbox_capabilities


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        Path(settings.REPORT_STORAGE_DIR).mkdir(parents=True, exist_ok=True)
    except OSError:
        fallback_dir = Path(tempfile.gettempdir()) / "doom_sentinel_reports"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        settings.REPORT_STORAGE_DIR = str(fallback_dir)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Autonomous Repository Auditing & Verified Patch Generation Platform — Detect. Analyze. Repair. Verify.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


logger = logging.getLogger(__name__)


@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/health", tags=["Health"])
def health_check() -> JSONResponse:
    """Verify application and database readiness without exposing secrets."""
    db_status = "ok"
    http_status = 200
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_status = "error"
        http_status = 503

    caps = get_sandbox_capabilities()
    payload = {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": db_status,
        "sandbox_mode": str(caps["isolation_mode"]),
    }
    return JSONResponse(status_code=http_status, content=payload)


app.include_router(api_router, prefix=settings.API_PREFIX)
