"""Phase 4D mocked tests for explicitly reviewed LinkedIn member publishing."""

from __future__ import annotations

import time
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.ai.credentials import (
    CredentialEncryptionUnavailable,
    encrypt_bound_text,
)
from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AuditEvent,
    LinkedInConnection,
    LinkedInOAuthTransaction,
    LinkedInPostPublication,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
import backend.app.routes.linkedin_integrations as linkedin_routes
from backend.app.routes.linkedin_integrations import (
    get_linkedin_oidc_client,
    get_linkedin_publishing_client,
)
from backend.app.services import linkedin_connections
from backend.app.services.linkedin_connections import (
    connection_aad,
    decrypt_access_token,
    get_connection,
    update_connection_tokens,
)
from backend.app.services.linkedin_oidc import (
    LINKEDIN_CONSENT_VERSION,
    LINKEDIN_DISCOVERY_URL,
    LINKEDIN_ISSUER,
    LINKEDIN_JWKS_URI,
    LINKEDIN_PUBLISHING_CONSENT_VERSION,
    LINKEDIN_PUBLISHING_SCOPES,
    LINKEDIN_SCOPES,
    LINKEDIN_TOKEN_ENDPOINT,
    LINKEDIN_USERINFO_ENDPOINT,
    LinkedInOIDCClient,
    LinkedInOIDCError,
    LinkedInTokenSet,
    ValidatedIdToken,
)
from backend.app.services import linkedin_publishing_service
from backend.app.services.linkedin_publishing_service import (
    LINKEDIN_UGC_POSTS_ENDPOINT,
    LinkedInPublishResult,
    LinkedInPublishingClient,
    LinkedInPublishingError,
    build_ugc_payload,
    resolve_person_urn,
    validate_article_url,
    validate_commentary,
)

PASSWORD = "Phase4D-LinkedIn-Publish-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
SUBJECT = "phase4d-subject"
OLD_ACCESS = "phase4d-old-access-token"
NEW_ACCESS = "phase4d-new-access-token"
POST_ID = "urn:li:ugcPost:123456789"

DISCOVERY = {
    "issuer": LINKEDIN_ISSUER,
    "authorization_endpoint": "https://www.linkedin.com/oauth/v2/authorization",
    "token_endpoint": LINKEDIN_TOKEN_ENDPOINT,
    "userinfo_endpoint": LINKEDIN_USERINFO_ENDPOINT,
    "jwks_uri": LINKEDIN_JWKS_URI,
    "response_types_supported": ["code"],
    "subject_types_supported": ["pairwise"],
    "id_token_signing_alg_values_supported": ["RS256"],
    "scopes_supported": ["openid", "profile", "email", "w_member_social"],
}


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


def _login(email: str) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _new_workspace() -> dict:
    suffix = _suffix()
    email = f"phase4d-owner-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase4D Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Phase4D Workspace {suffix}",
            slug=f"phase4d-{suffix}",
            owner_user_id=user.id,
            is_demo=False,
            is_active=True,
        )
        db.add(workspace)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role="Owner",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        user_id = user.id
        workspace_id = workspace.id
    client = _login(email)
    response = client.get("/api/workspaces/current")
    assert response.status_code == 200, response.text
    return {
        "client": client,
        "workspace_id": workspace_id,
        "user_id": user_id,
        "email": email,
    }


def _seed_connection(
    workspace_id: int,
    user_id: int,
    *,
    scopes: tuple[str, ...] = LINKEDIN_SCOPES,
    access_token: str = OLD_ACCESS,
    subject: str = SUBJECT,
    expires_in: int = 3600,
    sharing_revoked: bool = False,
) -> int:
    now = utcnow()
    with SessionLocal() as db:
        connection = LinkedInConnection(
            workspace_id=workspace_id,
            user_id=user_id,
            provider_subject=subject,
            scopes=" ".join(scopes),
            token_type="Bearer",
            access_token_encrypted="placeholder",
            access_token_key_version=1,
            refresh_token_encrypted=None,
            refresh_token_key_version=None,
            access_token_expires_at=now + timedelta(seconds=expires_in),
            refresh_token_expires_at=None,
            consent_version=LINKEDIN_CONSENT_VERSION,
            consented_at=now,
            connected_at=now,
            sharing_authorized_at=now if "w_member_social" in scopes else None,
            sharing_revoked_at=now if sharing_revoked else None,
            last_sharing_error_code=None,
        )
        db.add(connection)
        db.flush()
        encrypted, version = encrypt_bound_text(
            access_token,
            aad=connection_aad(
                workspace_id=workspace_id,
                user_id=user_id,
                connection_id=connection.id,
                field="access-token",
            ),
        )
        connection.access_token_encrypted = encrypted
        connection.access_token_key_version = version
        db.commit()
        return connection.id


class FakeOIDCClient(LinkedInOIDCClient):
    def __init__(self) -> None:
        super().__init__()
        self.scopes = LINKEDIN_PUBLISHING_SCOPES
        self.subject = SUBJECT
        self.exchange_error: LinkedInOIDCError | None = None
        self.userinfo_error: LinkedInOIDCError | None = None
        self.exchange_calls: list[dict] = []
        self.userinfo_calls: list[str] = []

    def discover(self, *, force: bool = False):
        return DISCOVERY

    def exchange_code(
        self,
        *,
        code,
        redirect_uri,
        client_id,
        token_endpoint,
        code_verifier=None,
    ):
        self.exchange_calls.append(
            {
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "token_endpoint": token_endpoint,
                "code_verifier_present": code_verifier is not None,
            }
        )
        if self.exchange_error:
            raise self.exchange_error
        return LinkedInTokenSet(
            access_token=NEW_ACCESS,
            refresh_token=None,
            token_type="Bearer",
            scopes=tuple(self.scopes),
            access_token_expires_in=3600,
            refresh_token_expires_in=None,
            id_token="phase4d.header.signature",
        )

    def validate_id_token(
        self,
        id_token,
        *,
        discovery,
        client_id,
        expected_nonce,
        require_nonce=False,
    ):
        now = int(time.time())
        return ValidatedIdToken(
            subject=self.subject,
            nonce_echoed=True,
            issued_at=now,
            expires_at=now + 3600,
        )

    def fetch_userinfo(self, access_token, *, userinfo_endpoint):
        self.userinfo_calls.append(access_token)
        if self.userinfo_error:
            raise self.userinfo_error
        return {"sub": SUBJECT}


class FakePublishingClient(LinkedInPublishingClient):
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.result = LinkedInPublishResult(post_id=POST_ID, status_code=201)
        self.error: LinkedInPublishingError | None = None

    def publish(self, *, access_token: str, payload: dict):
        self.calls.append({"access_token": access_token, "payload": payload})
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def enabled_publishing(monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_SHARE_PRODUCT_ENABLED", True)
    monkeypatch.setattr(settings, "LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID", True)


@pytest.fixture
def fake_clients():
    oidc = FakeOIDCClient()
    publisher = FakePublishingClient()
    app.dependency_overrides[get_linkedin_oidc_client] = lambda: oidc
    app.dependency_overrides[get_linkedin_publishing_client] = lambda: publisher
    try:
        yield oidc, publisher
    finally:
        app.dependency_overrides.pop(get_linkedin_oidc_client, None)
        app.dependency_overrides.pop(get_linkedin_publishing_client, None)


def _start_publishing_authorization(client: TestClient) -> tuple[str, dict]:
    response = client.post(
        "/api/integrations/linkedin/publishing/authorize",
        json={
            "consent_accepted": True,
            "consent_version": LINKEDIN_PUBLISHING_CONSENT_VERSION,
        },
    )
    assert response.status_code == 200, response.text
    from urllib.parse import parse_qs, urlparse

    payload = response.json()
    parsed = urlparse(payload["authorization_url"])
    return payload["authorization_url"], parse_qs(parsed.query)


def _callback(client: TestClient, state: str, **params):
    return client.get(
        "/api/integrations/linkedin/callback",
        params={"state": state, "code": "phase4d-code", **params},
        follow_redirects=False,
    )


def _publication_rows(workspace_id: int, user_id: int):
    with SessionLocal() as db:
        return (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == workspace_id,
                LinkedInPostPublication.user_id == user_id,
            )
            .order_by(LinkedInPostPublication.id.asc())
            .all()
        )


def test_share_product_disabled_state_and_authorization_block(monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_SHARE_PRODUCT_ENABLED", False)
    workspace = _new_workspace()
    _seed_connection(workspace["workspace_id"], workspace["user_id"])
    response = workspace["client"].get(
        "/api/integrations/linkedin/publishing/status"
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["state"] == "product_not_enabled"
    assert data["can_authorize"] is False
    assert data["can_publish"] is False
    authorization = workspace["client"].post(
        "/api/integrations/linkedin/publishing/authorize",
        json={
            "consent_accepted": True,
            "consent_version": LINKEDIN_PUBLISHING_CONSENT_VERSION,
        },
    )
    assert authorization.status_code == 409
    assert authorization.json()["detail"]["code"] == "share_product_not_enabled"


def test_publishing_scope_authorization_replaces_token_only_after_success(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    authorization_url, params = _start_publishing_authorization(client)
    assert params["scope"] == ["openid profile email w_member_social"]
    assert "w_member_social" in authorization_url
    state = params["state"][0]
    with SessionLocal() as db:
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.state_hash != "")
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        assert transaction is not None
        assert transaction.purpose == "publishing_scope"
        assert transaction.connection_id == connection_id
        assert transaction.scopes == "openid profile email w_member_social"

    response = _callback(client, state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_authorized")
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection is not None
        assert connection.scopes == "openid profile email w_member_social"
        assert connection.sharing_authorized_at is not None
        assert connection.sharing_revoked_at is None
        assert connection.last_sharing_error_code is None
        assert decrypt_access_token(connection) == NEW_ACCESS
        audits = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "linkedin.sharing_permission_granted",
            )
            .all()
        )
        assert audits
        assert "w_member_social" in (audits[-1].metadata_json or "")
        assert NEW_ACCESS not in (audits[-1].metadata_json or "")

    status = client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "available"
    assert status["permission_granted"] is True
    assert status["can_authorize"] is True
    assert status["can_publish"] is True
    assert status["person_urn_available"] is True


def test_publishing_scope_denial_keeps_existing_token_when_verifiably_usable(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    oidc.scopes = LINKEDIN_SCOPES
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    state = params["state"][0]
    response = _callback(client, state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_denied_usable")
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.scopes == "openid profile email"
        audits = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "linkedin.sharing_permission_denied",
            )
            .all()
        )
        assert audits
        assert "usable" in (audits[-1].metadata_json or "")
    status = client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "requires_member_authorization"
    assert status["permission_granted"] is False


def test_publishing_callback_without_code_preserves_old_grant(
    enabled_publishing,
    fake_clients,
):
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    response = client.get(
        "/api/integrations/linkedin/callback",
        params={"state": params["state"][0]},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith(
        "linkedin=publishing_failed_unverified"
    )
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.scopes == "openid profile email"
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.connection_id == connection_id)
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        assert transaction.status == "failed"
        assert transaction.error_code == "missing_code"
    status = client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "requires_member_authorization"


def test_publishing_scope_product_error_marks_scope_not_provisioned(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    oidc.exchange_error = LinkedInOIDCError(
        "scope_not_provisioned",
        "Synthetic invalid_scope.",
    )
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    response = _callback(client, params["state"][0])
    assert response.status_code == 303
    assert response.headers["location"].endswith(
        "linkedin=publishing_product_not_enabled_usable"
    )
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.last_sharing_error_code == "scope_not_provisioned"
    status = client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "product_not_enabled"


def test_publishing_scope_denial_marks_old_token_for_reconnect(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    oidc.scopes = LINKEDIN_SCOPES
    oidc.userinfo_error = LinkedInOIDCError(
        "reauthorization_required",
        "Synthetic 401.",
    )
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    response = _callback(client, params["state"][0])
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_denied_reconnect")
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection.access_token_expires_at <= utcnow()
    status = client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "authorization_expired"


def test_ordinary_connection_reconnect_is_blocked_when_publishing_scope_is_active(
    enabled_publishing,
    fake_clients,
):
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    response = workspace["client"].post(
        "/api/integrations/linkedin/connect",
        json={
            "consent_accepted": True,
            "consent_version": LINKEDIN_CONSENT_VERSION,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "publishing_reauthorization_required"


def test_publishing_callback_is_session_bound_and_single_use(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    state = params["state"][0]

    other = _new_workspace()
    foreign = _callback(other["client"], state)
    assert foreign.status_code == 303
    assert foreign.headers["location"].endswith("linkedin=invalid_state")
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.scopes == "openid profile email"
    assert oidc.exchange_calls == []

    success = _callback(client, state)
    assert success.status_code == 303
    assert success.headers["location"].endswith("linkedin=publishing_authorized")
    assert len(oidc.exchange_calls) == 1

    replay = _callback(client, state)
    assert replay.status_code == 303
    assert replay.headers["location"].endswith("linkedin=invalid_state")
    assert len(oidc.exchange_calls) == 1
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == NEW_ACCESS


def test_publishing_callback_rejects_expired_transaction(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    state = params["state"][0]
    with SessionLocal() as db:
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(
                LinkedInOAuthTransaction.connection_id == connection_id,
                LinkedInOAuthTransaction.purpose == "publishing_scope",
            )
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        transaction.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()

    response = _callback(client, state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=expired")
    assert oidc.exchange_calls == []
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.scopes == "openid profile email"


def test_publishing_callback_rejects_wrong_connection_binding(
    enabled_publishing,
    fake_clients,
):
    oidc, _ = fake_clients
    workspace = _new_workspace()
    member_id = _add_member(workspace["workspace_id"])
    owner_connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    member_connection_id = _seed_connection(
        workspace["workspace_id"],
        member_id,
        access_token="phase4d-bound-member-token",
        subject="phase4d-bound-member-subject",
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    with SessionLocal() as db:
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(
                LinkedInOAuthTransaction.connection_id == owner_connection_id,
                LinkedInOAuthTransaction.purpose == "publishing_scope",
            )
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        transaction.connection_id = member_connection_id
        db.commit()

    response = _callback(client, params["state"][0])
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_failed_missing")
    assert len(oidc.exchange_calls) == 1
    with SessionLocal() as db:
        owner_connection = db.get(LinkedInConnection, owner_connection_id)
        member_connection = db.get(LinkedInConnection, member_connection_id)
        assert decrypt_access_token(owner_connection) == OLD_ACCESS
        assert decrypt_access_token(member_connection) == "phase4d-bound-member-token"
        assert owner_connection.scopes == "openid profile email"
        assert member_connection.scopes == "openid profile email"


def test_publishing_scope_subject_mismatch_preserves_existing_connection(
    enabled_publishing,
    fake_clients,
):
    oidc, publisher = fake_clients
    oidc.subject = "phase4d-different-subject"
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)
    response = _callback(client, params["state"][0])
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_conflict_usable")
    assert publisher.calls == []
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection.provider_subject == SUBJECT
        assert connection.scopes == "openid profile email"
        assert decrypt_access_token(connection) == OLD_ACCESS
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.connection_id == connection_id)
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        assert transaction.status == "conflict"
        assert transaction.error_code == "publishing_subject_mismatch"


def test_publishing_token_encryption_failure_preserves_old_connection(
    enabled_publishing,
    fake_clients,
    monkeypatch,
):
    _, _ = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    client = workspace["client"]
    _, params = _start_publishing_authorization(client)

    def fail_encryption(*args, **kwargs):
        raise CredentialEncryptionUnavailable("Synthetic key ring failure.")

    monkeypatch.setattr(
        linkedin_routes,
        "update_connection_tokens",
        fail_encryption,
    )
    response = _callback(client, params["state"][0])
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=publishing_failed_unverified")
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection.scopes == "openid profile email"
        assert decrypt_access_token(connection) == OLD_ACCESS
        assert connection.sharing_authorized_at is None
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.connection_id == connection_id)
            .order_by(LinkedInOAuthTransaction.id.desc())
            .first()
        )
        assert transaction.status == "failed"
        assert transaction.error_code == "credential_storage_unavailable"


def test_publish_text_post_and_idempotent_replay(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    payload = {
        "content": "A reviewed LinkedIn post from BD_Copilot.",
        "visibility": "PUBLIC",
        "idempotency_key": f"phase4d-{_suffix()}",
        "confirm_publish": True,
    }
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=payload,
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["state"] == "published"
    assert data["post_id"] == POST_ID
    assert len(publisher.calls) == 1
    assert publisher.calls[0]["payload"]["author"] == f"urn:li:person:{SUBJECT}"
    assert publisher.calls[0]["payload"]["specificContent"][
        "com.linkedin.ugc.ShareContent"
    ]["shareMediaCategory"] == "NONE"
    with SessionLocal() as db:
        publication = (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == workspace["workspace_id"],
                LinkedInPostPublication.user_id == workspace["user_id"],
            )
            .one()
        )
        assert publication.status == "published"
        assert publication.provider_post_id == POST_ID
        assert publication.content_length == len(payload["content"])
        assert payload["content"] not in (publication.content_sha256 or "")
        audits = db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"]
        ).all()
        assert any(item.action == "linkedin.post_published" for item in audits)
        assert payload["content"] not in "\n".join(
            item.metadata_json or "" for item in audits
        )
        assert OLD_ACCESS not in "\n".join(
            item.metadata_json or "" for item in audits
        )

    replay = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=payload,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert len(publisher.calls) == 1

    conflicting = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={**payload, "content": "Different content under the same key."},
    )
    assert conflicting.status_code == 409
    assert conflicting.json()["detail"]["code"] == "idempotency_key_conflict"
    assert len(publisher.calls) == 1


def test_publish_article_payload_and_validation(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    article_payload = {
        "content": "Read this article.",
        "article_url": "https://example.test/insight",
        "visibility": "CONNECTIONS",
        "idempotency_key": f"phase4d-{_suffix()}",
        "confirm_publish": True,
    }
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=article_payload,
    )
    assert response.status_code == 201, response.text
    media = publisher.calls[0]["payload"]["specificContent"][
        "com.linkedin.ugc.ShareContent"
    ]
    assert media["shareMediaCategory"] == "ARTICLE"
    assert media["media"][0]["originalUrl"] == "https://example.test/insight"
    assert (
        publisher.calls[0]["payload"]["visibility"][
            "com.linkedin.ugc.MemberNetworkVisibility"
        ]
        == "CONNECTIONS"
    )

    replay = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=article_payload,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    different_url = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={**article_payload, "article_url": "https://example.test/other"},
    )
    assert different_url.status_code == 409
    assert different_url.json()["detail"]["code"] == "idempotency_key_conflict"
    assert len(publisher.calls) == 1

    invalid_payloads = [
        {"content": "   ", "visibility": "PUBLIC", "confirm_publish": True},
        {"content": "x" * 3001, "visibility": "PUBLIC", "confirm_publish": True},
        {"content": "hello", "article_url": "javascript:alert(1)", "visibility": "PUBLIC", "confirm_publish": True},
        {"content": "hello", "visibility": "SECRET", "confirm_publish": True},
        {"content": "hello", "visibility": "PUBLIC", "confirm_publish": False},
    ]
    for index, payload in enumerate(invalid_payloads):
        payload["idempotency_key"] = f"phase4d-invalid-{index}-{_suffix()}"
        response = workspace["client"].post(
            "/api/integrations/linkedin/publishing/posts",
            json=payload,
        )
        assert response.status_code == 422, (payload, response.text)


def test_publish_api_rejection_rate_limit_and_permission_revocation(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    base = {
        "content": "A reviewed post.",
        "visibility": "PUBLIC",
        "confirm_publish": True,
    }

    publisher.error = LinkedInPublishingError(
        "publish_rejected",
        "Synthetic post validation failure.",
        status_code=422,
        provider_status=422,
    )
    rejected = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={**base, "idempotency_key": f"phase4d-reject-{_suffix()}"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "publish_rejected"
    with SessionLocal() as db:
        row = db.query(LinkedInPostPublication).order_by(
            LinkedInPostPublication.id.desc()
        ).first()
        assert row.status == "failed"
        assert row.error_code == "publish_rejected"
        audits = db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"],
            AuditEvent.action == "linkedin.post_publish_failed",
        ).all()
        assert audits
        assert "Synthetic post validation failure" not in "\n".join(
            item.metadata_json or "" for item in audits
        )

    publisher.error = LinkedInPublishingError(
        "rate_limited",
        "Synthetic rate limit.",
        status_code=429,
        provider_status=429,
        retry_after=60,
    )
    limited = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={**base, "idempotency_key": f"phase4d-rate-{_suffix()}"},
    )
    assert limited.status_code == 429
    assert limited.headers.get("retry-after") == "60"

    publisher.error = LinkedInPublishingError(
        "permission_revoked",
        "Synthetic 403.",
        status_code=409,
        provider_status=403,
    )
    revoked = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={**base, "idempotency_key": f"phase4d-revoke-{_suffix()}"},
    )
    assert revoked.status_code == 409
    assert revoked.json()["detail"]["code"] == "permission_revoked"
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection.sharing_revoked_at is not None
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"],
            AuditEvent.action == "linkedin.sharing_permission_removed",
        ).count() >= 1
    status = workspace["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "permission_revoked"


def test_publish_timeout_is_unknown_and_never_retried_automatically(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    publisher.error = LinkedInPublishingError(
        "publish_unknown_outcome",
        "The post may have been published. Check LinkedIn.",
        status_code=504,
        ambiguous=True,
    )
    key = f"phase4d-timeout-{_suffix()}"
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Timeout post.",
            "visibility": "PUBLIC",
            "idempotency_key": key,
            "confirm_publish": True,
        },
    )
    assert response.status_code == 504
    assert response.json()["detail"]["code"] == "publish_unknown_outcome"
    with SessionLocal() as db:
        publication = (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == workspace["workspace_id"],
                LinkedInPostPublication.user_id == workspace["user_id"],
            )
            .one()
        )
        assert publication.status == "unknown_outcome"
        audits = db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"],
            AuditEvent.action == "linkedin.post_publish_unknown_outcome",
        ).all()
        assert audits
    attempts = len(publisher.calls)
    replay = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Timeout post.",
            "visibility": "PUBLIC",
            "idempotency_key": key,
            "confirm_publish": True,
        },
    )
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "publish_unknown_outcome"
    assert len(publisher.calls) == attempts


def test_publishing_client_must_confirm_201_before_success(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    publisher.result = LinkedInPublishResult(
        post_id=POST_ID,
        status_code=200,
    )
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Unconfirmed result.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-unconfirmed-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 504
    assert response.json()["detail"]["code"] == "publish_unknown_outcome"
    with SessionLocal() as db:
        publication = (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == workspace["workspace_id"],
                LinkedInPostPublication.user_id == workspace["user_id"],
            )
            .one()
        )
        assert publication.status == "unknown_outcome"
        assert publication.error_code == "unexpected_publish_result"
        assert publication.provider_post_id is None
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"],
            AuditEvent.action == "linkedin.post_publish_unknown_outcome",
        ).count() == 1


def test_person_urn_unresolved_blocks_publishing_by_default(
    monkeypatch,
    fake_clients,
):
    monkeypatch.setattr(settings, "LINKEDIN_SHARE_PRODUCT_ENABLED", True)
    monkeypatch.setattr(settings, "LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID", False)
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    status = workspace["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "unavailable"
    assert status["person_urn_available"] is False
    assert status["can_publish"] is False
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Should not publish.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-blocked-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "publishing_unavailable"
    assert publisher.calls == []


def test_publishing_authorization_blocked_until_person_identity_confirmed(
    monkeypatch,
    fake_clients,
):
    monkeypatch.setattr(settings, "LINKEDIN_SHARE_PRODUCT_ENABLED", True)
    monkeypatch.setattr(settings, "LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID", False)
    oidc, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(workspace["workspace_id"], workspace["user_id"])
    status = workspace["client"].get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert status["state"] == "unavailable"
    assert status["can_authorize"] is False
    assert status["can_publish"] is False
    assert "Person ID" in status["message"]
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/authorize",
        json={
            "consent_accepted": True,
            "consent_version": LINKEDIN_PUBLISHING_CONSENT_VERSION,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "publishing_identity_unconfirmed"
    assert oidc.exchange_calls == []
    assert oidc.userinfo_calls == []
    assert publisher.calls == []


def test_token_replacement_keeps_old_grants_when_encryption_fails(monkeypatch):
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
    )
    with SessionLocal() as db:
        connection = get_connection(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["user_id"],
        )
        assert connection is not None
        assert connection.id == connection_id
        old_scopes = connection.scopes
        old_access = connection.access_token_encrypted

        def fail_encryption(*args, **kwargs):
            raise CredentialEncryptionUnavailable("Synthetic key ring failure.")

        monkeypatch.setattr(
            linkedin_connections,
            "encrypt_bound_text",
            fail_encryption,
        )
        with pytest.raises(CredentialEncryptionUnavailable):
            update_connection_tokens(
                connection,
                LinkedInTokenSet(
                    access_token=NEW_ACCESS,
                    refresh_token="phase4d-new-refresh-token",
                    token_type="Bearer",
                    scopes=LINKEDIN_PUBLISHING_SCOPES,
                    access_token_expires_in=3600,
                    refresh_token_expires_in=3600,
                    id_token="phase4d.header.signature",
                ),
                now=utcnow(),
            )
        assert connection.scopes == old_scopes
        assert connection.access_token_encrypted == old_access
        db.rollback()


def test_invalid_person_identifier_blocks_publishing(enabled_publishing, fake_clients):
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
        subject="invalid:subject",
    )
    status = workspace["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "unavailable"
    assert status["person_urn_status"] == "invalid_person_id"
    assert status["can_authorize"] is False


def test_missing_subject_blocks_publishing(enabled_publishing, fake_clients):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
        subject="",
    )
    status = workspace["client"].get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert status["state"] == "unavailable"
    assert status["person_urn_status"] == "invalid_person_id"
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Missing identity must not publish.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-no-identity-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 409
    assert publisher.calls == []


def test_cross_user_and_cross_workspace_publishing_is_denied(
    enabled_publishing,
    fake_clients,
):
    first = _new_workspace()
    second = _new_workspace()
    _seed_connection(
        first["workspace_id"],
        first["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    payload = {
        "content": "Only the owner may publish.",
        "visibility": "PUBLIC",
        "idempotency_key": f"phase4d-isolation-{_suffix()}",
        "confirm_publish": True,
    }
    assert first["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=payload,
    ).status_code == 201
    second_payload = {
        **payload,
        "idempotency_key": f"phase4d-isolation-{_suffix()}",
    }
    second_response = second["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json=second_payload,
    )
    assert second_response.status_code == 409
    assert second_response.json()["detail"]["code"] == "linkedin_not_connected"
    first_status = first["client"].get("/api/integrations/linkedin/publishing/status").json()
    second_status = second["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert first_status["state"] == "available"
    assert second_status["state"] == "requires_member_authorization"
    first_history = first["client"].get(
        "/api/integrations/linkedin/publishing/history"
    ).json()
    second_history = second["client"].get(
        "/api/integrations/linkedin/publishing/history"
    ).json()
    assert [item["post_id"] for item in first_history["items"]] == [POST_ID]
    assert second_history["items"] == []


def test_workspace_switch_does_not_expose_another_workspace_connection(
    enabled_publishing,
    fake_clients,
):
    first = _new_workspace()
    second = _new_workspace()
    _seed_connection(
        first["workspace_id"],
        first["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    with SessionLocal() as db:
        db.add(
            WorkspaceMembership(
                workspace_id=second["workspace_id"],
                user_id=first["user_id"],
                role="Member",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()

    switched = first["client"].post(
        f"/api/workspaces/{second['workspace_id']}/select"
    )
    assert switched.status_code == 200, switched.text
    second_status = first["client"].get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert second_status["state"] == "requires_member_authorization"
    assert second_status["has_connection"] is False
    assert second_status["can_publish"] is False
    second_history = first["client"].get(
        "/api/integrations/linkedin/publishing/history"
    ).json()
    assert second_history["items"] == []

    restored = first["client"].post(
        f"/api/workspaces/{first['workspace_id']}/select"
    )
    assert restored.status_code == 200, restored.text
    first_status = first["client"].get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert first_status["state"] == "available"
    assert first_status["has_connection"] is True
    assert first_status["can_publish"] is True


def test_membership_suspension_removes_publishing_connection(
    enabled_publishing,
    fake_clients,
):
    owner = _new_workspace()
    target_user_id = _add_member(owner["workspace_id"])
    _seed_connection(
        owner["workspace_id"],
        target_user_id,
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    response = owner["client"].patch(
        f"/api/workspaces/{owner['workspace_id']}/members/{target_user_id}",
        json={"status": "suspended"},
    )
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        assert (
            db.query(LinkedInConnection)
            .filter(
                LinkedInConnection.workspace_id == owner["workspace_id"],
                LinkedInConnection.user_id == target_user_id,
            )
            .count()
            == 0
        )
        target = db.get(User, target_user_id)
        target_email = target.email
    suspended_client = _login(target_email)
    assert suspended_client.get(
        "/api/integrations/linkedin/publishing/status"
    ).status_code == 403
    assert suspended_client.get(
        "/api/integrations/linkedin/publishing/history"
    ).status_code == 403


def _add_member(workspace_id: int, *, role: str = "Member") -> int:
    suffix = _suffix()
    with SessionLocal() as db:
        user = User(
            name=f"Phase4D {role} {suffix}",
            email=f"phase4d-{role.lower()}-{suffix}@example.test",
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace_id,
                user_id=user.id,
                role=role,
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return user.id


def test_membership_removal_removes_publishing_connection_and_audits(
    enabled_publishing,
    fake_clients,
):
    owner = _new_workspace()
    target_user_id = _add_member(owner["workspace_id"])
    _seed_connection(
        owner["workspace_id"],
        target_user_id,
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    response = owner["client"].delete(
        f"/api/workspaces/{owner['workspace_id']}/members/{target_user_id}"
    )
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        assert (
            db.query(LinkedInConnection)
            .filter(
                LinkedInConnection.workspace_id == owner["workspace_id"],
                LinkedInConnection.user_id == target_user_id,
            )
            .count()
            == 0
        )
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == owner["workspace_id"],
                AuditEvent.action == "linkedin.connection_cleaned_up",
            )
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert audit is not None
        assert "membership_removed" in (audit.metadata_json or "")
        assert "remote_revocation" in (audit.metadata_json or "")


def test_local_permission_removal_keeps_profile_connection(
    enabled_publishing,
    fake_clients,
):
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/remove"
    )
    assert response.status_code == 200, response.text
    assert response.json()["remote_revocation"] is False
    with SessionLocal() as db:
        connection = db.get(LinkedInConnection, connection_id)
        assert connection is not None
        assert connection.sharing_revoked_at is not None
        audits = db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace["workspace_id"],
            AuditEvent.action == "linkedin.sharing_permission_removed",
        ).all()
        assert audits
        assert "access-token" not in (audits[-1].metadata_json or "")
    status = workspace["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "permission_revoked"


def test_disconnecting_linkedin_removes_local_publishing_grant(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    post = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "History survives disconnect.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-disconnect-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert post.status_code == 201, post.text
    response = workspace["client"].delete(
        "/api/integrations/linkedin/connection"
    )
    assert response.status_code == 200, response.text
    assert response.json()["remote_revocation"] is False
    assert "not contacted" in response.json()["message"]
    with SessionLocal() as db:
        assert db.get(LinkedInConnection, connection_id) is None
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "linkedin.disconnected",
            )
            .one()
        )
        assert "w_member_social" in (audit.metadata_json or "")
        assert OLD_ACCESS not in (audit.metadata_json or "")
    status = workspace["client"].get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert status["state"] == "requires_member_authorization"
    assert status["has_connection"] is False
    assert status["can_publish"] is False
    history = workspace["client"].get(
        "/api/integrations/linkedin/publishing/history"
    )
    assert history.status_code == 200
    assert POST_ID in history.text
    assert len(publisher.calls) == 1


def test_nova_draft_is_separate_from_publishing(
    enabled_publishing,
    fake_clients,
    monkeypatch,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    monkeypatch.setattr(
        linkedin_routes,
        "generate_nova",
        lambda db, req, *, ctx: {
            "content": "Synthetic Nova LinkedIn draft.",
            "provider_key": "gemini",
            "model_id": "synthetic-model",
        },
    )
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/draft",
        json={
            "brief": "Write about a new studio project.",
            "provider": "gemini",
            "model": "synthetic-model",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["content"] == "Synthetic Nova LinkedIn draft."
    assert response.headers["cache-control"] == "no-store"
    assert publisher.calls == []
    with SessionLocal() as db:
        assert (
            db.query(LinkedInPostPublication)
            .filter(
                LinkedInPostPublication.workspace_id == workspace["workspace_id"],
                LinkedInPostPublication.user_id == workspace["user_id"],
            )
            .count()
            == 0
        )


_REAL_HTTPX_CLIENT = httpx.Client


def _install_publishing_http(monkeypatch, handler):
    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(
        linkedin_publishing_service.httpx,
        "Client",
        factory,
    )


def test_real_publishing_client_sends_documented_request_and_reads_post_id(monkeypatch):
    client = LinkedInPublishingClient()
    seen = {}

    def handler(request: httpx.Request):
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["restli"] = request.headers.get("x-restli-protocol-version")
        seen["linkedin_version"] = request.headers.get("linkedin-version")
        seen["body"] = request.read().decode("utf-8")
        return httpx.Response(
            201,
            headers={"x-restli-id": POST_ID},
            json={"ok": True},
        )

    _install_publishing_http(monkeypatch, handler)
    result = client.publish(
        access_token=OLD_ACCESS,
        payload=build_ugc_payload(
            person_urn=f"urn:li:person:{SUBJECT}",
            content="Real client post.",
            article_url=None,
            visibility="PUBLIC",
        ),
    )
    assert result.post_id == POST_ID
    assert result.status_code == 201
    assert seen["method"] == "POST"
    assert seen["url"] == LINKEDIN_UGC_POSTS_ENDPOINT
    assert seen["authorization"] == f"Bearer {OLD_ACCESS}"
    assert seen["restli"] == "2.0.0"
    assert seen["linkedin_version"] is None
    assert f"urn:li:person:{SUBJECT}" in seen["body"]


def test_real_publishing_client_normalizes_permission_rate_limit_and_server_errors(
    monkeypatch,
):
    client = LinkedInPublishingClient()
    payload = build_ugc_payload(
        person_urn=f"urn:li:person:{SUBJECT}",
        content="Client error post.",
        article_url=None,
        visibility="PUBLIC",
    )

    _install_publishing_http(
        monkeypatch,
        lambda request: httpx.Response(403, json={"message": "denied"}),
    )
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "permission_revoked"
    assert exc.value.ambiguous is False

    _install_publishing_http(
        monkeypatch,
        lambda request: httpx.Response(
            429,
            headers={"retry-after": "120"},
            json={"message": "rate limited"},
        ),
    )
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "rate_limited"
    assert exc.value.retry_after == 120
    assert exc.value.ambiguous is False

    _install_publishing_http(
        monkeypatch,
        lambda request: httpx.Response(422, json={"message": "Synthetic rejection"}),
    )
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "publish_rejected"
    assert "Synthetic rejection" in exc.value.message

    _install_publishing_http(
        monkeypatch,
        lambda request: httpx.Response(500, json={"message": "server error"}),
    )
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "publish_unknown_outcome"
    assert exc.value.ambiguous is True


def test_real_publishing_client_marks_unexpected_statuses_ambiguous(monkeypatch):
    client = LinkedInPublishingClient()
    payload = build_ugc_payload(
        person_urn=f"urn:li:person:{SUBJECT}",
        content="Unexpected status post.",
        article_url=None,
        visibility="PUBLIC",
    )
    for status_code in (200, 202, 302, 408, 425):
        _install_publishing_http(
            monkeypatch,
            lambda request, status_code=status_code: httpx.Response(status_code),
        )
        with pytest.raises(LinkedInPublishingError) as exc:
            client.publish(access_token=OLD_ACCESS, payload=payload)
        assert exc.value.code == "publish_unknown_outcome"
        assert exc.value.ambiguous is True
        assert exc.value.status_code == 504
        assert exc.value.provider_status == status_code


def test_real_publishing_client_transport_error_is_ambiguous(monkeypatch):
    client = LinkedInPublishingClient()
    payload = build_ugc_payload(
        person_urn=f"urn:li:person:{SUBJECT}",
        content="Transport error post.",
        article_url=None,
        visibility="PUBLIC",
    )

    def handler(request: httpx.Request):
        raise httpx.ConnectError("Synthetic connection failure.", request=request)

    _install_publishing_http(monkeypatch, handler)
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "publish_unknown_outcome"
    assert exc.value.ambiguous is True
    assert exc.value.status_code == 504


def test_real_publishing_client_timeout_is_ambiguous(monkeypatch):
    client = LinkedInPublishingClient()
    payload = build_ugc_payload(
        person_urn=f"urn:li:person:{SUBJECT}",
        content="Timeout client post.",
        article_url=None,
        visibility="PUBLIC",
    )

    def handler(request: httpx.Request):
        raise httpx.ReadTimeout("Synthetic timeout.", request=request)

    _install_publishing_http(monkeypatch, handler)
    with pytest.raises(LinkedInPublishingError) as exc:
        client.publish(access_token=OLD_ACCESS, payload=payload)
    assert exc.value.code == "publish_unknown_outcome"
    assert exc.value.ambiguous is True
    assert exc.value.status_code == 504


def test_expired_token_and_unresolved_identity_block_publish(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
        expires_in=-1,
    )
    status = workspace["client"].get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "authorization_expired"
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Expired token post.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-expired-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "publishing_authorization_expired"
    assert publisher.calls == []

    with pytest.raises(LinkedInPublishingError):
        build_ugc_payload(
            person_urn="urn:li:organization:123",
            content="Wrong URN type.",
            article_url=None,
            visibility="PUBLIC",
        )
    with pytest.raises(LinkedInPublishingError):
        build_ugc_payload(
            person_urn="urn:li:person:bad:value",
            content="Wrong URN.",
            article_url=None,
            visibility="PUBLIC",
        )


def test_other_member_in_same_workspace_cannot_publish_owner_connection(
    enabled_publishing,
    fake_clients,
):
    owner = _new_workspace()
    member_id = _add_member(owner["workspace_id"])
    _seed_connection(
        owner["workspace_id"],
        owner["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    with SessionLocal() as db:
        member = db.get(User, member_id)
        email = member.email
    member_client = _login(email)
    status = member_client.get("/api/integrations/linkedin/publishing/status").json()
    assert status["state"] == "requires_member_authorization"
    response = member_client.post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Cross-user attempt.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-cross-user-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "linkedin_not_connected"


def test_publishing_endpoint_requires_csrf(enabled_publishing, fake_clients):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    client = workspace["client"]
    client.headers.pop("X-CSRF-Token", None)
    response = client.post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "CSRF test post.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-csrf-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 403
    assert publisher.calls == []


def test_viewer_cannot_authorize_publish_or_read_history(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    owner = _new_workspace()
    viewer_id = _add_member(owner["workspace_id"], role="Viewer")
    _seed_connection(
        owner["workspace_id"],
        viewer_id,
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    with SessionLocal() as db:
        viewer = db.get(User, viewer_id)
        email = viewer.email
    viewer_client = _login(email)
    status = viewer_client.get(
        "/api/integrations/linkedin/publishing/status"
    ).json()
    assert status["permission_granted"] is True
    assert status["state"] == "read_only"
    assert "workspace role cannot authorize or publish" in status["message"]
    assert status["can_authorize"] is False
    assert status["can_publish"] is False

    assert viewer_client.post(
        "/api/integrations/linkedin/publishing/authorize",
        json={
            "consent_accepted": True,
            "consent_version": LINKEDIN_PUBLISHING_CONSENT_VERSION,
        },
    ).status_code == 403
    assert viewer_client.post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Viewer must not publish.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-viewer-{_suffix()}",
            "confirm_publish": True,
        },
    ).status_code == 403
    assert viewer_client.get(
        "/api/integrations/linkedin/publishing/history"
    ).status_code == 403
    assert viewer_client.post(
        "/api/integrations/linkedin/publishing/remove"
    ).status_code == 403
    assert viewer_client.post(
        "/api/integrations/linkedin/publishing/draft",
        json={"brief": "Viewer must not draft."},
    ).status_code == 403
    assert publisher.calls == []


def test_member_uses_only_its_own_connection_and_history(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    member_id = _add_member(workspace["workspace_id"])
    owner_connection_id = _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
        access_token=OLD_ACCESS,
        subject=SUBJECT,
    )
    _seed_connection(
        workspace["workspace_id"],
        member_id,
        scopes=LINKEDIN_PUBLISHING_SCOPES,
        access_token="phase4d-member-access-token",
        subject="phase4d-member-subject",
    )
    with SessionLocal() as db:
        member = db.get(User, member_id)
        member_email = member.email
    member_client = _login(member_email)

    owner_post = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Owner publication.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-owner-post-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert owner_post.status_code == 201, owner_post.text

    injected = member_client.post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Injected author attempt.",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-injected-{_suffix()}",
            "confirm_publish": True,
            "author": f"urn:li:person:{SUBJECT}",
            "person_urn": f"urn:li:person:{SUBJECT}",
            "connection_id": owner_connection_id,
        },
    )
    assert injected.status_code == 422
    assert len(publisher.calls) == 1

    publisher.result = LinkedInPublishResult(
        post_id="urn:li:ugcPost:member-post",
        status_code=201,
    )
    member_post = member_client.post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": "Member publication.",
            "visibility": "CONNECTIONS",
            "idempotency_key": f"phase4d-member-post-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert member_post.status_code == 201, member_post.text
    assert len(publisher.calls) == 2
    assert publisher.calls[1]["access_token"] == "phase4d-member-access-token"
    assert (
        publisher.calls[1]["payload"]["author"]
        == "urn:li:person:phase4d-member-subject"
    )

    member_history = member_client.get(
        "/api/integrations/linkedin/publishing/history"
    )
    assert member_history.status_code == 200, member_history.text
    assert "urn:li:ugcPost:member-post" in member_history.text
    assert POST_ID not in member_history.text
    assert len(member_history.json()["items"]) == 1

    owner_history = workspace["client"].get(
        "/api/integrations/linkedin/publishing/history"
    )
    assert owner_history.status_code == 200, owner_history.text
    assert POST_ID in owner_history.text
    assert "urn:li:ugcPost:member-post" not in owner_history.text


def test_publication_history_contains_only_safe_metadata(
    enabled_publishing,
    fake_clients,
):
    _, publisher = fake_clients
    workspace = _new_workspace()
    _seed_connection(
        workspace["workspace_id"],
        workspace["user_id"],
        scopes=LINKEDIN_PUBLISHING_SCOPES,
    )
    content = "Safe metadata history post."
    response = workspace["client"].post(
        "/api/integrations/linkedin/publishing/posts",
        json={
            "content": content,
            "article_url": "https://example.test/history",
            "visibility": "PUBLIC",
            "idempotency_key": f"phase4d-history-{_suffix()}",
            "confirm_publish": True,
        },
    )
    assert response.status_code == 201, response.text
    history = workspace["client"].get(
        "/api/integrations/linkedin/publishing/history"
    )
    assert history.status_code == 200, history.text
    serialized = history.text
    assert content not in serialized
    assert OLD_ACCESS not in serialized
    assert "https://example.test/history" not in serialized
    assert "example.test" in serialized
    assert POST_ID in serialized


def test_compose_helpers_validate_length_url_and_visibility():
    assert validate_commentary("  hello  ") == "hello"
    with pytest.raises(LinkedInPublishingError):
        validate_commentary(" ")
    with pytest.raises(LinkedInPublishingError):
        validate_commentary("x" * 3001)
    assert validate_article_url("https://example.test/article") == (
        "https://example.test/article"
    )
    with pytest.raises(LinkedInPublishingError):
        validate_article_url("javascript:alert(1)")
    for rejected in (
        "https://127.0.0.1/article",
        "http://localhost./article",
        "http://localhost:8080/article",
        "http://sub.localhost/article",
        "http://printer.local./article",
        "http://0.0.0.0/article",
        "http://[::1]/article",
        "http://user:secret@example.test/article",
        "https://example.test\\@127.0.0.1/article",
        "http://127.1/article",
        "http://2130706433/article",
        "http://0x7f000001/article",
    ):
        with pytest.raises(LinkedInPublishingError):
            validate_article_url(rejected)
    assert validate_article_url("https://example.com./article") == (
        "https://example.com./article"
    )
    payload = build_ugc_payload(
        person_urn=f"urn:li:person:{SUBJECT}",
        content="Hello",
        article_url=None,
        visibility="PUBLIC",
    )
    assert payload["author"] == f"urn:li:person:{SUBJECT}"
    assert payload["specificContent"]["com.linkedin.ugc.ShareContent"][
        "shareMediaCategory"
    ] == "NONE"
