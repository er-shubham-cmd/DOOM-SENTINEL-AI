"""Safe public Git repository URL validation, shallow cloning, metadata pinning, and source extraction."""

from __future__ import annotations

from dataclasses import dataclass
import io
import ipaddress
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import zipfile

import httpx
from sqlalchemy.orm import Session

from app.analyzers.base import SUPPORTED_EXTENSIONS, validate_text_payload
from app.core.config import settings
from app.models.patch import GitIngestion
from app.models.user import User
from app.schemas.analysis import AnalysisDetailResponse
from app.services.analysis_persistence import persist_project_analysis


_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}


@dataclass
class ValidatedGitRepo:
    normalized_url: str
    provider: str
    host: str
    owner: str
    repo_name: str


def _allowed_hosts() -> set[str]:
    return {h.strip().lower() for h in settings.GIT_ALLOWED_HOSTS.split(",") if h.strip()}


def validate_git_repo_url(raw_url: str) -> ValidatedGitRepo:
    """Strictly validate a public HTTPS Git repository URL against host allowlist & SSRF traps."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("Repository URL is required.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Repository URL must not contain whitespace.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError("Only public HTTPS Git repository URLs are permitted.")
    if parsed.username or parsed.password or "@" in parsed.netloc:
        raise ValueError("Credentials in Git repository URLs are forbidden.")
    if parsed.query or parsed.fragment:
        raise ValueError("Query parameters and fragments are not permitted in repository URLs.")
    if parsed.port not in {None, 443}:
        raise ValueError("Non-standard ports are not permitted for Git repository URLs.")

    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("Invalid repository host.")
    if host in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Localhost destinations are forbidden.")
    try:
        ipaddress.ip_address(host)
        raise ValueError("Direct IP literal hosts are forbidden.")
    except ValueError as exc:
        if "Direct IP" in str(exc):
            raise

    allowed = _allowed_hosts()
    if host not in allowed:
        raise ValueError(
            f"Unsupported Git host '{host}'. Allowed hosts: {', '.join(sorted(allowed))}."
        )

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) != 2:
        raise ValueError("Expected repository URL format: https://github.com/<owner>/<repository>")

    owner, repo_raw = parts
    repo_name = repo_raw[:-4] if repo_raw.endswith(".git") else repo_raw
    if not _SLUG_RE.match(owner) or not _SLUG_RE.match(repo_name):
        raise ValueError("Invalid repository owner or name format.")
    if ".." in owner or ".." in repo_name:
        raise ValueError("Path traversal segments are not permitted in repository URLs.")

    provider = "github" if host == "github.com" else host.split(".")[0]
    normalized_url = f"https://{host}/{owner}/{repo_name}.git"
    return ValidatedGitRepo(
        normalized_url=normalized_url,
        provider=provider,
        host=host,
        owner=owner,
        repo_name=repo_name,
    )


def _verify_public_dns(host: str) -> None:
    """Block SSRF to private, loopback, link-local, or reserved IP addresses."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve Git host '{host}': {exc}") from exc

    if not infos:
        raise ValueError(f"No network addresses resolved for '{host}'.")

    for info in infos:
        ip_str = info[4][0].split("%")[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"Blocked non-public destination IP resolved for '{host}'.")


def _git_subprocess_env(empty_config_path: Path) -> Dict[str, str]:
    env: Dict[str, str] = {}
    for k in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "OS", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR"):
        if k in os.environ:
            env[k] = os.environ[k]
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = str(empty_config_path)
    return env


def _extract_cloned_sources(repo_dir: Path) -> Tuple[List[Tuple[str, str, str]], List[str]]:
    """Safely walk a cloned repository and extract supported source files under strict resource limits."""
    extracted: List[Tuple[str, str, str]] = []
    skipped: List[str] = []
    total_repo_bytes = 0
    total_extracted_bytes = 0
    repo_resolved = repo_dir.resolve()

    for root, dirs, filenames in os.walk(repo_dir, followlinks=False):
        # Prune ignored directories and symlinked directories before traversing
        pruned_dirs: List[str] = []
        for d in sorted(dirs):
            d_path = Path(root) / d
            if d in _IGNORED_DIRS or d_path.is_symlink():
                continue
            pruned_dirs.append(d)
        dirs[:] = pruned_dirs

        for fname in sorted(filenames):
            fpath = Path(root) / fname
            if fpath.is_symlink():
                skipped.append(f"Skipped symlink: {fname}")
                continue
            resolved = fpath.resolve()
            if repo_resolved not in resolved.parents:
                raise ValueError(f"Unsafe symlink/path escape detected in repository: {fname}")

            rel = fpath.relative_to(repo_dir).as_posix()
            posix = PurePosixPath(rel)
            if ".." in posix.parts or posix.is_absolute():
                raise ValueError(f"Unsafe relative path in repository: {rel}")

            size = fpath.stat().st_size
            total_repo_bytes += size
            if total_repo_bytes > settings.MAX_GIT_REPO_BYTES:
                raise ValueError(
                    f"Repository exceeds maximum allowed size ({settings.MAX_GIT_REPO_BYTES // (1024 * 1024)} MB)."
                )

            if posix.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue

            if len(extracted) >= settings.MAX_PROJECT_FILES:
                skipped.append(f"File limit ({settings.MAX_PROJECT_FILES}) reached; skipped {rel}")
                continue
            if size > settings.MAX_FILE_SIZE_BYTES:
                skipped.append(f"Skipped oversized file ({size} bytes): {rel}")
                continue

            total_extracted_bytes += size
            if total_extracted_bytes > settings.MAX_ZIP_SIZE_BYTES * 2:
                raise ValueError("Extracted repository source size exceeds safety threshold (10 MB).")

            raw = fpath.read_bytes()
            try:
                text, lang = validate_text_payload(raw, posix.name, settings.MAX_FILE_SIZE_BYTES)
            except ValueError as exc:
                skipped.append(f"Skipped {rel}: {exc}")
                continue
            extracted.append((rel, text, lang))

    if not extracted:
        raise ValueError("No valid supported source files were found in the Git repository.")
    return extracted, skipped


def _fetch_github_zipball(
    owner: str,
    repo_name: str,
    branch: Optional[str],
    clone_dir: Path,
) -> Tuple[str, str]:
    """Safely download and extract a public GitHub repo zipball when git CLI is absent (serverless fallback)."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "doom-sentinel-ai/1.0",
    }
    timeout = float(settings.GIT_CLONE_TIMEOUT_SECONDS)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        meta_url = f"https://api.github.com/repos/{owner}/{repo_name}"
        meta_res = client.get(meta_url, headers=headers)
        if meta_res.status_code != 200:
            raise ValueError(f"Failed to fetch public GitHub repository metadata (HTTP {meta_res.status_code}).")
        repo_meta = meta_res.json()
        resolved_branch = branch or str(repo_meta.get("default_branch") or "main")

        ref_url = f"https://api.github.com/repos/{owner}/{repo_name}/commits/{resolved_branch}"
        ref_res = client.get(ref_url, headers=headers)
        if ref_res.status_code != 200:
            raise ValueError(f"Branch '{resolved_branch}' not found on public repository (HTTP {ref_res.status_code}).")
        commit_sha = str(ref_res.json().get("sha") or "")[:64]
        if not commit_sha:
            raise ValueError("Unable to resolve commit SHA for repository snapshot.")

        _verify_public_dns("codeload.github.com")
        zip_url = f"https://codeload.github.com/{owner}/{repo_name}/zip/{commit_sha}"
        zip_res = client.get(zip_url, headers=headers)
        if zip_res.status_code != 200:
            raise ValueError(f"Failed to download repository archive (HTTP {zip_res.status_code}).")
        raw_zip = zip_res.content
        if len(raw_zip) > settings.MAX_GIT_REPO_BYTES:
            raise ValueError(
                f"Repository archive exceeds maximum allowed size ({settings.MAX_GIT_REPO_BYTES // (1024 * 1024)} MB)."
            )

    clone_dir.mkdir(parents=True, exist_ok=True)
    clone_resolved = clone_dir.resolve()
    total_unpacked = 0
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            # Reject symlinks embedded inside archive entries
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                continue
            raw_parts = PurePosixPath(member.filename.replace("\\", "/")).parts
            # GitHub zipballs wrap everything in "<repo>-<sha>/..."
            rel_parts = raw_parts[1:] if len(raw_parts) > 1 else raw_parts
            if not rel_parts or any(part in ("..", "", ".") or ":" in part for part in rel_parts):
                raise ValueError(f"Unsafe archive entry path rejected: {member.filename}")
            target_path = (clone_dir.joinpath(*rel_parts)).resolve()
            if clone_resolved not in target_path.parents:
                raise ValueError(f"Path traversal attempt rejected in archive: {member.filename}")
            total_unpacked += max(0, member.file_size)
            if total_unpacked > settings.MAX_GIT_REPO_BYTES * 2:
                raise ValueError("Extracted repository archive exceeds safety size limit.")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src_fh:
                target_path.write_bytes(src_fh.read(settings.MAX_FILE_SIZE_BYTES + 1))

    return resolved_branch[:120], commit_sha


def ingest_git_repository(
    db: Session,
    user: User,
    repo_url: str,
    branch: Optional[str] = None,
    analysis_type: str = "full",
    include_ai: bool = True,
    store_source_code: Optional[bool] = None,
    run_external: bool = True,
) -> Dict[str, Any]:
    """Validate, shallow-clone without hooks/submodules, analyze, and record commit-pinned Git metadata."""
    validated = validate_git_repo_url(repo_url)
    _verify_public_dns(validated.host)

    clean_branch = branch.strip() if branch and branch.strip() else None
    if clean_branch and not re.match(r"^[A-Za-z0-9._/-]{1,120}$", clean_branch):
        raise ValueError("Invalid branch name.")

    git_available = bool(shutil.which("git"))
    if not git_available and validated.host != "github.com":
        raise ValueError("Git CLI is not available on this host.")

    temp_root = Path(tempfile.mkdtemp(prefix="doom_git_"))
    empty_gitconfig = temp_root / ".gitconfig_empty"
    empty_gitconfig.write_text("", encoding="utf-8")
    clone_dir = temp_root / "repo"

    ingestion = GitIngestion(
        user_id=user.id,
        repo_url=validated.normalized_url,
        provider=validated.provider,
        owner=validated.owner,
        repo_name=validated.repo_name,
        branch=clean_branch or "default",
        commit_sha="",
        files_count=0,
        status="cloning",
    )
    db.add(ingestion)
    db.commit()
    db.refresh(ingestion)

    try:
        if git_available:
            env = _git_subprocess_env(empty_gitconfig)
            clone_cmd = [
                "git",
                "clone",
                "--depth",
                "1",
                "--no-tags",
                "--single-branch",
                "-c",
                "core.hooksPath=__disabled_hooks__",
                "-c",
                "submodule.recurse=false",
                "-c",
                "core.symlinks=false",
            ]
            if clean_branch:
                clone_cmd.extend(["--branch", clean_branch])
            clone_cmd.extend([validated.normalized_url, str(clone_dir)])

            try:
                proc = subprocess.run(
                    clone_cmd,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=settings.GIT_CLONE_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as exc:
                raise ValueError(
                    f"Git clone timed out after {settings.GIT_CLONE_TIMEOUT_SECONDS}s."
                ) from exc

            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "Clone failed").strip()
                # Sanitize error so no path internals leak
                raise ValueError(f"Failed to clone public repository: {err_msg[:240]}")

            sha_proc = subprocess.run(
                ["git", "-C", str(clone_dir), "rev-parse", "HEAD"],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
            )
            branch_proc = subprocess.run(
                ["git", "-C", str(clone_dir), "rev-parse", "--abbrev-ref", "HEAD"],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
            )
            commit_sha = (sha_proc.stdout or "").strip()[:64]
            resolved_branch = (branch_proc.stdout or clean_branch or "main").strip()[:120]
        else:
            resolved_branch, commit_sha = _fetch_github_zipball(
                validated.owner,
                validated.repo_name,
                clean_branch,
                clone_dir,
            )

        files, skipped_notes = _extract_cloned_sources(clone_dir)
        project_label = f"{validated.owner}/{validated.repo_name}"

        analysis_resp: AnalysisDetailResponse = persist_project_analysis(
            db=db,
            user=user,
            project_name=project_label,
            files=files,
            analysis_type=analysis_type,
            include_ai=include_ai,
            store_source_override=True if store_source_code is None else store_source_code,
            skipped_notes=skipped_notes,
            run_external=run_external,
        )

        # Record Git metadata into Analysis.summary_json as well for direct UI visibility
        from app.models.analysis import Analysis
        import json

        analysis_row = db.query(Analysis).filter(Analysis.id == analysis_resp.id).first()
        if analysis_row:
            summary_obj = json.loads(analysis_row.summary_json or "{}")
            summary_obj["git_metadata"] = {
                "repo_url": validated.normalized_url,
                "provider": validated.provider,
                "owner": validated.owner,
                "repo_name": validated.repo_name,
                "branch": resolved_branch,
                "commit_sha": commit_sha,
            }
            analysis_row.summary_json = json.dumps(summary_obj)

        ingestion.analysis_id = analysis_resp.id
        ingestion.branch = resolved_branch
        ingestion.commit_sha = commit_sha
        ingestion.files_count = len(files)
        ingestion.status = "completed"
        db.commit()
        db.refresh(ingestion)

        from app.services.analysis_persistence import analysis_to_detail_schema

        final_detail = analysis_to_detail_schema(analysis_row) if analysis_row else analysis_resp
        return {
            "ingestion_id": ingestion.id,
            "repo_url": ingestion.repo_url,
            "provider": ingestion.provider,
            "owner": ingestion.owner,
            "repo_name": ingestion.repo_name,
            "branch": ingestion.branch,
            "commit_sha": ingestion.commit_sha,
            "files_count": ingestion.files_count,
            "status": ingestion.status,
            "created_at": ingestion.created_at.isoformat(),
            "analysis": final_detail,
        }
    except Exception as exc:
        ingestion.status = "failed"
        ingestion.error_message = str(exc)[:500]
        db.commit()
        raise
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def list_git_ingestions(db: Session, user: User) -> List[GitIngestion]:
    return (
        db.query(GitIngestion)
        .filter(GitIngestion.user_id == user.id)
        .order_by(GitIngestion.created_at.desc())
        .all()
    )
