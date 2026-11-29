"""Schemas for exports, staged deletion and data lifecycle status."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import Field, field_validator

from backend.app.schemas.common import APIModel


class ExportOut(APIModel):
    export_id: str
    scope: str
    status: str
    format_version: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    artifact_sha256: Optional[str] = None
    artifact_size: Optional[int] = None
    counts: Dict[str, int] = Field(default_factory=dict)
    failure_code: Optional[str] = None
    failure_message: Optional[str] = None
    download_count: int = 0


class DeletionRequestOut(APIModel):
    request_id: str
    scope: str
    status: str
    reason: Optional[str] = None
    requested_at: datetime
    grace_until: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None


class HoldOut(APIModel):
    hold_id: str
    scope: str
    reason: str
    created_at: datetime
    status: str


class WorkspaceDeletionPreviewOut(APIModel):
    workspace_id: int
    workspace_name: str
    is_active: bool
    deleted_at: Optional[datetime] = None
    deletion_requested_at: Optional[datetime] = None
    deletion_scheduled_for: Optional[datetime] = None
    deletion_enabled: bool
    grace_period_hours: int
    pending_request: Optional[DeletionRequestOut] = None
    active_hold: Optional[HoldOut] = None
    processing_export: bool = False
    counts: Dict[str, int] = Field(default_factory=dict)
    notes: List[str] = Field(default_factory=list)


class WorkspaceDeletionRequest(APIModel):
    current_password: str = Field(min_length=1, max_length=1024)
    confirm_workspace_name: str = Field(min_length=1, max_length=255)
    reason: str = Field(default="", max_length=500)


class WorkspaceDeletionResponse(APIModel):
    status: str
    workspace_id: int
    workspace_name: str
    deletion_enabled: bool
    grace_period_hours: int
    request: DeletionRequestOut


class AccountDeletionPreviewOut(APIModel):
    user_id: int
    email: str
    deletion_enabled: bool
    grace_period_hours: int
    owned_workspaces: List[Dict[str, Any]] = Field(default_factory=list)
    owner_memberships: List[Dict[str, Any]] = Field(default_factory=list)
    active_hold: Optional[HoldOut] = None
    pending_request: Optional[DeletionRequestOut] = None
    processing_export: bool = False
    notes: List[str] = Field(default_factory=list)


class AccountDeletionRequest(APIModel):
    current_password: str = Field(min_length=1, max_length=1024)
    confirm_email: str = Field(min_length=3, max_length=255)
    reason: str = Field(default="", max_length=500)

    @field_validator("confirm_email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AccountDeletionResponse(APIModel):
    status: str
    request_id: str
    grace_until: Optional[datetime] = None
    deletion_enabled: bool


class AccountDeletionStatusOut(APIModel):
    scope: str
    user_id: int
    email: str
    is_active: bool
    anonymized_at: Optional[datetime] = None
    pending_request: Optional[DeletionRequestOut] = None
    active_hold: Optional[HoldOut] = None


class WorkspaceDeletionStatusOut(APIModel):
    scope: str
    workspace_id: int
    workspace_name: str
    is_active: bool
    pending_request: Optional[DeletionRequestOut] = None
    deletion_requested_at: Optional[datetime] = None
    deletion_scheduled_for: Optional[datetime] = None
    active_hold: Optional[HoldOut] = None
