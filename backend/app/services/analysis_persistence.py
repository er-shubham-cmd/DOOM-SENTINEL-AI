import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.ai.service import convert_suspicions_to_findings, run_ai_contextual_review
from app.analyzers.base import Finding, compute_quality_score, deduplicate_findings
from app.analyzers.pipeline import PipelineResult, analyze_single_file
from app.analyzers.repo_intelligence import analyze_repository_intelligence
from app.models.analysis import Analysis
from app.models.code_version import CodeVersion
from app.models.issue import Issue
from app.models.user import User
from app.schemas.analysis import AnalysisDetailResponse, CodeVersionResponse, IssueResponse


def _hash_reference(code: str) -> str:
    digest = hashlib.sha256(code.encode("utf-8", errors="replace")).hexdigest()[:24]
    return f"sha256:{digest}"


def persist_single_analysis(
    db: Session,
    user: User,
    code: str,
    filename: str,
    language: str,
    project_name: str,
    analysis_type: str,
    include_ai: bool,
    store_source_override: Optional[bool],
    run_external: bool = True,
) -> AnalysisDetailResponse:
    # Step 1: deterministic static + ML pass
    initial = analyze_single_file(
        code=code,
        filename=filename,
        language=language,
        analysis_type=analysis_type,
        run_external=run_external,
    )

    ai_findings: List[Finding] = []
    ai_provider_used = "offline"
    ai_notes: List[str] = []

    if include_ai:
        ai_res = run_ai_contextual_review(
            code=code,
            language=initial.language,
            filename=filename,
            static_findings=initial.findings,
            preferred_provider=user.preferred_ai_provider,
            rate_key=f"user:{user.id}",
        )
        ai_provider_used = ai_res.provider_used
        if ai_res.summary:
            ai_notes.append(ai_res.summary)
        if ai_res.suspicions:
            ai_findings = convert_suspicions_to_findings(ai_res.suspicions, code, filename)

    final_res: PipelineResult = (
        analyze_single_file(
            code=code,
            filename=filename,
            language=initial.language,
            analysis_type=analysis_type,
            ai_findings=ai_findings,
            ai_provider_used=ai_provider_used,
            ai_notes=ai_notes,
            run_external=run_external,
        )
        if ai_findings
        else PipelineResult(
            language=initial.language,
            findings=initial.findings,
            tools_used=initial.tools_used,
            syntax_valid=initial.syntax_valid,
            quality_score=initial.quality_score,
            ml_risk_score=initial.ml_risk_score,
            ml_risk_label=initial.ml_risk_label,
            ml_signals=initial.ml_signals,
            lines_analyzed=initial.lines_analyzed,
            ai_provider_used=ai_provider_used,
            ai_notes=ai_notes,
        )
    )

    should_store = user.store_source_code if store_source_override is None else store_source_override
    return _save_analysis_records(
        db=db,
        user_id=user.id,
        project_name=project_name,
        filename=filename,
        language=final_res.language,
        analysis_type=analysis_type,
        files_payload=[(filename, code)],
        findings=final_res.findings,
        quality_score=final_res.quality_score,
        ml_risk_score=final_res.ml_risk_score,
        lines_analyzed=final_res.lines_analyzed,
        summary={
            "tools_used": final_res.tools_used,
            "syntax_valid": final_res.syntax_valid,
            "ml_risk_label": final_res.ml_risk_label,
            "ml_signals": final_res.ml_signals,
            "ai_provider_used": final_res.ai_provider_used,
            "ai_notes": final_res.ai_notes,
        },
        should_store_code=should_store,
    )


def persist_project_analysis(
    db: Session,
    user: User,
    project_name: str,
    files: List[Tuple[str, str, str]],  # [(file_path, code, lang)]
    analysis_type: str,
    include_ai: bool,
    store_source_override: Optional[bool],
    skipped_notes: Optional[List[str]] = None,
    run_external: bool = True,
) -> AnalysisDetailResponse:
    all_findings: List[Finding] = []
    all_tools: set[str] = set()
    total_lines = 0
    ml_scores: List[float] = []
    all_signals: List[str] = []
    lang_counts: Dict[str, int] = {}
    syntax_all_valid = True
    ai_notes: List[str] = list(skipped_notes or [])
    ai_provider_used = "offline"

    for file_path, code, lang in files:
        res = analyze_single_file(
            code=code,
            filename=file_path,
            language=lang,
            analysis_type=analysis_type,
            run_external=run_external,
        )
        if include_ai and len(files) <= 5:
            ai_res = run_ai_contextual_review(
                code=code,
                language=res.language,
                filename=file_path,
                static_findings=res.findings,
                preferred_provider=user.preferred_ai_provider,
                rate_key=f"user:{user.id}",
            )
            ai_provider_used = ai_res.provider_used
            if ai_res.suspicions:
                ai_findings = convert_suspicions_to_findings(ai_res.suspicions, code, file_path)
                res.findings = deduplicate_findings(res.findings + ai_findings, res.lines_analyzed)

        all_findings.extend(res.findings)
        all_tools.update(res.tools_used)
        total_lines += res.lines_analyzed
        ml_scores.append(res.ml_risk_score)
        all_signals.extend(res.ml_signals)
        lang_counts[res.language] = lang_counts.get(res.language, 0) + 1
        if not res.syntax_valid:
            syntax_all_valid = False

    # Cross-file project insight: detect files with identical content or duplicate definitions
    seen_hashes: Dict[str, str] = {}
    for file_path, code, _ in files:
        h = _hash_reference(code)
        if h in seen_hashes:
            all_findings.append(
                Finding(
                    file_path=file_path,
                    category="Code Duplication",
                    severity="Low",
                    title=f"Duplicate file content matches '{seen_hashes[h]}'",
                    description=f"'{file_path}' has identical content to '{seen_hashes[h]}'.",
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
            seen_hashes[h] = file_path

    # Cross-file repository intelligence (dependency graph, broken imports, circular deps)
    repo_intel = analyze_repository_intelligence(files)
    if repo_intel.cross_file_findings:
        all_findings = deduplicate_findings(
            all_findings + repo_intel.cross_file_findings,
            total_lines=max(1, total_lines),
        )
        all_tools.add("repo_intelligence")

    primary_lang = max(lang_counts.items(), key=lambda x: x[1])[0] if lang_counts else "python"
    quality_score = compute_quality_score(all_findings, max(1, total_lines))
    avg_ml = round(sum(ml_scores) / len(ml_scores), 1) if ml_scores else 0.0
    should_store = user.store_source_code if store_source_override is None else store_source_override

    return _save_analysis_records(
        db=db,
        user_id=user.id,
        project_name=project_name,
        filename=files[0][0] if len(files) == 1 else f"{project_name} ({len(files)} files)",
        language=primary_lang,
        analysis_type=analysis_type,
        files_payload=[(fp, code) for fp, code, _ in files],
        findings=all_findings,
        quality_score=quality_score,
        ml_risk_score=avg_ml,
        lines_analyzed=total_lines,
        summary={
            "tools_used": sorted(all_tools),
            "syntax_valid": syntax_all_valid,
            "languages": lang_counts,
            "ml_signals": list(dict.fromkeys(all_signals))[:6],
            "ai_provider_used": ai_provider_used,
            "ai_notes": ai_notes,
            "files": [fp for fp, _, _ in files],
            "frameworks": repo_intel.frameworks,
            "test_files": repo_intel.test_files,
            "entry_points": repo_intel.entry_points,
            "dependency_graph": repo_intel.dependency_graph,
            "language_execution_support": repo_intel.language_execution_support,
        },
        should_store_code=should_store,
    )


def _save_analysis_records(
    db: Session,
    user_id: int,
    project_name: str,
    filename: str,
    language: str,
    analysis_type: str,
    files_payload: List[Tuple[str, str]],
    findings: List[Finding],
    quality_score: float,
    ml_risk_score: float,
    lines_analyzed: int,
    summary: Dict[str, Any],
    should_store_code: bool,
) -> AnalysisDetailResponse:
    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0, "Informational": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1

    analysis = Analysis(
        user_id=user_id,
        project_name=project_name,
        filename=filename,
        language=language,
        analysis_type=analysis_type,
        total_issues=len(findings),
        critical_count=counts["Critical"],
        high_count=counts["High"],
        medium_count=counts["Medium"],
        low_count=counts["Low"],
        info_count=counts["Informational"],
        resolved_count=0,
        quality_score=quality_score,
        ml_risk_score=ml_risk_score,
        lines_analyzed=lines_analyzed,
        files_count=len(files_payload),
        status="completed",
        summary_json=json.dumps(summary),
    )
    db.add(analysis)
    db.flush()

    for f in findings:
        db.add(
            Issue(
                analysis_id=analysis.id,
                file_path=f.file_path,
                category=f.category,
                severity=f.severity,
                title=f.title[:255],
                description=f.description,
                why_it_matters=f.why_it_matters,
                line_number=f.line_number,
                end_line_number=f.end_line_number,
                code_snippet=f.code_snippet,
                confidence=f.confidence,
                detection_source=f.detection_source,
                rule_id=f.rule_id,
                suggested_fix=f.suggested_fix,
                is_resolved=False,
            )
        )

    for file_path, code in files_payload:
        db.add(
            CodeVersion(
                analysis_id=analysis.id,
                file_path=file_path,
                original_code_reference=_hash_reference(code),
                original_code_stored=code if should_store_code else None,
            )
        )

    db.commit()
    db.refresh(analysis)
    return analysis_to_detail_schema(analysis)


def analysis_to_detail_schema(analysis: Analysis) -> AnalysisDetailResponse:
    summary_dict: Dict[str, Any] = {}
    if analysis.summary_json:
        try:
            summary_dict = json.loads(analysis.summary_json)
        except json.JSONDecodeError:
            summary_dict = {}

    return AnalysisDetailResponse(
        id=analysis.id,
        project_name=analysis.project_name,
        filename=analysis.filename,
        language=analysis.language,
        analysis_type=analysis.analysis_type,
        total_issues=analysis.total_issues,
        critical_count=analysis.critical_count,
        high_count=analysis.high_count,
        medium_count=analysis.medium_count,
        low_count=analysis.low_count,
        info_count=analysis.info_count,
        resolved_count=analysis.resolved_count,
        quality_score=analysis.quality_score,
        ml_risk_score=analysis.ml_risk_score,
        lines_analyzed=analysis.lines_analyzed,
        files_count=analysis.files_count,
        status=analysis.status,
        created_at=analysis.created_at,
        issues=[IssueResponse.model_validate(i) for i in analysis.issues],
        code_versions=[CodeVersionResponse.model_validate(cv) for cv in analysis.code_versions],
        summary=summary_dict,
    )
