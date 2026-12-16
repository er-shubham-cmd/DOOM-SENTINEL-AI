from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Dict, Optional
import uuid


@dataclass
class BackgroundJob:
    job_id: str
    user_id: int
    status: str = "queued"  # queued | running | completed | failed
    analysis_id: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None


class JobRegistry:
    def __init__(self) -> None:
        self._jobs: Dict[str, BackgroundJob] = {}
        self._lock = Lock()

    def create(self, user_id: int) -> BackgroundJob:
        job_id = uuid.uuid4().hex
        job = BackgroundJob(job_id=job_id, user_id=user_id)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str, user_id: int) -> Optional[BackgroundJob]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job and job.user_id == user_id:
                return job
            return None

    def update(
        self,
        job_id: str,
        status: str,
        analysis_id: Optional[int] = None,
        error: Optional[str] = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = status
            if analysis_id is not None:
                job.analysis_id = analysis_id
            if error is not None:
                job.error = error
            if status in {"completed", "failed"}:
                job.completed_at = datetime.now(timezone.utc)


job_registry = JobRegistry()
