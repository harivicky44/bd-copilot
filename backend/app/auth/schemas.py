"""Pydantic request/response models for local authentication."""

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field, field_validator

from backend.app.schemas.common import APIModel as BaseModel


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("A valid email address is required.")
        return normalized


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    designation: Optional[str] = None
    timezone: Optional[str] = None
    avatar: Optional[str] = None
    is_active: bool
    email_verified_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AuthResponse(BaseModel):
    user: UserOut
    csrf_token: str
    expires_at: datetime


class MessageResponse(BaseModel):
    status: str
    message: str


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)
    confirm_password: str = Field(min_length=1, max_length=1024)


class PasswordChangeResponse(MessageResponse):
    reauth_required: bool = True


class SessionRevokeResponse(MessageResponse):
    revoked_count: int
