"""Persistence and encryption helpers for LinkedIn OIDC connections."""

from __future__ import annotations

import datetime
import hashlib
import secrets
from dataclasses import dataclass
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from backend.app.ai.credentials import (
    CredentialDecryptionError,
    decrypt_bound_text,
    encrypt_bound_text,
)
from backend.app.auth.dependencies import RequestContext
from backend.app.models.models import (
    LinkedInConnection,
    LinkedInOAuthTransaction,
    utcnow,
)
from backend.app.services.audit_service import record_audit_event
from backend.app.services.linkedin_oidc import (
    LINKEDIN_SCOPES,
    LinkedInTokenSet,
    ValidatedIdToken,
)


TRANSACTION_MINUTES = 10


class LinkedInConnectionConflict(Exception):
    """Raised when a pairwise subject is already bound to another connection."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class StartedTransaction:
    transaction: LinkedInOAuthTransaction
    state: str
    nonce: str
    code_verifier: Optional[str]


def state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def oauth_transaction_aad(
    *,
    workspace_id: int,
    user_id: int,
    transaction_id: int,
) -> bytes:
    return (
        f"bd-copilot:linkedin-oauth:v1:{workspace_id}:{user_id}:"
        f"{transaction_id}:code-verifier"
    ).encode("utf-8")


def connection_aad(
    *,
    workspace_id: int,
    user_id: int,
    connection_id: int,
    field: str,
) -> bytes:
    return (
        f"bd-copilot:linkedin-connection:v1:{workspace_id}:{user_id}:"
        f"{connection_id}:{field}"
    ).encode("utf-8")


def start_transaction(
    db: Session,
    *,
    ctx: RequestContext,
    client_id: str,
    redirect_uri: str,
    consent_version: str,
    pkce_enabled: bool,
    scopes: tuple[str, ...] = LINKEDIN_SCOPES,
    purpose: str = "connect",
    connection_id: Optional[int] = None,
) -> StartedTransaction:
    now = utcnow()
    state = secrets.token_urlsafe(48)
    nonce = secrets.token_urlsafe(32)
    verifier: Optional[str] = secrets.token_urlsafe(64) if pkce_enabled else None

    transaction = LinkedInOAuthTransaction(
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        purpose=purpose,
        connection_id=connection_id,
        client_id=client_id,
        redirect_uri=redirect_uri,
        state_hash=state_hash(state),
        nonce=nonce,
        scopes=" ".join(scopes),
        consent_version=consent_version,
        consented_at=now,
        status="pending",
        created_at=now,
        expires_at=now + datetime.timedelta(minutes=TRANSACTION_MINUTES),
    )
    db.add(transaction)
    db.flush()
    if verifier is not None:
        encrypted, key_version = encrypt_bound_text(
            verifier,
            aad=oauth_transaction_aad(
                workspace_id=ctx.workspace.id,
                user_id=ctx.user.id,
                transaction_id=transaction.id,
            ),
        )
        transaction.code_verifier_encrypted = encrypted
        transaction.code_verifier_key_version = key_version
    db.commit()
    db.refresh(transaction)
    return StartedTransaction(
        transaction=transaction,
        state=state,
        nonce=nonce,
        code_verifier=verifier,
    )


def claim_transaction(
    db: Session,
    *,
    transaction: LinkedInOAuthTransaction,
    now: datetime.datetime,
) -> bool:
    """Atomically mark a pending transaction as processing exactly once."""
    claimed = (
        db.query(LinkedInOAuthTransaction)
        .filter(
            LinkedInOAuthTransaction.id == transaction.id,
            LinkedInOAuthTransaction.status == "pending",
            LinkedInOAuthTransaction.expires_at > now,
        )
        .update(
            {
                LinkedInOAuthTransaction.status: "processing",
                LinkedInOAuthTransaction.consumed_at: now,
            },
            synchronize_session=False,
        )
    )
    db.commit()
    if claimed == 1:
        db.refresh(transaction)
        return True
    db.refresh(transaction)
    return False


def mark_transaction(
    db: Session,
    *,
    transaction: LinkedInOAuthTransaction,
    status: str,
    error_code: Optional[str] = None,
) -> None:
    transaction.status = status
    transaction.error_code = (error_code or "")[:80] or None
    if transaction.consumed_at is None:
        transaction.consumed_at = utcnow()
    db.commit()


def decrypt_code_verifier(transaction: LinkedInOAuthTransaction) -> Optional[str]:
    if not transaction.code_verifier_encrypted:
        return None
    if transaction.code_verifier_key_version is None:
        raise CredentialDecryptionError("Stored OAuth verifier is invalid.")
    return decrypt_bound_text(
        transaction.code_verifier_encrypted,
        key_version=transaction.code_verifier_key_version,
        aad=oauth_transaction_aad(
            workspace_id=transaction.workspace_id,
            user_id=transaction.user_id,
            transaction_id=transaction.id,
        ),
    )


def get_connection(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
) -> Optional[LinkedInConnection]:
    return (
        db.query(LinkedInConnection)
        .filter(
            LinkedInConnection.workspace_id == workspace_id,
            LinkedInConnection.user_id == user_id,
        )
        .first()
    )


def update_connection_tokens(
    connection: LinkedInConnection,
    token_set: LinkedInTokenSet,
    *,
    now: datetime.datetime,
) -> None:
    # Encrypt every replacement grant before mutating the row. If encryption
    # fails, the caller must keep the previous scopes and tokens intact rather
    # than persisting a scope set that does not match the stored access token.
    access_token_encrypted, access_token_key_version = encrypt_bound_text(
        token_set.access_token,
        aad=connection_aad(
            workspace_id=connection.workspace_id,
            user_id=connection.user_id,
            connection_id=connection.id,
            field="access-token",
        ),
    )
    if token_set.refresh_token:
        refresh_token_encrypted, refresh_token_key_version = encrypt_bound_text(
            token_set.refresh_token,
            aad=connection_aad(
                workspace_id=connection.workspace_id,
                user_id=connection.user_id,
                connection_id=connection.id,
                field="refresh-token",
            ),
        )
    else:
        refresh_token_encrypted = None
        refresh_token_key_version = None

    connection.scopes = " ".join(token_set.scopes)[:300]
    connection.token_type = "Bearer"
    connection.access_token_encrypted = access_token_encrypted
    connection.access_token_key_version = access_token_key_version
    connection.refresh_token_encrypted = refresh_token_encrypted
    connection.refresh_token_key_version = refresh_token_key_version
    connection.access_token_expires_at = (
        now + datetime.timedelta(seconds=token_set.access_token_expires_in)
        if token_set.access_token_expires_in is not None
        else None
    )
    connection.refresh_token_expires_at = (
        now + datetime.timedelta(seconds=token_set.refresh_token_expires_in)
        if token_set.refresh_token_expires_in is not None
        else None
    )


def save_connection(
    db: Session,
    *,
    ctx: RequestContext,
    transaction: LinkedInOAuthTransaction,
    token_set: LinkedInTokenSet,
    validated: ValidatedIdToken,
) -> tuple[LinkedInConnection, str]:
    now = utcnow()
    existing = get_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
    )
    subject_owner = (
        db.query(LinkedInConnection)
        .filter(
            LinkedInConnection.workspace_id == ctx.workspace.id,
            LinkedInConnection.provider_subject == validated.subject,
        )
        .first()
    )
    if subject_owner is not None and subject_owner.user_id != ctx.user.id:
        raise LinkedInConnectionConflict("subject_owned_by_another_member")
    if existing is not None and existing.provider_subject != validated.subject:
        raise LinkedInConnectionConflict("different_subject_already_connected")

    if existing is None:
        connection = LinkedInConnection(
            workspace_id=ctx.workspace.id,
            user_id=ctx.user.id,
            provider_subject=validated.subject,
            scopes=" ".join(token_set.scopes)[:300],
            token_type="Bearer",
            # The row is flushed once to obtain the id used in the encryption
            # AAD. These placeholders are overwritten before the transaction
            # commits; a failure rolls the whole insert back.
            access_token_encrypted="",
            access_token_key_version=0,
            consent_version=transaction.consent_version,
            consented_at=transaction.consented_at,
            connected_at=now,
        )
        db.add(connection)
        db.flush()
        action = "linkedin.connected"
    else:
        connection = existing
        connection.provider_subject = validated.subject
        connection.consent_version = transaction.consent_version
        connection.consented_at = transaction.consented_at
        connection.connected_at = now
        action = "linkedin.reconnected"

    update_connection_tokens(connection, token_set, now=now)
    db.flush()
    return connection, action


def connection_scopes(connection: LinkedInConnection) -> list[str]:
    return [scope for scope in (connection.scopes or "").split() if scope]


def connection_has_sharing_scope(connection: LinkedInConnection) -> bool:
    return "w_member_social" in connection_scopes(connection)


def mark_sharing_authorized(
    connection: LinkedInConnection,
    *,
    now: Optional[datetime.datetime] = None,
) -> None:
    now = now or utcnow()
    connection.sharing_authorized_at = now
    connection.sharing_revoked_at = None
    connection.last_sharing_error_code = None


def mark_sharing_revoked(
    connection: LinkedInConnection,
    *,
    error_code: str,
    now: Optional[datetime.datetime] = None,
) -> None:
    now = now or utcnow()
    connection.sharing_revoked_at = now
    connection.last_sharing_error_code = (error_code or "permission_revoked")[:80]


def decrypt_access_token(connection: LinkedInConnection) -> str:
    return decrypt_bound_text(
        connection.access_token_encrypted,
        key_version=connection.access_token_key_version,
        aad=connection_aad(
            workspace_id=connection.workspace_id,
            user_id=connection.user_id,
            connection_id=connection.id,
            field="access-token",
        ),
    )


def credential_status(
    connection: LinkedInConnection,
    *,
    now: Optional[datetime.datetime] = None,
) -> str:
    now = now or utcnow()
    if (
        connection.access_token_expires_at is not None
        and connection.access_token_expires_at <= now
    ):
        return "expired"
    return "valid"


def is_expired(
    connection: LinkedInConnection,
    *,
    now: Optional[datetime.datetime] = None,
) -> bool:
    return credential_status(connection, now=now) == "expired"


def supersede_pending_transactions(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    now: Optional[datetime.datetime] = None,
) -> int:
    now = now or utcnow()
    return (
        db.query(LinkedInOAuthTransaction)
        .filter(
            LinkedInOAuthTransaction.workspace_id == workspace_id,
            LinkedInOAuthTransaction.user_id == user_id,
            LinkedInOAuthTransaction.status == "pending",
        )
        .update(
            {
                LinkedInOAuthTransaction.status: "superseded",
                LinkedInOAuthTransaction.error_code: "superseded",
                LinkedInOAuthTransaction.consumed_at: now,
            },
            synchronize_session=False,
        )
    )


def cleanup_workspace_member_connection(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    actor_user_id: int,
    reason: str,
    request: Optional[Request] = None,
) -> bool:
    """Delete one workspace member's local OIDC grant and pending authorizations.

    Other workspaces are deliberately untouched. The audit event never contains
    tokens and never claims that LinkedIn revoked the remote grant.
    """
    connection = get_connection(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
    )
    pending_cancelled = supersede_pending_transactions(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
    )
    if connection is None:
        if pending_cancelled:
            record_audit_event(
                db,
                action="linkedin.connection_cleaned_up",
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                entity_type="linkedin_integration",
                entity_id=None,
                metadata={
                    "reason": reason,
                    "target_user_id": user_id,
                    "connection_deleted": False,
                    "pending_authorization_cancelled": True,
                    "remote_revocation": False,
                },
                request=request,
            )
        return False

    record_audit_event(
        db,
        action="linkedin.connection_cleaned_up",
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        entity_type="linkedin_connection",
        entity_id=connection.id,
        metadata={
            "reason": reason,
            "target_user_id": user_id,
            "connection_deleted": True,
            "pending_authorization_cancelled": bool(pending_cancelled),
            "scopes": connection.scopes.split(),
            "consent_version": connection.consent_version,
            "remote_revocation": False,
        },
        request=request,
    )
    db.delete(connection)
    return True
