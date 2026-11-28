"""LinkedIn OpenID Connect connection APIs.

This router intentionally implements only the authenticated member's own OIDC
connection. It does not expose prospect lookup, Connections, messaging, Sales
Navigator, organization, Marketing, Lead Sync or posting capability.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Optional
from urllib.parse import quote, urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.ai.credentials import (
    CredentialDecryptionError,
    CredentialEncryptionUnavailable,
    encryption_status,
)
from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import ensure_permission
from backend.app.auth.roles import AI_USE, INTEGRATIONS_CONNECT_SELF
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.models import (
    LinkedInConnection,
    LinkedInOAuthTransaction,
    LinkedInPostPublication,
    utcnow,
)
from backend.app.schemas.linkedin import (
    LinkedInConnectOut,
    LinkedInConnectRequest,
    LinkedInConnectionOut,
    LinkedInDisconnectOut,
    LinkedInDisclosureOut,
    LinkedInProfileOut,
    LinkedInStatusOut,
)
from backend.app.schemas.linkedin_publishing import (
    LinkedInDraftOut,
    LinkedInDraftRequest,
    LinkedInPublicationHistoryOut,
    LinkedInPublicationOut,
    LinkedInPublishOut,
    LinkedInPublishRequest,
    LinkedInPublishingAuthorizeOut,
    LinkedInPublishingAuthorizeRequest,
    LinkedInPublishingDisclosureOut,
    LinkedInPublishingStatusOut,
    LinkedInSharingRemovalOut,
)
from backend.app.services.audit_service import record_audit_event
from backend.app.services.linkedin_connections import (
    LinkedInConnectionConflict,
    claim_transaction,
    connection_has_sharing_scope,
    credential_status,
    decrypt_access_token,
    decrypt_code_verifier,
    get_connection,
    is_expired,
    mark_sharing_authorized,
    mark_sharing_revoked,
    mark_transaction,
    save_connection,
    start_transaction,
    state_hash,
    supersede_pending_transactions,
    update_connection_tokens,
)
from backend.app.services.linkedin_oidc import (
    LINKEDIN_CONSENT_VERSION,
    LINKEDIN_PUBLISHING_CONSENT_VERSION,
    LINKEDIN_PUBLISHING_SCOPES,
    LINKEDIN_SCOPES,
    LinkedInOIDCClient,
    LinkedInOIDCError,
)
from backend.app.services.linkedin_publishing_service import (
    LinkedInPublishingClient,
    LinkedInPublishingError,
    build_ugc_payload,
    content_digest,
    publishing_capability,
    resolve_person_urn,
    validate_article_url,
    validate_commentary,
)
from backend.app.services.nova_provider_service import generate_nova
from backend.app.services.ai_provider_service import build_providers_response
from backend.app.schemas.schemas import NovaChatRequest


router = APIRouter(prefix="/integrations/linkedin", tags=["LinkedIn OIDC"])

_DEFAULT_CLIENT = LinkedInOIDCClient()
_DEFAULT_PUBLISHING_CLIENT = LinkedInPublishingClient()


def get_linkedin_oidc_client() -> LinkedInOIDCClient:
    """FastAPI dependency; tests override this with a mocked provider."""
    return _DEFAULT_CLIENT


def get_linkedin_publishing_client() -> LinkedInPublishingClient:
    """FastAPI dependency; tests override this with a mocked publisher."""
    return _DEFAULT_PUBLISHING_CLIENT


def _disclosure() -> LinkedInDisclosureOut:
    return LinkedInDisclosureOut(
        summary=(
            "BD_Copilot uses LinkedIn's self-service OpenID Connect product only "
            "to connect your own LinkedIn member account to this workspace. It "
            "does not sign you in to BD_Copilot and does not verify your "
            "real-world identity."
        ),
        scope_descriptions={
            "openid": (
                "Returns a signed ID token containing a pairwise LinkedIn member "
                "identifier for this application."
            ),
            "profile": (
                "Allows an on-demand request for your own lite LinkedIn profile: "
                "name, given/family name, locale and profile picture URL."
            ),
            "email": (
                "Allows an on-demand request for your own primary email address "
                "when LinkedIn returns it. The email and verification flag are "
                "optional."
            ),
        },
        data_accessed=[
            "Your own LinkedIn member identifier (pairwise for this application).",
            "Your own lite profile fields when you choose to fetch them.",
            "Your own primary email address and email_verified flag when LinkedIn returns them.",
        ],
        not_accessed=[
            "Other members' profiles or contact details.",
            "Your LinkedIn connections list or inbox/messages.",
            "Sales Navigator data, organization pages or Marketing data.",
            "Posting, messaging, connection requests or any automated LinkedIn action under this OIDC connection. Publishing requires a separate explicit authorization.",
        ],
        storage=(
            "OAuth access and refresh grants are encrypted server-side with "
            "AES-256-GCM and bound to this workspace, user and connection. ID "
            "tokens, profile claims and profile pictures are not stored by default. "
            "A refresh grant is stored if LinkedIn returns one, but this phase does "
            "not perform background refresh; an expired access grant requires "
            "reauthorization."
        ),
        control=(
            "You can disconnect at any time. Disconnecting deletes the encrypted "
            "local tokens for this workspace. LinkedIn is not contacted to revoke "
            "the grant; you can also remove the application's access in LinkedIn "
            "settings."
        ),
        identity_notice=(
            "LinkedIn states that Sign In with LinkedIn using OpenID Connect does "
            "not verify member identities. This connection is not proof of identity, "
            "employment, authority or account ownership beyond the OAuth grant."
        ),
    )


def _publishing_disclosure() -> LinkedInPublishingDisclosureOut:
    return LinkedInPublishingDisclosureOut(
        summary=(
            "LinkedIn publishing is an optional, separate authorization. It asks "
            "for the same OpenID Connect scopes plus w_member_social so BD_Copilot "
            "can publish a post on behalf of your own authenticated LinkedIn "
            "member account."
        ),
        permission=(
            "w_member_social allows this application to create a post, comment or "
            "like on behalf of the authenticated member. This phase uses it only "
            "for one explicitly reviewed personal post at a time."
        ),
        action=(
            "BD_Copilot will call POST https://api.linkedin.com/v2/ugcPosts only "
            "after you preview the exact content, confirm the publishing member "
            "account and press one final Publish action. There is no background, "
            "scheduled or automatic posting."
        ),
        storage=(
            "Access and refresh grants remain encrypted server-side. BD_Copilot "
            "stores a content hash and safe publication metadata, not the post "
            "text or full LinkedIn response. No member profile data is copied "
            "from the OIDC connection into LinkedIn."
        ),
        control=(
            "You can remove local publishing permission without deleting the "
            "profile connection. LinkedIn is not contacted to revoke the remote "
            "grant; remove the application's access in LinkedIn settings for a "
            "remote revocation. Disconnecting LinkedIn removes all local tokens."
        ),
        identity_notice=(
            "Only the LinkedIn member connected in this workspace can publish. "
            "Managers and workspace Owners/Admins cannot publish for you, and "
            "LinkedIn OIDC does not verify your real-world identity."
        ),
    )


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _error_detail(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _http_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=_error_detail(code, message),
    )


def _callback_redirect(status: str) -> RedirectResponse:
    response = RedirectResponse(
        url=f"/#settings?linkedin={quote(status)}",
        status_code=303,
    )
    return _no_store(response)


def _audit(
    db: Session,
    *,
    ctx: RequestContext,
    action: str,
    request: Optional[Request] = None,
    transaction: Optional[LinkedInOAuthTransaction] = None,
    connection_id: Optional[int] = None,
    metadata: Optional[dict] = None,
) -> None:
    record_audit_event(
        db,
        action=action,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        entity_type=(
            "linkedin_oauth_transaction"
            if transaction is not None
            else "linkedin_connection"
            if connection_id is not None
            else "linkedin_integration"
        ),
        entity_id=transaction.id if transaction is not None else connection_id,
        metadata=metadata,
        request=request,
    )


def _status_payload(ctx: RequestContext, db: Session) -> LinkedInStatusOut:
    configured = settings.linkedin_oauth_configured
    encryption = encryption_status()
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )

    if not configured:
        state = "unavailable"
        message = (
            "LinkedIn OIDC is not configured on this deployment. "
            "No LinkedIn connection can be started."
        )
    elif not encryption.get("configured"):
        state = "unavailable"
        message = (
            "Server credential encryption is unavailable. LinkedIn grants cannot "
            "be stored or read until the server key ring is configured."
        )
    elif connection is None:
        state = "not_connected"
        message = (
            "No LinkedIn account is connected for your user in this workspace."
        )
    elif is_expired(connection):
        state = "expired"
        if connection_has_sharing_scope(connection) and connection.sharing_revoked_at is None:
            message = (
                "The LinkedIn access grant has expired. Reauthorize from LinkedIn "
                "Publishing to keep both profile access and w_member_social, or "
                "remove local publishing permission first."
            )
        else:
            message = (
                "The LinkedIn access grant has expired. Reauthorize the connection "
                "to fetch your own profile again."
            )
    else:
        state = "connected"
        message = "A LinkedIn OIDC connection is active for your user in this workspace."

    sharing_scope_active = bool(
        connection is not None
        and connection_has_sharing_scope(connection)
        and connection.sharing_revoked_at is None
    )
    can_connect = bool(
        configured
        and encryption.get("configured")
        and INTEGRATIONS_CONNECT_SELF in ctx.permissions
        and state in {"not_connected", "expired"}
        and not sharing_scope_active
    )
    serialized = None
    if connection is not None:
        serialized = LinkedInConnectionOut(
            connected_at=connection.connected_at,
            access_token_expires_at=connection.access_token_expires_at,
            refresh_token_expires_at=connection.refresh_token_expires_at,
            scopes=connection.scopes.split(),
            consent_version=connection.consent_version,
            consented_at=connection.consented_at,
            credential_status=credential_status(connection),
            last_verified_at=connection.last_verified_at,
        )

    return LinkedInStatusOut(
        state=state,
        configured=configured,
        encryption_ready=bool(encryption.get("configured")),
        message=message,
        scopes=list(LINKEDIN_SCOPES),
        consent_version=LINKEDIN_CONSENT_VERSION,
        disclosure=_disclosure(),
        connection=serialized,
        can_connect=can_connect,
        can_disconnect=bool(
            connection is not None
            and INTEGRATIONS_CONNECT_SELF in ctx.permissions
        ),
    )


@router.get("/status", response_model=LinkedInStatusOut)
def linkedin_status(
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return _status_payload(ctx, db)


def _publishing_status_payload(
    ctx: RequestContext,
    db: Session,
) -> LinkedInPublishingStatusOut:
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    capability = publishing_capability(
        connection,
        configured=settings.linkedin_oauth_configured,
        encryption_ready=bool(encryption_status().get("configured")),
        now=utcnow(),
    )
    can_use = INTEGRATIONS_CONNECT_SELF in ctx.permissions
    if not can_use:
        capability["state"] = "read_only"
        capability["message"] = (
            "Your workspace role cannot authorize or publish LinkedIn content. "
            "Publishing remains read-only for this account."
        )
        capability["can_authorize"] = False
        capability["can_publish"] = False
    return LinkedInPublishingStatusOut(
        **capability,
        consent_version=LINKEDIN_PUBLISHING_CONSENT_VERSION,
        disclosure=_publishing_disclosure(),
    )


@router.get("/publishing/status", response_model=LinkedInPublishingStatusOut)
def linkedin_publishing_status(
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return _publishing_status_payload(ctx, db)


@router.post(
    "/publishing/authorize",
    response_model=LinkedInPublishingAuthorizeOut,
)
def linkedin_publishing_authorize(
    payload: LinkedInPublishingAuthorizeRequest,
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
    client: LinkedInOIDCClient = Depends(get_linkedin_oidc_client),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    if not payload.consent_accepted:
        raise _http_error(
            422,
            "consent_required",
            "Review the publishing disclosure and accept it before continuing.",
        )
    if payload.consent_version != LINKEDIN_PUBLISHING_CONSENT_VERSION:
        raise _http_error(
            409,
            "consent_version_changed",
            "The LinkedIn publishing disclosure has changed. Reload and review it again.",
        )
    if not settings.linkedin_oauth_configured:
        raise _http_error(
            503,
            "linkedin_not_configured",
            "LinkedIn OIDC is not configured on this deployment.",
        )
    if not encryption_status().get("configured"):
        raise _http_error(
            503,
            "credential_encryption_unavailable",
            "Server credential encryption is unavailable.",
        )
    if not settings.LINKEDIN_SHARE_PRODUCT_ENABLED:
        raise _http_error(
            409,
            "share_product_not_enabled",
            (
                "Share on LinkedIn is not enabled for this deployment. An operator "
                "must add the product, confirm w_member_social is provisioned, and "
                "set LINKEDIN_SHARE_PRODUCT_ENABLED=true."
            ),
        )
    if not settings.LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID:
        raise _http_error(
            409,
            "publishing_identity_unconfirmed",
            (
                "Publishing authorization is disabled because this deployment has "
                "not confirmed that the authenticated OIDC subject is a valid "
                "Person ID. Do not grant w_member_social until an operator verifies "
                "the mapping and sets LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true."
            ),
        )
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if connection is None:
        raise _http_error(
            409,
            "linkedin_not_connected",
            "Connect your LinkedIn account before requesting publishing permission.",
        )
    try:
        discovery = client.discover()
    except LinkedInOIDCError as exc:
        _audit(
            db,
            ctx=ctx,
            action="linkedin.sharing_permission_requested",
            request=request,
            connection_id=connection.id,
            metadata={"stage": "discovery", "error_code": exc.code},
        )
        db.commit()
        raise _http_error(
            503,
            "linkedin_unavailable",
            "LinkedIn discovery is unavailable right now.",
        ) from exc
    try:
        started = start_transaction(
            db,
            ctx=ctx,
            client_id=settings.LINKEDIN_CLIENT_ID,
            redirect_uri=settings.LINKEDIN_REDIRECT_URI,
            consent_version=LINKEDIN_PUBLISHING_CONSENT_VERSION,
            pkce_enabled=settings.LINKEDIN_PKCE_ENABLED,
            scopes=LINKEDIN_PUBLISHING_SCOPES,
            purpose="publishing_scope",
            connection_id=connection.id,
        )
    except CredentialEncryptionUnavailable as exc:
        raise _http_error(
            503,
            "credential_encryption_unavailable",
            "Server credential encryption is unavailable.",
        ) from exc
    params = {
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "scope": " ".join(LINKEDIN_PUBLISHING_SCOPES),
        "state": started.state,
        "nonce": started.nonce,
    }
    if started.code_verifier is not None:
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(started.code_verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        params["code_challenge"] = challenge
        params["code_challenge_method"] = "S256"
    authorization_url = (
        f"{discovery['authorization_endpoint']}?"
        f"{urlencode(params, quote_via=quote)}"
    )
    _audit(
        db,
        ctx=ctx,
        action="linkedin.sharing_permission_requested",
        request=request,
        transaction=started.transaction,
        connection_id=connection.id,
        metadata={
            "connection_id": connection.id,
            "scopes": list(LINKEDIN_PUBLISHING_SCOPES),
            "consent_version": LINKEDIN_PUBLISHING_CONSENT_VERSION,
            "pkce_enabled": started.code_verifier is not None,
        },
    )
    db.commit()
    return LinkedInPublishingAuthorizeOut(
        authorization_url=authorization_url,
        expires_at=started.transaction.expires_at,
    )


@router.post("/connect", response_model=LinkedInConnectOut)
def linkedin_connect(
    payload: LinkedInConnectRequest,
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
    client: LinkedInOIDCClient = Depends(get_linkedin_oidc_client),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)

    if not payload.consent_accepted:
        raise _http_error(
            422,
            "consent_required",
            "Review the LinkedIn disclosure and accept it before connecting.",
        )
    if payload.consent_version != LINKEDIN_CONSENT_VERSION:
        raise _http_error(
            409,
            "consent_version_changed",
            "The LinkedIn disclosure has changed. Reload Settings and review it again.",
        )
    if not settings.linkedin_oauth_configured:
        raise _http_error(
            503,
            "linkedin_not_configured",
            "LinkedIn OIDC is not configured on this deployment.",
        )
    if not encryption_status().get("configured"):
        raise _http_error(
            503,
            "credential_encryption_unavailable",
            "Server credential encryption is unavailable.",
        )

    existing_connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if (
        existing_connection is not None
        and connection_has_sharing_scope(existing_connection)
        and existing_connection.sharing_revoked_at is None
    ):
        raise _http_error(
            409,
            "publishing_reauthorization_required",
            (
                "This LinkedIn connection also has publishing permission. Do not "
                "reconnect with the ordinary OIDC scope set, because that can "
                "invalidate the existing publishing token. Use Reauthorize "
                "LinkedIn Publishing to request all current permissions, or remove "
                "local publishing permission first."
            ),
        )

    try:
        discovery = client.discover()
    except LinkedInOIDCError as exc:
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            metadata={"stage": "discovery", "error_code": exc.code},
        )
        db.commit()
        raise _http_error(
            503,
            "linkedin_unavailable",
            "LinkedIn discovery is unavailable right now. No authorization was started.",
        ) from exc

    try:
        started = start_transaction(
            db,
            ctx=ctx,
            client_id=settings.LINKEDIN_CLIENT_ID,
            redirect_uri=settings.LINKEDIN_REDIRECT_URI,
            consent_version=LINKEDIN_CONSENT_VERSION,
            pkce_enabled=settings.LINKEDIN_PKCE_ENABLED,
        )
    except CredentialEncryptionUnavailable as exc:
        raise _http_error(
            503,
            "credential_encryption_unavailable",
            "Server credential encryption is unavailable.",
        ) from exc

    params = {
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "scope": " ".join(LINKEDIN_SCOPES),
        "state": started.state,
        "nonce": started.nonce,
    }
    if started.code_verifier is not None:
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(started.code_verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        params["code_challenge"] = challenge
        params["code_challenge_method"] = "S256"

    authorization_url = (
        f"{discovery['authorization_endpoint']}?"
        f"{urlencode(params, quote_via=quote)}"
    )
    _audit(
        db,
        ctx=ctx,
        action="linkedin.oauth_started",
        request=request,
        transaction=started.transaction,
        metadata={
            "scopes": list(LINKEDIN_SCOPES),
            "consent_version": LINKEDIN_CONSENT_VERSION,
            "pkce_enabled": started.code_verifier is not None,
        },
    )
    db.commit()
    return LinkedInConnectOut(
        authorization_url=authorization_url,
        expires_at=started.transaction.expires_at,
    )


def _verify_existing_connection(
    client: LinkedInOIDCClient,
    connection,
    discovery: Optional[dict],
    *,
    now,
) -> str:
    """Return usable/reconnect/unverified without replacing any token."""
    if connection is None:
        return "missing"
    if is_expired(connection, now=now):
        return "reconnect"
    try:
        access_token = decrypt_access_token(connection)
    except (CredentialEncryptionUnavailable, CredentialDecryptionError):
        return "reconnect"
    if discovery is None:
        return "unverified"
    try:
        profile = client.fetch_userinfo(
            access_token,
            userinfo_endpoint=discovery["userinfo_endpoint"],
        )
    except LinkedInOIDCError as exc:
        if exc.code == "reauthorization_required":
            return "reconnect"
        return "unverified"
    if profile.get("sub") != connection.provider_subject:
        return "reconnect"
    return "usable"


def _transaction_connection(
    db: Session,
    transaction: LinkedInOAuthTransaction,
) -> Optional[LinkedInConnection]:
    """Load the bound connection with explicit workspace and user scope."""
    if transaction.connection_id is None:
        return None
    return (
        db.query(LinkedInConnection)
        .filter(
            LinkedInConnection.id == transaction.connection_id,
            LinkedInConnection.workspace_id == transaction.workspace_id,
            LinkedInConnection.user_id == transaction.user_id,
        )
        .first()
    )


def _handle_publishing_scope_failure(
    db: Session,
    *,
    ctx: RequestContext,
    request: Request,
    transaction: LinkedInOAuthTransaction,
    connection,
    client: LinkedInOIDCClient,
    discovery: Optional[dict],
    code: str,
    reason: str,
    now,
):
    existing_status = _verify_existing_connection(
        client,
        connection,
        discovery,
        now=now,
    )
    if connection is not None and existing_status == "reconnect":
        connection.access_token_expires_at = now
        connection.last_sharing_error_code = (code or "reauthorization_required")[:80]
    if connection is not None and code in {"scope_not_provisioned", "invalid_scope"}:
        connection.last_sharing_error_code = "scope_not_provisioned"
    transaction.status = "denied" if code == "access_denied" else "failed"
    transaction.error_code = (code or reason)[:80]
    transaction.consumed_at = transaction.consumed_at or now
    _audit(
        db,
        ctx=ctx,
        action="linkedin.sharing_permission_denied",
        request=request,
        transaction=transaction,
        metadata={
            "reason": reason,
            "error_code": code,
            "existing_connection_status": existing_status,
            "connection_id": connection.id if connection is not None else None,
        },
    )
    db.commit()
    if code in {"scope_not_provisioned", "invalid_scope"}:
        return _callback_redirect(f"publishing_product_not_enabled_{existing_status}")
    if code in {"access_denied", "scope_not_granted"}:
        return _callback_redirect(f"publishing_denied_{existing_status}")
    return _callback_redirect(f"publishing_failed_{existing_status}")


def _handle_publishing_scope_success(
    db: Session,
    *,
    ctx: RequestContext,
    request: Request,
    transaction: LinkedInOAuthTransaction,
    connection,
    token_set,
    validated,
    client: LinkedInOIDCClient,
    discovery: dict,
    now,
):
    if connection is None:
        transaction.status = "failed"
        transaction.error_code = "connection_missing"
        db.commit()
        _audit(
            db,
            ctx=ctx,
            action="linkedin.sharing_permission_denied",
            request=request,
            transaction=transaction,
            metadata={"reason": "connection_missing"},
        )
        db.commit()
        return _callback_redirect("publishing_failed_missing")
    if validated.subject != connection.provider_subject:
        existing_status = _verify_existing_connection(
            client,
            connection,
            discovery,
            now=now,
        )
        if existing_status == "reconnect":
            connection.access_token_expires_at = now
            connection.last_sharing_error_code = "publishing_subject_mismatch"
        transaction.status = "conflict"
        transaction.error_code = "publishing_subject_mismatch"
        _audit(
            db,
            ctx=ctx,
            action="linkedin.sharing_permission_denied",
            request=request,
            transaction=transaction,
            metadata={
                "reason": "subject_mismatch",
                "connection_id": connection.id,
                "existing_connection_status": existing_status,
            },
        )
        db.commit()
        return _callback_redirect(f"publishing_conflict_{existing_status}")
    granted = set(token_set.scopes)
    if not set(LINKEDIN_PUBLISHING_SCOPES).issubset(granted):
        return _handle_publishing_scope_failure(
            db,
            ctx=ctx,
            request=request,
            transaction=transaction,
            connection=connection,
            client=client,
            discovery=discovery,
            code="scope_not_granted",
            reason="granted_scopes_incomplete",
            now=now,
        )

    try:
        update_connection_tokens(connection, token_set, now=now)
    except (CredentialEncryptionUnavailable, CredentialDecryptionError):
        transaction.status = "failed"
        transaction.error_code = "credential_storage_unavailable"
        _audit(
            db,
            ctx=ctx,
            action="linkedin.sharing_permission_denied",
            request=request,
            transaction=transaction,
            metadata={
                "reason": "credential_storage_unavailable",
                "connection_id": connection.id,
            },
        )
        db.commit()
        return _callback_redirect("publishing_failed_unverified")
    mark_sharing_authorized(connection, now=now)
    connection.consent_version = transaction.consent_version
    transaction.status = "completed"
    transaction.error_code = None
    _audit(
        db,
        ctx=ctx,
        action="linkedin.sharing_permission_granted",
        request=request,
        transaction=transaction,
        metadata={
            "connection_id": connection.id,
            "scopes": list(token_set.scopes),
            "consent_version": transaction.consent_version,
            "nonce_echoed": validated.nonce_echoed,
            "expires_at": connection.access_token_expires_at,
        },
    )
    db.commit()
    return _callback_redirect("publishing_authorized")


@router.get("/callback")
def linkedin_callback(
    request: Request,
    state: Optional[str] = Query(default=None, max_length=512),
    code: Optional[str] = Query(default=None, max_length=4096),
    error: Optional[str] = Query(default=None, max_length=200),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
    client: LinkedInOIDCClient = Depends(get_linkedin_oidc_client),
):
    now = utcnow()
    if not state:
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            metadata={"reason": "missing_state"},
        )
        db.commit()
        return _callback_redirect("invalid_state")

    transaction = (
        db.query(LinkedInOAuthTransaction)
        .filter(LinkedInOAuthTransaction.state_hash == state_hash(state))
        .first()
    )
    if transaction is None:
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            metadata={"reason": "unknown_state"},
        )
        db.commit()
        return _callback_redirect("invalid_state")

    if (
        transaction.workspace_id != ctx.workspace.id
        or transaction.user_id != ctx.user.id
        or transaction.session_id != ctx.session.id
    ):
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            transaction=transaction,
            metadata={"reason": "session_or_workspace_mismatch"},
        )
        db.commit()
        return _callback_redirect("invalid_state")

    if transaction.status != "pending":
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            transaction=transaction,
            metadata={"reason": "transaction_not_pending", "status": transaction.status},
        )
        db.commit()
        return _callback_redirect("invalid_state")

    if transaction.expires_at <= now:
        mark_transaction(db, transaction=transaction, status="expired", error_code="expired")
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            transaction=transaction,
            metadata={"reason": "transaction_expired"},
        )
        db.commit()
        return _callback_redirect("expired")

    if INTEGRATIONS_CONNECT_SELF not in ctx.permissions:
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code="permission_denied",
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "permission", "error_code": "permission_denied"},
        )
        db.commit()
        return _callback_redirect("permission")

    if not claim_transaction(db, transaction=transaction, now=now):
        db.refresh(transaction)
        if transaction.status == "expired":
            _audit(
                db,
                ctx=ctx,
                action="linkedin.callback_rejected",
                request=request,
                transaction=transaction,
                metadata={"reason": "transaction_expired"},
            )
            db.commit()
            return _callback_redirect("expired")
        _audit(
            db,
            ctx=ctx,
            action="linkedin.callback_rejected",
            request=request,
            transaction=transaction,
            metadata={"reason": "transaction_already_used"},
        )
        db.commit()
        return _callback_redirect("invalid_state")

    if error:
        if transaction.purpose == "publishing_scope":
            try:
                failure_discovery = client.discover()
            except LinkedInOIDCError:
                failure_discovery = None
            connection = _transaction_connection(db, transaction)
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=connection,
                client=client,
                discovery=failure_discovery,
                code="access_denied" if error == "access_denied" else "authorization_error",
                reason="member_denied" if error == "access_denied" else "provider_authorization_error",
                now=now,
            )
        if error == "access_denied":
            mark_transaction(
                db,
                transaction=transaction,
                status="denied",
                error_code="access_denied",
            )
            _audit(
                db,
                ctx=ctx,
                action="linkedin.oauth_declined",
                request=request,
                transaction=transaction,
                metadata={"provider_error": "access_denied"},
            )
            db.commit()
            return _callback_redirect("denied")
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code="authorization_error",
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "authorization", "error_code": "authorization_error"},
        )
        db.commit()
        return _callback_redirect("error")

    if not code:
        if transaction.purpose == "publishing_scope":
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=_transaction_connection(db, transaction),
                client=client,
                discovery=None,
                code="missing_code",
                reason="missing_code",
                now=now,
            )
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code="missing_code",
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "authorization", "error_code": "missing_code"},
        )
        db.commit()
        return _callback_redirect("error")

    try:
        discovery = client.discover()
    except LinkedInOIDCError as exc:
        if transaction.purpose == "publishing_scope":
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=_transaction_connection(db, transaction),
                client=client,
                discovery=None,
                code=exc.code,
                reason="discovery",
                now=now,
            )
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code=exc.code,
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "discovery", "error_code": exc.code},
        )
        db.commit()
        return _callback_redirect("unavailable")

    try:
        code_verifier = decrypt_code_verifier(transaction)
    except CredentialEncryptionUnavailable:
        if transaction.purpose == "publishing_scope":
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=_transaction_connection(db, transaction),
                client=client,
                discovery=None,
                code="credential_encryption_unavailable",
                reason="verifier",
                now=now,
            )
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code="credential_encryption_unavailable",
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "verifier", "error_code": "credential_encryption_unavailable"},
        )
        db.commit()
        return _callback_redirect("unavailable")
    except CredentialDecryptionError:
        if transaction.purpose == "publishing_scope":
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=_transaction_connection(db, transaction),
                client=client,
                discovery=None,
                code="verifier_decryption_failed",
                reason="verifier",
                now=now,
            )
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code="verifier_decryption_failed",
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "verifier", "error_code": "verifier_decryption_failed"},
        )
        db.commit()
        return _callback_redirect("error")

    try:
        token_set = client.exchange_code(
            code=code,
            redirect_uri=transaction.redirect_uri,
            client_id=transaction.client_id,
            token_endpoint=discovery["token_endpoint"],
            code_verifier=code_verifier,
        )
        validated = client.validate_id_token(
            token_set.id_token,
            discovery=discovery,
            client_id=transaction.client_id,
            expected_nonce=transaction.nonce,
            require_nonce=settings.LINKEDIN_REQUIRE_ID_TOKEN_NONCE,
        )
    except LinkedInOIDCError as exc:
        if transaction.purpose == "publishing_scope":
            connection = _transaction_connection(db, transaction)
            return _handle_publishing_scope_failure(
                db,
                ctx=ctx,
                request=request,
                transaction=transaction,
                connection=connection,
                client=client,
                discovery=discovery,
                code=exc.code,
                reason="token_or_id_token",
                now=now,
            )
        mark_transaction(
            db,
            transaction=transaction,
            status="failed",
            error_code=exc.code,
        )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={"stage": "token_or_id_token", "error_code": exc.code},
        )
        db.commit()
        return _callback_redirect(
            "unavailable" if exc.code in {"provider_unavailable", "rate_limited"} else "error"
        )

    if transaction.purpose == "publishing_scope":
        connection = _transaction_connection(db, transaction)
        return _handle_publishing_scope_success(
            db,
            ctx=ctx,
            request=request,
            transaction=transaction,
            connection=connection,
            token_set=token_set,
            validated=validated,
            client=client,
            discovery=discovery,
            now=now,
        )

    existing_connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if (
        existing_connection is not None
        and connection_has_sharing_scope(existing_connection)
        and existing_connection.sharing_revoked_at is None
        and "w_member_social" not in token_set.scopes
    ):
        existing_status = _verify_existing_connection(
            client,
            existing_connection,
            discovery,
            now=now,
        )
        if existing_status == "reconnect":
            existing_connection.access_token_expires_at = now
            existing_connection.last_sharing_error_code = "publishing_scope_would_be_removed"
        transaction.status = "failed"
        transaction.error_code = "publishing_scope_would_be_removed"
        _audit(
            db,
            ctx=ctx,
            action="linkedin.connect_failed",
            request=request,
            transaction=transaction,
            metadata={
                "stage": "scope_replacement",
                "error_code": "publishing_scope_would_be_removed",
                "existing_connection_status": existing_status,
            },
        )
        db.commit()
        return _callback_redirect("publishing_reauthorization_required")

    try:
        connection, action = save_connection(
            db,
            ctx=ctx,
            transaction=transaction,
            token_set=token_set,
            validated=validated,
        )
        transaction.status = "completed"
        transaction.error_code = None
        _audit(
            db,
            ctx=ctx,
            action=action,
            request=request,
            connection_id=connection.id,
            metadata={
                "scopes": list(token_set.scopes),
                "consent_version": transaction.consent_version,
                "nonce_echoed": validated.nonce_echoed,
                "expires_at": connection.access_token_expires_at,
                "reauthorized": action == "linkedin.reconnected",
            },
        )
        db.commit()
        return _callback_redirect(
            "reconnected" if action == "linkedin.reconnected" else "connected"
        )
    except LinkedInConnectionConflict as exc:
        db.rollback()
        transaction = db.get(LinkedInOAuthTransaction, transaction.id)
        if transaction is not None:
            mark_transaction(
                db,
                transaction=transaction,
                status="conflict",
                error_code=exc.reason,
            )
            _audit(
                db,
                ctx=ctx,
                action="linkedin.connect_conflict",
                request=request,
                transaction=transaction,
                metadata={"reason": exc.reason},
            )
            db.commit()
        return _callback_redirect("conflict")
    except IntegrityError:
        db.rollback()
        transaction = db.get(LinkedInOAuthTransaction, transaction.id)
        if transaction is not None:
            mark_transaction(
                db,
                transaction=transaction,
                status="conflict",
                error_code="unique_constraint",
            )
            _audit(
                db,
                ctx=ctx,
                action="linkedin.connect_conflict",
                request=request,
                transaction=transaction,
                metadata={"reason": "unique_constraint"},
            )
            db.commit()
        return _callback_redirect("conflict")
    except (CredentialEncryptionUnavailable, CredentialDecryptionError):
        db.rollback()
        transaction = db.get(LinkedInOAuthTransaction, transaction.id)
        if transaction is not None:
            mark_transaction(
                db,
                transaction=transaction,
                status="failed",
                error_code="credential_storage_unavailable",
            )
            _audit(
                db,
                ctx=ctx,
                action="linkedin.connect_failed",
                request=request,
                transaction=transaction,
                metadata={"stage": "credential_storage", "error_code": "credential_storage_unavailable"},
            )
            db.commit()
        return _callback_redirect("unavailable")


def _publication_out(publication: LinkedInPostPublication) -> LinkedInPublicationOut:
    return LinkedInPublicationOut(
        id=publication.id,
        state=publication.status,
        content_length=publication.content_length,
        has_article=bool(publication.has_article),
        article_url_host=publication.article_url_host,
        visibility=publication.visibility,
        post_id=publication.provider_post_id,
        provider_status_code=publication.provider_status_code,
        error_code=publication.error_code,
        created_at=publication.created_at,
        completed_at=publication.completed_at,
    )


@router.post("/publishing/posts", response_model=LinkedInPublishOut)
def linkedin_publish_post(
    payload: LinkedInPublishRequest,
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
    publisher: LinkedInPublishingClient = Depends(get_linkedin_publishing_client),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    if not payload.confirm_publish:
        raise _http_error(
            422,
            "publish_confirmation_required",
            "Preview the post and explicitly confirm publication before sending it to LinkedIn.",
        )
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if connection is None:
        raise _http_error(
            409,
            "linkedin_not_connected",
            "No LinkedIn connection is stored for your user.",
        )
    capability = publishing_capability(
        connection,
        configured=settings.linkedin_oauth_configured,
        encryption_ready=bool(encryption_status().get("configured")),
        now=utcnow(),
    )
    if capability["state"] != "available":
        raise _http_error(
            409,
            f"publishing_{capability['state']}",
            capability["message"],
        )
    person = resolve_person_urn(connection)
    if not person.available or not person.person_urn:
        raise _http_error(
            409,
            "publishing_person_urn_unresolved",
            person.message,
        )
    try:
        commentary = validate_commentary(payload.content)
        article_url = validate_article_url(payload.article_url)
        ugc_payload = build_ugc_payload(
            person_urn=person.person_urn,
            content=commentary,
            article_url=article_url,
            visibility=payload.visibility,
        )
    except LinkedInPublishingError as exc:
        raise _http_error(exc.status_code, exc.code, exc.message) from exc

    article_host = (
        (urlsplit(article_url).hostname or "").casefold() if article_url else None
    )
    article_host = article_host[:255] if article_host else None
    article_url_digest = content_digest(article_url) if article_url else None
    digest = content_digest(commentary)
    existing = (
        db.query(LinkedInPostPublication)
        .filter(
            LinkedInPostPublication.workspace_id == ctx.workspace.id,
            LinkedInPostPublication.user_id == ctx.user.id,
            LinkedInPostPublication.idempotency_key == payload.idempotency_key,
        )
        .first()
    )
    if existing is not None:
        if existing.status == "published":
            if (
                existing.content_sha256 != digest
                or bool(existing.has_article) != bool(article_url)
                or existing.article_url_host != article_host
                or existing.article_url_sha256 != article_url_digest
                or existing.visibility != payload.visibility
            ):
                raise _http_error(
                    409,
                    "idempotency_key_conflict",
                    (
                        "This confirmation key was already used for a different "
                        "post. Use a new confirmation key for a deliberate new "
                        "publication."
                    ),
                )
            response.status_code = 200
            return LinkedInPublishOut(
                publication_id=existing.id,
                state=existing.status,
                post_id=existing.provider_post_id,
                provider_status_code=existing.provider_status_code,
                message="This exact publication request was already confirmed by LinkedIn.",
                idempotent_replay=True,
                created_at=existing.created_at,
                completed_at=existing.completed_at,
            )
        if existing.status == "unknown_outcome":
            raise _http_error(
                409,
                "publish_unknown_outcome",
                (
                    "This publication request has an unknown outcome. Check your "
                    "LinkedIn account before creating a new attempt. The app will "
                    "not retry automatically."
                ),
            )
        if existing.status == "pending":
            raise _http_error(
                409,
                "publish_in_progress",
                "This publication request is already in progress.",
            )
        raise _http_error(
            409,
            "publish_previous_failed",
            (
                "This publication request already failed. Review the result and "
                "use a new idempotency key for a deliberate new attempt."
            ),
        )

    publication = LinkedInPostPublication(
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
        connection_id=connection.id,
        idempotency_key=payload.idempotency_key,
        content_sha256=digest,
        content_length=len(commentary),
        has_article=bool(article_url),
        article_url_host=article_host,
        article_url_sha256=article_url_digest,
        visibility=payload.visibility,
        status="pending",
    )
    db.add(publication)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == ctx.workspace.id,
                LinkedInPostPublication.user_id == ctx.user.id,
                LinkedInPostPublication.idempotency_key == payload.idempotency_key,
            )
            .first()
        )
        raise _http_error(
            409,
            "publish_in_progress",
            (
                "Another publication request with this confirmation key is already "
                "in progress."
                if existing is not None
                else "The publication request conflicted with another attempt."
            ),
        )
    _audit(
        db,
        ctx=ctx,
        action="linkedin.post_publish_requested",
        request=request,
        connection_id=connection.id,
        metadata={
            "publication_id": publication.id,
            "content_length": publication.content_length,
            "has_article": publication.has_article,
            "article_url_host": publication.article_url_host,
            "visibility": publication.visibility,
        },
    )
    db.commit()

    try:
        access_token = decrypt_access_token(connection)
    except (CredentialEncryptionUnavailable, CredentialDecryptionError) as exc:
        publication.status = "failed"
        publication.error_code = "credential_unavailable"
        publication.completed_at = utcnow()
        _audit(
            db,
            ctx=ctx,
            action="linkedin.post_publish_failed",
            request=request,
            connection_id=connection.id,
            metadata={
                "publication_id": publication.id,
                "error_code": "credential_unavailable",
            },
        )
        db.commit()
        raise _http_error(
            503,
            "linkedin_credential_unavailable",
            "The stored LinkedIn credential cannot be read.",
        ) from exc

    try:
        result = publisher.publish(
            access_token=access_token,
            payload=ugc_payload,
        )
    except LinkedInPublishingError as exc:
        completed_at = utcnow()
        if exc.ambiguous:
            publication.status = "unknown_outcome"
            publication.provider_status_code = exc.provider_status
            publication.error_code = exc.code
            publication.completed_at = completed_at
            _audit(
                db,
                ctx=ctx,
                action="linkedin.post_publish_unknown_outcome",
                request=request,
                connection_id=connection.id,
                metadata={
                    "publication_id": publication.id,
                    "error_code": exc.code,
                    "provider_status": exc.provider_status,
                },
            )
            db.commit()
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        publication.status = "failed"
        publication.provider_status_code = exc.provider_status
        publication.error_code = exc.code
        publication.completed_at = completed_at
        if exc.code == "permission_revoked":
            mark_sharing_revoked(connection, error_code=exc.code, now=completed_at)
            _audit(
                db,
                ctx=ctx,
                action="linkedin.sharing_permission_removed",
                request=request,
                connection_id=connection.id,
                metadata={"reason": "LinkedIn rejected publishing access"},
            )
        _audit(
            db,
            ctx=ctx,
            action="linkedin.post_publish_failed",
            request=request,
            connection_id=connection.id,
            metadata={
                "publication_id": publication.id,
                "error_code": exc.code,
                "provider_status": exc.provider_status,
            },
        )
        db.commit()
        headers = (
            {"Retry-After": str(exc.retry_after)}
            if exc.retry_after
            else None
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
            headers=headers,
        ) from exc

    completed_at = utcnow()
    if result.status_code != 201:
        publication.status = "unknown_outcome"
        publication.provider_status_code = result.status_code
        publication.error_code = "unexpected_publish_result"
        publication.completed_at = completed_at
        _audit(
            db,
            ctx=ctx,
            action="linkedin.post_publish_unknown_outcome",
            request=request,
            connection_id=connection.id,
            metadata={
                "publication_id": publication.id,
                "error_code": "unexpected_publish_result",
                "provider_status": result.status_code,
            },
        )
        db.commit()
        raise _http_error(
            504,
            "publish_unknown_outcome",
            (
                "The publishing client did not confirm a 201 LinkedIn response. "
                "The post may or may not have been published. Check your LinkedIn "
                "account before trying again; this app will not retry automatically."
            ),
        )
    publication.status = "published"
    publication.provider_post_id = result.post_id
    publication.provider_status_code = result.status_code
    publication.error_code = None
    publication.completed_at = completed_at
    connection.last_sharing_error_code = None
    if connection.sharing_revoked_at is not None:
        connection.sharing_revoked_at = None
    if connection.sharing_authorized_at is None:
        connection.sharing_authorized_at = completed_at
    _audit(
        db,
        ctx=ctx,
        action="linkedin.post_published",
        request=request,
        connection_id=connection.id,
        metadata={
            "publication_id": publication.id,
            "post_id": result.post_id,
            "provider_status": result.status_code,
            "has_article": publication.has_article,
            "article_url_host": publication.article_url_host,
            "visibility": publication.visibility,
            "content_length": publication.content_length,
        },
    )
    db.commit()
    response.status_code = 201
    return LinkedInPublishOut(
        publication_id=publication.id,
        state=publication.status,
        post_id=publication.provider_post_id,
        provider_status_code=publication.provider_status_code,
        message=(
            "LinkedIn confirmed the post was created."
            if publication.provider_post_id
            else "LinkedIn confirmed the post was created but did not return a post identifier."
        ),
        idempotent_replay=False,
        created_at=publication.created_at,
        completed_at=publication.completed_at,
    )


@router.get(
    "/publishing/history",
    response_model=LinkedInPublicationHistoryOut,
)
def linkedin_publishing_history(
    response: Response,
    limit: int = Query(20, ge=1, le=50),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    rows = (
        db.query(LinkedInPostPublication)
        .filter(
            LinkedInPostPublication.workspace_id == ctx.workspace.id,
            LinkedInPostPublication.user_id == ctx.user.id,
        )
        .order_by(
            LinkedInPostPublication.created_at.desc(),
            LinkedInPostPublication.id.desc(),
        )
        .limit(limit)
        .all()
    )
    return LinkedInPublicationHistoryOut(
        items=[_publication_out(row) for row in rows]
    )


@router.post(
    "/publishing/remove",
    response_model=LinkedInSharingRemovalOut,
)
def linkedin_remove_sharing_permission(
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if connection is None:
        return LinkedInSharingRemovalOut(
            state="not_connected",
            message=(
                "No LinkedIn connection is stored for your user. "
                "No remote LinkedIn action was taken."
            ),
            remote_revocation=False,
        )
    mark_sharing_revoked(
        connection,
        error_code="removed_by_user",
        now=utcnow(),
    )
    _audit(
        db,
        ctx=ctx,
        action="linkedin.sharing_permission_removed",
        request=request,
        connection_id=connection.id,
        metadata={
            "reason": "removed_by_user",
            "remote_revocation": False,
        },
    )
    db.commit()
    return LinkedInSharingRemovalOut(
        state="permission_removed",
        message=(
            "Local LinkedIn publishing permission is removed. The profile "
            "connection remains. LinkedIn was not contacted to revoke the grant; "
            "remove the application in LinkedIn settings for a remote revocation."
        ),
        remote_revocation=False,
    )


@router.post("/publishing/draft", response_model=LinkedInDraftOut)
def linkedin_publishing_draft(
    payload: LinkedInDraftRequest,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    ensure_permission(ctx, AI_USE)
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if (
        connection is None
        or not connection_has_sharing_scope(connection)
        or connection.sharing_revoked_at is not None
    ):
        raise _http_error(
            409,
            "publishing_permission_required",
            "Enable LinkedIn publishing permission before asking Nova for a post draft.",
        )
    provider_key = (payload.provider or "").strip().lower()
    model_id = (payload.model or "").strip()
    if not provider_key or not model_id:
        providers = build_providers_response(
            db,
            ctx.workspace.id,
            can_manage=False,
            can_use=True,
        ).get("providers", [])
        selected = next(
            (
                provider
                for provider in providers
                if provider.get("enabled")
                and provider.get("generation_available")
                and provider.get("allowed_models")
            ),
            None,
        )
        if selected is None:
            raise _http_error(
                409,
                "ai_provider_required",
                (
                    "No enabled AI provider/model is available for a LinkedIn post "
                    "draft. Configure Gemini, OpenAI or Claude in AI Providers, or "
                    "write the post manually."
                ),
            )
        provider_key = selected["provider_key"]
        allowed = selected["allowed_models"]
        recommended = selected.get("recommended_default_model")
        model_id = recommended if recommended in allowed else allowed[0]
    request_model = NovaChatRequest(
        context_page="settings",
        mode="provider",
        provider=provider_key,
        model=model_id,
        prompt_action="linkedin_post",
        source_text=payload.brief.strip(),
    )
    result = generate_nova(db, request_model, ctx=ctx)
    content = str(result.get("content") or "").strip()
    if not content:
        raise _http_error(
            502,
            "ai_draft_unavailable",
            "The selected AI provider returned an empty draft.",
        )
    return LinkedInDraftOut(
        content=content,
        provider_key=str(result.get("provider_key") or provider_key),
        model_id=str(result.get("model_id") or model_id),
        mode="provider",
    )


@router.get("/profile", response_model=LinkedInProfileOut)
def linkedin_profile(
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
    client: LinkedInOIDCClient = Depends(get_linkedin_oidc_client),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if connection is None:
        raise _http_error(
            409,
            "linkedin_not_connected",
            "No LinkedIn connection is stored for your user in this workspace.",
        )
    if is_expired(connection):
        raise _http_error(
            409,
            "linkedin_reauthorization_required",
            "The LinkedIn access grant has expired. Reauthorize before fetching your profile.",
        )
    if not encryption_status().get("configured"):
        raise _http_error(
            503,
            "credential_encryption_unavailable",
            "Server credential encryption is unavailable.",
        )

    try:
        discovery = client.discover()
    except LinkedInOIDCError as exc:
        raise _http_error(
            502,
            "linkedin_unavailable",
            "LinkedIn discovery is unavailable right now.",
        ) from exc

    try:
        access_token = decrypt_access_token(connection)
    except (CredentialEncryptionUnavailable, CredentialDecryptionError) as exc:
        raise _http_error(
            503,
            "linkedin_credential_unavailable",
            "The stored LinkedIn grant cannot be read with the current server key ring.",
        ) from exc

    try:
        profile = client.fetch_userinfo(
            access_token,
            userinfo_endpoint=discovery["userinfo_endpoint"],
        )
    except LinkedInOIDCError as exc:
        if exc.code == "reauthorization_required":
            connection.access_token_expires_at = utcnow()
            _audit(
                db,
                ctx=ctx,
                action="linkedin.profile_fetch_failed",
                request=request,
                connection_id=connection.id,
                metadata={"error_code": exc.code},
            )
            db.commit()
            raise _http_error(
                409,
                "linkedin_reauthorization_required",
                "LinkedIn rejected the stored access grant. Reauthorize the connection.",
            ) from exc
        if exc.code == "rate_limited":
            _audit(
                db,
                ctx=ctx,
                action="linkedin.profile_fetch_failed",
                request=request,
                connection_id=connection.id,
                metadata={"error_code": exc.code},
            )
            db.commit()
            raise _http_error(
                429,
                "linkedin_rate_limited",
                "LinkedIn rate-limited the profile request. Try again later.",
            ) from exc
        _audit(
            db,
            ctx=ctx,
            action="linkedin.profile_fetch_failed",
            request=request,
            connection_id=connection.id,
            metadata={"error_code": exc.code},
        )
        db.commit()
        raise _http_error(
            502,
            "linkedin_profile_unavailable",
            "LinkedIn userinfo is unavailable right now.",
        ) from exc

    if profile["sub"] != connection.provider_subject:
        connection.access_token_expires_at = utcnow()
        _audit(
            db,
            ctx=ctx,
            action="linkedin.profile_fetch_failed",
            request=request,
            connection_id=connection.id,
            metadata={"error_code": "subject_mismatch"},
        )
        db.commit()
        raise _http_error(
            409,
            "linkedin_subject_mismatch",
            "The LinkedIn profile does not match the connected member. Reauthorize the connection.",
        )

    fetched_at = utcnow()
    connection.last_verified_at = fetched_at
    returned_fields = [
        field
        for field in (
            "name",
            "given_name",
            "family_name",
            "email",
            "email_verified",
            "locale",
            "picture",
        )
        if profile.get(field) is not None
    ]
    _audit(
        db,
        ctx=ctx,
        action="linkedin.profile_fetched",
        request=request,
        connection_id=connection.id,
        metadata={"fields": returned_fields, "persisted": False},
    )
    db.commit()

    return LinkedInProfileOut(
        name=profile.get("name"),
        given_name=profile.get("given_name"),
        family_name=profile.get("family_name"),
        email=profile.get("email"),
        email_verified=profile.get("email_verified"),
        locale=profile.get("locale"),
        picture_url=profile.get("picture"),
        source="LinkedIn userinfo (own member, fetched on demand)",
        fetched_at=fetched_at,
        persisted=False,
    )


@router.delete("/connection", response_model=LinkedInDisconnectOut)
def linkedin_disconnect(
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _no_store(response)
    ensure_permission(ctx, INTEGRATIONS_CONNECT_SELF)
    connection = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    superseded = supersede_pending_transactions(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    if connection is None:
        if superseded:
            db.commit()
        return LinkedInDisconnectOut(
            state="not_connected",
            message=(
                "No LinkedIn connection is stored for your user in this workspace. "
                "Any pending LinkedIn authorization was cancelled. No remote "
                "LinkedIn action was taken."
            ),
            remote_revocation=False,
        )
    _audit(
        db,
        ctx=ctx,
        action="linkedin.disconnected",
        request=request,
        connection_id=connection.id,
        metadata={
            "scopes": connection.scopes.split(),
            "consent_version": connection.consent_version,
            "remote_revocation": False,
        },
    )
    db.delete(connection)
    db.commit()
    return LinkedInDisconnectOut(
        state="disconnected",
        message=(
            "The LinkedIn connection and encrypted local tokens were deleted. "
            "LinkedIn was not contacted to revoke the grant; remove the application "
            "in LinkedIn settings if you also want to revoke it there."
        ),
        remote_revocation=False,
    )
