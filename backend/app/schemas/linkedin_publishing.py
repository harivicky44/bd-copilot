"""Pydantic contracts for explicit user-reviewed LinkedIn publishing."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import ConfigDict, Field

from backend.app.schemas.common import APIModel


class LinkedInPublishingDisclosureOut(APIModel):
    summary: str
    permission: str
    action: str
    storage: str
    control: str
    identity_notice: str


class LinkedInPublishingStatusOut(APIModel):
    state: str
    message: str
    has_connection: bool
    product_enabled_setting: bool
    permission_granted: bool
    can_authorize: bool
    can_publish: bool
    required_scopes: list[str]
    granted_scopes: list[str]
    person_urn_available: bool
    person_urn_status: str
    sharing_authorized_at: Optional[datetime] = None
    sharing_revoked_at: Optional[datetime] = None
    last_sharing_error_code: Optional[str] = None
    consent_version: str
    disclosure: LinkedInPublishingDisclosureOut


class LinkedInPublishingAuthorizeRequest(APIModel):
    consent_accepted: bool
    consent_version: str = Field(min_length=1, max_length=80)


class LinkedInPublishingAuthorizeOut(APIModel):
    authorization_url: str
    expires_at: datetime


class LinkedInPublishRequest(APIModel):
    # Reject attempts to smuggle an author URN, connection ID or workspace ID.
    # The server derives all of those from the authenticated session.
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=3000)
    article_url: Optional[str] = Field(default=None, max_length=2000)
    visibility: Literal["PUBLIC", "CONNECTIONS"]
    idempotency_key: str = Field(
        min_length=8,
        max_length=80,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    confirm_publish: bool


class LinkedInPublishOut(APIModel):
    publication_id: int
    state: str
    post_id: Optional[str] = None
    provider_status_code: Optional[int] = None
    message: str
    idempotent_replay: bool = False
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class LinkedInPublicationOut(APIModel):
    id: int
    state: str
    content_length: int
    has_article: bool
    article_url_host: Optional[str] = None
    visibility: str
    post_id: Optional[str] = None
    provider_status_code: Optional[int] = None
    error_code: Optional[str] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class LinkedInPublicationHistoryOut(APIModel):
    items: list[LinkedInPublicationOut]


class LinkedInDraftRequest(APIModel):
    brief: str = Field(min_length=1, max_length=2000)
    provider: Optional[str] = Field(default=None, max_length=40)
    model: Optional[str] = Field(default=None, max_length=120)


class LinkedInDraftOut(APIModel):
    content: str
    provider_key: str
    model_id: str
    mode: str


class LinkedInSharingRemovalOut(APIModel):
    state: str
    message: str
    remote_revocation: bool = False
