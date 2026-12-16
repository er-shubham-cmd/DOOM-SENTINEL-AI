from fastapi import APIRouter, Depends

from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.ai import TestGenerateRequest, TestGenerateResponse
from app.services.test_gen_service import generate_test_cases

router = APIRouter(prefix="/tests", tags=["Test Generator"])


@router.post("/generate", response_model=TestGenerateResponse)
def generate_tests(
    payload: TestGenerateRequest,
    current_user: User = Depends(get_current_user),
) -> TestGenerateResponse:
    res = generate_test_cases(
        code=payload.code,
        language=payload.language,
        target_function=payload.target_function,
        filename=payload.filename,
        preferred_provider=current_user.preferred_ai_provider,
        rate_key=f"user:{current_user.id}",
    )
    return TestGenerateResponse(**res)
