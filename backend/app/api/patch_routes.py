"""API routes for DOOM SENTINEL AI patch generation, verification, and agent history."""

import json
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.patch import AgentExecution, Patch, PatchVerification
from app.models.user import User
from app.schemas.analysis import ProjectFileInput
from app.services.patch_service import (
    approve_patch,
    generate_patch,
    get_agent_execution,
    get_patch,
    get_verification,
    list_agent_executions,
    list_patches,
    list_verifications,
    run_agent_workflow,
    run_patch_verification,
)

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


class AgentWorkflowRequest(BaseModel):
    project_name: str = "Agent Run"
    files: List[ProjectFileInput] = Field(default_factory=list)
    analysis_type: str = "full"
    include_ai: bool = True
    preferred_provider: Optional[str] = None
    store_source_code: Optional[bool] = None


class AgentWorkflowResponse(BaseModel):
    execution_id: int
    status: str
    project_name: str
    analysis_id: Optional[int]
    steps: List[dict]
    total_issues_detected: int
    patches_generated: int
    patches_verified: int
    quality_score: float
    findings_count: int


def _safe_json_list(value: Optional[str]) -> List[int]:
    if not value:
        return []
    try:
        data = json.loads(value)
        return [int(x) for x in data if isinstance(x, (int, str)) and str(x).isdigit()]
    except (json.JSONDecodeError, ValueError):
        return []


@router.post("/generate", response_model=dict)
def create_patch(
    payload: PatchGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate a patch for a detected issue without modifying original files."""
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
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    patch = get_patch(db, current_user, result.patch_id)
    return {
        "patch_id": result.patch_id,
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


@router.get("/{patch_id}", response_model=dict)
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


@router.post("/verify", response_model=dict)
def verify_patch_endpoint(
    payload: PatchVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run explicit verification on a patch: VERIFIED / FAILED / PARTIALLY VERIFIED / NOT VERIFIED."""
    try:
        result = run_patch_verification(db, current_user, payload.patch_id)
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


@router.post("/agent/run", response_model=dict)
def run_agent_workflow_endpoint(
    payload: AgentWorkflowRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start the autonomous agent workflow (repository → patches → verification → report)."""
    if not payload.files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file is required for agent workflow.",
        )
    files = [(f.file_path, f.code, f.language or "auto") for f in payload.files]
    try:
        result = run_agent_workflow(
            db=db,
            user=current_user,
            project_name=payload.project_name,
            files=files,
            analysis_type=payload.analysis_type,
            include_ai=payload.include_ai,
            preferred_provider=payload.preferred_provider,
            store_source_code=payload.store_source_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return result


@router.get("/agent/history", response_model=List[dict])
def list_agent_executions_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    executions = list_agent_executions(db, current_user)
    return [
        {
            "id": e.id,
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
        for e in executions
    ]


@router.get("/agent/history/{execution_id}", response_model=dict)
def get_agent_execution_endpoint(
    execution_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    execution = get_agent_execution(db, current_user, execution_id)
    if not execution:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent execution not found.")
    return {
        "id": execution.id,
        "project_name": execution.project_name,
        "status": execution.status,
        "current_step": execution.current_step,
        "progress_percent": execution.progress_percent,
        "step_details": execution.step_details,
        "total_issues_detected": execution.total_issues_detected,
        "patches_generated": execution.patches_generated,
        "patches_verified": execution.patches_verified,
        "error_message": execution.error_message,
        "created_at": execution.created_at.isoformat(),
        "completed_at": execution.completed_at.isoformat() if execution.completed_at else None,
    }
