import os
from pathlib import Path
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.services import git_ingestion as git_mod
from app.services import sandbox_runner as sb_mod
from app.services.git_ingestion import validate_git_repo_url
from app.services.sandbox_runner import (
    _build_docker_run_command,
    _safe_stage_files,
    _sanitized_env,
    get_sandbox_capabilities,
    reproduce_issue_in_sandbox,
    run_sandbox_verification,
)


# --- A. Filesystem Security ---


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "",
        "../outside.py",
        "sub/../../escape.py",
        "bad\x00name.py",
        "\\\\server\\share\\file.py",
        "C:/Windows/win.py",
        "CON.py",
        "NUL.py",
        ".git/config",
        ".env",
        ".env.production",
    ],
)
def test_sandbox_rejects_unsafe_paths_and_env_files(tmp_path, unsafe_path):
    with pytest.raises(ValueError):
        _safe_stage_files(tmp_path, [(unsafe_path, "x = 1\n")])


def test_sandbox_and_zip_reject_symlinks(tmp_path, monkeypatch):
    import io
    import zipfile
    from app.security.archive import extract_safe_zip_sources

    # 1. Verify ZIP ingestion skips Unix symlink entries (0o120000) cross-platform
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        sym = zipfile.ZipInfo("evil_link.py")
        sym.create_system = 3
        sym.external_attr = (0o120777 << 16)
        zf.writestr(sym, "/etc/passwd")
        zf.writestr("safe.py", "def ok():\n    return 1\n")
    extracted, skipped = extract_safe_zip_sources(buf.getvalue())
    assert [fp for fp, _, _ in extracted] == ["safe.py"]
    assert any("symlink" in note.lower() for note in skipped)

    # 2. Verify _safe_stage_files rejects symlinks inside sandbox directory
    sb_dir = tmp_path / "sandbox"
    sb_dir.mkdir()
    link_path = sb_dir / "linked.py"
    link_path.write_text("placeholder", encoding="utf-8")
    real_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self.name == "linked.py" else real_is_symlink(self))

    with pytest.raises(ValueError, match="Symlink"):
        _safe_stage_files(sb_dir, [("linked.py", "print(1)\n")])


def test_sandbox_cleanup_after_success_failure_and_timeout(monkeypatch):
    created_dirs = []
    real_mkdtemp = tempfile.mkdtemp

    def _tracking_mkdtemp(*args, **kwargs):
        d = real_mkdtemp(*args, **kwargs)
        created_dirs.append(Path(d))
        return d

    monkeypatch.setattr(sb_mod.tempfile, "mkdtemp", _tracking_mkdtemp)

    # 1. Passing run
    repro_ok = reproduce_issue_in_sandbox([("test_ok.py", "def test_pass():\n    assert 1 == 1\n")])
    assert repro_ok.reproduced is False

    # 2. Failing run
    repro_fail = reproduce_issue_in_sandbox([("test_fail.py", "def test_bad():\n    assert 1 == 2\n")])
    assert repro_fail.reproduced is True

    # 3. Timed-out run
    repro_to = reproduce_issue_in_sandbox(
        [("test_to.py", "import time\ndef test_sleep():\n    time.sleep(3)\n")],
        timeout_seconds=1,
    )
    assert repro_to.timed_out is True

    # Every temporary workspace created must be completely removed
    assert len(created_dirs) >= 3
    for d in created_dirs:
        assert not d.exists(), f"Leaked sandbox temp directory: {d}"


# --- B. Process & Cross-Workspace Security ---


def test_sandbox_cross_workspace_isolation():
    first = reproduce_issue_in_sandbox(
        [("secret_ws1.py", "TOKEN = 'ws1'\n"), ("test_w1.py", "def test_w1():\n    assert True\n")]
    )
    assert first.reproduced is False

    second = reproduce_issue_in_sandbox(
        [
            (
                "test_w2.py",
                "from pathlib import Path\n"
                "def test_no_ws1_file():\n"
                "    assert not Path('secret_ws1.py').exists()\n",
            )
        ]
    )
    assert second.reproduced is False
    assert second.exit_code == 0


def test_sandbox_timeout_terminates_process():
    res = reproduce_issue_in_sandbox(
        [("test_hang.py", "import time\ndef test_forever():\n    time.sleep(10)\n")],
        timeout_seconds=1,
    )
    assert res.timed_out is True
    assert res.exit_code == 124


# --- C. Environment Security ---


def test_sandbox_runtime_strips_all_secrets_and_blocks_host_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "gsk-live-secret-check")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-secret-check")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-check")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-secret-check")
    monkeypatch.setenv("JWT_SECRET_KEY", "jwt-secret-check")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@host/db")
    monkeypatch.setenv("CUSTOM_INTERNAL_TOKEN", "custom-token-check")

    env = _sanitized_env(tmp_path)
    for key in (
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "JWT_SECRET_KEY",
        "DATABASE_URL",
        "CUSTOM_INTERNAL_TOKEN",
    ):
        assert key not in env

    # Live child pytest execution verifying secrets & .env are absent inside the child process
    res = reproduce_issue_in_sandbox(
        [
            (
                "test_env_isolation.py",
                "import os\nfrom pathlib import Path\n\n"
                "def test_no_secrets_in_sandbox_env():\n"
                "    for k in ['GROQ_API_KEY', 'GEMINI_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'JWT_SECRET_KEY', 'DATABASE_URL', 'CUSTOM_INTERNAL_TOKEN']:\n"
                "        assert k not in os.environ\n"
                "    assert not Path('.env').exists()\n",
            )
        ]
    )
    assert res.reproduced is False
    assert res.exit_code == 0


# --- D. Network & SSRF Security ---


@pytest.mark.parametrize(
    "blocked_ip",
    ["127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.10", "169.254.169.254", "::1", "0.0.0.0"],
)
def test_git_ssrf_blocks_all_non_public_ips(monkeypatch, blocked_ip):
    monkeypatch.setattr(
        git_mod.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(2, 1, 6, "", (blocked_ip, 443))],
    )
    with pytest.raises(ValueError, match="non-public"):
        git_mod._verify_public_dns("github.com")


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://github.com/org/repo",
        "file:///etc/passwd",
        "ssh://git@github.com/org/repo.git",
        "git://github.com/org/repo.git",
        "https://token@github.com/org/repo",
        "https://10.0.0.1/org/repo",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost:8000/org/repo",
        "https://gitlab.com/org/repo",
    ],
)
def test_git_url_allowlist_and_scheme_enforcement(unsafe_url):
    with pytest.raises(ValueError):
        validate_git_repo_url(unsafe_url)


# --- E. Container Command & Honest Capabilities Security ---


def test_docker_command_builder_enforces_strict_hardening_flags(tmp_path):
    cmd = _build_docker_run_command(tmp_path, "doom_sb_verify")
    joined = " ".join(cmd)

    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--security-opt=no-new-privileges" in cmd
    assert "--user=65534:65534" in cmd
    assert "--cpus=1" in cmd
    assert "--memory=256m" in cmd
    assert "--pids-limit=64" in cmd
    assert "/tmp:rw,noexec,nosuid,size=64m" in cmd
    assert "--privileged" not in cmd
    assert "docker.sock" not in joined
    assert f"{tmp_path.resolve()}:/workspace:ro" in cmd


def test_sandbox_capabilities_honest_reporting(client: TestClient, auth_headers: dict[str, str]):
    caps = get_sandbox_capabilities()
    if not caps["docker_available"]:
        assert caps["isolation_mode"] == "subprocess_tempdir"
        assert caps["network_isolated"] is False
        assert any("Does NOT provide" in lim for lim in caps["limitations"])

    resp = client.get("/api/patches/sandbox/status", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["env_isolation"] == "strict_allowlist"
    assert body["isolation_mode"] == caps["isolation_mode"]
