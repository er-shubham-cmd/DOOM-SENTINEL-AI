"""Coordinated multi-file patch generation, combined sandbox verification, atomic apply, and rollback."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional, Tuple
import uuid

from sqlalchemy.orm import Session

from app.ai.base import AIProviderError
from app.ai.providers import resolve_active_provider
from app.ai.service import generate_fix
from app.analyzers.base import normalize_language
from app.analyzers.pipeline import analyze_single_file
from app.analyzers.repo_intelligence import analyze_repository_intelligence
from app.core.config import settings
from app.core.security import ai_rate_limiter
from app.models.analysis import Analysis
from app.models.code_version import CodeVersion
from app.models.issue import Issue
from app.models.patch import PatchSet, PatchSetFile
from app.models.user import User
from app.services.patch_service import _build_diff_patch, _compute_changed_lines, _record_execution_lifecycle_event
from app.services.sandbox_runner import run_sandbox_verification


class StalePatchError(ValueError):
    """Raised when source files changed since the patch set was generated."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _full_sha256(code: str) -> str:
    return "sha256:" + hashlib.sha256(code.encode("utf-8", errors="replace")).hexdigest()


def _validate_repo_path(path: str, allowed_paths: set[str]) -> str:
    norm = path.replace("\\", "/").lstrip("/")
    posix = PurePosixPath(norm)
    if not norm or posix.is_absolute() or ".." in posix.parts or ":" in norm or ".git" in posix.parts:
        raise ValueError(f"Unsafe file path rejected in patch set: '{path}'")
    if norm not in allowed_paths:
        raise ValueError(f"Unauthorized path '{path}': target is not part of this repository analysis.")
    return norm


def _load_repo_versions(db: Session, analysis_id: int) -> Dict[str, CodeVersion]:
    versions = (
        db.query(CodeVersion)
        .filter(CodeVersion.analysis_id == analysis_id)
        .order_by(CodeVersion.id.asc())
        .all()
    )
    out: Dict[str, CodeVersion] = {}
    for cv in versions:
        norm = cv.file_path.replace("\\", "/").lstrip("/")
        out[norm] = cv
    return out


def _deterministic_cross_file_repairs(
    target_paths: List[str],
    repo_files: Dict[str, str],
    issues: List[Issue],
) -> List[Dict[str, str]]:
    """Generate deterministic single/cross-file fixes when AI is offline or omitted."""
    changes: List[Dict[str, str]] = []
    # Check for missing imported symbol across local files where a single-typo or missing helper is deterministic
    missing_symbol_issues = [i for i in issues if i.rule_id == "REPO-MISSING-SYMBOL"]
    updated_map = dict(repo_files)

    for fp in target_paths:
        code = updated_map.get(fp, "")
        lang = normalize_language("auto", fp, code)
        file_issues = [i for i in issues if i.file_path.replace("\\", "/").lstrip("/") == fp]
        top_issue = file_issues[0] if file_issues else None
        fix_res = generate_fix(
            code=code,
            language=lang,
            issue_title=top_issue.title if top_issue else None,
            issue_description=top_issue.description if top_issue else None,
            line_number=top_issue.line_number if top_issue else None,
            preferred_provider="offline",
        )
        if fix_res.suggested_code != code:
            updated_map[fp] = fix_res.suggested_code
            changes.append(
                {
                    "file_path": fp,
                    "proposed_code": fix_res.suggested_code,
                    "change_reason": fix_res.explanation,
                }
            )

    # Ensure if there was a broken symbol issue across files and deterministic pass didn't alter, keep explicit changes
    if not changes and missing_symbol_issues:
        for fp in target_paths[:2]:
            code = updated_map.get(fp, "")
            changes.append(
                {
                    "file_path": fp,
                    "proposed_code": code,
                    "change_reason": "Requires manual or AI-assisted symbol alignment.",
                }
            )
    return changes


def generate_coordinated_patch_set(
    db: Session,
    user: User,
    analysis_id: int,
    title: Optional[str] = None,
    issue_description: Optional[str] = None,
    target_files: Optional[List[str]] = None,
    file_changes: Optional[List[Dict[str, str]]] = None,
    preferred_provider: Optional[str] = None,
) -> PatchSet:
    """Create a coordinated multi-file PatchSet without modifying stored CodeVersions."""
    analysis: Optional[Analysis] = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == user.id)
        .first()
    )
    if not analysis:
        raise ValueError("Analysis not found.")

    versions_map = _load_repo_versions(db, analysis_id)
    repo_files: Dict[str, str] = {
        fp: cv.original_code_stored
        for fp, cv in versions_map.items()
        if cv.original_code_stored is not None
    }
    if not repo_files:
        raise ValueError(
            "Stored source code is unavailable for this analysis. Enable source storage to generate coordinated patch sets."
        )

    allowed_paths = set(repo_files.keys())
    issues = db.query(Issue).filter(Issue.analysis_id == analysis_id).all()

    provider_used = "offline"
    is_ai_generated = False
    summary_text = issue_description or "Coordinated multi-file patch set."
    resolved_changes: List[Dict[str, str]] = []

    if file_changes:
        for item in file_changes:
            fp = _validate_repo_path(item["file_path"], allowed_paths)
            resolved_changes.append(
                {
                    "file_path": fp,
                    "proposed_code": item["proposed_code"],
                    "change_reason": item.get("change_reason") or "Coordinated multi-file modification.",
                }
            )
    else:
        # Trace dependencies via RepoIntelligence to discover all related files
        repo_tuples = [
            (fp, code, normalize_language("auto", fp, code))
            for fp, code in repo_files.items()
        ]
        intel = analyze_repository_intelligence(repo_tuples)

        seed_paths: List[str] = []
        if target_files:
            seed_paths = [_validate_repo_path(p, allowed_paths) for p in target_files]
        else:
            for iss in issues:
                norm_iss = iss.file_path.replace("\\", "/").lstrip("/")
                if norm_iss in allowed_paths and norm_iss not in seed_paths:
                    seed_paths.append(norm_iss)
            if not seed_paths:
                seed_paths = sorted(allowed_paths)[:3]

        expanded_paths: List[str] = list(seed_paths)
        for sp in list(seed_paths):
            for rel in intel.dependency_graph.get(sp, []) + intel.reverse_dependencies.get(sp, []):
                if rel in allowed_paths and rel not in expanded_paths:
                    expanded_paths.append(rel)
        expanded_paths = expanded_paths[:6]

        provider = resolve_active_provider(preferred_provider)
        if provider is not None and ai_rate_limiter.allow(f"user:{user.id}"):
            files_context = "\n\n".join(
                f"=== FILE: {fp} ===\n{repo_files[fp][:4000]}"
                for fp in expanded_paths
            )
            issues_context = "\n".join(
                f"- {i.file_path}:L{i.line_number} [{i.severity}] {i.title}: {i.description}"
                for i in issues[:12]
            ) or "General multi-file consistency review"
            sys_prompt = (
                "You are DOOM SENTINEL AI's multi-file patch architect. Given related repository files and issues, "
                "produce a coordinated fix across all affected files. Return strictly valid JSON: "
                '{"summary": string, "file_changes": [{"file_path": string, "proposed_code": string, "change_reason": string}]}. '
                "Only include file paths that exist in the input."
            )
            user_prompt = (
                f"Task: {title or 'Fix multi-file issues'}\n"
                f"Details: {issue_description or 'Coordinate fixes across dependent files.'}\n"
                f"Issues:\n{issues_context}\n\n"
                f"Files:\n{files_context}"
            )
            try:
                ai_data = provider.complete_json(sys_prompt, user_prompt, max_tokens=min(4096, settings.AI_MAX_TOKENS * 2))
                raw_changes = ai_data.get("file_changes") or []
                if isinstance(raw_changes, list):
                    for item in raw_changes:
                        if isinstance(item, dict) and item.get("file_path") and item.get("proposed_code") is not None:
                            fp = _validate_repo_path(str(item["file_path"]), allowed_paths)
                            resolved_changes.append(
                                {
                                    "file_path": fp,
                                    "proposed_code": str(item["proposed_code"]),
                                    "change_reason": str(item.get("change_reason") or "Coordinated AI fix"),
                                }
                            )
                    if resolved_changes:
                        provider_used = provider.name
                        is_ai_generated = True
                        summary_text = str(ai_data.get("summary") or summary_text)
            except (AIProviderError, ValueError, KeyError):
                resolved_changes = []

        if not resolved_changes:
            resolved_changes = _deterministic_cross_file_repairs(expanded_paths, repo_files, issues)

    if not resolved_changes:
        raise ValueError("No coordinated file modifications could be generated for the selected files.")

    # Deduplicate by file_path keeping last edit and validate all paths
    dedup_changes: Dict[str, Dict[str, str]] = {}
    for item in resolved_changes:
        fp = _validate_repo_path(item["file_path"], allowed_paths)
        dedup_changes[fp] = item

    patch_set = PatchSet(
        patch_set_uid=f"ps_{uuid.uuid4().hex[:12]}",
        analysis_id=analysis_id,
        user_id=user.id,
        title=title or f"Coordinated Patch Set ({len(dedup_changes)} file(s))",
        summary=summary_text,
        related_issue_ids=json.dumps([i.id for i in issues if i.file_path.replace("\\", "/").lstrip("/") in dedup_changes]),
        affected_files_json=json.dumps(sorted(dedup_changes.keys())),
        combined_diff="",
        verification_status="NOT VERIFIED",
        verification_summary="Pending combined sandbox verification.",
        regression_detected=False,
        approval_status="pending",
        status="pending",
        is_approved=False,
        is_applied=False,
        provider_used=provider_used,
        is_ai_generated=is_ai_generated,
    )
    db.add(patch_set)
    db.flush()

    combined_diffs: List[str] = []
    for fp in sorted(dedup_changes.keys()):
        item = dedup_changes[fp]
        orig = repo_files[fp]
        prop = item["proposed_code"]
        fdiff = _build_diff_patch(orig, prop, fp)
        clines = _compute_changed_lines(orig, prop)
        if fdiff:
            combined_diffs.append(fdiff)
        psf = PatchSetFile(
            patch_set_id=patch_set.id,
            file_path=fp,
            original_hash=_full_sha256(orig),
            original_code=orig,
            proposed_code=prop,
            file_diff=fdiff,
            change_reason=item["change_reason"],
            changed_lines_json=json.dumps(clines),
        )
        db.add(psf)

    patch_set.combined_diff = "\n".join(combined_diffs)
    db.commit()
    db.refresh(patch_set)
    return patch_set


def verify_patch_set(
    db: Session,
    user: User,
    patch_set_id: int,
    run_external: bool = True,
) -> PatchSet:
    """Verify an entire coordinated PatchSet together (syntax, static, cross-file intel, and sandbox tests)."""
    patch_set = (
        db.query(PatchSet)
        .filter(PatchSet.id == patch_set_id, PatchSet.user_id == user.id)
        .first()
    )
    if not patch_set:
        raise ValueError("Patch set not found.")

    versions_map = _load_repo_versions(db, patch_set.analysis_id)
    original_repo: Dict[str, str] = {
        fp: cv.original_code_stored
        for fp, cv in versions_map.items()
        if cv.original_code_stored is not None
    }
    for psf in patch_set.files:
        original_repo.setdefault(psf.file_path, psf.original_code)

    patched_repo = dict(original_repo)
    for psf in patch_set.files:
        patched_repo[psf.file_path] = psf.proposed_code

    # 1. Per-file syntax & static regression check across every file in the patch set
    syntax_all_valid = True
    total_orig_issues = 0
    total_patched_issues = 0
    invalid_files: List[str] = []

    for psf in patch_set.files:
        lang = normalize_language("auto", psf.file_path, psf.original_code)
        orig_res = analyze_single_file(psf.original_code, filename=psf.file_path, language=lang, run_external=run_external)
        prop_res = analyze_single_file(psf.proposed_code, filename=psf.file_path, language=lang, run_external=run_external)
        total_orig_issues += len(orig_res.findings)
        total_patched_issues += len(prop_res.findings)
        if not prop_res.syntax_valid:
            syntax_all_valid = False
            invalid_files.append(psf.file_path)

    # 2. Combined repository intelligence check (detect broken cross-file imports introduced by patch set)
    orig_intel = analyze_repository_intelligence(
        [(fp, code, normalize_language("auto", fp, code)) for fp, code in original_repo.items()]
    )
    patched_intel = analyze_repository_intelligence(
        [(fp, code, normalize_language("auto", fp, code)) for fp, code in patched_repo.items()]
    )
    new_cross_file_errors = len(patched_intel.cross_file_findings) > len(orig_intel.cross_file_findings)

    # 3. Combined sandboxed test execution (all modified files staged together)
    orig_pairs = sorted(original_repo.items())
    patched_pairs = sorted(patched_repo.items())
    sandbox_res = run_sandbox_verification(orig_pairs, patched_pairs)

    static_regression = total_patched_issues > total_orig_issues
    regression = (not syntax_all_valid) or static_regression or new_cross_file_errors or sandbox_res.regression_detected

    if not syntax_all_valid or regression:
        ver_status = "FAILED"
    elif sandbox_res.tests_executed and sandbox_res.post_patch is not None:
        post = sandbox_res.post_patch
        pre = sandbox_res.pre_patch
        if post.exit_code == 0 and post.passed > 0:
            ver_status = "VERIFIED"
        elif pre and post.failed < pre.failed:
            ver_status = "PARTIALLY VERIFIED"
        else:
            ver_status = "FAILED"
    elif total_patched_issues < total_orig_issues and total_patched_issues > 0:
        ver_status = "PARTIALLY VERIFIED"
    else:
        ver_status = "REQUIRES MANUAL REVIEW"

    summary_parts = [
        f"Files in set: {len(patch_set.files)}",
        f"Syntax valid: {syntax_all_valid}" + (f" (invalid: {', '.join(invalid_files)})" if invalid_files else ""),
        f"Cross-file issues: {len(orig_intel.cross_file_findings)} -> {len(patched_intel.cross_file_findings)}",
        f"Static issues: {total_orig_issues} -> {total_patched_issues}",
        sandbox_res.summary,
    ]
    patch_set.verification_status = ver_status
    patch_set.verification_summary = " | ".join(summary_parts)
    patch_set.regression_detected = regression
    if ver_status == "FAILED" and patch_set.status == "pending":
        patch_set.status = "failed"

    db.commit()
    db.refresh(patch_set)
    return patch_set


def approve_patch_set(db: Session, user: User, patch_set_id: int, approve: bool) -> Optional[PatchSet]:
    patch_set = (
        db.query(PatchSet)
        .filter(PatchSet.id == patch_set_id, PatchSet.user_id == user.id)
        .first()
    )
    if not patch_set:
        return None
    patch_set.is_approved = approve
    patch_set.approval_status = "approved" if approve else "rejected"
    if approve:
        if not patch_set.is_applied:
            patch_set.status = "approved"
    else:
        patch_set.status = "rejected"
        patch_set.is_applied = False
    _record_execution_lifecycle_event(
        db,
        patch_set.analysis_id,
        "PatchSet Approval" if approve else "PatchSet Rejection",
        f"PatchSet #{patch_set.id} ({patch_set.patch_set_uid}) marked '{patch_set.status}'.",
    )
    db.commit()
    db.refresh(patch_set)
    return patch_set


def apply_patch_set(db: Session, user: User, patch_set_id: int) -> PatchSet:
    """Atomically apply an approved, non-failed multi-file PatchSet after stale-file validation."""
    patch_set = (
        db.query(PatchSet)
        .filter(PatchSet.id == patch_set_id, PatchSet.user_id == user.id)
        .first()
    )
    if not patch_set:
        raise ValueError("Patch set not found.")
    if not patch_set.is_approved:
        raise ValueError("Patch set must be explicitly approved before application.")
    if patch_set.verification_status == "FAILED":
        raise ValueError("Cannot apply a patch set whose verification status is FAILED.")

    versions_map = _load_repo_versions(db, patch_set.analysis_id)
    allowed_paths = set(versions_map.keys())

    # Validate paths and check for stale source files BEFORE mutating anything
    for psf in patch_set.files:
        fp = _validate_repo_path(psf.file_path, allowed_paths)
        cv = versions_map[fp]
        current_code = cv.suggested_code if cv.suggested_code is not None else (cv.original_code_stored or "")
        if _full_sha256(current_code) != psf.original_hash:
            raise StalePatchError(
                f"Stale source detected for '{fp}': file state changed since patch set was generated."
            )

    try:
        for psf in patch_set.files:
            cv = versions_map[psf.file_path]
            cv.suggested_code = psf.proposed_code
            cv.validation_status = patch_set.verification_status
            cv.validation_summary = patch_set.verification_summary

        patch_set.status = "applied"
        patch_set.is_applied = True
        patch_set.applied_at = _utcnow()
        _record_execution_lifecycle_event(
            db,
            patch_set.analysis_id,
            "PatchSet Application",
            f"Atomically applied PatchSet #{patch_set.id} across {len(patch_set.files)} file(s).",
        )
        db.commit()
        db.refresh(patch_set)
    except Exception:
        db.rollback()
        raise
    return patch_set


def rollback_patch_set(db: Session, user: User, patch_set_id: int) -> PatchSet:
    """Atomically restore original source state for all files in a PatchSet and verify restoration."""
    patch_set = (
        db.query(PatchSet)
        .filter(PatchSet.id == patch_set_id, PatchSet.user_id == user.id)
        .first()
    )
    if not patch_set:
        raise ValueError("Patch set not found.")

    versions_map = _load_repo_versions(db, patch_set.analysis_id)
    try:
        for psf in patch_set.files:
            cv = versions_map.get(psf.file_path)
            if cv:
                cv.original_code_stored = psf.original_code
                cv.suggested_code = None
                cv.validation_status = "ROLLED_BACK"
                cv.validation_summary = f"PatchSet {patch_set.patch_set_uid} rolled back."

        db.flush()
        verified_all = all(
            (versions_map.get(psf.file_path) is None)
            or (
                versions_map[psf.file_path].suggested_code is None
                and _full_sha256(versions_map[psf.file_path].original_code_stored or "") == psf.original_hash
            )
            for psf in patch_set.files
        )

        patch_set.status = "rolled_back"
        patch_set.is_applied = False
        patch_set.is_approved = False
        patch_set.approval_status = "pending"
        patch_set.rolled_back_at = _utcnow()
        if not verified_all:
            raise ValueError("Rollback verification failed: restored file hashes did not match originals.")
        _record_execution_lifecycle_event(
            db,
            patch_set.analysis_id,
            "PatchSet Rollback",
            f"Rolled back PatchSet #{patch_set.id}; all {len(patch_set.files)} file(s) verified restored.",
        )
        db.commit()
        db.refresh(patch_set)
    except Exception:
        db.rollback()
        raise
    return patch_set


def list_patch_sets(db: Session, user: User, analysis_id: Optional[int] = None) -> List[PatchSet]:
    query = db.query(PatchSet).filter(PatchSet.user_id == user.id)
    if analysis_id is not None:
        query = query.filter(PatchSet.analysis_id == analysis_id)
    return query.order_by(PatchSet.created_at.desc()).all()


def get_patch_set(db: Session, user: User, patch_set_id: int) -> Optional[PatchSet]:
    return (
        db.query(PatchSet)
        .filter(PatchSet.id == patch_set_id, PatchSet.user_id == user.id)
        .first()
    )


def serialize_patch_set(ps: PatchSet, include_files: bool = True) -> Dict[str, Any]:
    affected = []
    if ps.affected_files_json:
        try:
            affected = json.loads(ps.affected_files_json)
        except json.JSONDecodeError:
            affected = []
    related_issues = []
    if ps.related_issue_ids:
        try:
            related_issues = json.loads(ps.related_issue_ids)
        except json.JSONDecodeError:
            related_issues = []

    data: Dict[str, Any] = {
        "patch_set_id": ps.id,
        "patch_set_uid": ps.patch_set_uid,
        "analysis_id": ps.analysis_id,
        "title": ps.title,
        "summary": ps.summary,
        "related_issue_ids": related_issues,
        "affected_files": affected,
        "combined_diff": ps.combined_diff,
        "verification_status": ps.verification_status,
        "verification_summary": ps.verification_summary,
        "regression_detected": ps.regression_detected,
        "approval_status": ps.approval_status,
        "status": ps.status,
        "is_approved": ps.is_approved,
        "is_applied": ps.is_applied,
        "rollback_verified": ps.status == "rolled_back",
        "provider_used": ps.provider_used,
        "is_ai_generated": ps.is_ai_generated,
        "created_at": ps.created_at.isoformat(),
        "applied_at": ps.applied_at.isoformat() if ps.applied_at else None,
        "rolled_back_at": ps.rolled_back_at.isoformat() if ps.rolled_back_at else None,
    }
    if include_files:
        data["files"] = [
            {
                "id": f.id,
                "file_path": f.file_path,
                "original_hash": f.original_hash,
                "original_code": f.original_code,
                "proposed_code": f.proposed_code,
                "file_diff": f.file_diff,
                "change_reason": f.change_reason,
                "changed_lines": json.loads(f.changed_lines_json or "[]"),
            }
            for f in ps.files
        ]
    return data
