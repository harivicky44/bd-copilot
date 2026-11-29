"""Pydantic contracts for workspaces, membership, invitations and audit."""

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field, field_validator, model_validator

from backend.app.schemas.common import APIModel as BaseModel

from backend.app.auth.roles import (
    ROLE_ADMIN,
    ROLE_MANAGER,
    ROLE_MEMBER,
    ROLE_VIEWER,
)


ASSIGNABLE_ROLES = {ROLE_ADMIN, ROLE_MANAGER, ROLE_MEMBER, ROLE_VIEWER}
MEMBER_STATUSES = {"active", "suspended"}


def _normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
        raise ValueError("A valid email address is required.")
    return normalized


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Workspace name cannot be blank.")
        return cleaned


class WorkspaceOut(BaseModel):
    id: int
    name: str
    slug: str
    role: str
    is_active: bool
    is_demo: bool
    is_current: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CurrentWorkspaceOut(BaseModel):
    workspace: WorkspaceOut
    role: str
    permissions: list[str]


class MemberOut(BaseModel):
    user_id: int
    name: str
    email: str
    designation: Optional[str] = None
    is_active: bool
    role: str
    status: str
    joined_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class MemberUpdateRequest(BaseModel):
    role: Optional[str] = None
    status: Optional[str] = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if value not in ASSIGNABLE_ROLES:
            raise ValueError("Role must be one of Admin, Manager, Member or Viewer.")
        return value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if value not in MEMBER_STATUSES:
            raise ValueError("Status must be active or suspended.")
        return value

    @model_validator(mode="after")
    def require_change(self):
        if self.role is None and self.status is None:
            raise ValueError("A role or status change is required.")
        return self


class OwnershipTransferRequest(BaseModel):
    user_id: int


class OwnershipTransferResponse(BaseModel):
    status: str
    workspace_id: int
    owner_user_id: int


class WorkspaceArchiveResponse(BaseModel):
    status: str
    workspace_id: int
    archived: bool


class InvitationCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    role: str = Field(default=ROLE_MEMBER)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        if value not in ASSIGNABLE_ROLES:
            raise ValueError("Invitation role cannot be Owner.")
        return value


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    status: str
    invited_by_user_id: Optional[int] = None
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    accepted_by_user_id: Optional[int] = None
    revoked_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    delivery: Optional[str] = None


class InvitationDeliveryOut(InvitationOut):
    delivery: str


class InvitationAcceptRequest(BaseModel):
    token: str = Field(min_length=20, max_length=500)
    name: Optional[str] = Field(default=None, max_length=255)
    password: Optional[str] = Field(default=None, max_length=1024)

    @field_validator("token")
    @classmethod
    def trim_token(cls, value: str) -> str:
        return value.strip()


class InvitationAcceptResponse(BaseModel):
    status: str
    workspace_id: int
    workspace_name: str
    role: str
    user_id: int
    email: str
    email_verified: bool


class AuditEventOut(BaseModel):
    id: int
    workspace_id: Optional[int] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[int] = None
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime
