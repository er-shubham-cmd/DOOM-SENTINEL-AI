"""API routes for DOOM SENTINEL AI patch generation, coordinated patch sets, verification, and agent history."""

import json
import os
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.patch import AgentExecution
from app.models.user import User
from app.schemas.analysis import ProjectFileInput
from app.services.patch_service import (
    AGENT_STEPS,
    apply_patch,
    approve_patch,
    cancel_agent_execution,
    generate_patch,
    get_agent_execution,
    get_patch,
    get_verification,
    list_agent_executions,
    list_patches,
    list_verifications,
    regenerate_patch,
    rollback_patch,
    run_agent_workflow,
    run_agent_workflow_background,
    run_patch_verification,
)
from app.services.patch_set_service import (
    StalePatchError,
    apply_patch_set,
    approve_patch_set,
    generate_coordinated_patch_set,
    get_patch_set,
    list_patch_sets,
    rollback_patch_set,
    serialize_patch_set,
    verify_patch_set,
)
from app.services.sandbox_runner import get_sandbox_capabilities

router = APIRouter(prefix="/patches", tags=["Patch Generation & Verification"])


class PatchGenerateRequest(BaseModel):
    analysis_id: int
    file_path: str
    issue_title: Optional[str] = None
    issue_description: Optional[str] = None
    line_number: Optional[int] = None
    preferred_provider: Optional[str] = None
    store_source_code: Optional[bool] = None


class PatchApproveRequest(BaseModel):
    patch_id: int
    approve: bool


class PatchVerifyRequest(BaseModel):
    patch_id: int


class PatchActionRequest(BaseModel):
    patch_id: int


class PatchRegenerateRequest(BaseModel):
    patch_id: int
    feedback: Optional[str] = None
    preferred_provider: Optional[str] = None


class PatchSetFileChangeInput(BaseModel):
    file_path: str
    proposed_code: str
    change_reason: Optional[str] = None


class PatchSetGenerateRequest(BaseModel):
    analysis_id: int
    title: Optional[str] = None
    issue_description: Optional[str] = None
    target_files: Optional[List[str]] = None
    file_changes: Optional[List[PatchSetFileChangeInput]] = None
    preferred_provider: Optional[str] = None


class PatchSetApproveRequest(BaseModel):
    patch_set_id: int
    approve: bool


class PatchSetActionRequest(BaseModel):
    patch_set_id: int


class AgentWorkflowRequest(BaseModel):
    project_name: str = "Agent Run"
    analysis_id: Optional[int] = None
    files: List[ProjectFileInput] = Field(default_factory=list)
    analysis_type: str = "full"
    include_ai: bool = True
    preferred_provider: Optional[str] = None
    store_source_code: Optional[bool] = None
    async_mode: bool = False


class AgentCancelRequest(BaseModel):
    execution_id: int


def _safe_json_list(value: Optional[str]) -> List[int]:
    if not value:
        return []
    try:
        data = json.loads(value)
        return [int(x) for x in data if isinstance(x, (int, str)) and str(x).isdigit()]
    except (json.JSONDecodeError, ValueError):
        return []


def _serialize_execution(e: AgentExecution) -> dict:
    return {
        "id": e.id,
        "analysis_id": e.analysis_id,
        "project_name": e.project_name,
        "status": e.status,
        "current_step": e.current_step,
        "progress_percent": e.progress_percent,
        "step_details": e.step_details,
        "total_issues_detected": e.total_issues_detected,
        "patches_generated": e.patches_generated,
        "patches_verified": e.patches_verified,
        "error_message": e.error_message,
        "created_at": e.created_at.isoformat(),
        "completed_at": e.completed_at.isoformat() if e.completed_at else None,
    }


@router.get("/sandbox/status", response_model=dict)
def get_sandbox_status_endpoint(
    current_user: User = Depends(get_current_user),
):
    """Report actual sandbox isolation mode and OS/container limitations."""
    _ = current_user
    return get_sandbox_capabilities()


@router.post("/generate", response_model=dict)
def create_patch(
    payload: PatchGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate a single-file patch for a detected issue without modifying original files."""
    try:
        result, analysis = generate_patch(
            db=db,
            user=current_user,
            analysis_id=payload.analysis_id,
            file_path=payload.file_path,
            issue_title=payload.issue_title,
            issue_description=payload.issue_description,
            line_number=payload.line_number,
            preferred_provider=payload.preferred_provider,
            store_source_code=payload.store_source_code,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    patch = get_patch(db, current_user, result.patch_id)
    return {
        "patch_id": result.patch_id,
        "analysis_id": payload.analysis_id,
        "file_path": result.file_path,
        "title": result.title,
        "status": result.status,
        "diff_patch": result.diff_patch,
        "changed_lines": result.changed_lines,
        "explanation": patch.explanation if patch else None,
        "expected_improvement": patch.expected_improvement if patch else None,
        "provider_used": patch.provider_used if patch else "offline",
        "is_ai_generated": patch.is_ai_generated if patch else False,
        "is_approved": patch.is_approved if patch else False,
        "is_applied": patch.is_applied if patch else False,
        "analysis": analysis,
    }


@router.get("", response_model=List[dict], include_in_schema=False)
@router.get("/", response_model=List[dict])
def list_patches_endpoint(
    analysis_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    patches = list_patches(db, current_user, analysis_id=analysis_id)
    return [
        {
            "patch_id": p.id,
            "analysis_id": p.analysis_id,
            "file_path": p.file_path,
            "title": p.title,
            "description": p.description,
            "status": p.status,
            "is_approved": p.is_approved,
            "is_applied": p.is_applied,
            "is_ai_generated": p.is_ai_generated,
            "provider_used": p.provider_used,
            "created_at": p.created_at.isoformat(),
        }
        for p in patches
    ]


@router.post("/approve", response_model=dict)
def approve_patch_endpoint(
    payload: PatchApproveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    patch = approve_patch(db, current_user, payload.patch_id, payload.approve)
    if not patch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patch not found.")
    return {
        "patch_id": patch.id,
        "status": patch.status,
        "is_approved": patch.is_approved,
        "is_applied": patch.is_applied,
    }


@router.post("/apply", response_model=dict)
def apply_patch_endpoint(
    payload: PatchActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Apply an explicitly approved, non-failed patch."""
    try:
        patch = apply_patch(db, current_user, payload.patch_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {
        "patch_id": patch.id,
        "status": patch.status,
        "is_approved": patch.is_approved,
        "is_applied": patch.is_applied,
    }


@router.post("/rollback", response_model=dict)
def rollback_patch_endpoint(
    payload: PatchActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Roll back a patch, restore original source state, and verify restoration."""
    try:
        res = rollback_patch(db, current_user, payload.patch_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    patch = res["patch"]
    return {
        "patch_id": patch.id,
        "status": patch.status,
        "is_approved": patch.is_approved,
        "is_applied": patch.is_applied,
        "rollback_verified": res["rollback_verified"],
        "restored_hash": res["restored_hash"],
    }


@router.post("/regenerate", response_model=dict)
def regenerate_patch_endpoint(
    payload: PatchRegenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reject a patch and regenerate a new candidate incorporating optional user feedback."""
    try:
        result, _ = regenerate_patch(
            db=db,
            user=current_user,
            patch_id=payload.patch_id,
            feedback=payload.feedback,
            preferred_provider=payload.preferred_provider,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    patch = get_patch(db, current_user, result.patch_id)
    return {
        "patch_id": result.patch_id,
        "analysis_id": patch.analysis_id if patch else None,
        "file_path": result.file_path,
        "title": result.title,
        "status": result.status,
        "diff_patch": result.diff_patch,
        "changed_lines": result.changed_lines,
        "explanation": patch.explanation if patch else None,
        "expected_improvement": patch.expected_improvement if patch else None,
        "provider_used": patch.provider_used if patch else "offline",
        "is_ai_generated": patch.is_ai_generated if patch else False,
        "is_approved": patch.is_approved if patch else False,
        "is_applied": patch.is_applied if patch else False,
    }


@router.post("/verify", response_model=dict)
def verify_patch_endpoint(
    payload: PatchVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run explicit sandbox & static verification on a single-file patch."""
    try:
        result = run_patch_verification(db, current_user, payload.patch_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {
        "verification_id": result.verification_id,
        "patch_id": result.patch_id,
        "status": result.status,
        "syntax_valid": result.syntax_valid,
        "previous_issue_count": result.previous_issue_count,
        "new_issue_count": result.new_issue_count,
        "resolved_issues": result.resolved_issues,
        "remaining_issues": result.remaining_issues,
        "regression_detected": result.regression_detected,
        "summary": result.summary,
    }


@router.get("/verifications", response_model=List[dict])
def list_verifications_endpoint(
    patch_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verifications = list_verifications(db, current_user, patch_id=patch_id)
    return [
        {
            "verification_id": v.id,
            "patch_id": v.patch_id,
            "status": v.status,
            "syntax_valid": v.syntax_valid,
            "previous_issue_count": v.previous_issue_count,
            "new_issue_count": v.new_issue_count,
            "resolved_issues": v.resolved_issues,
            "remaining_issues": v.remaining_issues,
            "regression_detected": v.regression_detected,
            "summary": v.summary,
            "created_at": v.created_at.isoformat(),
        }
        for v in verifications
    ]


@router.get("/verifications/{verification_id}", response_model=dict)
def get_verification_endpoint(
    verification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verification = get_verification(db, current_user, verification_id)
    if not verification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification not found.")
    return {
        "verification_id": verification.id,
        "patch_id": verification.patch_id,
        "status": verification.status,
        "syntax_valid": verification.syntax_valid,
        "previous_issue_count": verification.previous_issue_count,
        "new_issue_count": verification.new_issue_count,
        "resolved_issues": verification.resolved_issues,
        "remaining_issues": verification.remaining_issues,
        "regression_detected": verification.regression_detected,
        "summary": verification.summary,
        "created_at": verification.created_at.isoformat(),
    }


# --- Coordinated Multi-File Patch Sets ---


@router.post("/sets/generate", response_model=dict)
def create_patch_set_endpoint(
    payload: PatchSetGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        changes = (
            [
                {
                    "file_path": c.file_path,
                    "proposed_code": c.proposed_code,
                    "change_reason": c.change_reason or "Coordinated modification",
                }
                for c in payload.file_changes
            ]
            if payload.file_changes
            else None
        )
        ps = generate_coordinated_patch_set(
            db=db,
            user=current_user,
            analysis_id=payload.analysis_id,
            title=payload.title,
            issue_description=payload.issue_description,
            target_files=payload.target_files,
            file_changes=changes,
            preferred_provider=payload.preferred_provider,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_patch_set(ps, include_files=True)


@router.get("/sets", response_model=List[dict])
def list_patch_sets_endpoint(
    analysis_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_patch_sets(db, current_user, analysis_id=analysis_id)
    return [serialize_patch_set(ps, include_files=False) for ps in rows]


@router.get("/sets/{patch_set_id}", response_model=dict)
def get_patch_set_endpoint(
    patch_set_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ps = get_patch_set(db, current_user, patch_set_id)
    if not ps:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patch set not found.")
    return serialize_patch_set(ps, include_files=True)


@router.post("/sets/verify", response_model=dict)
def verify_patch_set_endpoint(
    payload: PatchSetActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ps = verify_patch_set(db, current_user, payload.patch_set_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_patch_set(ps, include_files=True)


@router.post("/sets/approve", response_model=dict)
def approve_patch_set_endpoint(
    payload: PatchSetApproveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ps = approve_patch_set(db, current_user, payload.patch_set_id, payload.approve)
    if not ps:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patch set not found.")
    return serialize_patch_set(ps, include_files=False)


@router.post("/sets/apply", response_model=dict)
def apply_patch_set_endpoint(
    payload: PatchSetActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ps = apply_patch_set(db, current_user, payload.patch_set_id)
    except StalePatchError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_patch_set(ps, include_files=True)


@router.post("/sets/rollback", response_model=dict)
def rollback_patch_set_endpoint(
    payload: PatchSetActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ps = rollback_patch_set(db, current_user, payload.patch_set_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return serialize_patch_set(ps, include_files=True)


# --- Autonomous Agent Workflow ---


@router.post("/agent/run", response_model=dict)
def run_agent_workflow_endpoint(
    payload: AgentWorkflowRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start the autonomous agent workflow using either uploaded files or an existing analysis_id."""
    if not payload.files and payload.analysis_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either 'files' or an existing 'analysis_id' for the agent workflow.",
        )
    files = [(f.file_path, f.code, f.language or "auto") for f in payload.files] if payload.files else None

    if payload.analysis_id is not None:
        active_dup = (
            db.query(AgentExecution)
            .filter(
                AgentExecution.user_id == current_user.id,
                AgentExecution.analysis_id == payload.analysis_id,
                AgentExecution.status == "running",
            )
            .first()
        )
        if active_dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An autonomous agent execution (#{active_dup.id}) is already running for this repository.",
            )

    if payload.async_mode and not os.environ.get("VERCEL"):
        execution = AgentExecution(
            user_id=current_user.id,
            analysis_id=payload.analysis_id,
            project_name=payload.project_name,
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
        background_tasks.add_task(
            run_agent_workflow_background,
            execution.id,
            current_user.id,
            payload.project_name,
            files,
            payload.analysis_id,
            payload.analysis_type,
            payload.include_ai,
            payload.preferred_provider,
            payload.store_source_code,
        )
        return {
            "execution_id": execution.id,
            "status": execution.status,
            "project_name": execution.project_name,
            "analysis_id": execution.analysis_id,
            "current_step": execution.current_step,
            "progress_percent": execution.progress_percent,
        }

    try:
        return run_agent_workflow(
            db=db,
            user=current_user,
            project_name=payload.project_name,
            files=files,
            analysis_id=payload.analysis_id,
            analysis_type=payload.analysis_type,
            include_ai=payload.include_ai,
            preferred_provider=payload.preferred_provider,
            store_source_code=payload.store_source_code,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/agent/cancel", response_model=dict)
def cancel_agent_execution_endpoint(
    payload: AgentCancelRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    execution = cancel_agent_execution(db, current_user, payload.execution_id)
    if not execution:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent execution not found.")
    return _serialize_execution(execution)


@router.get("/agent/history", response_model=List[dict])
def list_agent_executions_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    executions = list_agent_executions(db, current_user)
    return [_serialize_execution(e) for e in executions]


@router.get("/agent/history/{execution_id}", response_model=dict)
def get_agent_execution_endpoint(
    execution_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    execution = get_agent_execution(db, current_user, execution_id)
    if not execution:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent execution not found.")
    return _serialize_execution(execution)


@router.get("/{patch_id:int}", response_model=dict)
def get_patch_endpoint(
    patch_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    patch = get_patch(db, current_user, patch_id)
    if not patch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patch not found.")
    return {
        "patch_id": patch.id,
        "analysis_id": patch.analysis_id,
        "file_path": patch.file_path,
        "title": patch.title,
        "description": patch.description,
        "original_code": patch.original_code,
        "suggested_code": patch.suggested_code,
        "diff_patch": patch.diff_patch,
        "changed_lines": _safe_json_list(patch.changed_lines),
        "explanation": patch.explanation,
        "expected_improvement": patch.expected_improvement,
        "provider_used": patch.provider_used,
        "is_ai_generated": patch.is_ai_generated,
        "status": patch.status,
        "is_approved": patch.is_approved,
        "is_applied": patch.is_applied,
        "created_at": patch.created_at.isoformat(),
    }
