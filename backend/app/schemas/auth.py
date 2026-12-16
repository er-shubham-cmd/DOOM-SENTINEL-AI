from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=120)
    store_source_code: bool = False


class UserLoginRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=255, description="Username or email")
    password: str = Field(min_length=1, max_length=128)


class UserProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    store_source_code: Optional[bool] = None
    preferred_ai_provider: Optional[str] = Field(
        default=None, pattern=r"^(auto|gemini|openai|anthropic|ollama|offline)$"
    )


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    full_name: Optional[str] = None
    store_source_code: bool
    preferred_ai_provider: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class PasswordResetTokenResponse(BaseModel):
    message: str
    reset_token_preview: Optional[str] = None
    expires_in_minutes: int = 30
