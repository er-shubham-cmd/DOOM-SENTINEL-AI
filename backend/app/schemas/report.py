from datetime import datetime
from typing import Any, Dict, List

from pydantic import BaseModel


class ReportResponse(BaseModel):
    analysis_id: int
    project_name: str
    filename: str
    language: str
    generated_at: datetime
    files_analyzed: int
    total_lines_analyzed: int
    total_detected_issues: int
    quality_score: float
    ml_risk_score: float | None = None
    severity_distribution: Dict[str, int]
    bug_findings: List[Dict[str, Any]]
    security_findings: List[Dict[str, Any]]
    performance_findings: List[Dict[str, Any]]
    suggested_corrections: List[Dict[str, Any]]
    ai_explanations: List[str]
    validation_summary: str
