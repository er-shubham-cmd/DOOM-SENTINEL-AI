from fastapi import APIRouter, Depends

from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.ai import PerformanceAnalyzeRequest, PerformanceAnalyzeResponse
from app.services.performance_service import analyze_performance

router = APIRouter(prefix="/performance", tags=["Performance Analyzer"])


@router.post("/analyze", response_model=PerformanceAnalyzeResponse)
def performance_analyze(
    payload: PerformanceAnalyzeRequest,
    current_user: User = Depends(get_current_user),
) -> PerformanceAnalyzeResponse:
    _ = current_user
    res = analyze_performance(
        code=payload.code,
        filename=payload.filename,
        language=payload.language,
        run_safe_microbenchmark=payload.run_safe_microbenchmark,
        optimized_code=payload.optimized_code,
    )
    return PerformanceAnalyzeResponse(**res)
