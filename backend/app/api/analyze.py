import os
from pathlib import Path
from typing import List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.providers import get_supported_provider_names, resolve_active_provider
from app.analyzers.base import normalize_language, validate_text_payload
from app.analyzers.pipeline import get_language_capabilities
from app.core.config import settings
from app.core.deps import get_current_user
from app.database.session import SessionLocal, get_db
from app.models.user import User
from app.schemas.analysis import (
    AnalysisDetailResponse,
    AnalyzeCodeRequest,
    AnalyzeProjectRequest,
    CapabilitiesResponse,
    JobStatusResponse,
)
from app.security.archive import extract_safe_zip_sources
from app.services.analysis_persistence import persist_project_analysis, persist_single_analysis
from app.services.git_ingestion import ingest_git_repository, list_git_ingestions
from app.services.job_manager import job_registry

router = APIRouter(tags=["Code Analysis"])


class GitAnalyzeRequest(BaseModel):
    repo_url: str
    branch: Optional[str] = None
    analysis_type: str = "full"
    include_ai: bool = True
    store_source_code: Optional[bool] = None


@router.get("/capabilities", response_model=CapabilitiesResponse)
def get_capabilities() -> CapabilitiesResponse:
    active = resolve_active_provider()
    return CapabilitiesResponse(
        ai_provider_active=active.name if active else "offline",
        ai_provider_configured=active is not None,
        supported_providers=get_supported_provider_names(),
        languages=get_language_capabilities(),
        max_file_size_bytes=settings.MAX_FILE_SIZE_BYTES,
        max_zip_size_bytes=settings.MAX_ZIP_SIZE_BYTES,
        max_project_files=settings.MAX_PROJECT_FILES,
    )


@router.post("/analyze", response_model=AnalysisDetailResponse)
def analyze_code(
    payload: AnalyzeCodeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    if len(payload.code.encode("utf-8")) > settings.MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Code input exceeds {settings.MAX_FILE_SIZE_BYTES // 1024} KB limit.",
        )
    return persist_single_analysis(
        db=db,
        user=current_user,
        code=payload.code,
        filename=payload.filename,
        language=payload.language,
        project_name=payload.project_name,
        analysis_type=payload.analysis_type,
        include_ai=payload.include_ai,
        store_source_override=payload.store_source_code,
    )


@router.post("/analyze/upload", response_model=AnalysisDetailResponse)
async def analyze_uploaded_file(
    file: UploadFile = File(...),
    language: str = Form("auto"),
    project_name: str = Form("Uploaded File Analysis"),
    analysis_type: str = Form("full"),
    include_ai: bool = Form(True),
    store_source_code: Optional[bool] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    raw_bytes = await file.read(settings.MAX_FILE_SIZE_BYTES + 1)
    filename = Path(file.filename or "uploaded.py").name
    try:
        text, detected_lang = validate_text_payload(raw_bytes, filename, settings.MAX_FILE_SIZE_BYTES)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    chosen_lang = detected_lang if language == "auto" else normalize_language(language, filename, text)
    return persist_single_analysis(
        db=db,
        user=current_user,
        code=text,
        filename=filename,
        language=chosen_lang,
        project_name=project_name,
        analysis_type=analysis_type,
        include_ai=include_ai,
        store_source_override=store_source_code,
    )


def _run_background_project_job(
    job_id: str,
    user_id: int,
    project_name: str,
    files: List[Tuple[str, str, str]],
    analysis_type: str,
    include_ai: bool,
    store_source_override: Optional[bool],
    skipped_notes: List[str],
) -> None:
    db = SessionLocal()
    try:
        job_registry.update(job_id, "running")
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            job_registry.update(job_id, "failed", error="User no longer exists")
            return
        res = persist_project_analysis(
            db=db,
            user=user,
            project_name=project_name,
            files=files,
            analysis_type=analysis_type,
            include_ai=include_ai,
            store_source_override=store_source_override,
            skipped_notes=skipped_notes,
        )
        job_registry.update(job_id, "completed", analysis_id=res.id)
    except Exception as exc:
        job_registry.update(job_id, "failed", error=str(exc))
    finally:
        db.close()


@router.post("/analyze/project")
async def analyze_project(
    background_tasks: BackgroundTasks,
    files: Optional[List[UploadFile]] = File(default=None),
    archive: Optional[UploadFile] = File(default=None),
    project_name: str = Form("Multi-File Project"),
    analysis_type: str = Form("full"),
    include_ai: bool = Form(True),
    store_source_code: Optional[bool] = Form(None),
    async_mode: bool = Form(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validated_files: List[Tuple[str, str, str]] = []
    skipped_notes: List[str] = []

    if archive is not None:
        zip_bytes = await archive.read(settings.MAX_ZIP_SIZE_BYTES + 1)
        try:
            validated_files, skipped_notes = extract_safe_zip_sources(zip_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    elif files:
        if len(files) > settings.MAX_PROJECT_FILES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"At most {settings.MAX_PROJECT_FILES} files may be analyzed per project request.",
            )
        for upload in files:
            raw = await upload.read(settings.MAX_FILE_SIZE_BYTES + 1)
            raw_name = upload.filename or "file.py"
            safe_name = raw_name.replace("\\", "/").lstrip("/")
            if "\x00" in raw_name or ":" in safe_name or ".." in Path(safe_name).parts:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid filename '{safe_name}'")
            try:
                text, lang = validate_text_payload(raw, Path(safe_name).name, settings.MAX_FILE_SIZE_BYTES)
                validated_files.append((safe_name, text, lang))
            except ValueError as exc:
                skipped_notes.append(f"Skipped {safe_name}: {exc}")
        if not validated_files:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="; ".join(skipped_notes) or "No valid source files uploaded.",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either 'files' or a '.zip' 'archive' upload.",
        )

    is_serverless = bool(os.environ.get("VERCEL"))
    if (async_mode or len(validated_files) > 10) and not is_serverless:
        job = job_registry.create(current_user.id)
        background_tasks.add_task(
            _run_background_project_job,
            job.job_id,
            current_user.id,
            project_name,
            validated_files,
            analysis_type,
            include_ai,
            store_source_code,
            skipped_notes,
        )
        return JobStatusResponse(
            job_id=job.job_id,
            status=job.status,
            analysis_id=job.analysis_id,
            created_at=job.created_at,
        )

    return persist_project_analysis(
        db=db,
        user=current_user,
        project_name=project_name,
        files=validated_files,
        analysis_type=analysis_type,
        include_ai=include_ai,
        store_source_override=store_source_code,
        skipped_notes=skipped_notes,
    )


@router.post("/analyze/project-json", response_model=AnalysisDetailResponse)
def analyze_project_json(
    payload: AnalyzeProjectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    validated: List[Tuple[str, str, str]] = []
    for f in payload.files:
        lang = normalize_language(f.language, f.file_path, f.code)
        validated.append((f.file_path, f.code, lang))
    return persist_project_analysis(
        db=db,
        user=current_user,
        project_name=payload.project_name,
        files=validated,
        analysis_type=payload.analysis_type,
        include_ai=payload.include_ai,
        store_source_override=payload.store_source_code,
    )


@router.post("/analyze/git", response_model=dict)
def analyze_git_repository(
    payload: GitAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely shallow-clone and analyze a public HTTPS Git repository pinned to its commit SHA."""
    try:
        return ingest_git_repository(
            db=db,
            user=current_user,
            repo_url=payload.repo_url,
            branch=payload.branch,
            analysis_type=payload.analysis_type,
            include_ai=payload.include_ai,
            store_source_code=payload.store_source_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/analyze/git/history", response_model=List[dict])
def get_git_ingestion_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_git_ingestions(db, current_user)
    return [
        {
            "ingestion_id": r.id,
            "analysis_id": r.analysis_id,
            "repo_url": r.repo_url,
            "provider": r.provider,
            "owner": r.owner,
            "repo_name": r.repo_name,
            "branch": r.branch,
            "commit_sha": r.commit_sha,
            "files_count": r.files_count,
            "status": r.status,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/analyze/jobs/{job_id}", response_model=JobStatusResponse)
def get_analysis_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
) -> JobStatusResponse:
    job = job_registry.get(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis job not found.")
    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        analysis_id=job.analysis_id,
        error=job.error,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )
