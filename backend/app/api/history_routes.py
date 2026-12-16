from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.analysis import Analysis
from app.models.user import User
from app.schemas.analysis import AnalysisDetailResponse
from app.schemas.history import HistoryItemResponse, HistoryListResponse
from app.services.analysis_persistence import analysis_to_detail_schema

router = APIRouter(prefix="/history", tags=["Analysis History"])


@router.get("", response_model=HistoryListResponse)
def list_history(
    search: Optional[str] = Query(default=None),
    language: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HistoryListResponse:
    query = db.query(Analysis).filter(Analysis.user_id == current_user.id)
    if search:
        like = f"%{search.strip()}%"
        query = query.filter((Analysis.filename.ilike(like)) | (Analysis.project_name.ilike(like)))
    if language and language.lower() != "all":
        query = query.filter(Analysis.language == language.lower())
    if severity and severity.lower() != "all":
        sev_lower = severity.lower()
        if sev_lower == "critical":
            query = query.filter(Analysis.critical_count > 0)
        elif sev_lower == "high":
            query = query.filter(Analysis.high_count > 0)
        elif sev_lower == "medium":
            query = query.filter(Analysis.medium_count > 0)
        elif sev_lower == "low":
            query = query.filter(Analysis.low_count > 0)
    if date_from:
        query = query.filter(Analysis.created_at >= date_from)
    if date_to:
        query = query.filter(Analysis.created_at <= date_to)

    items = query.order_by(Analysis.created_at.desc()).all()
    history_items = []
    for a in items:
        source_stored = any(cv.original_code_stored is not None for cv in a.code_versions)
        history_items.append(
            HistoryItemResponse(
                id=a.id,
                project_name=a.project_name,
                filename=a.filename,
                language=a.language,
                analysis_type=a.analysis_type,
                total_issues=a.total_issues,
                critical_count=a.critical_count,
                high_count=a.high_count,
                medium_count=a.medium_count,
                low_count=a.low_count,
                info_count=a.info_count,
                resolved_count=a.resolved_count,
                quality_score=a.quality_score,
                ml_risk_score=a.ml_risk_score,
                lines_analyzed=a.lines_analyzed,
                files_count=a.files_count,
                status=a.status,
                source_stored=source_stored,
                created_at=a.created_at,
            )
        )
    return HistoryListResponse(total=len(history_items), items=history_items)


@router.get("/{analysis_id}", response_model=AnalysisDetailResponse)
def get_history_detail(
    analysis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    analysis = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis record not found.")
    return analysis_to_detail_schema(analysis)


@router.delete("/{analysis_id}")
def delete_history_item(
    analysis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    analysis = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis record not found.")
    db.delete(analysis)
    db.commit()
    return {"message": f"Analysis #{analysis_id} deleted."}


@router.delete("")
def clear_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    items = db.query(Analysis).filter(Analysis.user_id == current_user.id).all()
    count = len(items)
    for item in items:
        db.delete(item)
    db.commit()
    return {"message": "Analysis history cleared.", "deleted_count": count}
