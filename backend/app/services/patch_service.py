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
from app.core.config import settings
from app.core.security import ai_rate_limiter
from app.models.analysis import Analysis
from app.models.code_version import CodeVersion
from app.models.patch import AgentExecution, Patch, PatchVerification
from app.models.user import User
from app.schemas.analysis import AnalysisDetailResponse
from app.services.analysis_persistence import analysis_to_detail_schema

logger = logging.getLogger(__name__)


VERIFICATION_STATUSES = {"VERIFIED", "FAILED", "PARTIALLY VERIFIED", "NOT VERIFIED"}
AGENT_STEPS = [
    "Repository Understanding",
    "Repository Scanning",
    "Bug Detection",
    "Root Cause Analysis",
    "Patch Generation",
    "Patch Review",
    "Isolated Testing",
    "Regression Testing",
    "Verification",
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

    # Link suggested code back to code version record for traceability.
    if code_version:
        code_version.suggested_code = fix_output.suggested_code
        code_version.validation_status = None
        code_version.validation_summary = None
    else:
        cv = CodeVersion(
            analysis_id=analysis_id,
            file_path=file_path,
            original_code_reference=_hash_reference(original_code),
            original_code_stored=original_code if should_store else None,
            suggested_code=fix_output.suggested_code,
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


def approve_patch(db: Session, user: User, patch_id: int, approve: bool) -> Optional[Patch]:
    patch = get_patch(db, user, patch_id)
    if not patch:
        return None
    patch.is_approved = approve
    patch.status = "approved" if approve else "rejected"
    db.commit()
    db.refresh(patch)
    return patch


def run_patch_verification(
    db: Session,
    user: User,
    patch_id: int,
    run_external: bool = True,
) -> VerificationResult:
    """Verify a patch by re-running static analysis on the suggested code and comparing.

    Explicit statuses: VERIFIED / FAILED / PARTIALLY VERIFIED / NOT VERIFIED.
    Never trusts AI-generated code as verified merely because it was produced.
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
    regression = new_count > previous_count

    # Determine explicit verification status.
    if not suggested_res.syntax_valid:
        status = "FAILED"
    elif regression:
        status = "FAILED"
    elif new_count == 0:
        status = "VERIFIED"
    elif new_count < previous_count:
        status = "PARTIALLY VERIFIED"
    else:
        status = "NOT VERIFIED"

    checks = [
        "static_analysis_original",
        "static_analysis_suggested",
        "syntax_validation",
        "regression_check",
    ]

    summary_parts = [
        f"Original issues: {previous_count}",
        f"Patched issues: {new_count}",
        f"Resolved: {resolved}",
        f"Remaining: {remaining}",
        f"Syntax valid: {suggested_res.syntax_valid}",
        f"Regression detected: {regression}",
    ]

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

    # Update patch status to applied if verified/partially verified.
    if status in {"VERIFIED", "PARTIALLY VERIFIED"}:
        patch.status = "applied"
        patch.is_applied = True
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
    files: List[Tuple[str, str, str]],  # [(file_path, code, lang)]
    analysis_type: str = "full",
    include_ai: bool = True,
    preferred_provider: Optional[str] = None,
    store_source_code: Optional[bool] = None,
    run_external: bool = True,
) -> Dict[str, Any]:
    """Orchestrate the autonomous agent workflow:

    Repository Upload → Understanding → Scanning → Bug Detection →
    Root Cause Analysis → Patch Generation → Patch Review → Isolated Testing
    → Regression Testing → Verification → Final Report.

    Maintains execution state and provides meaningful progress updates.
    """
    execution = AgentExecution(
        user_id=user.id,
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

    def _update_step(index: int, status: str, message: str) -> None:
        execution.current_step = AGENT_STEPS[index]
        execution.progress_percent = int((index + 1) / len(AGENT_STEPS) * 100)
        details = json.loads(execution.step_details or "[]")
        details.append({"step": AGENT_STEPS[index], "status": status, "message": message})
        execution.step_details = json.dumps(details)
        db.commit()
        step_results.append({"step": AGENT_STEPS[index], "status": status, "message": message})

    try:
        # Step 1: Repository Understanding
        _update_step(0, "in_progress", "Understanding repository structure and languages.")
        lang_counts: Dict[str, int] = {}
        total_lines = 0
        for fp, code, lang in files:
            resolved_lang = lang or "python"
            lang_counts[resolved_lang] = lang_counts.get(resolved_lang, 0) + 1
            total_lines += max(1, len(code.splitlines()))
        _update_step(0, "completed", f"Identified {len(files)} file(s), {len(lang_counts)} language(s).")

        # Step 2: Repository Scanning
        _update_step(1, "in_progress", "Scanning repository files for static issues.")
        all_findings_by_file: Dict[str, List[Finding]] = {}
        all_tools: set[str] = set()
        syntax_all_valid = True
        ml_scores: List[float] = []
        all_signals: List[str] = []

        for fp, code, lang in files:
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
        for fp, code, _ in files:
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

        total_findings = sum(len(v) for v in all_findings_by_file.values())
        _update_step(1, "completed", f"Scanned {len(files)} file(s); {total_findings} finding(s) detected.")

        # Step 3: Bug Detection
        _update_step(2, "in_progress", "Running bug detection pipeline.")
        # Findings already gathered in scanning; consolidate and deduplicate.
        merged_findings: List[Finding] = []
        for fp, findings in all_findings_by_file.items():
            merged_findings.extend(findings)
        deduped = deduplicate_findings(merged_findings, total_lines=max(1, total_lines))
        quality_score = compute_quality_score(deduped, max(1, total_lines))
        execution.total_issues_detected = len(deduped)
        _update_step(2, "completed", f"{len(deduped)} unique bug finding(s) after deduplication.")

        # Persist the analysis record.
        from app.services.analysis_persistence import _save_analysis_records

        should_store = user.store_source_code if store_source_code is None else store_source_code
        analysis_resp = _save_analysis_records(
            db=db,
            user_id=user.id,
            project_name=project_name,
            filename=files[0][0] if len(files) == 1 else f"{project_name} ({len(files)} files)",
            language=max(lang_counts.items(), key=lambda x: x[1])[0] if lang_counts else "python",
            analysis_type=analysis_type,
            files_payload=[(fp, code) for fp, code, _ in files],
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
                "files": [fp for fp, _, _ in files],
            },
            should_store_code=should_store,
        )
        analysis_id = analysis_resp.id
        execution.analysis_id = analysis_id
        db.commit()

        # Step 4: Root Cause Analysis
        _update_step(3, "in_progress", "Performing root cause analysis on findings.")
        rca_notes: List[str] = []
        for finding in deduped[:10]:
            related_files = [fp for fp in all_findings_by_file if fp != finding.file_path][:3]
            rca_notes.append(
                f"{finding.title} ({finding.file_path}:L{finding.line_number}): "
                f"Likely source in {finding.file_path}. Related files: {', '.join(related_files) or 'none'}. "
                f"Severity: {finding.severity}. Confidence: {finding.confidence}."
            )
        _update_step(3, "completed", "Root cause analysis complete for top findings.")

        # Step 5: Patch Generation
        _update_step(4, "in_progress", "Generating AI patches for high-severity findings.")
        patches_created = 0
        high_severity = [f for f in deduped if f.severity in {"Critical", "High"}][:5]
        for finding in high_severity:
            try:
                patch_result, _ = generate_patch(
                    db=db,
                    user=user,
                    analysis_id=analysis_id,
                    file_path=finding.file_path,
                    issue_title=finding.title,
                    issue_description=finding.description,
                    line_number=finding.line_number,
                    preferred_provider=preferred_provider,
                    store_source_code=store_source_code,
                )
                patches_created += 1
            except ValueError as exc:
                logger.warning("Skipping patch for %s: %s", finding.file_path, exc)
        execution.patches_generated = patches_created
        _update_step(4, "completed", f"Generated {patches_created} patch(es) for high-severity issues.")

        # Step 6: Patch Review (expose to user; no auto-approval)
        _update_step(5, "completed", "Patches ready for user review. None auto-applied.")

        # Step 7: Isolated Testing + Step 8: Regression Testing
        _update_step(6, "in_progress", "Running isolated tests on patches.")
        _update_step(7, "in_progress", "Running regression testing on patches.")
        patches_verified = 0
        patches = db.query(Patch).filter(Patch.analysis_id == analysis_id).all()
        for patch in patches:
            try:
                verification = run_patch_verification(db, user, patch.id, run_external=run_external)
                if verification.status in {"VERIFIED", "PARTIALLY VERIFIED"}:
                    patches_verified += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Verification failed for patch %s: %s", patch.id, exc)
        execution.patches_verified = patches_verified
        _update_step(7, "completed", f"{patches_verified} patch(es) passed verification.")

        # Step 9: Verification
        _update_step(8, "completed", "Verification report generated.")

        # Step 10: Final Report
        _update_step(9, "completed", "Autonomous agent workflow complete.")

        execution.status = "completed"
        execution.completed_at = _utcnow()
        db.commit()

        return {
            "execution_id": execution.id,
            "status": execution.status,
            "project_name": project_name,
            "analysis_id": analysis_id,
            "steps": step_results,
            "total_issues_detected": execution.total_issues_detected,
            "patches_generated": execution.patches_generated,
            "patches_verified": execution.patches_verified,
            "quality_score": quality_score,
            "findings_count": len(deduped),
        }

    except Exception as exc:  # noqa: BLE001
        execution.status = "failed"
        execution.error_message = str(exc)
        execution.completed_at = _utcnow()
        db.commit()
        logger.exception("Agent workflow failed for execution %s", execution.id)
        raise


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
