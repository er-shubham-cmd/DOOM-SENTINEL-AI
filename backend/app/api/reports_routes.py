from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.analysis import Analysis
from app.models.user import User
from app.schemas.report import ReportResponse
from app.services.report_service import build_report_payload, generate_report_file

router = APIRouter(prefix="/reports", tags=["Analysis Reports"])


@router.get("/{analysis_id}", response_model=ReportResponse)
def get_report(
    analysis_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportResponse:
    analysis = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")
    return ReportResponse(**build_report_payload(analysis))


@router.get("/{analysis_id}/download")
def download_report(
    analysis_id: int,
    format: str = Query(default="pdf", pattern=r"^(pdf|json)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    out_path = generate_report_file(db, analysis, fmt=format)
    media_type = "application/pdf" if format == "pdf" else "application/json"
    return FileResponse(
        path=str(out_path),
        media_type=media_type,
        filename=f"ai-code-guardian-report-{analysis.id}.{format}",
    )
