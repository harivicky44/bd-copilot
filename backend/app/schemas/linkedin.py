"""Pydantic contracts for the LinkedIn OpenID Connect connection."""

from datetime import datetime
from typing import Optional

from pydantic import Field

from backend.app.schemas.common import APIModel


class LinkedInConnectRequest(APIModel):
    consent_accepted: bool
    consent_version: str = Field(min_length=1, max_length=80)


class LinkedInConnectionOut(APIModel):
    connected_at: datetime
    access_token_expires_at: Optional[datetime] = None
    refresh_token_expires_at: Optional[datetime] = None
    scopes: list[str]
    consent_version: str
    consented_at: datetime
    credential_status: str
    last_verified_at: Optional[datetime] = None


class LinkedInDisclosureOut(APIModel):
    summary: str
    scope_descriptions: dict[str, str]
    data_accessed: list[str]
    not_accessed: list[str]
    storage: str
    control: str
    identity_notice: str


class LinkedInStatusOut(APIModel):
    state: str
    configured: bool
    encryption_ready: bool
    message: str
    scopes: list[str]
    consent_version: str
    disclosure: LinkedInDisclosureOut
    connection: Optional[LinkedInConnectionOut] = None
    can_connect: bool = False
    can_disconnect: bool = False


class LinkedInConnectOut(APIModel):
    authorization_url: str
    expires_at: datetime


class LinkedInProfileOut(APIModel):
    name: Optional[str] = None
    given_name: Optional[str] = None
    family_name: Optional[str] = None
    email: Optional[str] = None
    email_verified: Optional[bool] = None
    locale: Optional[str] = None
    picture_url: Optional[str] = None
    source: str
    fetched_at: datetime
    persisted: bool = False


class LinkedInDisconnectOut(APIModel):
    state: str
    message: str
    remote_revocation: bool = False
