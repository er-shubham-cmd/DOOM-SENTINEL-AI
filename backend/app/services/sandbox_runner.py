"""Isolated sandbox runner for safe error reproduction and pre/post-patch test verification."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple
import uuid

from app.core.config import settings


# Explicit allowlist prevents leakage of any host API keys, DB credentials, or custom secrets.
_ALLOWED_ENV_KEYS = {
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "OS",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "PYTHONIOENCODING",
    "VIRTUAL_ENV",
}

_SECRET_ENV_PATTERN = re.compile(
    r"(API_KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL|DATABASE_URL|JWT_|GEMINI_|OPENAI_|ANTHROPIC_|GROQ_|AWS_)",
    re.IGNORECASE,
)

_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


@dataclass
class JsTsTestEnvironment:
    framework: Optional[str]
    supported_for_docker_execution: bool
    package_manager: Optional[str] = None
    lockfile: Optional[str] = None
    config_file: Optional[str] = None
    test_script: Optional[str] = None
    test_files: List[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class SandboxCommandResult:
    command: str
    exit_code: int
    passed: int
    failed: int
    errors: int
    failing_tests: List[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    isolation_mode: str = "subprocess_tempdir"


@dataclass
class ReproductionResult:
    reproduced: bool
    command: str
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    isolation_mode: str = "subprocess_tempdir"
    reproduction_status: str = "NOT_REPRODUCED"  # REPRODUCED | NOT_REPRODUCED | UNSUPPORTED
    unsupported_reason: Optional[str] = None
    summary: str = ""


@dataclass
class SandboxVerificationResult:
    tests_executed: bool
    pre_patch: Optional[SandboxCommandResult] = None
    post_patch: Optional[SandboxCommandResult] = None
    newly_failing_tests: List[str] = field(default_factory=list)
    regression_detected: bool = False
    isolation_mode: str = "subprocess_tempdir"
    summary: str = ""


def is_docker_sandbox_available() -> bool:
    """Return True only when Docker CLI exists and a daemon responds cleanly."""
    if not shutil.which("docker"):
        return False
    try:
        proc = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return proc.returncode == 0 and bool((proc.stdout or "").strip())
    except (subprocess.SubprocessError, OSError):
        return False


def get_sandbox_capabilities() -> Dict[str, object]:
    """Report actual sandbox isolation capabilities and honest OS-level limitations."""
    docker_available = is_docker_sandbox_available()
    active_mode = (
        "docker_container"
        if (settings.SANDBOX_USE_DOCKER and docker_available)
        else "subprocess_tempdir"
    )
    if active_mode == "docker_container":
        limitations = [
            "Container runtime isolation active (non-root, read-only rootfs, network=none, CPU/memory/PID caps)."
        ]
    else:
        limitations = [
            "Docker runtime is unavailable or disabled on this host; executing inside an isolated temporary directory subprocess.",
            "Provides path-traversal prevention, allowlisted environment stripping, strict execution timeout, and workspace cleanup.",
            "Does NOT provide kernel namespace network isolation or container-level cgroup memory/CPU limits on Windows hosts.",
        ]
    return {
        "isolation_mode": active_mode,
        "docker_available": docker_available,
        "docker_enabled": settings.SANDBOX_USE_DOCKER,
        "timeout_seconds": settings.SANDBOX_TIMEOUT_SECONDS,
        "env_isolation": "strict_allowlist",
        "python_config_isolated": True,
        "js_ts_sandbox_execution": active_mode == "docker_container",
        "network_isolated": active_mode == "docker_container",
        "limitations": limitations,
        "docker_setup_requirements": [
            "Install Docker Desktop (WSL 2 backend on Windows) or Docker Engine on Linux with user approval.",
            "Pull or build an image with Python pytest (e.g. python:3.12-slim + pytest) and Node.js if JS/TS execution is needed.",
            "Set SANDBOX_USE_DOCKER=true in backend configuration.",
        ],
    }


def _sanitized_env(sandbox_dir: Path) -> Dict[str, str]:
    """Build a strictly allowlisted subprocess environment without host API keys or secrets."""
    env: Dict[str, str] = {}
    for k in _ALLOWED_ENV_KEYS:
        if k in os.environ and not _SECRET_ENV_PATTERN.search(k):
            env[k] = os.environ[k]
    env["PYTHONPATH"] = str(sandbox_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "0"
    env["HOME"] = str(sandbox_dir)
    env["TMP"] = str(sandbox_dir)
    env["TEMP"] = str(sandbox_dir)
    env["TMPDIR"] = str(sandbox_dir)
    return env


def _posix_resource_limits():
    """Apply soft/hard CPU and memory limits on POSIX hosts before exec."""
    if os.name != "posix":
        return None
    try:
        import resource

        def _set_limits() -> None:
            resource.setrlimit(resource.RLIMIT_CPU, (settings.SANDBOX_TIMEOUT_SECONDS, settings.SANDBOX_TIMEOUT_SECONDS + 2))
            mem_bytes = 512 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))

        return _set_limits
    except ImportError:
        return None


def _safe_stage_files(sandbox_dir: Path, files: List[Tuple[str, str]]) -> List[str]:
    """Write repository files into sandbox_dir while preventing traversal, symlinks, and oversized staging."""
    if len(files) > settings.MAX_PROJECT_FILES * 2:
        raise ValueError(f"Sandbox file limit exceeded ({len(files)} files).")

    staged: List[str] = []
    total_bytes = 0
    sandbox_resolved = sandbox_dir.resolve()

    for raw_path, content in files:
        if "\x00" in raw_path or raw_path.startswith("\\\\"):
            raise ValueError(f"Unsafe path rejected by sandbox: '{raw_path}'")
        norm = raw_path.replace("\\", "/").lstrip("/")
        posix = PurePosixPath(norm)
        if not norm or posix.is_absolute() or ".." in posix.parts or ":" in norm:
            raise ValueError(f"Unsafe path rejected by sandbox: '{raw_path}'")
        if ".git" in posix.parts:
            raise ValueError(f"Refusing to stage .git metadata into sandbox: '{raw_path}'")
        if posix.name == ".env" or posix.name.startswith(".env."):
            raise ValueError(f"Refusing to stage environment file into sandbox: '{raw_path}'")
        if posix.stem.upper() in _WINDOWS_RESERVED_NAMES:
            raise ValueError(f"Reserved OS device filename rejected by sandbox: '{raw_path}'")

        encoded = content.encode("utf-8", errors="replace")
        if len(encoded) > settings.MAX_FILE_SIZE_BYTES:
            raise ValueError(f"File '{norm}' exceeds sandbox per-file size limit.")
        total_bytes += len(encoded)
        if total_bytes > settings.MAX_ZIP_SIZE_BYTES * 2:
            raise ValueError("Total staged sandbox payload exceeds safety limit.")

        # Verify no existing parent directory inside sandbox_dir is a symlink
        rel_parent = sandbox_dir
        for part in posix.parts[:-1]:
            rel_parent = rel_parent / part
            if rel_parent.exists() and rel_parent.is_symlink():
                raise ValueError(f"Symlink directory rejected by sandbox: '{raw_path}'")

        target = (sandbox_dir / norm).resolve()
        if sandbox_resolved not in target.parents and target != sandbox_resolved:
            raise ValueError(f"Path escapes sandbox root: '{raw_path}'")
        if target.exists() and target.is_symlink():
            raise ValueError(f"Symlink target rejected by sandbox: '{raw_path}'")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        staged.append(norm)
    return staged


def _parse_pytest_output(stdout: str, stderr: str) -> Tuple[int, int, int, List[str]]:
    combined = f"{stdout}\n{stderr}"
    passed = 0
    failed = 0
    errors = 0
    m_pass = re.search(r"(\d+)\s+passed", combined)
    m_fail = re.search(r"(\d+)\s+failed", combined)
    m_err = re.search(r"(\d+)\s+error", combined)
    if m_pass:
        passed = int(m_pass.group(1))
    if m_fail:
        failed = int(m_fail.group(1))
    if m_err:
        errors = int(m_err.group(1))

    failing_tests = re.findall(r"^FAILED\s+([^\s]+)", combined, flags=re.MULTILINE)
    return passed, failed, errors, failing_tests


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Terminate a timed-out sandbox process and all of its child processes."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, subprocess.SubprocessError, OSError):
        try:
            proc.kill()
        except OSError:
            pass


def _write_isolated_pytest_config(sandbox_dir: Path) -> str:
    """Create a locked-down pytest INI inside sandbox_dir so repo configs cannot redirect paths."""
    cfg_name = ".doom_sentinel_pytest.ini"
    (sandbox_dir / cfg_name).write_text(
        "[pytest]\ntestpaths = .\npythonpath = .\nnorecursedirs = .git .venv venv node_modules dist build\n",
        encoding="utf-8",
    )
    return cfg_name


def _build_docker_run_command(sandbox_dir: Path, container_name: str) -> List[str]:
    """Construct a hardened, network-disabled, non-root Docker execution command."""
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--cpus=1",
        "--memory=256m",
        "--pids-limit=64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-e",
        "HOME=/tmp",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-v",
        f"{sandbox_dir.resolve()}:/workspace:ro",
        "-w",
        "/workspace",
        settings.SANDBOX_DOCKER_IMAGE,
        "python",
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "--no-header",
        "-c",
        "/workspace/.doom_sentinel_pytest.ini",
        "--rootdir=.",
        "--confcutdir=.",
        "--basetemp=/tmp/pytest_tmp",
        "-o",
        "cache_dir=/tmp/pytest_cache",
    ]


def _run_pytest_in_docker(sandbox_dir: Path, timeout_seconds: int) -> SandboxCommandResult:
    """Execute pytest inside a hardened non-root, network-disabled Docker container."""
    _write_isolated_pytest_config(sandbox_dir)
    container_name = f"doom_sb_{uuid.uuid4().hex[:12]}"
    cmd = _build_docker_run_command(sandbox_dir, container_name)
    cmd_str = "docker run --network=none --read-only --cap-drop=ALL ... python -m pytest -q"
    cap = settings.SANDBOX_MAX_OUTPUT_CHARS
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_seconds)
        stdout = (proc.stdout or "")[:cap]
        stderr = (proc.stderr or "")[: cap // 2]
        passed, failed, errors, failing = _parse_pytest_output(stdout, stderr)
        return SandboxCommandResult(
            command=cmd_str,
            exit_code=proc.returncode,
            passed=passed,
            failed=failed,
            errors=errors,
            failing_tests=failing,
            stdout=stdout,
            stderr=stderr,
            timed_out=False,
            isolation_mode="docker_container",
        )
    except subprocess.TimeoutExpired as exc:
        try:
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=5)
        except (subprocess.SubprocessError, OSError):
            pass
        return SandboxCommandResult(
            command=cmd_str,
            exit_code=124,
            passed=0,
            failed=0,
            errors=1,
            failing_tests=[],
            stdout=(exc.stdout or "")[: cap // 2] if isinstance(exc.stdout, str) else "",
            stderr=f"Docker sandbox timed out after {timeout_seconds}s.",
            timed_out=True,
            isolation_mode="docker_container",
        )


def _run_pytest_in_dir(sandbox_dir: Path, timeout_seconds: Optional[int] = None) -> SandboxCommandResult:
    effective_timeout = timeout_seconds or settings.SANDBOX_TIMEOUT_SECONDS
    if settings.SANDBOX_USE_DOCKER and is_docker_sandbox_available():
        return _run_pytest_in_docker(sandbox_dir, effective_timeout)

    cfg_name = _write_isolated_pytest_config(sandbox_dir)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "--no-header",
        "-c",
        cfg_name,
        "--rootdir=.",
        "--confcutdir=.",
        "--basetemp=.pytest_tmp",
        "-o",
        "cache_dir=.pytest_cache",
    ]
    cmd_str = f"python -m pytest -q --tb=short --no-header -c {cfg_name} --rootdir=. --confcutdir=."
    cap = settings.SANDBOX_MAX_OUTPUT_CHARS
    popen_kwargs: Dict[str, object] = {
        "cwd": str(sandbox_dir),
        "env": _sanitized_env(sandbox_dir),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True
        preexec = _posix_resource_limits()
        if preexec is not None:
            popen_kwargs["preexec_fn"] = preexec

    proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
    try:
        raw_out, raw_err = proc.communicate(timeout=effective_timeout)
        stdout = (raw_out or "")[:cap]
        stderr = (raw_err or "")[: cap // 2]
        passed, failed, errors, failing = _parse_pytest_output(stdout, stderr)
        return SandboxCommandResult(
            command=cmd_str,
            exit_code=proc.returncode,
            passed=passed,
            failed=failed,
            errors=errors,
            failing_tests=failing,
            stdout=stdout,
            stderr=stderr,
            timed_out=False,
            isolation_mode="subprocess_tempdir",
        )
    except subprocess.TimeoutExpired:
        _terminate_process_tree(proc)
        try:
            raw_out, _ = proc.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            raw_out = ""
        return SandboxCommandResult(
            command=cmd_str,
            exit_code=124,
            passed=0,
            failed=0,
            errors=1,
            failing_tests=[],
            stdout=(raw_out or "")[: cap // 2],
            stderr=f"Sandbox test execution timed out after {effective_timeout}s.",
            timed_out=True,
            isolation_mode="subprocess_tempdir",
        )


def detect_js_ts_test_environment(files: List[Tuple[str, str]]) -> JsTsTestEnvironment:
    """Inspect package.json, lockfiles, configs, and test files for JS/TS test capabilities."""
    files_map = {fp.replace("\\", "/").lstrip("./"): code for fp, code in files}
    test_files = sorted(
        fp
        for fp in files_map
        if any(fp.lower().endswith(ext) for ext in (".test.js", ".test.jsx", ".test.ts", ".test.tsx", ".spec.js", ".spec.ts", ".spec.tsx"))
    )

    lockfile = next(
        (lf for lf in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb") if lf in files_map),
        None,
    )
    pm_map = {
        "package-lock.json": "npm",
        "pnpm-lock.yaml": "pnpm",
        "yarn.lock": "yarn",
        "bun.lockb": "bun",
    }
    package_manager = pm_map.get(lockfile, "npm" if "package.json" in files_map else None)

    config_file = next(
        (
            fp
            for fp in sorted(files_map)
            if PurePosixPath(fp).name.startswith(("vitest.config.", "jest.config."))
        ),
        None,
    )

    test_script: Optional[str] = None
    deps_lower: set[str] = set()
    if "package.json" in files_map:
        try:
            pkg = json.loads(files_map["package.json"])
            scripts = pkg.get("scripts") or {}
            if isinstance(scripts, dict) and isinstance(scripts.get("test"), str):
                test_script = scripts["test"]
            for sec in ("dependencies", "devDependencies"):
                if isinstance(pkg.get(sec), dict):
                    deps_lower.update(str(k).lower() for k in pkg[sec].keys())
        except json.JSONDecodeError:
            pass

    joined_test_code = "\n".join(files_map[tf] for tf in test_files).lower()
    framework: Optional[str] = None
    if "vitest" in deps_lower or (config_file and "vitest" in config_file) or (test_script and "vitest" in test_script.lower()) or "from 'vitest'" in joined_test_code or 'from "vitest"' in joined_test_code:
        framework = "vitest"
    elif "jest" in deps_lower or (config_file and "jest" in config_file) or (test_script and "jest" in test_script.lower()):
        framework = "jest"
    elif "mocha" in deps_lower or (test_script and "mocha" in test_script.lower()):
        framework = "mocha"
    elif test_files:
        framework = "unknown"

    supported = framework in {"vitest", "jest"}
    if not framework:
        reason = "No JavaScript/TypeScript test framework detected."
    elif not supported:
        reason = f"Detected JS/TS test framework '{framework}' is unsupported for automated execution."
    else:
        reason = (
            f"Detected {framework} ({package_manager or 'no package.json'}, lockfile={lockfile or 'none'}, "
            f"config={config_file or 'none'}). Automated execution requires Docker container isolation."
        )

    return JsTsTestEnvironment(
        framework=framework,
        supported_for_docker_execution=supported,
        package_manager=package_manager,
        lockfile=lockfile,
        config_file=config_file,
        test_script=test_script,
        test_files=test_files,
        reason=reason,
    )


def _build_docker_js_ts_command(sandbox_dir: Path, container_name: str, framework: str) -> List[str]:
    """Construct a network-disabled, non-root, offline Docker command for Vitest/Jest without lifecycle scripts."""
    runner_args = ["npx", "--no-install", "vitest", "run", "--run"] if framework == "vitest" else ["npx", "--no-install", "jest", "--runInBand"]
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--cpus=1",
        "--memory=256m",
        "--pids-limit=64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-e",
        "HOME=/tmp",
        "-e",
        "npm_config_ignore_scripts=true",
        "-v",
        f"{sandbox_dir.resolve()}:/workspace:ro",
        "-w",
        "/workspace",
        settings.SANDBOX_DOCKER_IMAGE,
        *runner_args,
    ]


def run_js_ts_sandbox_tests(
    files: List[Tuple[str, str]],
    timeout_seconds: Optional[int] = None,
) -> ReproductionResult:
    """Detect JS/TS tests and refuse unsafe host execution when container isolation is unavailable."""
    js_env = detect_js_ts_test_environment(files)
    if not js_env.supported_for_docker_execution:
        return ReproductionResult(
            reproduced=False,
            command="none",
            exit_code=0,
            stdout="",
            stderr="",
            isolation_mode=str(get_sandbox_capabilities()["isolation_mode"]),
            reproduction_status="UNSUPPORTED",
            unsupported_reason=js_env.reason,
            summary=js_env.reason,
        )

    if not (settings.SANDBOX_USE_DOCKER and is_docker_sandbox_available()):
        msg = (
            f"JS/TS framework '{js_env.framework}' detected ({len(js_env.test_files)} test file(s)), "
            "but Docker container isolation is unavailable on this host; refusing unsafe host execution."
        )
        return ReproductionResult(
            reproduced=False,
            command="none",
            exit_code=0,
            stdout="",
            stderr="",
            isolation_mode="subprocess_tempdir",
            reproduction_status="UNSUPPORTED",
            unsupported_reason=msg,
            summary=msg,
        )

    effective_timeout = timeout_seconds or settings.SANDBOX_TIMEOUT_SECONDS
    sandbox_dir = Path(tempfile.mkdtemp(prefix="doom_js_"))
    container_name = f"doom_js_{uuid.uuid4().hex[:12]}"
    try:
        _safe_stage_files(sandbox_dir, files)
        if not (sandbox_dir / "node_modules").exists():
            msg = (
                f"JS/TS framework '{js_env.framework}' detected, but no pre-staged offline node_modules exists "
                "and package downloads/lifecycle scripts are disabled."
            )
            return ReproductionResult(
                reproduced=False,
                command="none",
                exit_code=0,
                stdout="",
                stderr="",
                isolation_mode="docker_container",
                reproduction_status="UNSUPPORTED",
                unsupported_reason=msg,
                summary=msg,
            )
        cmd = _build_docker_js_ts_command(sandbox_dir, container_name, js_env.framework or "vitest")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=effective_timeout)
        cap = settings.SANDBOX_MAX_OUTPUT_CHARS
        reproduced = proc.returncode != 0
        return ReproductionResult(
            reproduced=reproduced,
            command=" ".join(cmd[-4:]),
            exit_code=proc.returncode,
            stdout=(proc.stdout or "")[:cap],
            stderr=(proc.stderr or "")[: cap // 2],
            isolation_mode="docker_container",
            reproduction_status="REPRODUCED" if reproduced else "NOT_REPRODUCED",
            summary=f"Executed {js_env.framework} inside Docker container (exit={proc.returncode}).",
        )
    except subprocess.TimeoutExpired:
        try:
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=5)
        except (subprocess.SubprocessError, OSError):
            pass
        return ReproductionResult(
            reproduced=True,
            command=f"{js_env.framework} (docker)",
            exit_code=124,
            stdout="",
            stderr=f"JS/TS Docker sandbox timed out after {effective_timeout}s.",
            timed_out=True,
            isolation_mode="docker_container",
            reproduction_status="REPRODUCED",
            summary=f"JS/TS Docker sandbox timed out after {effective_timeout}s.",
        )
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)


def _has_python_tests(files: List[Tuple[str, str]]) -> bool:
    return any(
        PurePosixPath(fp.replace("\\", "/")).name.startswith("test_")
        or PurePosixPath(fp.replace("\\", "/")).name.endswith("_test.py")
        for fp, _ in files
    )


def reproduce_issue_in_sandbox(
    files: List[Tuple[str, str]],
    target_file: Optional[str] = None,
    timeout_seconds: Optional[int] = None,
) -> ReproductionResult:
    """Attempt to reproduce an error in an isolated workspace using repo tests or compile check."""
    effective_timeout = timeout_seconds or settings.SANDBOX_TIMEOUT_SECONDS
    sandbox_dir = Path(tempfile.mkdtemp(prefix="doom_repro_"))
    try:
        _safe_stage_files(sandbox_dir, files)
        if _has_python_tests(files):
            res = _run_pytest_in_dir(sandbox_dir, timeout_seconds=effective_timeout)
            reproduced = res.exit_code != 0
            summary = (
                f"Reproduced test failure (exit={res.exit_code}, failed={res.failed}, errors={res.errors}, mode={res.isolation_mode})."
                if reproduced
                else f"All {res.passed} sandbox test(s) passed; no failure reproduced (mode={res.isolation_mode})."
            )
            return ReproductionResult(
                reproduced=reproduced,
                command=res.command,
                exit_code=res.exit_code,
                stdout=res.stdout,
                stderr=res.stderr,
                timed_out=res.timed_out,
                isolation_mode=res.isolation_mode,
                reproduction_status="REPRODUCED" if reproduced else "NOT_REPRODUCED",
                summary=summary,
            )

        js_env = detect_js_ts_test_environment(files)
        if js_env.framework is not None:
            return run_js_ts_sandbox_tests(files, timeout_seconds=effective_timeout)

        if target_file and target_file.endswith(".py"):
            mod_norm = target_file.replace("\\", "/").lstrip("/")
            if ".." in PurePosixPath(mod_norm).parts or PurePosixPath(mod_norm).is_absolute():
                raise ValueError(f"Unsafe target file path rejected: '{target_file}'")
            cmd = [sys.executable, "-m", "py_compile", mod_norm]
            proc = subprocess.run(
                cmd,
                cwd=str(sandbox_dir),
                env=_sanitized_env(sandbox_dir),
                capture_output=True,
                text=True,
                timeout=effective_timeout,
            )
            if proc.returncode != 0:
                return ReproductionResult(
                    reproduced=True,
                    command=f"python -m py_compile {mod_norm}",
                    exit_code=proc.returncode,
                    stdout=(proc.stdout or "")[:2000],
                    stderr=(proc.stderr or "")[:2000],
                    isolation_mode="subprocess_tempdir",
                    reproduction_status="REPRODUCED",
                    summary="Syntax/compile failure reproduced via py_compile.",
                )

            # Safe read-only import diagnostic probe to reproduce ImportError / top-level runtime failures
            probe_cmd = [
                sys.executable,
                "-c",
                (
                    "import importlib.util, sys; "
                    f"spec = importlib.util.spec_from_file_location('doom_probe', {mod_norm!r}); "
                    "mod = importlib.util.module_from_spec(spec); "
                    "spec.loader.exec_module(mod)"
                ),
            ]
            probe = subprocess.run(
                probe_cmd,
                cwd=str(sandbox_dir),
                env=_sanitized_env(sandbox_dir),
                capture_output=True,
                text=True,
                timeout=effective_timeout,
            )
            probe_reproduced = probe.returncode != 0
            return ReproductionResult(
                reproduced=probe_reproduced,
                command=f"python -c \"<import probe {mod_norm}>\"",
                exit_code=probe.returncode,
                stdout=(probe.stdout or "")[:2000],
                stderr=(probe.stderr or "")[:2000],
                isolation_mode="subprocess_tempdir",
                reproduction_status="REPRODUCED" if probe_reproduced else "NOT_REPRODUCED",
                summary="Module import/runtime failure reproduced via isolated import probe."
                if probe_reproduced
                else "Compile and import probe succeeded; no unit tests present to trigger function-level bug.",
            )

        return ReproductionResult(
            reproduced=False,
            command="none",
            exit_code=0,
            stdout="",
            stderr="",
            isolation_mode="subprocess_tempdir",
            reproduction_status="UNSUPPORTED",
            unsupported_reason="No runnable Python test suite or Python target module present in repository.",
            summary="Automated sandbox reproduction unsupported for this language/file set; static analysis performed.",
        )
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)


def run_sandbox_verification(
    original_files: List[Tuple[str, str]],
    patched_files: List[Tuple[str, str]],
    timeout_seconds: Optional[int] = None,
) -> SandboxVerificationResult:
    """Run pre-patch and post-patch test suites in separate isolated sandboxes to verify fixes & regressions."""
    if not _has_python_tests(original_files) and not _has_python_tests(patched_files):
        return SandboxVerificationResult(
            tests_executed=False,
            regression_detected=False,
            isolation_mode=str(get_sandbox_capabilities()["isolation_mode"]),
            summary="No runnable pytest suite present in repository.",
        )

    pre_dir = Path(tempfile.mkdtemp(prefix="doom_pre_"))
    post_dir = Path(tempfile.mkdtemp(prefix="doom_post_"))
    try:
        _safe_stage_files(pre_dir, original_files)
        _safe_stage_files(post_dir, patched_files)

        pre_res = _run_pytest_in_dir(pre_dir, timeout_seconds=timeout_seconds)
        post_res = _run_pytest_in_dir(post_dir, timeout_seconds=timeout_seconds)

        pre_fail_set = set(pre_res.failing_tests)
        newly_failing = [t for t in post_res.failing_tests if t not in pre_fail_set]

        regression = (
            post_res.timed_out
            or len(newly_failing) > 0
            or (post_res.failed + post_res.errors) > (pre_res.failed + pre_res.errors)
            or (pre_res.exit_code == 0 and post_res.exit_code != 0)
        )

        summary = (
            f"Mode: {post_res.isolation_mode} | "
            f"Pre-patch: passed={pre_res.passed}, failed={pre_res.failed}, errors={pre_res.errors} | "
            f"Post-patch: passed={post_res.passed}, failed={post_res.failed}, errors={post_res.errors} | "
            f"Regression={regression}"
        )
        return SandboxVerificationResult(
            tests_executed=True,
            pre_patch=pre_res,
            post_patch=post_res,
            newly_failing_tests=newly_failing,
            regression_detected=regression,
            isolation_mode=post_res.isolation_mode,
            summary=summary,
        )
    finally:
        shutil.rmtree(pre_dir, ignore_errors=True)
        shutil.rmtree(post_dir, ignore_errors=True)
