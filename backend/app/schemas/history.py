from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class HistoryItemResponse(BaseModel):
    id: int
    project_name: str
    filename: str
    language: str
    analysis_type: str
    total_issues: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    info_count: int
    resolved_count: int
    quality_score: float
    ml_risk_score: Optional[float] = None
    lines_analyzed: int
    files_count: int
    status: str
    source_stored: bool
    created_at: datetime


class HistoryListResponse(BaseModel):
    total: int
    items: List[HistoryItemResponse]
