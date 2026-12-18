from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, inspect

from app.ai import providers as providers_module
from app.ai.base import AIProviderError
from app.ai.providers import AnthropicProvider, OpenAIProvider
from app.core.config import Settings, settings
from app.models.patch import AgentExecution
from app.models.user import User


def test_alembic_incremental_and_fresh_migrations(tmp_path):
    db_file = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # Override settings.DATABASE_URL temporarily since env.py reads settings.DATABASE_URL
    orig_url = settings.DATABASE_URL
    settings.DATABASE_URL = db_url
    try:
        command.upgrade(alembic_cfg, "0001_initial_schema")
        command.upgrade(alembic_cfg, "0002_patches_verifications_agents")
        command.upgrade(alembic_cfg, "head")
    finally:
        settings.DATABASE_URL = orig_url

    eng = create_engine(db_url)
    tables = set(inspect(eng).get_table_names())
    eng.dispose()

    expected_tables = {
        "users",
        "revoked_tokens",
        "password_reset_tokens",
        "analyses",
        "issues",
        "code_versions",
        "reports",
        "patches",
        "patch_verifications",
        "agent_executions",
        "patch_sets",
        "patch_set_files",
        "git_ingestions",
    }
    assert expected_tables.issubset(tables)


def test_production_settings_disable_debug_and_health_endpoint(client: TestClient):
    prod_settings = Settings(APP_ENV="production", DEBUG=True)
    assert prod_settings.DEBUG is False

    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert "sandbox_mode" in body
    assert "DATABASE_URL" not in str(body)


def test_openai_and_anthropic_sanitized_error_handling(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-placeholder")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "ant-test-placeholder")
    monkeypatch.setattr(providers_module.time, "sleep", lambda _s: None)

    class _UnauthorizedClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            class _Resp:
                status_code = 401
                text = "Invalid key"

            return _Resp()

    monkeypatch.setattr(providers_module.httpx, "Client", _UnauthorizedClient)
    with pytest.raises(AIProviderError) as oai_err:
        OpenAIProvider().complete_json("s", "u", 64)
    assert oai_err.value.code == "invalid_api_key"

    with pytest.raises(AIProviderError) as ant_err:
        AnthropicProvider().complete_json("s", "u", 64)
    assert ant_err.value.code == "invalid_api_key"

    class _TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            raise httpx.TimeoutException("timeout")

    monkeypatch.setattr(providers_module.httpx, "Client", _TimeoutClient)
    with pytest.raises(AIProviderError) as oai_to:
        OpenAIProvider().complete_json("s", "u", 64)
    assert oai_to.value.code == "network_error"


def test_duplicate_agent_execution_blocked_and_cancel_recovery(
    client: TestClient, auth_headers: dict[str, str], db_session
):
    # Create an analysis first
    an_res = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={
            "code": "def f(x):\n    if x == None:\n        return True\n    return False\n",
            "language": "python",
            "filename": "dup_test.py",
            "project_name": "Dup Guard",
            "include_ai": False,
            "store_source_code": True,
        },
    )
    assert an_res.status_code == 200
    analysis_id = an_res.json()["id"]

    user = db_session.query(User).first()
    running_exec = AgentExecution(
        user_id=user.id,
        analysis_id=analysis_id,
        project_name="Dup Guard",
        status="running",
        current_step="Repository Loading",
        progress_percent=10,
    )
    db_session.add(running_exec)
    db_session.commit()
    db_session.refresh(running_exec)

    # Duplicate run on same analysis_id must return 409 Conflict
    dup_res = client.post(
        "/api/patches/agent/run",
        headers=auth_headers,
        json={"project_name": "Dup Guard", "analysis_id": analysis_id, "include_ai": False},
    )
    assert dup_res.status_code == 409

    # Cancel the interrupted/running execution
    cancel_res = client.post(
        "/api/patches/agent/cancel",
        headers=auth_headers,
        json={"execution_id": running_exec.id},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Now re-running the agent on the same analysis succeeds
    ok_res = client.post(
        "/api/patches/agent/run",
        headers=auth_headers,
        json={"project_name": "Dup Guard", "analysis_id": analysis_id, "include_ai": False},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "completed"


def test_vercel_serverless_config_sync_execution_and_cors_isolation(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
):
    import tempfile
    from app.core.config import Settings

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("POSTGRES_URL", "postgres://user:pass@ep-demo.neon.tech/neondb?sslmode=require")
    s_vercel = Settings(APP_ENV="production")
    assert s_vercel.DEBUG is False
    assert s_vercel.REPORT_STORAGE_DIR.startswith(tempfile.gettempdir())
    assert s_vercel.MAX_ZIP_SIZE_BYTES <= 4194304
    assert s_vercel.DATABASE_URL == "postgresql+psycopg://user:pass@ep-demo.neon.tech/neondb?sslmode=require"
    assert "https://ai-code-guardian-pink.vercel.app" not in s_vercel.cors_origin_list

    # Even with async_mode=True under VERCEL=1, agent workflow runs synchronously cleanly
    res = client.post(
        "/api/patches/agent/run",
        headers=auth_headers,
        json={
            "project_name": "Vercel Sync Agent",
            "include_ai": False,
            "async_mode": True,
            "files": [{"file_path": "app.py", "language": "python", "code": "def f(x):\n    return x / 0\n"}],
        },
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert res.json()["progress_percent"] == 100

