from pathlib import Path

from fastapi.testclient import TestClient


def test_full_end_to_end_samples_and_capabilities(client: TestClient, auth_headers: dict[str, str]):
    caps = client.get("/api/capabilities")
    assert caps.status_code == 200
    caps_data = caps.json()
    langs = {item["language"] for item in caps_data["languages"]}
    assert {"python", "javascript", "typescript", "java", "c", "cpp"}.issubset(langs)

    samples_dir = Path(__file__).resolve().parent / "samples"
    buggy_code = (samples_dir / "buggy_sample.py").read_text(encoding="utf-8")
    clean_code = (samples_dir / "clean_sample.py").read_text(encoding="utf-8")

    buggy_resp = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={"code": buggy_code, "language": "python", "filename": "buggy_sample.py"},
    )
    assert buggy_resp.status_code == 200
    buggy_data = buggy_resp.json()
    assert buggy_data["critical_count"] >= 1
    assert buggy_data["quality_score"] < 70.0
    assert buggy_data["ml_risk_score"] is not None

    clean_resp = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={"code": clean_code, "language": "python", "filename": "clean_sample.py"},
    )
    assert clean_resp.status_code == 200
    clean_data = clean_resp.json()
    assert clean_data["critical_count"] == 0
    assert clean_data["quality_score"] > buggy_data["quality_score"]


def test_database_url_normalization_for_render_postgres():
    from app.core.config import Settings

    s1 = Settings(DATABASE_URL="postgres://user:pass@host:5432/dbname")
    assert s1.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/dbname"

    s2 = Settings(DATABASE_URL="postgresql://user:pass@host:5432/dbname")
    assert s2.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/dbname"

    s3 = Settings(DATABASE_URL="sqlite:///./local.db")
    assert s3.DATABASE_URL == "sqlite:///./local.db"


def test_cors_origin_normalization_and_production_origin():
    from starlette.middleware.cors import CORSMiddleware
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.core.config import Settings

    s_prod = Settings(
        APP_ENV="production",
        CORS_ORIGINS=' "http://localhost:5173/", * , https://doom-sentinel-ai.vercel.app/ ',
        FRONTEND_URL="https://doom-sentinel-ai.vercel.app/",
    )
    assert "*" not in s_prod.cors_origin_list
    assert "https://doom-sentinel-ai.vercel.app" in s_prod.cors_origin_list
    assert "http://localhost:5173" in s_prod.cors_origin_list

    # Protected project origin must NOT be auto-included in production CORS defaults
    s_default = Settings(
        APP_ENV="production",
        CORS_ORIGINS="http://localhost:5173",
        PRODUCTION_FRONTEND_ORIGIN="https://doom-sentinel-ai.vercel.app",
    )
    assert "https://doom-sentinel-ai.vercel.app" in s_default.cors_origin_list
    assert "https://ai-code-guardian-pink.vercel.app" not in Settings(APP_ENV="production").cors_origin_list

    tmp_app = FastAPI()
    tmp_app.add_middleware(
        CORSMiddleware,
        allow_origins=s_default.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @tmp_app.post("/api/auth/register")
    def _ok():
        return {"ok": True}

    tc = TestClient(tmp_app)
    allowed = tc.options(
        "/api/auth/register",
        headers={
            "Origin": "https://doom-sentinel-ai.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "https://doom-sentinel-ai.vercel.app"
    assert allowed.headers.get("access-control-allow-credentials") == "true"

    blocked = tc.options(
        "/api/auth/register",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert blocked.status_code == 400
    assert blocked.headers.get("access-control-allow-origin") is None
