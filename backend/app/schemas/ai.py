from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ExplainCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200_000)
    language: str = Field(default="python", max_length=32)
    question: str = Field(default="What does this code do?", max_length=500)
    selected_block: Optional[str] = Field(default=None, max_length=50_000)
    include_bengali: bool = True
    analysis_id: Optional[int] = None


class ExplainCodeResponse(BaseModel):
    language: str
    question: str
    provider_used: str
    is_ai_generated: bool
    simple_english: str
    detailed_technical: str
    bengali_explanation: Optional[str] = None
    edge_cases: List[str] = []
    efficiency_notes: str = ""
    improvement_tips: List[str] = []


class FixCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200_000)
    language: str = Field(default="python", max_length=32)
    filename: str = Field(default="snippet.py", max_length=255)
    issue_title: Optional[str] = Field(default=None, max_length=255)
    issue_description: Optional[str] = Field(default=None, max_length=2000)
    line_number: Optional[int] = None
    analysis_id: Optional[int] = None


class FixValidationResult(BaseModel):
    passed: bool
    previous_issue_count: int
    new_issue_count: int
    resolved_issues: int
    remaining_issues: int
    syntax_valid: bool
    checks_run: List[str]
    summary: str


class FixCodeResponse(BaseModel):
    language: str
    provider_used: str
    is_ai_generated: bool
    original_code: str
    suggested_code: str
    changed_lines: List[int]
    total_changed_lines: int
    explanation: str
    expected_improvement: str
    validation: FixValidationResult


class OptimizeCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200_000)
    language: str = Field(default="python", max_length=32)
    filename: str = Field(default="snippet.py", max_length=255)
    analysis_id: Optional[int] = None


class OptimizeCodeResponse(BaseModel):
    language: str
    provider_used: str
    is_ai_generated: bool
    original_code: str
    optimized_code: str
    changed_lines: List[int]
    explanation: str
    complexity_before: str
    complexity_after: str
    trade_offs: List[str]
    validation: FixValidationResult


class SecurityScanRequest(BaseModel):
    code: str = Field(min_length=1, max_length=500_000)
    language: str = Field(default="auto", max_length=32)
    filename: str = Field(default="snippet.py", max_length=255)
    analysis_id: Optional[int] = None


class SecurityFindingResponse(BaseModel):
    category: str
    severity: str
    line_number: int
    title: str
    description: str
    potential_impact: str
    recommended_practice: str
    detection_source: str
    confidence: float
    code_snippet: str
    cwe_id: Optional[str] = None


class SecurityScanResponse(BaseModel):
    language: str
    filename: str
    tools_used: List[str]
    total_findings: int
    risk_level: str
    findings: List[SecurityFindingResponse]


class PerformanceAnalyzeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=500_000)
    language: str = Field(default="auto", max_length=32)
    filename: str = Field(default="snippet.py", max_length=255)
    run_safe_microbenchmark: bool = False
    optimized_code: Optional[str] = Field(default=None, max_length=500_000)


class ComplexityEstimate(BaseModel):
    estimated_time_complexity: str
    estimated_space_complexity: str
    max_loop_nesting: int
    cyclomatic_complexity: int
    analysis_basis: str


class PerformanceFindingResponse(BaseModel):
    title: str
    severity: str
    line_number: int
    description: str
    estimated_time_complexity: str
    estimated_space_complexity: str
    suggested_optimization: str
    trade_offs: str
    detection_source: str
    code_snippet: str


class BenchmarkComparisonPoint(BaseModel):
    input_size: int
    original_ms: float
    optimized_ms: Optional[float] = None


class PerformanceAnalyzeResponse(BaseModel):
    language: str
    filename: str
    complexity: ComplexityEstimate
    findings: List[PerformanceFindingResponse]
    benchmark_executed: bool
    benchmark_note: str
    benchmark_points: List[BenchmarkComparisonPoint] = []


class TestGenerateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200_000)
    language: str = Field(default="python", max_length=32)
    target_function: Optional[str] = Field(default=None, max_length=128)
    filename: str = Field(default="snippet.py", max_length=255)


class GeneratedTestCase(BaseModel):
    name: str
    category: str
    description: str
    input_values: str
    expected_output: str


class TestGenerateResponse(BaseModel):
    language: str
    framework: str
    provider_used: str
    is_ai_generated: bool
    test_filename: str
    test_code: str
    cases: List[GeneratedTestCase]
    sandbox_note: str
    summary: Dict[str, Any] = {}
