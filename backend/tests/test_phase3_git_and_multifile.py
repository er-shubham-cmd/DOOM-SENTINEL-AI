import subprocess
import time
import pytest
from fastapi.testclient import TestClient

from app.services import git_ingestion as git_mod
from app.services.git_ingestion import ValidatedGitRepo, validate_git_repo_url
from app.services.sandbox_runner import (
    _sanitized_env,
    get_sandbox_capabilities,
    reproduce_issue_in_sandbox,
    run_sandbox_verification,
)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://github.com/owner/repo",
        "file:///C:/Windows/System32",
        "ssh://git@github.com/owner/repo.git",
        "https://user:secret@github.com/owner/repo",
        "https://localhost/owner/repo",
        "https://127.0.0.1/owner/repo",
        "https://169.254.169.254/owner/repo",
        "https://evil.example.com/owner/repo",
        "https://github.com/owner/repo?token=abc",
        "https://github.com/owner/../etc/passwd",
        "https://github.com/onlyowner",
    ],
)
def test_git_url_validation_rejects_unsafe_inputs(bad_url):
    with pytest.raises(ValueError):
        validate_git_repo_url(bad_url)


def test_git_url_validation_and_ssrf_dns_block(monkeypatch):
    valid = validate_git_repo_url("https://github.com/pallets/flask")
    assert valid.owner == "pallets"
    assert valid.repo_name == "flask"
    assert valid.normalized_url == "https://github.com/pallets/flask.git"

    # Mock DNS resolution returning a private metadata IP -> must be blocked
    monkeypatch.setattr(
        git_mod.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(2, 1, 6, "", ("169.254.169.254", 443))],
    )
    with pytest.raises(ValueError, match="non-public"):
        git_mod._verify_public_dns("github.com")


def test_controlled_git_ingestion_commit_pinning_and_agent_entry(
    client: TestClient, auth_headers: dict[str, str], tmp_path, monkeypatch
):
    # Create a real local git repository in tmp_path to exercise real `git clone --depth 1`
    src_repo = tmp_path / "sample_upstream_repo"
    src_repo.mkdir()
    (src_repo / "app.py").write_text(
        "def is_empty(val):\n    if val == None:\n        return True\n    return False\n",
        encoding="utf-8",
    )
    (src_repo / "test_sample.py").write_text(
        "from app import is_empty\n\ndef test_none():\n    assert is_empty(None) is True\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-b", "main"], cwd=src_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=src_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=src_repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=src_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=src_repo, check=True, capture_output=True)
    expected_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=src_repo, check=True, capture_output=True, text=True
    ).stdout.strip()

    # Safely route validated github URL to our local controlled fixture without network calls
    monkeypatch.setattr(
        git_mod,
        "validate_git_repo_url",
        lambda _url: ValidatedGitRepo(
            normalized_url=src_repo.as_uri(),
            provider="github",
            host="github.com",
            owner="demo-org",
            repo_name="sample-repo",
        ),
    )
    monkeypatch.setattr(git_mod, "_verify_public_dns", lambda _host: None)

    res = client.post(
        "/api/analyze/git",
        headers=auth_headers,
        json={"repo_url": "https://github.com/demo-org/sample-repo", "include_ai": False},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["owner"] == "demo-org"
    assert data["repo_name"] == "sample-repo"
    assert data["branch"] == "main"
    assert data["commit_sha"] == expected_sha
    assert data["files_count"] == 2
    analysis_id = data["analysis"]["id"]

    # Check git history endpoint
    hist_res = client.get("/api/analyze/git/history", headers=auth_headers)
    assert hist_res.status_code == 200
    assert any(r["commit_sha"] == expected_sha for r in hist_res.json())

    # Enter normal autonomous agent workflow using ingested analysis_id
    agent_res = client.post(
        "/api/patches/agent/run",
        headers=auth_headers,
        json={"project_name": "demo-org/sample-repo", "analysis_id": analysis_id, "include_ai": False},
    )
    assert agent_res.status_code == 200, agent_res.text
    agent_data = agent_res.json()
    assert agent_data["status"] == "completed"
    assert agent_data["analysis_id"] == analysis_id
    step_names = {s["step"] for s in agent_data["steps"]}
    assert {
        "Repository Loading",
        "Repository Intelligence",
        "Dependency Analysis",
        "Bug Detection",
        "Root Cause Analysis",
        "Error Reproduction",
        "Patch Generation",
        "Sandbox Verification",
        "Regression Testing",
        "Awaiting User Approval",
        "Final Report",
    }.issubset(step_names)


def test_sandbox_security_allowlist_timeout_and_capabilities(client: TestClient, auth_headers: dict[str, str], tmp_path, monkeypatch):
    monkeypatch.setenv("CUSTOM_APP_SECRET_XYZ", "super-secret")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-secret")
    env = _sanitized_env(tmp_path)
    assert "CUSTOM_APP_SECRET_XYZ" not in env
    assert "GROQ_API_KEY" not in env

    # Path traversal & .git staging blocked
    with pytest.raises(ValueError, match="Unsafe path"):
        reproduce_issue_in_sandbox([("../escape.py", "x = 1\n")])
    with pytest.raises(ValueError, match=r"\.git"):
        reproduce_issue_in_sandbox([(".git/config", "[core]\n")])

    # Timeout enforcement in sandbox
    slow_repo = [
        ("test_slow.py", "import time\n\ndef test_hang():\n    time.sleep(3)\n    assert True\n"),
    ]
    repro = reproduce_issue_in_sandbox(slow_repo, timeout_seconds=1)
    assert repro.timed_out is True
    assert repro.exit_code == 124

    # Sandbox capabilities API honestly reports isolation mode
    sb_res = client.get("/api/patches/sandbox/status", headers=auth_headers)
    assert sb_res.status_code == 200
    sb = sb_res.json()
    assert sb["env_isolation"] == "strict_allowlist"
    assert sb["isolation_mode"] in {"subprocess_tempdir", "docker_container"}


def test_multifile_coordinated_patch_set_verify_regression_stale_and_rollback(
    client: TestClient, auth_headers: dict[str, str]
):
    # Multi-file repository with signature mismatch bug across math_api.py + service.py + test_service.py
    proj_res = client.post(
        "/api/analyze/project-json",
        headers=auth_headers,
        json={
            "project_name": "MultiFile Sig Bug",
            "include_ai": False,
            "store_source_code": True,
            "files": [
                {
                    "file_path": "math_api.py",
                    "language": "python",
                    "code": "def compute_total(price, tax_rate=0.1):\n    return round(price * (1 + tax_rate), 2)\n",
                },
                {
                    "file_path": "service.py",
                    "language": "python",
                    "code": "from math_api import compute_total\n\ndef invoice(price):\n    return compute_total(price, 0.2, True)\n",
                },
                {
                    "file_path": "test_service.py",
                    "language": "python",
                    "code": "from service import invoice\n\ndef test_invoice():\n    assert invoice(100) == 120.0\n",
                },
            ],
        },
    )
    assert proj_res.status_code == 200, proj_res.text
    analysis_id = proj_res.json()["id"]

    # Unauthorized / traversal path inside PatchSet must be rejected
    bad_ps = client.post(
        "/api/patches/sets/generate",
        headers=auth_headers,
        json={
            "analysis_id": analysis_id,
            "file_changes": [{"file_path": "../outside.py", "proposed_code": "x = 1\n"}],
        },
    )
    assert bad_ps.status_code == 400

    # Generate valid coordinated PatchSet updating BOTH math_api.py and service.py
    ps_res = client.post(
        "/api/patches/sets/generate",
        headers=auth_headers,
        json={
            "analysis_id": analysis_id,
            "title": "Align compute_total signature and caller",
            "file_changes": [
                {
                    "file_path": "math_api.py",
                    "proposed_code": (
                        "def compute_total(price, tax_rate=0.1, round_result=True):\n"
                        "    val = price * (1 + tax_rate)\n"
                        "    return round(val, 2) if round_result else val\n"
                    ),
                    "change_reason": "Add round_result flag to compute_total",
                },
                {
                    "file_path": "service.py",
                    "proposed_code": (
                        "from math_api import compute_total\n\n"
                        "def invoice(price):\n"
                        "    return compute_total(price, 0.2, round_result=True)\n"
                    ),
                    "change_reason": "Pass keyword argument matching updated signature",
                },
            ],
        },
    )
    assert ps_res.status_code == 200, ps_res.text
    ps = ps_res.json()
    ps_id = ps["patch_set_id"]
    assert set(ps["affected_files"]) == {"math_api.py", "service.py"}
    assert "math_api.py" in ps["combined_diff"] and "service.py" in ps["combined_diff"]
    assert ps["is_approved"] is False
    assert ps["is_applied"] is False

    # Verify combined PatchSet in sandbox -> VERIFIED
    ver_res = client.post("/api/patches/sets/verify", headers=auth_headers, json={"patch_set_id": ps_id})
    assert ver_res.status_code == 200, ver_res.text
    ver_data = ver_res.json()
    assert ver_data["verification_status"] == "VERIFIED"
    assert ver_data["regression_detected"] is False

    # Unapproved apply rejected
    assert client.post("/api/patches/sets/apply", headers=auth_headers, json={"patch_set_id": ps_id}).status_code == 400

    # Create a second competing PatchSet with a regression -> verify FAILED & cannot be applied
    reg_ps_res = client.post(
        "/api/patches/sets/generate",
        headers=auth_headers,
        json={
            "analysis_id": analysis_id,
            "title": "Broken multi-file regression set",
            "file_changes": [
                {
                    "file_path": "math_api.py",
                    "proposed_code": "def compute_total(price, tax_rate=0.1):\n    return 0\n",
                    "change_reason": "Wrong return value",
                },
                {
                    "file_path": "service.py",
                    "proposed_code": "from math_api import compute_total\n\ndef invoice(price):\n    return compute_total(price, 0.2)\n",
                    "change_reason": "Caller update",
                },
            ],
        },
    )
    reg_ps_id = reg_ps_res.json()["patch_set_id"]
    reg_ver = client.post("/api/patches/sets/verify", headers=auth_headers, json={"patch_set_id": reg_ps_id}).json()
    assert reg_ver["verification_status"] == "FAILED"
    assert reg_ver["regression_detected"] is True
    client.post("/api/patches/sets/approve", headers=auth_headers, json={"patch_set_id": reg_ps_id, "approve": True})
    assert client.post("/api/patches/sets/apply", headers=auth_headers, json={"patch_set_id": reg_ps_id}).status_code == 400

    # Approve and atomically apply valid PatchSet
    assert client.post("/api/patches/sets/approve", headers=auth_headers, json={"patch_set_id": ps_id, "approve": True}).status_code == 200
    applied = client.post("/api/patches/sets/apply", headers=auth_headers, json={"patch_set_id": ps_id})
    assert applied.status_code == 200
    assert applied.json()["is_applied"] is True
    assert applied.json()["status"] == "applied"

    # A stale competing PatchSet generated against original hashes is blocked with 409 Conflict
    stale_ps = client.post(
        "/api/patches/sets/generate",
        headers=auth_headers,
        json={
            "analysis_id": analysis_id,
            "title": "Stale set",
            "file_changes": [
                {"file_path": "math_api.py", "proposed_code": "def compute_total(p):\n    return p\n"}
            ],
        },
    ).json()
    client.post("/api/patches/sets/approve", headers=auth_headers, json={"patch_set_id": stale_ps["patch_set_id"], "approve": True})
    stale_apply = client.post("/api/patches/sets/apply", headers=auth_headers, json={"patch_set_id": stale_ps["patch_set_id"]})
    assert stale_apply.status_code == 409

    # Rollback valid PatchSet restores original state
    rb = client.post("/api/patches/sets/rollback", headers=auth_headers, json={"patch_set_id": ps_id})
    assert rb.status_code == 200
    assert rb.json()["status"] == "rolled_back"
    assert rb.json()["is_applied"] is False
