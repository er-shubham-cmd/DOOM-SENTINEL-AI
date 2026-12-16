from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.service import compute_changed_lines, explain_code, generate_fix, optimize_code
from app.analyzers.base import normalize_language
from app.analyzers.pipeline import analyze_single_file
from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.analysis import Analysis
from app.models.code_version import CodeVersion
from app.models.user import User
from app.schemas.ai import (
    ExplainCodeRequest,
    ExplainCodeResponse,
    FixCodeRequest,
    FixCodeResponse,
    FixValidationResult,
    OptimizeCodeRequest,
    OptimizeCodeResponse,
)

router = APIRouter(prefix="/ai", tags=["AI Assistant"])


def _validate_modified_code(
    original_code: str,
    modified_code: str,
    filename: str,
    language: str,
) -> FixValidationResult:
    before = analyze_single_file(code=original_code, filename=filename, language=language, run_external=True)
    after = analyze_single_file(code=modified_code, filename=filename, language=language, run_external=True)
    prev_cnt = len(before.findings)
    new_cnt = len(after.findings)
    resolved = max(0, prev_cnt - new_cnt)
    changed_anything = original_code.strip() != modified_code.strip()
    passed = after.syntax_valid and changed_anything and (new_cnt <= prev_cnt)

    if not after.syntax_valid:
        summary = "Validation failed: suggested code contains syntax or compilation errors."
    elif not changed_anything:
        summary = "No edits applied; original diagnostics remain unchanged."
    elif resolved > 0:
        summary = (
            f"Validation passed: syntax valid; static findings reduced from {prev_cnt} to {new_cnt} "
            f"({resolved} resolved)."
        )
    elif new_cnt == prev_cnt:
        summary = f"Syntax valid; static finding count remains {new_cnt} (verify behavioral logic before accepting)."
    else:
        summary = f"Warning: static findings increased from {prev_cnt} to {new_cnt}; review diff carefully."

    return FixValidationResult(
        passed=passed,
        previous_issue_count=prev_cnt,
        new_issue_count=new_cnt,
        resolved_issues=resolved,
        remaining_issues=new_cnt,
        syntax_valid=after.syntax_valid,
        checks_run=after.tools_used,
        summary=summary,
    )


@router.post("/explain", response_model=ExplainCodeResponse)
def ai_explain(
    payload: ExplainCodeRequest,
    current_user: User = Depends(get_current_user),
) -> ExplainCodeResponse:
    lang = normalize_language(payload.language, code=payload.code)
    result = explain_code(
        code=payload.code,
        language=lang,
        question=payload.question,
        selected_block=payload.selected_block,
        include_bengali=payload.include_bengali,
        preferred_provider=current_user.preferred_ai_provider,
        rate_key=f"user:{current_user.id}",
    )
    return ExplainCodeResponse(
        language=lang,
        question=payload.question,
        provider_used=result.provider_used,
        is_ai_generated=result.is_ai_generated,
        simple_english=result.simple_english,
        detailed_technical=result.detailed_technical,
        bengali_explanation=result.bengali_explanation,
        edge_cases=result.edge_cases,
        efficiency_notes=result.efficiency_notes,
        improvement_tips=result.improvement_tips,
    )


@router.post("/fix", response_model=FixCodeResponse)
def ai_fix(
    payload: FixCodeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FixCodeResponse:
    lang = normalize_language(payload.language, payload.filename, payload.code)
    fix_res = generate_fix(
        code=payload.code,
        language=lang,
        issue_title=payload.issue_title,
        issue_description=payload.issue_description,
        line_number=payload.line_number,
        preferred_provider=current_user.preferred_ai_provider,
        rate_key=f"user:{current_user.id}",
    )
    validation = _validate_modified_code(payload.code, fix_res.suggested_code, payload.filename, lang)
    changed_lines = compute_changed_lines(payload.code, fix_res.suggested_code)

    if payload.analysis_id is not None:
        analysis = (
            db.query(Analysis)
            .filter(Analysis.id == payload.analysis_id, Analysis.user_id == current_user.id)
            .first()
        )
        if analysis:
            cv = (
                db.query(CodeVersion)
                .filter(CodeVersion.analysis_id == analysis.id)
                .first()
            )
            if cv:
                cv.suggested_code = fix_res.suggested_code
                cv.validation_status = "passed" if validation.passed else "needs_review"
                cv.validation_summary = validation.summary
                db.commit()

    return FixCodeResponse(
        language=lang,
        provider_used=fix_res.provider_used,
        is_ai_generated=fix_res.is_ai_generated,
        original_code=payload.code,
        suggested_code=fix_res.suggested_code,
        changed_lines=changed_lines,
        total_changed_lines=len(changed_lines),
        explanation=fix_res.explanation,
        expected_improvement=fix_res.expected_improvement,
        validation=validation,
    )


@router.post("/optimize", response_model=OptimizeCodeResponse)
def ai_optimize(
    payload: OptimizeCodeRequest,
    current_user: User = Depends(get_current_user),
) -> OptimizeCodeResponse:
    lang = normalize_language(payload.language, payload.filename, payload.code)
    opt_res = optimize_code(
        code=payload.code,
        language=lang,
        preferred_provider=current_user.preferred_ai_provider,
        rate_key=f"user:{current_user.id}",
    )
    validation = _validate_modified_code(payload.code, opt_res.optimized_code, payload.filename, lang)
    changed_lines = compute_changed_lines(payload.code, opt_res.optimized_code)

    return OptimizeCodeResponse(
        language=lang,
        provider_used=opt_res.provider_used,
        is_ai_generated=opt_res.is_ai_generated,
        original_code=payload.code,
        optimized_code=opt_res.optimized_code,
        changed_lines=changed_lines,
        explanation=opt_res.explanation,
        complexity_before=opt_res.complexity_before,
        complexity_after=opt_res.complexity_after,
        trade_offs=opt_res.trade_offs,
        validation=validation,
    )
