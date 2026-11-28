"""LinkedIn OpenID Connect connection APIs.

This router intentionally implements only the authenticated member's own OIDC
connection. It does not expose prospect lookup, Connections, messaging, Sales
Navigator, organization, Marketing, Lead Sync or posting capability.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Optional
from urllib.parse import quote, urlencode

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
from backend.app.auth.roles import INTEGRATIONS_CONNECT_SELF
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.models import LinkedInOAuthTransaction, utcnow
from backend.app.schemas.linkedin import (
    LinkedInConnectOut,
    LinkedInConnectRequest,
    LinkedInConnectionOut,
    LinkedInDisconnectOut,
    LinkedInDisclosureOut,
    LinkedInProfileOut,
    LinkedInStatusOut,
)
from backend.app.services.audit_service import record_audit_event
from backend.app.services.linkedin_connections import (
    LinkedInConnectionConflict,
    claim_transaction,
    credential_status,
    decrypt_access_token,
    decrypt_code_verifier,
    get_connection,
    is_expired,
    mark_transaction,
    save_connection,
    start_transaction,
    state_hash,
    supersede_pending_transactions,
)
from backend.app.services.linkedin_oidc import (
    LINKEDIN_CONSENT_VERSION,
    LINKEDIN_SCOPES,
    LinkedInOIDCClient,
    LinkedInOIDCError,
)


router = APIRouter(prefix="/integrations/linkedin", tags=["LinkedIn OIDC"])

_DEFAULT_CLIENT = LinkedInOIDCClient()


def get_linkedin_oidc_client() -> LinkedInOIDCClient:
    """FastAPI dependency; tests override this with a mocked provider."""
    return _DEFAULT_CLIENT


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
            "Posting, messaging, connection requests or any automated LinkedIn action.",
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
        message = (
            "The LinkedIn access grant has expired. Reauthorize the connection to "
            "fetch your own profile again."
        )
    else:
        state = "connected"
        message = "A LinkedIn OIDC connection is active for your user in this workspace."

    can_connect = bool(
        configured
        and encryption.get("configured")
        and INTEGRATIONS_CONNECT_SELF in ctx.permissions
        and state in {"not_connected", "expired"}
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
