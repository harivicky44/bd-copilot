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
    pending_email: Optional[str] = None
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


class EmailVerificationRequest(BaseModel):
    pass


class EmailVerificationConfirmRequest(BaseModel):
    token: str = Field(min_length=20, max_length=500)

    @field_validator("token")
    @classmethod
    def trim_token(cls, value: str) -> str:
        return value.strip()


class EmailVerificationResponse(MessageResponse):
    email: Optional[str] = None
    email_verified: bool = False
    pending_email: Optional[str] = None
    promoted: bool = False


class EmailChangeRequest(BaseModel):
    new_email: str = Field(min_length=3, max_length=255)
    current_password: str = Field(min_length=1, max_length=1024)

    @field_validator("new_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("A valid email address is required.")
        return normalized


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("A valid email address is required.")
        return normalized


class ForgotPasswordResponse(MessageResponse):
    pass


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=500)
    new_password: str = Field(min_length=1, max_length=1024)
    confirm_password: str = Field(min_length=1, max_length=1024)

    @field_validator("token")
    @classmethod
    def trim_token(cls, value: str) -> str:
        return value.strip()
