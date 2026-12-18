import pytest
from fastapi.testclient import TestClient

from app.analyzers.repo_intelligence import analyze_repository_intelligence
from app.models.code_version import CodeVersion
from app.models.patch import PatchSet
from app.services import patch_set_service
from app.services.sandbox_runner import (
    _build_docker_js_ts_command,
    _build_docker_run_command,
    detect_js_ts_test_environment,
    get_sandbox_capabilities,
    reproduce_issue_in_sandbox,
    run_js_ts_sandbox_tests,
)


def test_python_sandbox_ignores_malicious_repo_pytest_ini_and_pyproject():
    """Untrusted pytest.ini / pyproject.toml testpaths or addopts must not redirect outside sandbox."""
    malicious_repo = [
        ("pytest.ini", "[pytest]\ntestpaths = ../../..\naddopts = --version\n"),
        ("pyproject.toml", "[tool.pytest.ini_options]\ntestpaths = [\"../../..\"]\n"),
        ("test_local.py", "def test_isolated_local():\n    assert 2 + 2 == 4\n"),
    ]
    res = reproduce_issue_in_sandbox(malicious_repo)
    assert res.reproduced is False
    assert res.exit_code == 0
    assert "1 passed" in res.stdout
    assert "-c .doom_sentinel_pytest.ini" in res.command


def test_js_ts_framework_lockfile_detection_and_host_execution_refusal():
    vitest_files = [
        (
            "package.json",
            '{"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^2.1.0"}}',
        ),
        ("package-lock.json", "{}"),
        ("vitest.config.ts", "export default {}"),
        ("src/app.test.ts", "import { expect, it } from 'vitest'; it('ok', () => expect(1).toBe(1));"),
    ]
    env_v = detect_js_ts_test_environment(vitest_files)
    assert env_v.framework == "vitest"
    assert env_v.supported_for_docker_execution is True
    assert env_v.package_manager == "npm"
    assert env_v.lockfile == "package-lock.json"
    assert env_v.config_file == "vitest.config.ts"

    # Without Docker available, execution MUST be refused and marked UNSUPPORTED
    run_v = run_js_ts_sandbox_tests(vitest_files)
    assert run_v.reproduced is False
    assert run_v.reproduction_status == "UNSUPPORTED"
    assert run_v.command == "none"

    jest_files = [
        ("package.json", '{"scripts": {"test": "jest"}, "devDependencies": {"jest": "^29.0.0"}}'),
        ("yarn.lock", ""),
        ("jest.config.js", "module.exports = {};"),
        ("src/app.test.js", "test('ok', () => expect(1).toBe(1));"),
    ]
    env_j = detect_js_ts_test_environment(jest_files)
    assert env_j.framework == "jest"
    assert env_j.supported_for_docker_execution is True
    assert env_j.package_manager == "yarn"
    assert env_j.lockfile == "yarn.lock"
    assert env_j.config_file == "jest.config.js"

    mocha_files = [
        ("package.json", '{"scripts": {"test": "mocha"}, "devDependencies": {"mocha": "^10.0.0"}}'),
        ("test/app.spec.js", "it('ok', () => {});"),
    ]
    env_m = detect_js_ts_test_environment(mocha_files)
    assert env_m.framework == "mocha"
    assert env_m.supported_for_docker_execution is False

    intel = analyze_repository_intelligence(
        [(fp, code, "typescript" if fp.endswith(".ts") else "unknown") for fp, code in vitest_files]
    )
    ts_support = intel.language_execution_support["typescript"]
    assert ts_support["test_runner"] == "vitest"
    assert ts_support["lockfile"] == "package-lock.json"
    assert ts_support["config_file"] == "vitest.config.ts"


def test_docker_python_and_js_command_hardening_flags(tmp_path):
    py_cmd = _build_docker_run_command(tmp_path, "doom_py_sb")
    assert "-c" in py_cmd and "/workspace/.doom_sentinel_pytest.ini" in py_cmd
    assert "--basetemp=/tmp/pytest_tmp" in py_cmd
    assert "--network=none" in py_cmd and "--read-only" in py_cmd and "--cap-drop=ALL" in py_cmd

    js_cmd = _build_docker_js_ts_command(tmp_path, "doom_js_sb", "vitest")
    assert "--network=none" in js_cmd
    assert "--read-only" in js_cmd
    assert "--cap-drop=ALL" in js_cmd
    assert "--security-opt=no-new-privileges" in js_cmd
    assert "--user=65534:65534" in js_cmd
    assert "npm_config_ignore_scripts=true" in js_cmd
    assert "--no-install" in js_cmd
    assert "--privileged" not in js_cmd

    caps = get_sandbox_capabilities()
    assert caps["python_config_isolated"] is True
    assert len(caps["docker_setup_requirements"]) >= 1


def test_atomic_patch_set_recovery_on_commit_failure(
    client: TestClient, auth_headers: dict[str, str], db_session, monkeypatch
):
    proj_res = client.post(
        "/api/analyze/project-json",
        headers=auth_headers,
        json={
            "project_name": "Atomic Recovery Repo",
            "include_ai": False,
            "store_source_code": True,
            "files": [
                {"file_path": "a.py", "language": "python", "code": "def f():\n    return 1\n"},
                {"file_path": "b.py", "language": "python", "code": "def g():\n    return 2\n"},
            ],
        },
    ).json()
    analysis_id = proj_res["id"]

    ps = client.post(
        "/api/patches/sets/generate",
        headers=auth_headers,
        json={
            "analysis_id": analysis_id,
            "title": "Two-file update",
            "file_changes": [
                {"file_path": "a.py", "proposed_code": "def f():\n    return 10\n"},
                {"file_path": "b.py", "proposed_code": "def g():\n    return 20\n"},
            ],
        },
    ).json()
    ps_id = ps["patch_set_id"]

    assert client.post("/api/patches/sets/approve", headers=auth_headers, json={"patch_set_id": ps_id, "approve": True}).status_code == 200

    # Simulate database commit failure during atomic apply
    real_commit = db_session.commit

    def _fail_once():
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(db_session, "commit", _fail_once)
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        from app.models.user import User

        user = db_session.query(User).first()
        patch_set_service.apply_patch_set(db_session, user, ps_id)

    monkeypatch.setattr(db_session, "commit", real_commit)

    # Confirm zero partial mutations leaked to CodeVersion or PatchSet
    ps_row = db_session.query(PatchSet).filter(PatchSet.id == ps_id).first()
    assert ps_row is not None
    assert ps_row.is_applied is False
    assert ps_row.status == "approved"

    cvs = db_session.query(CodeVersion).filter(CodeVersion.analysis_id == analysis_id).all()
    assert all(cv.suggested_code is None for cv in cvs)
