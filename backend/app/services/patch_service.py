"""Patch generation, verification, root-cause analysis, and autonomous agent workflow services."""

from __future__ import annotations

import difflib
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.ai.base import extract_json_object
from app.ai.service import generate_fix, run_ai_contextual_review
from app.analyzers.base import Finding, compute_quality_score, deduplicate_findings, extract_snippet
from app.analyzers.pipeline import analyze_single_file
from app.analyzers.repo_intelligence import analyze_repository_intelligence, build_root_cause_report, prioritize_findings
from app.core.config import settings
from app.core.security import ai_rate_limiter
from app.models.analysis import Analysis
from app.models.code_version import CodeVersion
from app.models.patch import AgentExecution, Patch, PatchVerification
from app.models.user import User
from app.schemas.analysis import AnalysisDetailResponse
from app.services.analysis_persistence import analysis_to_detail_schema
from app.services.sandbox_runner import reproduce_issue_in_sandbox, run_sandbox_verification

logger = logging.getLogger(__name__)


VERIFICATION_STATUSES = {"VERIFIED", "FAILED", "PARTIALLY VERIFIED", "REQUIRES MANUAL REVIEW", "NOT VERIFIED"}
AGENT_STEPS = [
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
]


@dataclass
class PatchResult:
    patch_id: int
    file_path: str
    title: str
    status: str
    diff_patch: Optional[str]
    changed_lines: List[int]


@dataclass
class VerificationResult:
    verification_id: int
    patch_id: int
    status: str
    syntax_valid: bool
    previous_issue_count: int
    new_issue_count: int
    resolved_issues: int
    remaining_issues: int
    regression_detected: bool
    summary: str


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_reference(code: str) -> str:
    import hashlib

    digest = hashlib.sha256(code.encode("utf-8", errors="replace")).hexdigest()[:24]
    return f"sha256:{digest}"


def _build_diff_patch(original: str, suggested: str, filename: str) -> str:
    """Generate a git-compatible unified diff between original and suggested code."""
    orig_lines = original.splitlines(keepends=True)
    sug_lines = suggested.splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines,
        sug_lines,
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        lineterm="",
    )
    return "".join(diff)


def _compute_changed_lines(original: str, suggested: str) -> List[int]:
    orig_lines = original.splitlines()
    sug_lines = suggested.splitlines()
    matcher = difflib.SequenceMatcher(None, orig_lines, sug_lines)
    changed: List[int] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changed.extend(range(j1 + 1, j2 + 1))
    return changed


def _safe_json_list(value: Optional[str]) -> List[int]:
    if not value:
        return []
    try:
        data = json.loads(value)
        return [int(x) for x in data if isinstance(x, (int, str)) and str(x).isdigit()]
    except (json.JSONDecodeError, ValueError):
        return []


def generate_patch(
    db: Session,
    user: User,
    analysis_id: int,
    file_path: str,
    issue_title: Optional[str] = None,
    issue_description: Optional[str] = None,
    line_number: Optional[int] = None,
    preferred_provider: Optional[str] = None,
    store_source_code: Optional[bool] = None,
) -> Tuple[PatchResult, AnalysisDetailResponse]:
    """Generate a verified-code patch for a specific issue/file within an analysis.

    Never overwrites original project files. The patch is stored separately and
    requires explicit user approval before application.
    """
    analysis: Optional[Analysis] = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == user.id)
        .first()
    )
    if not analysis:
        raise ValueError("Analysis not found.")

    # Resolve original code for the target file from its code version record.
    code_version: Optional[CodeVersion] = (
        db.query(CodeVersion)
        .filter(CodeVersion.analysis_id == analysis_id, CodeVersion.file_path == file_path)
        .first()
    )
    original_code = code_version.original_code_stored if code_version else None

    if not original_code:
        raise ValueError(
            f"Original source code for '{file_path}' is not available. "
            "Enable source code storage when analyzing to generate patches."
        )

    language = analysis.language

    # Generate the fix using AI or deterministic fallback.
    fix_output = generate_fix(
        code=original_code,
        language=language,
        issue_title=issue_title,
        issue_description=issue_description,
        line_number=line_number,
        preferred_provider=preferred_provider,
        rate_key=f"user:{user.id}",
    )

    diff_patch = _build_diff_patch(original_code, fix_output.suggested_code, file_path)
    changed_lines = _compute_changed_lines(original_code, fix_output.suggested_code)

    should_store = user.store_source_code if store_source_code is None else store_source_code

    patch = Patch(
        analysis_id=analysis_id,
        code_version_id=code_version.id if code_version else None,
        file_path=file_path,
        title=issue_title or f"Patch for {file_path}",
        description=issue_description or "AI-generated code patch for detected issue(s).",
        original_code=original_code,
        suggested_code=fix_output.suggested_code,
        diff_patch=diff_patch,
        changed_lines=json.dumps(changed_lines),
        explanation=fix_output.explanation,
        expected_improvement=fix_output.expected_improvement,
        provider_used=fix_output.provider_used,
        is_ai_generated=fix_output.is_ai_generated,
        status="pending",
        is_approved=False,
        is_applied=False,
    )
    db.add(patch)
    db.flush()

    # Keep Patch isolated from CodeVersion until explicitly approved & applied.
    if not code_version:
        cv = CodeVersion(
            analysis_id=analysis_id,
            file_path=file_path,
            original_code_reference=_hash_reference(original_code),
            original_code_stored=original_code if should_store else None,
            suggested_code=None,
        )
        db.add(cv)

    db.commit()
    db.refresh(patch)

    detail = analysis_to_detail_schema(analysis)
    return (
        PatchResult(
            patch_id=patch.id,
            file_path=file_path,
            title=patch.title,
            status=patch.status,
            diff_patch=patch.diff_patch,
            changed_lines=changed_lines,
        ),
        detail,
    )


def list_patches(db: Session, user: User, analysis_id: Optional[int] = None) -> List[Patch]:
    query = db.query(Patch).join(Analysis, Analysis.id == Patch.analysis_id).filter(
        Analysis.user_id == user.id
    )
    if analysis_id is not None:
        query = query.filter(Patch.analysis_id == analysis_id)
    return query.order_by(Patch.created_at.desc()).all()


def get_patch(db: Session, user: User, patch_id: int) -> Optional[Patch]:
    patch = (
        db.query(Patch)
        .join(Analysis, Analysis.id == Patch.analysis_id)
        .filter(Patch.id == patch_id, Analysis.user_id == user.id)
        .first()
    )
    return patch


def _record_execution_lifecycle_event(db: Session, analysis_id: int, step_name: str, message: str) -> None:
    """Append post-agent lifecycle events (approve/apply/rollback/regenerate) to execution audit history."""
    executions = (
        db.query(AgentExecution)
        .filter(AgentExecution.analysis_id == analysis_id)
        .order_by(AgentExecution.created_at.desc())
        .all()
    )
    for ex in executions[:1]:
        try:
            details = json.loads(ex.step_details or "[]")
        except json.JSONDecodeError:
            details = []
        details.append({"step": step_name, "status": "completed", "message": message})
        ex.step_details = json.dumps(details)


def approve_patch(db: Session, user: User, patch_id: int, approve: bool) -> Optional[Patch]:
    patch = get_patch(db, user, patch_id)
    if not patch:
        return None
    patch.is_approved = approve
    patch.status = "approved" if approve else "rejected"
    if not approve:
        patch.is_applied = False
    _record_execution_lifecycle_event(
        db,
        patch.analysis_id,
        "Patch Approval" if approve else "Patch Rejection",
        f"Patch #{patch.id} ({patch.file_path}) marked '{patch.status}'.",
    )
    db.commit()
    db.refresh(patch)
    return patch


def regenerate_patch(
    db: Session,
    user: User,
    patch_id: int,
    feedback: Optional[str] = None,
    preferred_provider: Optional[str] = None,
) -> Tuple[PatchResult, AnalysisDetailResponse]:
    """Reject an existing patch and generate a fresh candidate incorporating feedback."""
    old_patch = get_patch(db, user, patch_id)
    if not old_patch:
        raise ValueError("Patch not found.")

    old_patch.is_approved = False
    old_patch.is_applied = False
    old_patch.status = "rejected"
    db.commit()

    desc_parts = [old_patch.description or "Regenerate fix"]
    if feedback and feedback.strip():
        desc_parts.append(f"User feedback: {feedback.strip()}")

    res, detail = generate_patch(
        db=db,
        user=user,
        analysis_id=old_patch.analysis_id,
        file_path=old_patch.file_path,
        issue_title=old_patch.title,
        issue_description=" | ".join(desc_parts),
        preferred_provider=preferred_provider,
        store_source_code=True,
    )
    _record_execution_lifecycle_event(
        db,
        old_patch.analysis_id,
        "Patch Regeneration",
        f"Rejected Patch #{old_patch.id} and generated Patch #{res.patch_id} ({old_patch.file_path}).",
    )
    db.commit()
    return res, detail


def apply_patch(db: Session, user: User, patch_id: int) -> Patch:
    """Apply an approved, non-failed patch to the tracked CodeVersion without mutating host disk."""
    patch = get_patch(db, user, patch_id)
    if not patch:
        raise ValueError("Patch not found.")
    if not patch.is_approved:
        raise ValueError("Patch must be explicitly approved before it can be applied.")

    latest_ver: Optional[PatchVerification] = (
        db.query(PatchVerification)
        .filter(PatchVerification.patch_id == patch.id)
        .order_by(PatchVerification.created_at.desc())
        .first()
    )
    if latest_ver and latest_ver.status == "FAILED":
        raise ValueError("Cannot apply a patch whose latest verification status is FAILED.")

    code_version: Optional[CodeVersion] = (
        db.query(CodeVersion)
        .filter(CodeVersion.analysis_id == patch.analysis_id, CodeVersion.file_path == patch.file_path)
        .first()
    )
    if code_version and code_version.suggested_code is not None:
        if _hash_reference(code_version.suggested_code) != _hash_reference(patch.suggested_code):
            raise ValueError(
                f"Stale patch detected for '{patch.file_path}': another modification is currently applied."
            )

    patch.status = "applied"
    patch.is_applied = True

    if code_version:
        code_version.suggested_code = patch.suggested_code
        code_version.validation_status = latest_ver.status if latest_ver else "APPROVED"
        code_version.validation_summary = latest_ver.summary if latest_ver else "Approved and applied."

    _record_execution_lifecycle_event(
        db,
        patch.analysis_id,
        "Patch Application",
        f"Applied approved Patch #{patch.id} ({patch.file_path}).",
    )
    db.commit()
    db.refresh(patch)
    return patch


def rollback_patch(db: Session, user: User, patch_id: int) -> Dict[str, Any]:
    """Roll back an applied or approved patch, restore original CodeVersion state, and verify restoration."""
    patch = get_patch(db, user, patch_id)
    if not patch:
        raise ValueError("Patch not found.")

    patch.status = "rolled_back"
    patch.is_applied = False
    patch.is_approved = False

    expected_hash = _hash_reference(patch.original_code)
    code_version: Optional[CodeVersion] = (
        db.query(CodeVersion)
        .filter(CodeVersion.analysis_id == patch.analysis_id, CodeVersion.file_path == patch.file_path)
        .first()
    )
    if code_version:
        code_version.original_code_stored = patch.original_code
        code_version.suggested_code = None
        code_version.validation_status = "ROLLED_BACK"
        code_version.validation_summary = f"Patch #{patch.id} rolled back; original source preserved ({expected_hash})."

    db.flush()
    rollback_verified = (
        code_version is None
        or (
            code_version.suggested_code is None
            and _hash_reference(code_version.original_code_stored or "") == expected_hash
        )
    )
    _record_execution_lifecycle_event(
        db,
        patch.analysis_id,
        "Patch Rollback",
        f"Rolled back Patch #{patch.id} ({patch.file_path}); verified={rollback_verified} ({expected_hash}).",
    )
    db.commit()
    db.refresh(patch)
    return {
        "patch": patch,
        "rollback_verified": rollback_verified,
        "restored_hash": expected_hash,
    }


def run_patch_verification(
    db: Session,
    user: User,
    patch_id: int,
    run_external: bool = True,
    repo_files: Optional[List[Tuple[str, str]]] = None,
) -> VerificationResult:
    """Verify a patch using static analysis AND isolated sandbox test execution.

    Explicit statuses: VERIFIED / FAILED / PARTIALLY VERIFIED / REQUIRES MANUAL REVIEW.
    Never marks an untested patch as VERIFIED, and never auto-applies unapproved patches.
    """
    patch = get_patch(db, user, patch_id)
    if not patch:
        raise ValueError("Patch not found.")

    analysis: Optional[Analysis] = (
        db.query(Analysis)
        .filter(Analysis.id == patch.analysis_id, Analysis.user_id == user.id)
        .first()
    )
    if not analysis:
        raise ValueError("Associated analysis not found.")

    language = analysis.language
    filename = patch.file_path

    # Analyze the original code to get baseline issue count.
    original_res = analyze_single_file(
        code=patch.original_code,
        filename=filename,
        language=language,
        run_external=run_external,
    )
    original_findings = original_res.findings

    # Analyze the suggested (patched) code.
    suggested_res = analyze_single_file(
        code=patch.suggested_code,
        filename=filename,
        language=language,
        run_external=run_external,
    )
    suggested_findings = suggested_res.findings

    previous_count = len(original_findings)
    new_count = len(suggested_findings)
    resolved = max(0, previous_count - new_count)
    remaining = new_count
    static_regression = new_count > previous_count

    # Gather repository files from parameter or stored CodeVersions for sandboxed test execution.
    if repo_files is None:
        siblings = db.query(CodeVersion).filter(CodeVersion.analysis_id == patch.analysis_id).all()
        repo_files = [
            (cv.file_path, cv.original_code_stored)
            for cv in siblings
            if cv.original_code_stored is not None
        ]
    if not any(fp == filename for fp, _ in repo_files):
        repo_files = list(repo_files) + [(filename, patch.original_code)]

    patched_repo_files = [
        (fp, patch.suggested_code if fp == filename else code)
        for fp, code in repo_files
    ]
    sandbox_res = run_sandbox_verification(repo_files, patched_repo_files)
    regression = static_regression or sandbox_res.regression_detected

    checks = [
        "static_analysis_original",
        "static_analysis_suggested",
        "syntax_validation",
        "regression_check",
    ]
    if sandbox_res.tests_executed:
        checks.append("sandbox_pytest_pre_patch")
        checks.append("sandbox_pytest_post_patch")

    # Determine explicit verification status.
    if not suggested_res.syntax_valid or regression:
        status = "FAILED"
    elif sandbox_res.tests_executed and sandbox_res.post_patch is not None:
        pre = sandbox_res.pre_patch
        post = sandbox_res.post_patch
        if post.exit_code == 0 and post.passed > 0 and new_count <= previous_count:
            status = "VERIFIED"
        elif (pre and post.failed < pre.failed) or new_count < previous_count:
            status = "PARTIALLY VERIFIED"
        else:
            status = "FAILED"
    else:
        # No runnable automated tests present; never mark VERIFIED without test evidence.
        if new_count < previous_count and new_count > 0:
            status = "PARTIALLY VERIFIED"
        else:
            status = "REQUIRES MANUAL REVIEW"

    summary_parts = [
        f"Original issues: {previous_count}",
        f"Patched issues: {new_count}",
        f"Resolved: {resolved}",
        f"Remaining: {remaining}",
        f"Syntax valid: {suggested_res.syntax_valid}",
        f"Regression detected: {regression}",
    ]
    if sandbox_res.tests_executed:
        summary_parts.append(sandbox_res.summary)
    else:
        summary_parts.append("Sandbox tests: none found (manual review required)")

    verification = PatchVerification(
        patch_id=patch.id,
        status=status,
        previous_issue_count=previous_count,
        new_issue_count=new_count,
        resolved_issues=resolved,
        remaining_issues=remaining,
        syntax_valid=suggested_res.syntax_valid,
        checks_run=json.dumps(checks),
        summary=" | ".join(summary_parts),
        regression_detected=regression,
    )
    db.add(verification)

    # Record verification status on CodeVersion if present, without auto-applying unapproved patches.
    code_version: Optional[CodeVersion] = (
        db.query(CodeVersion)
        .filter(CodeVersion.analysis_id == patch.analysis_id, CodeVersion.file_path == filename)
        .first()
    )
    if code_version:
        code_version.validation_status = status
        code_version.validation_summary = verification.summary

    db.commit()
    db.refresh(verification)

    return VerificationResult(
        verification_id=verification.id,
        patch_id=patch.id,
        status=status,
        syntax_valid=suggested_res.syntax_valid,
        previous_issue_count=previous_count,
        new_issue_count=new_count,
        resolved_issues=resolved,
        remaining_issues=remaining,
        regression_detected=regression,
        summary=verification.summary,
    )


def list_verifications(db: Session, user: User, patch_id: Optional[int] = None) -> List[PatchVerification]:
    query = db.query(PatchVerification).join(Patch, Patch.id == PatchVerification.patch_id).join(
        Analysis, Analysis.id == Patch.analysis_id
    ).filter(Analysis.user_id == user.id)
    if patch_id is not None:
        query = query.filter(PatchVerification.patch_id == patch_id)
    return query.order_by(PatchVerification.created_at.desc()).all()


def get_verification(db: Session, user: User, verification_id: int) -> Optional[PatchVerification]:
    return (
        db.query(PatchVerification)
        .join(Patch, Patch.id == PatchVerification.patch_id)
        .join(Analysis, Analysis.id == Patch.analysis_id)
        .filter(PatchVerification.id == verification_id, Analysis.user_id == user.id)
        .first()
    )


@dataclass
class AgentStepResult:
    step: str
    status: str  # completed | in_progress | failed | pending
    message: str


def run_agent_workflow(
    db: Session,
    user: User,
    project_name: str,
    files: Optional[List[Tuple[str, str, str]]] = None,  # [(file_path, code, lang)]
    analysis_id: Optional[int] = None,
    analysis_type: str = "full",
    include_ai: bool = True,
    preferred_provider: Optional[str] = None,
    store_source_code: Optional[bool] = None,
    run_external: bool = True,
    execution_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Orchestrate the autonomous agent workflow with real step-by-step DB persistence."""
    if execution_id is None and analysis_id is not None:
        active_dup = (
            db.query(AgentExecution)
            .filter(
                AgentExecution.user_id == user.id,
                AgentExecution.analysis_id == analysis_id,
                AgentExecution.status == "running",
            )
            .first()
        )
        if active_dup:
            raise RuntimeError(
                f"An autonomous agent execution (#{active_dup.id}) is already running for analysis #{analysis_id}."
            )

    if execution_id is not None:
        execution = db.query(AgentExecution).filter(AgentExecution.id == execution_id, AgentExecution.user_id == user.id).first()
        if not execution:
            raise ValueError("Agent execution not found.")
        execution.status = "running"
        execution.current_step = AGENT_STEPS[0]
        execution.progress_percent = 0
        execution.step_details = json.dumps([])
        db.commit()
    else:
        execution = AgentExecution(
            user_id=user.id,
            analysis_id=analysis_id,
            project_name=project_name,
            status="running",
            current_step=AGENT_STEPS[0],
            progress_percent=0,
            step_details=json.dumps([]),
            total_issues_detected=0,
            patches_generated=0,
            patches_verified=0,
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)

    step_results: List[Dict[str, Any]] = []

    def _update_step(index: int, status: str, message: str, detail: Optional[Dict[str, Any]] = None) -> None:
        execution.current_step = AGENT_STEPS[index]
        execution.progress_percent = int((index + 1) / len(AGENT_STEPS) * 100)
        details = json.loads(execution.step_details or "[]")
        entry: Dict[str, Any] = {"step": AGENT_STEPS[index], "status": status, "message": message}
        if detail is not None:
            entry["detail"] = detail
        details.append(entry)
        execution.step_details = json.dumps(details)
        db.commit()
        step_results.append(entry)

    try:
        # Step 0: Repository Loading
        _update_step(0, "in_progress", "Loading repository files.")
        loaded_files: List[Tuple[str, str, str]] = list(files or [])
        existing_analysis: Optional[Analysis] = None
        if not loaded_files and analysis_id is not None:
            existing_analysis = (
                db.query(Analysis)
                .filter(Analysis.id == analysis_id, Analysis.user_id == user.id)
                .first()
            )
            if not existing_analysis:
                raise ValueError("Selected repository analysis not found.")
            project_name = existing_analysis.project_name or project_name
            execution.project_name = project_name
            cvs = (
                db.query(CodeVersion)
                .filter(CodeVersion.analysis_id == analysis_id)
                .order_by(CodeVersion.id.asc())
                .all()
            )
            from app.analyzers.base import normalize_language

            for cv in cvs:
                if cv.original_code_stored is not None:
                    loaded_files.append(
                        (cv.file_path, cv.original_code_stored, normalize_language("auto", cv.file_path, cv.original_code_stored))
                    )
        if not loaded_files:
            raise ValueError("No stored source files available for autonomous agent analysis.")
        _update_step(0, "completed", f"Loaded {len(loaded_files)} repository file(s) for '{project_name}'.")

        # Step 1: Repository Intelligence
        _update_step(1, "in_progress", "Discovering repository languages, frameworks, and entry points.")
        lang_counts: Dict[str, int] = {}
        total_lines = 0
        for fp, code, lang in loaded_files:
            resolved_lang = lang or "python"
            lang_counts[resolved_lang] = lang_counts.get(resolved_lang, 0) + 1
            total_lines += max(1, len(code.splitlines()))
        repo_intel = analyze_repository_intelligence(loaded_files)
        _update_step(
            1,
            "completed",
            f"Identified {len(loaded_files)} file(s), languages={list(lang_counts.keys())}, "
            f"frameworks={repo_intel.frameworks or ['none']}, tests={len(repo_intel.test_files)}.",
        )

        # Step 2: Dependency Analysis
        _update_step(2, "in_progress", "Mapping cross-file imports and dependency graph.")
        dep_edges = sum(len(v) for v in repo_intel.dependency_graph.values())
        _update_step(
            2,
            "completed",
            f"Mapped {dep_edges} internal dependency edge(s); cross-file issues={len(repo_intel.cross_file_findings)}.",
            detail={"dependency_graph": repo_intel.dependency_graph, "frameworks": repo_intel.frameworks},
        )

        # Step 3: Bug Detection
        _update_step(3, "in_progress", "Scanning files and consolidating bug findings.")
        all_findings_by_file: Dict[str, List[Finding]] = {}
        all_tools: set[str] = set()
        syntax_all_valid = True
        ml_scores: List[float] = []
        all_signals: List[str] = []

        for fp, code, lang in loaded_files:
            res = analyze_single_file(
                code=code,
                filename=fp,
                language=lang,
                analysis_type=analysis_type,
                run_external=run_external,
            )
            all_findings_by_file[fp] = res.findings
            all_tools.update(res.tools_used)
            if not res.syntax_valid:
                syntax_all_valid = False
            ml_scores.append(res.ml_risk_score)
            all_signals.extend(res.ml_signals)

        # Cross-file duplicate detection.
        seen_hashes: Dict[str, str] = {}
        for fp, code, _ in loaded_files:
            h = _hash_reference(code)
            if h in seen_hashes:
                all_findings_by_file.setdefault(fp, []).append(
                    Finding(
                        file_path=fp,
                        category="Code Duplication",
                        severity="Low",
                        title=f"Duplicate file content matches '{seen_hashes[h]}'",
                        description=f"'{fp}' has identical content to '{seen_hashes[h]}'.",
                        why_it_matters="Duplicate source files create divergence and maintenance overhead.",
                        line_number=1,
                        code_snippet=code.splitlines()[0] if code.splitlines() else "",
                        confidence=1.0,
                        detection_source="static_analyzer",
                        rule_id="PROJ-DUP-FILE",
                        suggested_fix=f"Consolidate shared code into one module and import from '{seen_hashes[h]}'.",
                    )
                )
            else:
                seen_hashes[h] = fp

        for cf in repo_intel.cross_file_findings:
            all_findings_by_file.setdefault(cf.file_path, []).append(cf)
        if repo_intel.cross_file_findings:
            all_tools.add("repo_intelligence")

        merged_findings: List[Finding] = []
        for findings in all_findings_by_file.values():
            merged_findings.extend(findings)
        deduped = prioritize_findings(deduplicate_findings(merged_findings, total_lines=max(1, total_lines)))
        quality_score = compute_quality_score(deduped, max(1, total_lines))
        execution.total_issues_detected = len(deduped)
        _update_step(3, "completed", f"Detected {len(deduped)} unique bug finding(s) across {len(loaded_files)} file(s).")

        # Persist a fresh Analysis record unless reusing an existing one cleanly
        if existing_analysis is not None:
            resolved_analysis_id = existing_analysis.id
        else:
            from app.services.analysis_persistence import _save_analysis_records

            should_store = True if store_source_code is None else store_source_code
            analysis_resp = _save_analysis_records(
                db=db,
                user_id=user.id,
                project_name=project_name,
                filename=loaded_files[0][0] if len(loaded_files) == 1 else f"{project_name} ({len(loaded_files)} files)",
                language=max(lang_counts.items(), key=lambda x: x[1])[0] if lang_counts else "python",
                analysis_type=analysis_type,
                files_payload=[(fp, code) for fp, code, _ in loaded_files],
                findings=deduped,
                quality_score=quality_score,
                ml_risk_score=round(sum(ml_scores) / len(ml_scores), 1) if ml_scores else 0.0,
                lines_analyzed=total_lines,
                summary={
                    "tools_used": sorted(all_tools),
                    "syntax_valid": syntax_all_valid,
                    "languages": lang_counts,
                    "ml_signals": list(dict.fromkeys(all_signals))[:6],
                    "ai_provider_used": "offline",
                    "ai_notes": [],
                    "files": [fp for fp, _, _ in loaded_files],
                    "frameworks": repo_intel.frameworks,
                    "test_files": repo_intel.test_files,
                    "entry_points": repo_intel.entry_points,
                    "dependency_graph": repo_intel.dependency_graph,
                    "language_execution_support": repo_intel.language_execution_support,
                },
                should_store_code=should_store,
            )
            resolved_analysis_id = analysis_resp.id

        execution.analysis_id = resolved_analysis_id
        db.commit()

        # Step 4: Root Cause Analysis
        _update_step(4, "in_progress", "Tracing dependencies and generating root cause reports.")
        rca_reports = [build_root_cause_report(f, repo_intel) for f in deduped[:10]]
        _update_step(
            4,
            "completed",
            f"Generated {len(rca_reports)} dependency-grounded root cause report(s).",
            detail={"root_cause_reports": rca_reports[:5]},
        )

        # Step 5: Error Reproduction
        _update_step(5, "in_progress", "Attempting isolated sandbox error reproduction.")
        repo_pairs = [(fp, code) for fp, code, _ in loaded_files]
        target_for_repro = deduped[0].file_path if deduped else loaded_files[0][0]
        reproduction = reproduce_issue_in_sandbox(repo_pairs, target_file=target_for_repro)
        repro_payload = {
            "reproduced": reproduction.reproduced,
            "reproduction_status": reproduction.reproduction_status,
            "command": reproduction.command,
            "exit_code": reproduction.exit_code,
            "isolation_mode": reproduction.isolation_mode,
            "stdout": reproduction.stdout,
            "stderr": reproduction.stderr,
            "unsupported_reason": reproduction.unsupported_reason,
            "summary": reproduction.summary,
        }
        _update_step(5, "completed", reproduction.summary, detail={"reproduction": repro_payload})

        # Step 6: Patch Generation (single-file + coordinated multi-file patch set when applicable)
        _update_step(6, "in_progress", "Generating isolated single-file and multi-file patches.")
        patches_created = 0
        high_severity = [f for f in deduped if f.severity in {"Critical", "High"}][:5]
        for finding in high_severity:
            try:
                generate_patch(
                    db=db,
                    user=user,
                    analysis_id=resolved_analysis_id,
                    file_path=finding.file_path,
                    issue_title=finding.title,
                    issue_description=finding.description,
                    line_number=finding.line_number,
                    preferred_provider=preferred_provider,
                    store_source_code=True if store_source_code is None else store_source_code,
                )
                patches_created += 1
            except ValueError as exc:
                logger.warning("Skipping patch for %s: %s", finding.file_path, exc)

        generated_patch_set_id: Optional[int] = None
        if len(loaded_files) > 1 and deduped:
            try:
                from app.services.patch_set_service import generate_coordinated_patch_set, verify_patch_set

                ps = generate_coordinated_patch_set(
                    db=db,
                    user=user,
                    analysis_id=resolved_analysis_id,
                    title=f"Coordinated Fix Set for {project_name}",
                    preferred_provider=preferred_provider,
                )
                generated_patch_set_id = ps.id
            except ValueError as exc:
                logger.info("Coordinated patch set skipped: %s", exc)

        execution.patches_generated = patches_created
        _update_step(
            6,
            "completed",
            f"Generated {patches_created} single-file patch(es)"
            + (f" and coordinated patch set #{generated_patch_set_id}." if generated_patch_set_id else "."),
        )

        # Step 7: Sandbox Verification + Step 8: Regression Testing
        _update_step(7, "in_progress", "Executing patches inside isolated sandbox.")
        _update_step(8, "in_progress", "Comparing pre-patch and post-patch tests for regressions.")
        patches_verified = 0
        patches = db.query(Patch).filter(Patch.analysis_id == resolved_analysis_id).all()
        for patch in patches:
            try:
                verification = run_patch_verification(
                    db,
                    user,
                    patch.id,
                    run_external=run_external,
                    repo_files=repo_pairs,
                )
                if verification.status in {"VERIFIED", "PARTIALLY VERIFIED"}:
                    patches_verified += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Verification failed for patch %s: %s", patch.id, exc)

        patch_set_status: Optional[str] = None
        if generated_patch_set_id is not None:
            try:
                from app.services.patch_set_service import verify_patch_set

                verified_ps = verify_patch_set(db, user, generated_patch_set_id, run_external=run_external)
                patch_set_status = verified_ps.verification_status
            except Exception as exc:  # noqa: BLE001
                logger.warning("PatchSet verification failed: %s", exc)

        execution.patches_verified = patches_verified
        _update_step(7, "completed", f"Sandbox execution complete for {len(patches)} patch(es).")
        _update_step(
            8,
            "completed",
            f"{patches_verified} patch(es) verified without regression"
            + (f"; coordinated patch set status: {patch_set_status}." if patch_set_status else "."),
        )

        # Step 9: Awaiting User Approval
        _update_step(
            9,
            "completed",
            "Patches remain isolated pending explicit user approval before application.",
        )

        # Step 10: Final Report
        _update_step(
            10,
            "completed",
            "Autonomous repository audit, reproduction, patching, and verification complete.",
            detail={
                "analysis_id": resolved_analysis_id,
                "patch_set_id": generated_patch_set_id,
                "patch_set_status": patch_set_status,
            },
        )

        execution.status = "completed"
        execution.completed_at = _utcnow()
        db.commit()

        return {
            "execution_id": execution.id,
            "status": execution.status,
            "current_step": execution.current_step,
            "progress_percent": execution.progress_percent,
            "project_name": project_name,
            "analysis_id": resolved_analysis_id,
            "steps": step_results,
            "total_issues_detected": execution.total_issues_detected,
            "patches_generated": execution.patches_generated,
            "patches_verified": execution.patches_verified,
            "patch_set_id": generated_patch_set_id,
            "patch_set_status": patch_set_status,
            "quality_score": quality_score,
            "findings_count": len(deduped),
            "frameworks": repo_intel.frameworks,
            "dependency_graph": repo_intel.dependency_graph,
            "language_execution_support": repo_intel.language_execution_support,
            "root_cause_reports": rca_reports,
            "reproduction": repro_payload,
        }

    except Exception as exc:  # noqa: BLE001
        execution.status = "failed"
        execution.error_message = str(exc)
        execution.completed_at = _utcnow()
        db.commit()
        logger.exception("Agent workflow failed for execution %s", execution.id)
        raise


def run_agent_workflow_background(
    execution_id: int,
    user_id: int,
    project_name: str,
    files: Optional[List[Tuple[str, str, str]]] = None,
    analysis_id: Optional[int] = None,
    analysis_type: str = "full",
    include_ai: bool = True,
    preferred_provider: Optional[str] = None,
    store_source_code: Optional[bool] = None,
) -> None:
    """Background worker wrapper opening an isolated SQLAlchemy session."""
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return
        run_agent_workflow(
            db=db,
            user=user,
            project_name=project_name,
            files=files,
            analysis_id=analysis_id,
            analysis_type=analysis_type,
            include_ai=include_ai,
            preferred_provider=preferred_provider,
            store_source_code=store_source_code,
            execution_id=execution_id,
        )
    except Exception:  # noqa: BLE001
        logger.warning("Background agent workflow %s ended with error.", execution_id)
    finally:
        db.close()


def list_agent_executions(db: Session, user: User) -> List[AgentExecution]:
    return (
        db.query(AgentExecution)
        .filter(AgentExecution.user_id == user.id)
        .order_by(AgentExecution.created_at.desc())
        .all()
    )


def get_agent_execution(db: Session, user: User, execution_id: int) -> Optional[AgentExecution]:
    return (
        db.query(AgentExecution)
        .filter(AgentExecution.id == execution_id, AgentExecution.user_id == user.id)
        .first()
    )


def cancel_agent_execution(db: Session, user: User, execution_id: int) -> Optional[AgentExecution]:
    """Mark a running or queued agent execution as cancelled cleanly."""
    execution = get_agent_execution(db, user, execution_id)
    if not execution:
        return None
    if execution.status in {"running", "queued"}:
        execution.status = "cancelled"
        execution.completed_at = _utcnow()
        try:
            details = json.loads(execution.step_details or "[]")
        except json.JSONDecodeError:
            details = []
        details.append({"step": "Execution Cancelled", "status": "failed", "message": "Execution cancelled by user."})
        execution.step_details = json.dumps(details)
        db.commit()
        db.refresh(execution)
    return execution
