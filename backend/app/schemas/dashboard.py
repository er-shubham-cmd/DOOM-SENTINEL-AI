from datetime import datetime
from typing import List

from pydantic import BaseModel


class SeverityDistributionItem(BaseModel):
    severity: str
    count: int


class LanguageDistributionItem(BaseModel):
    language: str
    count: int
    avg_quality_score: float


class QualityTrendPoint(BaseModel):
    date: str
    avg_quality_score: float
    analyses_count: int
    issues_count: int


class RecentActivityItem(BaseModel):
    analysis_id: int
    filename: str
    project_name: str
    language: str
    total_issues: int
    critical_count: int
    quality_score: float
    status: str
    created_at: datetime


class DashboardStatsResponse(BaseModel):
    total_analyses: int
    total_detected_issues: int
    critical_issues: int
    resolved_issues: int
    average_quality_score: float
    severity_distribution: List[SeverityDistributionItem]
    language_distribution: List[LanguageDistributionItem]
    quality_trend: List[QualityTrendPoint]
    recent_analyses: List[RecentActivityItem]
