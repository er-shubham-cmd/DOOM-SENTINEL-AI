from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AnalyzeCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=500_000)
    language: str = Field(default="auto", max_length=32)
    filename: str = Field(default="snippet.py", max_length=255)
    project_name: str = Field(default="Single File Analysis", max_length=200)
    analysis_type: str = Field(default="full", pattern=r"^(full|bugs|security|performance|quick)$")
    include_ai: bool = True
    store_source_code: Optional[bool] = None


class ProjectFileInput(BaseModel):
    file_path: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=500_000)
    language: Optional[str] = Field(default="auto", max_length=32)


class AnalyzeProjectRequest(BaseModel):
    project_name: str = Field(default="Multi-File Project", max_length=200)
    files: List[ProjectFileInput] = Field(min_length=1, max_length=25)
    analysis_type: str = Field(default="full", pattern=r"^(full|bugs|security|performance|quick)$")
    include_ai: bool = True
    store_source_code: Optional[bool] = None


class IssueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    analysis_id: int
    file_path: str
    category: str
    severity: str
    title: str
    description: str
    why_it_matters: str
    line_number: int
    end_line_number: Optional[int] = None
    code_snippet: str
    confidence: float
    detection_source: str
    rule_id: Optional[str] = None
    suggested_fix: Optional[str] = None
    is_resolved: bool
    created_at: datetime


class CodeVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_path: str
    original_code_reference: str
    original_code_stored: Optional[str] = None
    suggested_code: Optional[str] = None
    validation_status: Optional[str] = None
    validation_summary: Optional[str] = None
    created_at: datetime


class AnalysisSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    created_at: datetime


class AnalysisDetailResponse(AnalysisSummaryResponse):
    issues: List[IssueResponse] = []
    code_versions: List[CodeVersionResponse] = []
    summary: Dict[str, Any] = {}


class IssueResolveRequest(BaseModel):
    is_resolved: bool = True


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    analysis_id: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class LanguageCapability(BaseModel):
    language: str
    extensions: List[str]
    static_tools: List[str]
    available_tools: List[str]
    compiler_available: bool
    support_level: str
    notes: str


class CapabilitiesResponse(BaseModel):
    ai_provider_active: str
    ai_provider_configured: bool
    supported_providers: List[str]
    languages: List[LanguageCapability]
    max_file_size_bytes: int
    max_zip_size_bytes: int
    max_project_files: int
