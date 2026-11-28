"""User-reviewed personal member publishing through Share on LinkedIn.

The service uses the documented legacy UGC endpoint because the self-service
Share on LinkedIn page still documents it. It adds only the documented Rest.li
protocol header; it does not invent a LinkedIn-Version header for this endpoint.
No post is sent unless the caller has already passed an explicit confirmation
and the server has a confirmed member Person URN.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

import httpx

from backend.app.config import settings
from backend.app.models.models import LinkedInConnection
from backend.app.services.linkedin_oidc import LINKEDIN_PUBLISHING_SCOPES


LINKEDIN_UGC_POSTS_ENDPOINT = "https://api.linkedin.com/v2/ugcPosts"
LINKEDIN_RESTLI_PROTOCOL_VERSION = "2.0.0"
LINKEDIN_MAX_COMMENTARY_CHARS = 3000
LINKEDIN_MAX_ARTICLE_URL_CHARS = 2000
LINKEDIN_PUBLISHING_TIMEOUT_SECONDS = 15.0
LINKEDIN_VISIBILITIES = frozenset({"PUBLIC", "CONNECTIONS"})
_PERSON_ID = re.compile(r"^[A-Za-z0-9_-]{1,240}$")
_PERSON_URN = re.compile(r"^urn:li:person:[A-Za-z0-9_-]{1,240}$")
_POST_URN = re.compile(r"^urn:li:[A-Za-z]+:[A-Za-z0-9_-]{1,240}$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class LinkedInPublishingError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 502,
        ambiguous: bool = False,
        provider_status: Optional[int] = None,
        retry_after: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.ambiguous = ambiguous
        self.provider_status = provider_status
        self.retry_after = retry_after


@dataclass(frozen=True)
class PersonUrnResolution:
    available: bool
    person_urn: Optional[str]
    status: str
    message: str


@dataclass(frozen=True)
class LinkedInPublishResult:
    post_id: Optional[str]
    status_code: int


def resolve_person_urn(connection: LinkedInConnection) -> PersonUrnResolution:
    """Resolve the current member's Person URN without trusting the browser.

    Official Share documentation points to OIDC for the Person URN, but does
    not explicitly state that the pairwise ``sub`` is the Person ID. The
    operator must explicitly confirm that mapping after live verification.
    """
    if not settings.LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID:
        return PersonUrnResolution(
            available=False,
            person_urn=None,
            status="oidc_sub_mapping_unconfirmed",
            message=(
                "Publishing is disabled because the deployment has not confirmed "
                "that this LinkedIn app's OIDC subject is a valid Person ID. "
                "A server operator must verify the mapping with LinkedIn and then "
                "set LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true."
            ),
        )
    subject = (connection.provider_subject or "").strip()
    if not _PERSON_ID.fullmatch(subject):
        return PersonUrnResolution(
            available=False,
            person_urn=None,
            status="invalid_person_id",
            message=(
                "The stored LinkedIn member identifier is not in the documented "
                "Person ID format, so publishing cannot be enabled."
            ),
        )
    return PersonUrnResolution(
        available=True,
        person_urn=f"urn:li:person:{subject}",
        status="available",
        message="The connection has a server-side Person URN for this member.",
    )


def validate_commentary(content: str) -> str:
    if not isinstance(content, str):
        raise LinkedInPublishingError(
            "invalid_content",
            "Post text must be plain text.",
            status_code=422,
        )
    cleaned = content.strip()
    if not cleaned:
        raise LinkedInPublishingError(
            "invalid_content",
            "Post text cannot be blank.",
            status_code=422,
        )
    if len(cleaned) > LINKEDIN_MAX_COMMENTARY_CHARS:
        raise LinkedInPublishingError(
            "invalid_content",
            f"Post text must be at most {LINKEDIN_MAX_COMMENTARY_CHARS} characters.",
            status_code=422,
        )
    if _CONTROL.search(cleaned):
        raise LinkedInPublishingError(
            "invalid_content",
            "Post text cannot contain unsupported control characters.",
            status_code=422,
        )
    return cleaned


def validate_article_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > LINKEDIN_MAX_ARTICLE_URL_CHARS:
        raise LinkedInPublishingError(
            "invalid_article_url",
            f"Article URL must be at most {LINKEDIN_MAX_ARTICLE_URL_CHARS} characters.",
            status_code=422,
        )
    if any(ord(char) < 32 or ord(char) == 127 for char in text) or any(
        char.isspace() for char in text
    ):
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL cannot contain whitespace or control characters.",
            status_code=422,
        )
    if "\\" in text:
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL cannot contain backslashes.",
            status_code=422,
        )
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL is malformed.",
            status_code=422,
        ) from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL must be an absolute HTTP(S) URL.",
            status_code=422,
        )
    if parsed.username or parsed.password:
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL cannot include a username or password.",
            status_code=422,
        )
    # A trailing dot is an absolute-DNS form of the same host, so normalize it
    # before applying the localhost/private-host checks. Otherwise
    # ``localhost.`` or ``127.0.0.1.`` would bypass them.
    host = (parsed.hostname or "").strip().casefold().rstrip(".")
    if not host:
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL must include a hostname.",
            status_code=422,
        )
    if (
        host in {"localhost", "local"}
        or host.endswith(".localhost")
        or host.endswith(".local")
    ):
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL must use a public hostname.",
            status_code=422,
        )
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is None and (
        re.fullmatch(r"[0-9.]+", host)
        or re.fullmatch(r"0[xX][0-9A-Fa-f.]+", host)
    ):
        # Legacy IPv4 notations such as 127.1, 2130706433 or 0x7f000001 are
        # resolvable by some clients but are not parsed by ipaddress.
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL must use a public hostname.",
            status_code=422,
        )
    if address is not None and (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
    ):
        raise LinkedInPublishingError(
            "invalid_article_url",
            "Article URL must use a public hostname.",
            status_code=422,
        )
    return text


def validate_visibility(value: str) -> str:
    normalized = str(value or "").strip().upper()
    if normalized not in LINKEDIN_VISIBILITIES:
        raise LinkedInPublishingError(
            "invalid_visibility",
            "Visibility must be PUBLIC or CONNECTIONS.",
            status_code=422,
        )
    return normalized


def build_ugc_payload(
    *,
    person_urn: str,
    content: str,
    article_url: Optional[str],
    visibility: str,
) -> dict:
    if not _PERSON_URN.fullmatch(person_urn):
        raise LinkedInPublishingError(
            "invalid_person_urn",
            "The server-side Person URN is invalid.",
            status_code=409,
        )
    commentary = validate_commentary(content)
    article = validate_article_url(article_url)
    visibility_value = validate_visibility(visibility)
    share_content: dict = {
        "shareCommentary": {"text": commentary},
        "shareMediaCategory": "ARTICLE" if article else "NONE",
    }
    if article:
        share_content["media"] = [
            {
                "status": "READY",
                "originalUrl": article,
            }
        ]
    return {
        "author": person_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {"com.linkedin.ugc.ShareContent": share_content},
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": visibility_value,
        },
    }


def content_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _safe_provider_message(payload: object) -> Optional[str]:
    if not isinstance(payload, dict):
        return None
    message = payload.get("message")
    if message is None and isinstance(payload.get("error"), dict):
        message = payload["error"].get("message")
    if not isinstance(message, str):
        return None
    cleaned = " ".join(message.split())
    if not cleaned:
        return None
    return cleaned[:300]


def publishing_capability(
    connection: Optional[LinkedInConnection],
    *,
    configured: bool,
    encryption_ready: bool,
    now,
) -> dict:
    product_enabled = bool(settings.LINKEDIN_SHARE_PRODUCT_ENABLED)
    identity_confirmed = bool(settings.LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID)
    person_urn = (
        resolve_person_urn(connection)
        if connection is not None
        else PersonUrnResolution(
            available=False,
            person_urn=None,
            status="no_connection",
            message="Connect LinkedIn before enabling publishing.",
        )
    )
    scopes = [scope for scope in (connection.scopes or "").split()] if connection else []
    permission_granted = "w_member_social" in scopes
    expired = bool(
        connection
        and connection.access_token_expires_at is not None
        and connection.access_token_expires_at <= now
    )
    revoked = bool(connection and connection.sharing_revoked_at is not None)
    last_error = (connection.last_sharing_error_code or "") if connection else ""

    if not configured:
        state = "not_configured"
        message = "LinkedIn OIDC is not configured on this deployment."
    elif not encryption_ready:
        state = "not_configured"
        message = "Server credential encryption is unavailable."
    elif not product_enabled:
        state = "product_not_enabled"
        message = (
            "Share on LinkedIn is not enabled for this deployment. An operator "
            "must add the Share on LinkedIn product in the LinkedIn Developer "
            "Portal, confirm w_member_social is provisioned, and set "
            "LINKEDIN_SHARE_PRODUCT_ENABLED=true."
        )
    elif connection is None:
        state = "requires_member_authorization"
        message = (
            "Connect your LinkedIn account first, then explicitly authorize "
            "LinkedIn publishing."
        )
    elif last_error in {"scope_not_provisioned", "invalid_scope"}:
        state = "product_not_enabled"
        message = (
            "LinkedIn did not accept the w_member_social scope for this "
            "application. Confirm that the Share on LinkedIn product is enabled "
            "in the Developer Portal and that this member granted the scope."
        )
    elif revoked:
        state = "permission_revoked"
        message = (
            "LinkedIn publishing permission is marked revoked. Reauthorize "
            "publishing or continue using the LinkedIn profile connection."
        )
    elif not identity_confirmed:
        state = "unavailable"
        message = (
            "Publishing is disabled because this deployment has not confirmed "
            "that the OIDC subject is a valid Person ID. Do not grant "
            "w_member_social until an operator verifies that mapping with "
            "LinkedIn. The existing profile connection is unaffected."
        )
    elif expired:
        state = "authorization_expired"
        message = (
            "The LinkedIn access grant has expired. Reauthorize before publishing."
        )
    elif not permission_granted:
        state = "requires_member_authorization"
        message = (
            "Your existing LinkedIn connection does not include w_member_social. "
            "Use Enable LinkedIn Publishing to authorize this additional permission."
        )
    elif not person_urn.available:
        state = "unavailable"
        message = person_urn.message
    else:
        state = "available"
        message = (
            "Publishing is available for your own LinkedIn member account. "
            "Every post still requires preview and explicit confirmation."
        )

    return {
        "state": state,
        "message": message,
        "has_connection": connection is not None,
        "product_enabled_setting": product_enabled,
        "permission_granted": permission_granted,
        "can_authorize": bool(
            configured
            and encryption_ready
            and product_enabled
            and identity_confirmed
            and connection is not None
            and person_urn.available
        ),
        "can_publish": state == "available",
        "required_scopes": list(LINKEDIN_PUBLISHING_SCOPES),
        "granted_scopes": scopes,
        "person_urn_available": person_urn.available,
        "person_urn_status": person_urn.status,
        "sharing_authorized_at": connection.sharing_authorized_at if connection else None,
        "sharing_revoked_at": connection.sharing_revoked_at if connection else None,
        "last_sharing_error_code": connection.last_sharing_error_code if connection else None,
    }


class LinkedInPublishingClient:
    """Thin HTTP client for the documented UGC post creation endpoint."""

    def publish(
        self,
        *,
        access_token: str,
        payload: dict,
    ) -> LinkedInPublishResult:
        if not access_token:
            raise LinkedInPublishingError(
                "reauthorization_required",
                "The LinkedIn access token is missing.",
                status_code=409,
            )
        try:
            with httpx.Client(
                timeout=httpx.Timeout(
                    LINKEDIN_PUBLISHING_TIMEOUT_SECONDS,
                    connect=5.0,
                ),
                follow_redirects=False,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "BD-Copilot/1.0 LinkedIn-Share",
                },
            ) as client:
                response = client.post(
                    LINKEDIN_UGC_POSTS_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "X-Restli-Protocol-Version": LINKEDIN_RESTLI_PROTOCOL_VERSION,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise LinkedInPublishingError(
                "publish_unknown_outcome",
                (
                    "LinkedIn did not respond before the timeout. The post may or "
                    "may not have been published. Check your LinkedIn account "
                    "before trying again; this app will not retry automatically."
                ),
                status_code=504,
                ambiguous=True,
            ) from exc
        except httpx.TransportError as exc:
            raise LinkedInPublishingError(
                "publish_unknown_outcome",
                (
                    "The connection to LinkedIn failed after the request was "
                    "submitted. The post may or may not have been published. Check "
                    "your LinkedIn account before trying again."
                ),
                status_code=504,
                ambiguous=True,
            ) from exc

        if len(response.content) > 512 * 1024:
            raise LinkedInPublishingError(
                "publish_unknown_outcome",
                "LinkedIn returned an oversized response. Check your LinkedIn account before retrying.",
                status_code=504,
                ambiguous=True,
            )
        try:
            response_payload = response.json()
        except (ValueError, TypeError):
            response_payload = None

        if response.status_code == 201:
            raw_id = (
                response.headers.get("x-restli-id")
                or response.headers.get("X-RestLi-Id")
                or ""
            ).strip()
            post_id = raw_id if _POST_URN.fullmatch(raw_id) else None
            return LinkedInPublishResult(
                post_id=post_id,
                status_code=response.status_code,
            )
        if response.status_code in {401, 403}:
            raise LinkedInPublishingError(
                "permission_revoked",
                (
                    "LinkedIn rejected the publishing permission. Reauthorize "
                    "LinkedIn publishing before trying again."
                ),
                status_code=409,
                provider_status=response.status_code,
            )
        if response.status_code == 429:
            retry_after = None
            raw_retry = response.headers.get("retry-after")
            if raw_retry and raw_retry.isdigit():
                retry_after = min(int(raw_retry), 3600)
            raise LinkedInPublishingError(
                "rate_limited",
                "LinkedIn rate-limited this publishing request. Try again later.",
                status_code=429,
                provider_status=response.status_code,
                retry_after=retry_after,
            )
        if response.status_code >= 500 or response.status_code in {408, 425}:
            raise LinkedInPublishingError(
                "publish_unknown_outcome",
                (
                    "LinkedIn returned a server or timeout error. The post may or "
                    "may not have been published. Check your LinkedIn account "
                    "before trying again."
                ),
                status_code=504,
                ambiguous=True,
                provider_status=response.status_code,
            )
        if 200 <= response.status_code < 400:
            raise LinkedInPublishingError(
                "publish_unknown_outcome",
                (
                    "LinkedIn returned an unexpected response status. The post may "
                    "or may not have been published. Check your LinkedIn account "
                    "before trying again."
                ),
                status_code=504,
                ambiguous=True,
                provider_status=response.status_code,
            )
        if response.status_code in {400, 404, 409, 422}:
            provider_message = _safe_provider_message(response_payload)
            raise LinkedInPublishingError(
                "publish_rejected",
                provider_message
                or "LinkedIn rejected the post. Review the content and try again.",
                status_code=422 if response.status_code != 409 else 409,
                provider_status=response.status_code,
            )
        raise LinkedInPublishingError(
            "unexpected_publish_response",
            "LinkedIn returned an unexpected publishing response. The post was not confirmed.",
            status_code=502,
            provider_status=response.status_code,
        )
