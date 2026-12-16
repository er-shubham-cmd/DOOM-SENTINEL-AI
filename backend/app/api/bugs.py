from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.analysis import Analysis
from app.models.issue import Issue
from app.models.user import User
from app.schemas.analysis import (
    AnalysisDetailResponse,
    AnalyzeCodeRequest,
    IssueResolveRequest,
    IssueResponse,
)
from app.services.analysis_persistence import persist_single_analysis

router = APIRouter(prefix="/bugs", tags=["Bug Detection"])


@router.post("/detect", response_model=AnalysisDetailResponse)
def detect_bugs(
    payload: AnalyzeCodeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    return persist_single_analysis(
        db=db,
        user=current_user,
        code=payload.code,
        filename=payload.filename,
        language=payload.language,
        project_name=payload.project_name,
        analysis_type="bugs",
        include_ai=payload.include_ai,
        store_source_override=payload.store_source_code,
    )


@router.get("/{analysis_id}", response_model=List[IssueResponse])
def get_bugs_for_analysis(
    analysis_id: int,
    severity: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[IssueResponse]:
    analysis = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    query = db.query(Issue).filter(Issue.analysis_id == analysis_id)
    if severity:
        query = query.filter(Issue.severity == severity)
    if category:
        query = query.filter(Issue.category == category)

    return [IssueResponse.model_validate(item) for item in query.all()]


@router.patch("/issues/{issue_id}/resolve", response_model=IssueResponse)
def set_issue_resolved(
    issue_id: int,
    payload: IssueResolveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IssueResponse:
    issue = (
        db.query(Issue)
        .join(Analysis, Analysis.id == Issue.analysis_id)
        .filter(Issue.id == issue_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found.")

    issue.is_resolved = payload.is_resolved
    db.flush()

    resolved_count = (
        db.query(Issue)
        .filter(Issue.analysis_id == issue.analysis_id, Issue.is_resolved.is_(True))
        .count()
    )
    analysis = db.query(Analysis).filter(Analysis.id == issue.analysis_id).first()
    if analysis:
        analysis.resolved_count = resolved_count

    db.commit()
    db.refresh(issue)
    return IssueResponse.model_validate(issue)
