"""Phase 4B LinkedIn OpenID Connect connection tests.

All LinkedIn responses and signing keys are mocked. No real LinkedIn account,
credential or network request is used.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.ai.credentials import CredentialDecryptionError, decrypt_bound_text
from backend.app.auth.passwords import hash_password
from backend.app.auth.roles import ROLE_MEMBER, ROLE_OWNER, ROLE_VIEWER
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AuditEvent,
    LinkedInConnection,
    LinkedInOAuthTransaction,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.routes.linkedin_integrations import get_linkedin_oidc_client
from backend.app.services import linkedin_oidc as linkedin_oidc_module
from backend.app.services.linkedin_connections import connection_aad, state_hash
from backend.app.services.linkedin_oidc import (
    LINKEDIN_AUTHORIZATION_ENDPOINT,
    LINKEDIN_DISCOVERY_URL,
    LINKEDIN_ISSUER,
    LINKEDIN_JWKS_URI,
    LINKEDIN_TOKEN_ENDPOINT,
    LINKEDIN_USERINFO_ENDPOINT,
    LinkedInOIDCClient,
    LinkedInOIDCError,
    LinkedInTokenSet,
    validate_discovery,
)

PASSWORD = "Phase4B-LinkedIn-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
CLIENT_ID = "test-linkedin-client"
ACCESS_TOKEN = "phase4b-access-token-UNIQUE-0123456789"
REFRESH_TOKEN = "phase4b-refresh-token-UNIQUE-0123456789"
PROFILE_EMAIL = "phase4b-member@example.test"
PROFILE_NAME = "Phase4B LinkedIn Member"
PICTURE_URL = "https://media.example.test/phase4b-picture.jpg"
NOW = int(time.time())

DISCOVERY = {
    "issuer": LINKEDIN_ISSUER,
    "authorization_endpoint": LINKEDIN_AUTHORIZATION_ENDPOINT,
    "token_endpoint": LINKEDIN_TOKEN_ENDPOINT,
    "userinfo_endpoint": LINKEDIN_USERINFO_ENDPOINT,
    "jwks_uri": LINKEDIN_JWKS_URI,
    "response_types_supported": ["code"],
    "subject_types_supported": ["pairwise"],
    "id_token_signing_alg_values_supported": ["RS256"],
    "scopes_supported": ["openid", "profile", "email"],
}

_SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_ALTERNATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_REAL_HTTPX_CLIENT = httpx.Client


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _jwk(key: rsa.RSAPrivateKey, kid: str = "phase4b-test-key") -> dict:
    numbers = key.public_key().public_numbers()
    return {
        "kty": "RSA",
        "kid": kid,
        "n": _b64url(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
        "e": _b64url(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")),
    }


JWKS = {"keys": [_jwk(_SIGNING_KEY)]}


def _make_id_token(
    *,
    claims: dict | None = None,
    header: dict | None = None,
    key: rsa.RSAPrivateKey | None = None,
) -> str:
    now = int(time.time())
    payload = {
        "iss": LINKEDIN_ISSUER,
        "aud": CLIENT_ID,
        "sub": "phase4b-subject-a",
        "iat": now,
        "exp": now + 3600,
        "name": PROFILE_NAME,
        "email": PROFILE_EMAIL,
        "email_verified": True,
        "picture": PICTURE_URL,
    }
    if claims:
        payload.update(claims)
    jwt_header = {"alg": "RS256", "typ": "JWT", "kid": "phase4b-test-key"}
    if header:
        jwt_header.update(header)
    signing_input = (
        f"{_b64url(json.dumps(jwt_header, separators=(',', ':')).encode())}."
        f"{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    )
    signature = (key or _SIGNING_KEY).sign(
        signing_input.encode("ascii"),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    return f"{signing_input}.{_b64url(signature)}"


class FakeLinkedInClient(LinkedInOIDCClient):
    def __init__(self) -> None:
        super().__init__()
        self.discovery_calls = 0
        self.exchange_calls: list[dict] = []
        self.userinfo_calls: list[dict] = []
        self.id_token_subject = "phase4b-subject-a"
        self.id_token_nonce: str | None = None
        self.access_token = ACCESS_TOKEN
        self.refresh_token: str | None = REFRESH_TOKEN
        self.expires_in: int | None = 1234
        self.refresh_expires_in: int | None = 7200
        self.scopes = ("openid", "profile", "email")
        self.discovery_error: LinkedInOIDCError | None = None
        self.exchange_error: LinkedInOIDCError | None = None
        self.userinfo_error: LinkedInOIDCError | None = None
        self.userinfo_payload = {
            "sub": "phase4b-subject-a",
            "name": PROFILE_NAME,
            "given_name": "Phase4B",
            "family_name": "Member",
            "email": PROFILE_EMAIL,
            "email_verified": True,
            "locale": "en-US",
            "picture": PICTURE_URL,
        }

    def discover(self, *, force: bool = False):
        self.discovery_calls += 1
        if self.discovery_error:
            raise self.discovery_error
        return DISCOVERY

    def get_jwks(self, discovery, *, force: bool = False):
        return JWKS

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
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            token_type="Bearer",
            scopes=self.scopes,
            access_token_expires_in=self.expires_in,
            refresh_token_expires_in=self.refresh_expires_in,
            id_token=_make_id_token(
                claims={
                    "sub": self.id_token_subject,
                    **(
                        {"nonce": self.id_token_nonce}
                        if self.id_token_nonce is not None
                        else {}
                    ),
                }
            ),
        )

    def fetch_userinfo(self, access_token, *, userinfo_endpoint):
        self.userinfo_calls.append(
            {
                "access_token": access_token,
                "userinfo_endpoint": userinfo_endpoint,
            }
        )
        if self.userinfo_error:
            raise self.userinfo_error
        return dict(self.userinfo_payload)


@pytest.fixture
def fake_linkedin():
    fake = FakeLinkedInClient()
    app.dependency_overrides[get_linkedin_oidc_client] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_linkedin_oidc_client, None)


def _login(email: str) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _create_workspace() -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase4b-owner-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase4B Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Phase4B Workspace {suffix}",
            slug=f"phase4b-{suffix}",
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
                role=ROLE_OWNER,
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        user_id = user.id
        workspace_id = workspace.id
    client = _login(email)
    response = client.get("/api/integrations/linkedin/status")
    assert response.status_code == 200, response.text
    return {
        "client": client,
        "email": email,
        "user_id": user_id,
        "workspace_id": workspace_id,
    }


def _add_member(workspace_id: int, role: str) -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase4b-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase4B {role} {suffix}",
            email=email,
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
        user_id = user.id
    client = _login(email)
    response = client.get("/api/integrations/linkedin/status")
    assert response.status_code == 200, response.text
    return {"client": client, "user_id": user_id, "email": email}


def _second_workspace(user_id: int) -> int:
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        workspace = Workspace(
            name=f"Phase4B Second {suffix}",
            slug=f"phase4b-second-{suffix}",
            owner_user_id=user_id,
            is_demo=False,
            is_active=True,
        )
        db.add(workspace)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user_id,
                role=ROLE_OWNER,
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return workspace.id


def _start_connect(
    client: TestClient,
    *,
    accept: bool = True,
    fake: FakeLinkedInClient | None = None,
    echo_nonce: bool = False,
) -> tuple[str, dict]:
    response = client.post(
        "/api/integrations/linkedin/connect",
        json={
            "consent_accepted": accept,
            "consent_version": "2026-11-28.1",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    parsed = urlparse(payload["authorization_url"])
    query = parse_qs(parsed.query)
    if fake is not None:
        transaction = _transaction_for_state(query["state"][0])
        fake.id_token_nonce = transaction.nonce if echo_nonce else None
    return payload["authorization_url"], query


def _state_from_url(authorization_url: str) -> str:
    return parse_qs(urlparse(authorization_url).query)["state"][0]


def _callback(
    client: TestClient,
    state: str,
    *,
    code: str | None = "phase4b-code",
    error: str | None = None,
):
    params = {"state": state}
    if code is not None:
        params["code"] = code
    if error is not None:
        params["error"] = error
    return client.get(
        "/api/integrations/linkedin/callback",
        params=params,
        follow_redirects=False,
    )


def _transaction_for_state(state: str) -> LinkedInOAuthTransaction:
    with SessionLocal() as db:
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.state_hash == state_hash(state))
            .one()
        )
        db.expunge(transaction)
        return transaction


def _connection_for(workspace_id: int, user_id: int) -> LinkedInConnection | None:
    with SessionLocal() as db:
        connection = (
            db.query(LinkedInConnection)
            .filter(
                LinkedInConnection.workspace_id == workspace_id,
                LinkedInConnection.user_id == user_id,
            )
            .first()
        )
        if connection is not None:
            db.expunge(connection)
        return connection


def _connected_workspace(fake: FakeLinkedInClient, *, subject: str = "phase4b-subject-a") -> dict:
    workspace = _create_workspace()
    fake.id_token_subject = subject
    authorization_url, _ = _start_connect(
        workspace["client"],
        fake=fake,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    response = _callback(workspace["client"], state)
    assert response.status_code == 303, response.text
    assert response.headers["location"].endswith("linkedin=connected"), response.headers["location"]
    return workspace


def test_status_requires_authentication():
    client = TestClient(app)
    response = client.get("/api/integrations/linkedin/status")
    assert response.status_code == 401


def test_status_is_honest_and_does_not_leak_credentials(fake_linkedin):
    workspace = _create_workspace()
    response = workspace["client"].get("/api/integrations/linkedin/status")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["state"] == "not_connected"
    assert data["configured"] is True
    assert data["encryption_ready"] is True
    assert data["can_connect"] is True
    assert data["connection"] is None
    assert data["scopes"] == ["openid", "profile", "email"]
    assert data["disclosure"]["scope_descriptions"]["openid"]
    assert "not verify" in data["disclosure"]["identity_notice"].lower()
    assert settings.LINKEDIN_CLIENT_SECRET not in response.text
    assert "access_token" not in response.text
    assert "refresh_token" not in response.text


def test_status_reports_unavailable_without_fake_connection(monkeypatch, fake_linkedin):
    workspace = _create_workspace()
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "")
    monkeypatch.setattr(settings, "LINKEDIN_REDIRECT_URI", "")
    response = workspace["client"].get("/api/integrations/linkedin/status")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["state"] == "unavailable"
    assert data["configured"] is False
    assert data["can_connect"] is False
    assert data["connection"] is None


def test_connect_requires_consent_csrf_and_permission(fake_linkedin):
    workspace = _create_workspace()
    client = workspace["client"]

    response = client.post(
        "/api/integrations/linkedin/connect",
        json={"consent_accepted": False, "consent_version": "2026-11-28.1"},
    )
    assert response.status_code == 422
    response = client.post(
        "/api/integrations/linkedin/connect",
        json={"consent_accepted": True, "consent_version": "old-version"},
    )
    assert response.status_code == 409

    csrf = client.headers.pop("X-CSRF-Token")
    try:
        response = client.post(
            "/api/integrations/linkedin/connect",
            json={"consent_accepted": True, "consent_version": "2026-11-28.1"},
        )
        assert response.status_code == 403
    finally:
        client.headers["X-CSRF-Token"] = csrf

    viewer = _add_member(workspace["workspace_id"], ROLE_VIEWER)
    response = viewer["client"].get("/api/integrations/linkedin/status")
    assert response.status_code == 200
    assert response.json()["can_connect"] is False
    response = viewer["client"].post(
        "/api/integrations/linkedin/connect",
        json={"consent_accepted": True, "consent_version": "2026-11-28.1"},
    )
    assert response.status_code == 403

    with SessionLocal() as db:
        assert (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.workspace_id == workspace["workspace_id"])
            .count()
            == 0
        )


def test_connect_uses_state_nonce_and_optional_pkce(fake_linkedin, monkeypatch):
    workspace = _create_workspace()
    authorization_url, params = _start_connect(workspace["client"])
    assert params["response_type"] == ["code"]
    assert params["client_id"] == [CLIENT_ID]
    assert params["scope"] == ["openid profile email"]
    assert params["state"]
    assert params["nonce"]
    assert "code_challenge" not in params
    assert "code_challenge_method" not in params
    assert "client_secret" not in authorization_url
    assert settings.LINKEDIN_CLIENT_SECRET not in authorization_url

    state = _state_from_url(authorization_url)
    transaction = _transaction_for_state(state)
    assert transaction.state_hash == state_hash(state)
    assert transaction.state_hash != state
    assert len(transaction.state_hash) == 64
    assert transaction.nonce == params["nonce"][0]
    assert transaction.code_verifier_encrypted is None
    assert transaction.consent_version == "2026-11-28.1"
    assert transaction.expires_at - transaction.created_at == timedelta(minutes=10)

    monkeypatch.setattr(settings, "LINKEDIN_PKCE_ENABLED", True)
    pkce_url, pkce_params = _start_connect(workspace["client"])
    assert pkce_params["code_challenge_method"] == ["S256"]
    assert len(pkce_params["code_challenge"][0]) == 43
    pkce_state = pkce_params["state"][0]
    pkce_transaction = _transaction_for_state(pkce_state)
    assert pkce_transaction.code_verifier_encrypted
    assert pkce_transaction.code_verifier_key_version is not None
    assert pkce_params["code_challenge"][0] not in pkce_transaction.code_verifier_encrypted
    assert pkce_url != authorization_url

    with SessionLocal() as db:
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "linkedin.oauth_started",
            )
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert audit is not None
        assert state not in (audit.metadata_json or "")
        assert pkce_params["state"][0] not in (audit.metadata_json or "")


def test_callback_happy_path_encrypts_tokens_and_stores_no_profile(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    workspace_id = workspace["workspace_id"]
    user_id = workspace["user_id"]
    connection = _connection_for(workspace_id, user_id)
    assert connection is not None
    assert connection.provider_subject == "phase4b-subject-a"
    assert connection.scopes == "openid profile email"
    assert connection.token_type == "Bearer"
    assert connection.consent_version == "2026-11-28.1"
    assert connection.access_token_expires_at is not None
    assert connection.refresh_token_expires_at is not None
    assert abs(
        (
            connection.access_token_expires_at
            - (connection.connected_at + timedelta(seconds=1234))
        ).total_seconds()
    ) < 5
    assert connection.access_token_encrypted != ACCESS_TOKEN
    assert connection.refresh_token_encrypted != REFRESH_TOKEN
    assert ACCESS_TOKEN not in (connection.access_token_encrypted or "")
    assert PROFILE_EMAIL not in (connection.access_token_encrypted or "")

    access_token = decrypt_bound_text(
        connection.access_token_encrypted,
        key_version=connection.access_token_key_version,
        aad=connection_aad(
            workspace_id=workspace_id,
            user_id=user_id,
            connection_id=connection.id,
            field="access-token",
        ),
    )
    refresh_token = decrypt_bound_text(
        connection.refresh_token_encrypted,
        key_version=connection.refresh_token_key_version,
        aad=connection_aad(
            workspace_id=workspace_id,
            user_id=user_id,
            connection_id=connection.id,
            field="refresh-token",
        ),
    )
    assert access_token == ACCESS_TOKEN
    assert refresh_token == REFRESH_TOKEN

    with SessionLocal() as db:
        transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.workspace_id == workspace_id)
            .one()
        )
        assert transaction.status == "completed"
        assert transaction.consumed_at is not None
        assert transaction.code_verifier_encrypted is None

    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "connected"
    assert status["can_connect"] is False
    assert status["can_disconnect"] is True
    assert status["connection"]["scopes"] == ["openid", "profile", "email"]
    assert status["connection"]["credential_status"] == "valid"
    assert status["connection"]["access_token_expires_at"]
    assert "provider_subject" not in status["connection"]
    assert "access_token" not in status["connection"]
    assert "refresh_token" not in status["connection"]
    assert ACCESS_TOKEN not in json.dumps(status)
    assert PROFILE_EMAIL not in json.dumps(status)


def test_callback_rejects_reused_expired_and_wrong_session_state(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    client = workspace["client"]
    authorization_url, _ = _start_connect(
        client,
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    first = _callback(client, state)
    assert first.status_code == 303
    exchange_count = len(fake_linkedin.exchange_calls)
    reused = _callback(client, state)
    assert reused.status_code == 303
    assert reused.headers["location"].endswith("linkedin=invalid_state")
    assert len(fake_linkedin.exchange_calls) == exchange_count

    expired_url, _ = _start_connect(
        client,
        fake=fake_linkedin,
        echo_nonce=True,
    )
    expired_state = _state_from_url(expired_url)
    with SessionLocal() as db:
        expired_transaction = (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.state_hash == state_hash(expired_state))
            .one()
        )
        expired_transaction.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    expired = _callback(client, expired_state)
    assert expired.status_code == 303
    assert expired.headers["location"].endswith("linkedin=expired")
    assert len(fake_linkedin.exchange_calls) == exchange_count

    foreign_url, _ = _start_connect(
        client,
        fake=fake_linkedin,
        echo_nonce=True,
    )
    foreign_state = _state_from_url(foreign_url)
    other = _create_workspace()
    mismatch = _callback(other["client"], foreign_state)
    assert mismatch.status_code == 303
    assert mismatch.headers["location"].endswith("linkedin=invalid_state")
    assert len(fake_linkedin.exchange_calls) == exchange_count

    unknown = _callback(client, "not-a-real-state")
    assert unknown.status_code == 303
    assert unknown.headers["location"].endswith("linkedin=invalid_state")


def test_callback_handles_declined_and_token_exchange_errors(fake_linkedin):
    workspace = _create_workspace()
    client = workspace["client"]
    authorization_url, _ = _start_connect(
        client,
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    declined = _callback(client, state, code=None, error="access_denied")
    assert declined.status_code == 303
    assert declined.headers["location"].endswith("linkedin=denied")
    transaction = _transaction_for_state(state)
    assert transaction.status == "denied"
    assert _connection_for(workspace["workspace_id"], workspace["user_id"]) is None

    authorization_url, _ = _start_connect(
        client,
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    fake_linkedin.exchange_error = LinkedInOIDCError(
        "authorization_code_rejected",
        "Synthetic token exchange failure.",
    )
    failed = _callback(client, state)
    assert failed.status_code == 303
    assert failed.headers["location"].endswith("linkedin=error")
    transaction = _transaction_for_state(state)
    assert transaction.status == "failed"
    assert transaction.error_code == "authorization_code_rejected"
    assert _connection_for(workspace["workspace_id"], workspace["user_id"]) is None


def test_callback_requires_nonce_when_configured(fake_linkedin, monkeypatch):
    workspace = _create_workspace()
    monkeypatch.setattr(settings, "LINKEDIN_REQUIRE_ID_TOKEN_NONCE", True)
    authorization_url, _ = _start_connect(
        workspace["client"],
        fake=fake_linkedin,
        echo_nonce=False,
    )
    state = _state_from_url(authorization_url)
    response = _callback(workspace["client"], state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=error")
    transaction = _transaction_for_state(state)
    assert transaction.status == "failed"
    assert transaction.error_code == "id_token_nonce_missing"
    assert _connection_for(workspace["workspace_id"], workspace["user_id"]) is None


def test_missing_provider_expiry_is_not_invented(fake_linkedin):
    workspace = _create_workspace()
    fake_linkedin.expires_in = None
    fake_linkedin.refresh_expires_in = None
    authorization_url, _ = _start_connect(
        workspace["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    response = _callback(workspace["client"], state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=connected")
    connection = _connection_for(workspace["workspace_id"], workspace["user_id"])
    assert connection is not None
    assert connection.access_token_expires_at is None
    assert connection.refresh_token_expires_at is None
    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "connected"
    assert status["connection"]["access_token_expires_at"] is None


def test_tokens_are_bound_to_the_exact_connection_aad(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    connection = _connection_for(workspace["workspace_id"], workspace["user_id"])
    assert connection is not None
    with pytest.raises(CredentialDecryptionError):
        decrypt_bound_text(
            connection.access_token_encrypted,
            key_version=connection.access_token_key_version,
            aad=connection_aad(
                workspace_id=workspace["workspace_id"] + 1,
                user_id=workspace["user_id"],
                connection_id=connection.id,
                field="access-token",
            ),
        )
    with pytest.raises(CredentialDecryptionError):
        decrypt_bound_text(
            connection.access_token_encrypted,
            key_version=connection.access_token_key_version,
            aad=connection_aad(
                workspace_id=workspace["workspace_id"],
                user_id=workspace["user_id"],
                connection_id=connection.id,
                field="refresh-token",
            ),
        )


def test_disconnect_cancels_a_pending_authorization(fake_linkedin):
    workspace = _create_workspace()
    authorization_url, _ = _start_connect(
        workspace["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    response = workspace["client"].delete("/api/integrations/linkedin/connection")
    assert response.status_code == 200
    assert response.json()["state"] == "not_connected"
    assert "pending" in response.json()["message"].lower()
    transaction = _transaction_for_state(state)
    assert transaction.status == "superseded"
    exchange_count = len(fake_linkedin.exchange_calls)
    callback = _callback(workspace["client"], state)
    assert callback.status_code == 303
    assert callback.headers["location"].endswith("linkedin=invalid_state")
    assert len(fake_linkedin.exchange_calls) == exchange_count


def test_connect_fails_closed_without_server_encryption(monkeypatch, fake_linkedin):
    workspace = _create_workspace()
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_KEYS", "")
    response = workspace["client"].post(
        "/api/integrations/linkedin/connect",
        json={"consent_accepted": True, "consent_version": "2026-11-28.1"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "credential_encryption_unavailable"
    with SessionLocal() as db:
        assert (
            db.query(LinkedInOAuthTransaction)
            .filter(LinkedInOAuthTransaction.workspace_id == workspace["workspace_id"])
            .count()
            == 0
        )


def test_duplicate_and_conflicting_subject_policy(fake_linkedin):
    first = _connected_workspace(fake_linkedin)
    # Another member in the same workspace tries to bind the same pairwise sub.
    member = _add_member(first["workspace_id"], ROLE_MEMBER)
    fake_linkedin.id_token_subject = "phase4b-subject-a"
    member_url, _ = _start_connect(
        member["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    member_state = _state_from_url(member_url)
    member_result = _callback(member["client"], member_state)
    assert member_result.status_code == 303
    assert member_result.headers["location"].endswith("linkedin=conflict")
    assert _connection_for(first["workspace_id"], member["user_id"]) is None

    original = _connection_for(first["workspace_id"], first["user_id"])
    assert original is not None
    original_ciphertext = original.access_token_encrypted

    fake_linkedin.id_token_subject = "phase4b-subject-different"
    different_url, _ = _start_connect(
        first["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    different_state = _state_from_url(different_url)
    different = _callback(first["client"], different_state)
    assert different.status_code == 303
    assert different.headers["location"].endswith("linkedin=conflict")
    unchanged = _connection_for(first["workspace_id"], first["user_id"])
    assert unchanged.access_token_encrypted == original_ciphertext

    fake_linkedin.id_token_subject = "phase4b-subject-a"
    reconnect_url, _ = _start_connect(
        first["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    reconnect_state = _state_from_url(reconnect_url)
    reconnect = _callback(first["client"], reconnect_state)
    assert reconnect.status_code == 303
    assert reconnect.headers["location"].endswith("linkedin=reconnected")
    reconnected = _connection_for(first["workspace_id"], first["user_id"])
    assert reconnected.id == original.id
    assert reconnected.access_token_encrypted != original_ciphertext
    with SessionLocal() as db:
        count = (
            db.query(LinkedInConnection)
            .filter(LinkedInConnection.workspace_id == first["workspace_id"])
            .count()
        )
        assert count == 1
        actions = {
            row.action
            for row in db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == first["workspace_id"],
                AuditEvent.action.like("linkedin.%"),
            )
            .all()
        }
    assert "linkedin.connected" in actions
    assert "linkedin.reconnected" in actions


def test_same_pairwise_subject_can_connect_in_another_workspace(fake_linkedin):
    first = _connected_workspace(fake_linkedin)
    second_workspace_id = _second_workspace(first["user_id"])
    response = first["client"].post(f"/api/workspaces/{second_workspace_id}/select")
    assert response.status_code == 200, response.text
    fake_linkedin.id_token_subject = "phase4b-subject-a"
    authorization_url, _ = _start_connect(
        first["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    response = _callback(first["client"], state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=connected")
    assert _connection_for(first["workspace_id"], first["user_id"]) is not None
    assert _connection_for(second_workspace_id, first["user_id"]) is not None


def test_workspace_isolation_and_local_disconnect(fake_linkedin):
    first = _connected_workspace(fake_linkedin)
    second = _create_workspace()
    assert second["workspace_id"] != first["workspace_id"]

    second_status = second["client"].get("/api/integrations/linkedin/status").json()
    assert second_status["state"] == "not_connected"
    assert second_status["connection"] is None
    second_profile = second["client"].get("/api/integrations/linkedin/profile")
    assert second_profile.status_code == 409
    second_delete = second["client"].delete("/api/integrations/linkedin/connection")
    assert second_delete.status_code == 200
    assert second_delete.json()["state"] == "not_connected"
    assert _connection_for(first["workspace_id"], first["user_id"]) is not None

    response = first["client"].delete("/api/integrations/linkedin/connection")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["state"] == "disconnected"
    assert data["remote_revocation"] is False
    assert "not contacted" in data["message"]
    assert _connection_for(first["workspace_id"], first["user_id"]) is None
    status = first["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "not_connected"
    with SessionLocal() as db:
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == first["workspace_id"],
                AuditEvent.action == "linkedin.disconnected",
            )
            .one()
        )
        assert "remote_revocation" in (audit.metadata_json or "")


def test_profile_is_fetched_on_demand_and_not_persisted(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "connected"
    assert fake_linkedin.userinfo_calls == []

    response = workspace["client"].get("/api/integrations/linkedin/profile")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["name"] == PROFILE_NAME
    assert data["email"] == PROFILE_EMAIL
    assert data["email_verified"] is True
    assert data["persisted"] is False
    assert data["source"].startswith("LinkedIn userinfo")
    assert len(fake_linkedin.userinfo_calls) == 1
    assert fake_linkedin.userinfo_calls[0]["access_token"] == ACCESS_TOKEN
    assert fake_linkedin.userinfo_calls[0]["userinfo_endpoint"] == LINKEDIN_USERINFO_ENDPOINT

    connection = _connection_for(workspace["workspace_id"], workspace["user_id"])
    assert connection is not None
    assert connection.last_verified_at is not None
    with SessionLocal() as db:
        columns = {
            column["name"]
            for column in inspect(db.get_bind()).get_columns(
                "linkedin_connections"
            )
        }
        assert {"name", "email", "picture"}.isdisjoint(columns)
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "linkedin.profile_fetched",
            )
            .one()
        )
        metadata = audit.metadata_json or ""
        assert "fields" in metadata
        assert PROFILE_EMAIL not in metadata
        assert PROFILE_NAME not in metadata
        assert PICTURE_URL not in metadata

    with SessionLocal() as db:
        connection = (
            db.query(LinkedInConnection)
            .filter(LinkedInConnection.id == connection.id)
            .one()
        )
        connection.access_token_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "expired"
    expired_profile = workspace["client"].get("/api/integrations/linkedin/profile")
    assert expired_profile.status_code == 409
    assert len(fake_linkedin.userinfo_calls) == 1


def test_profile_reauthorization_and_subject_mismatch(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    fake_linkedin.userinfo_error = LinkedInOIDCError(
        "reauthorization_required",
        "Synthetic 401.",
    )
    response = workspace["client"].get("/api/integrations/linkedin/profile")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "linkedin_reauthorization_required"
    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "expired"

    # Reauthorize and then return a different subject from userinfo.
    fake_linkedin.userinfo_error = None
    fake_linkedin.id_token_subject = "phase4b-subject-a"
    authorization_url, _ = _start_connect(
        workspace["client"],
        fake=fake_linkedin,
        echo_nonce=True,
    )
    state = _state_from_url(authorization_url)
    response = _callback(workspace["client"], state)
    assert response.status_code == 303
    assert response.headers["location"].endswith("linkedin=reconnected")
    fake_linkedin.userinfo_payload = {
        **fake_linkedin.userinfo_payload,
        "sub": "phase4b-subject-other",
    }
    mismatch = workspace["client"].get("/api/integrations/linkedin/profile")
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"]["code"] == "linkedin_subject_mismatch"
    status = workspace["client"].get("/api/integrations/linkedin/status").json()
    assert status["state"] == "expired"


def test_id_token_validation_checks_signature_algorithm_issuer_audience_times_and_nonce(
    monkeypatch,
):
    client = LinkedInOIDCClient()
    monkeypatch.setattr(
        client,
        "get_jwks",
        lambda discovery, force=False: JWKS,
    )

    now = int(time.time())
    valid = _make_id_token(claims={"nonce": "expected-nonce"})
    validated = client.validate_id_token(
        valid,
        discovery=DISCOVERY,
        client_id=CLIENT_ID,
        expected_nonce="expected-nonce",
    )
    assert validated.subject == "phase4b-subject-a"
    assert validated.nonce_echoed is True

    missing_nonce = _make_id_token()
    accepted = client.validate_id_token(
        missing_nonce,
        discovery=DISCOVERY,
        client_id=CLIENT_ID,
        expected_nonce="expected-nonce",
    )
    assert accepted.nonce_echoed is False
    with pytest.raises(LinkedInOIDCError) as exc:
        client.validate_id_token(
            missing_nonce,
            discovery=DISCOVERY,
            client_id=CLIENT_ID,
            expected_nonce="expected-nonce",
            require_nonce=True,
        )
    assert exc.value.code == "id_token_nonce_missing"

    cases = [
        (
            _make_id_token(claims={"nonce": "wrong-nonce"}),
            "id_token_nonce_invalid",
        ),
        (
            _make_id_token(key=_ALTERNATE_KEY),
            "id_token_signature_invalid",
        ),
        (
            _make_id_token(header={"alg": "none"}),
            "id_token_algorithm_invalid",
        ),
        (
            _make_id_token(claims={"iss": "https://www.linkedin.com"}),
            "id_token_issuer_invalid",
        ),
        (
            _make_id_token(claims={"aud": "another-client"}),
            "id_token_audience_invalid",
        ),
        (
            _make_id_token(claims={"exp": now - 3600}),
            "id_token_expired",
        ),
        (
            _make_id_token(claims={"iat": now + 3600}),
            "id_token_issued_at_invalid",
        ),
        (
            _make_id_token(claims={"iat": now - 3600}),
            "id_token_issued_at_invalid",
        ),
        (
            _make_id_token(header={"kid": None}),
            "id_token_invalid",
        ),
    ]
    for token, expected_code in cases:
        with pytest.raises(LinkedInOIDCError) as exc:
            client.validate_id_token(
                token,
                discovery=DISCOVERY,
                client_id=CLIENT_ID,
                expected_nonce="expected-nonce",
            )
        assert exc.value.code == expected_code


def _install_mock_http(monkeypatch, handler):
    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(linkedin_oidc_module.httpx, "Client", factory)


def test_real_token_exchange_parses_provider_response(monkeypatch):
    client = LinkedInOIDCClient()
    requests = []

    def handler(request: httpx.Request):
        assert request.url == httpx.URL(LINKEDIN_TOKEN_ENDPOINT)
        assert request.method == "POST"
        form = parse_qs(request.content.decode("ascii"))
        requests.append(form)
        return httpx.Response(
            200,
            json={
                "access_token": ACCESS_TOKEN,
                "refresh_token": REFRESH_TOKEN,
                "token_type": "bearer",
                "expires_in": 1234,
                "refresh_token_expires_in": 7200,
                "scope": "openid profile email",
                "id_token": "phase4b.header.signature",
            },
        )

    _install_mock_http(monkeypatch, handler)
    token_set = client.exchange_code(
        code="phase4b-code",
        redirect_uri=settings.LINKEDIN_REDIRECT_URI,
        client_id=CLIENT_ID,
        token_endpoint=LINKEDIN_TOKEN_ENDPOINT,
        code_verifier="phase4b-verifier",
    )
    assert requests
    assert requests[0]["grant_type"] == ["authorization_code"]
    assert requests[0]["client_id"] == [CLIENT_ID]
    assert requests[0]["client_secret"] == [settings.LINKEDIN_CLIENT_SECRET]
    assert requests[0]["code_verifier"] == ["phase4b-verifier"]
    assert token_set.access_token == ACCESS_TOKEN
    assert token_set.refresh_token == REFRESH_TOKEN
    assert token_set.token_type == "Bearer"
    assert token_set.scopes == ("openid", "profile", "email")
    assert token_set.access_token_expires_in == 1234
    assert token_set.refresh_token_expires_in == 7200


def test_real_token_exchange_normalizes_errors_without_secret_material(monkeypatch):
    client = LinkedInOIDCClient()

    def handler(request: httpx.Request):
        return httpx.Response(
            400,
            json={
                "error": "invalid_grant",
                "error_description": "Synthetic provider detail with " + ACCESS_TOKEN,
            },
        )

    _install_mock_http(monkeypatch, handler)
    with pytest.raises(LinkedInOIDCError) as exc:
        client.exchange_code(
            code="phase4b-code",
            redirect_uri=settings.LINKEDIN_REDIRECT_URI,
            client_id=CLIENT_ID,
            token_endpoint=LINKEDIN_TOKEN_ENDPOINT,
        )
    assert exc.value.code == "authorization_code_rejected"
    assert ACCESS_TOKEN not in str(exc.value)
    assert settings.LINKEDIN_CLIENT_SECRET not in str(exc.value)


def test_real_userinfo_parses_and_validates_own_profile(monkeypatch):
    client = LinkedInOIDCClient()
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "sub": "phase4b-subject-a",
                "name": PROFILE_NAME,
                "given_name": "Phase4B",
                "family_name": "Member",
                "email": PROFILE_EMAIL,
                "email_verified": True,
                "locale": "en-US",
                "picture": PICTURE_URL,
            },
        )

    _install_mock_http(monkeypatch, handler)
    profile = client.fetch_userinfo(
        ACCESS_TOKEN,
        userinfo_endpoint=LINKEDIN_USERINFO_ENDPOINT,
    )
    assert seen["url"] == LINKEDIN_USERINFO_ENDPOINT
    assert seen["authorization"] == f"Bearer {ACCESS_TOKEN}"
    assert profile["sub"] == "phase4b-subject-a"
    assert profile["email"] == PROFILE_EMAIL
    assert profile["email_verified"] is True
    assert profile["picture"] == PICTURE_URL


def test_real_userinfo_maps_unauthorized_and_invalid_picture(monkeypatch):
    client = LinkedInOIDCClient()

    def unauthorized(request: httpx.Request):
        return httpx.Response(401, json={"message": "expired"})

    _install_mock_http(monkeypatch, unauthorized)
    with pytest.raises(LinkedInOIDCError) as exc:
        client.fetch_userinfo(
            ACCESS_TOKEN,
            userinfo_endpoint=LINKEDIN_USERINFO_ENDPOINT,
        )
    assert exc.value.code == "reauthorization_required"

    def unsafe_picture(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "sub": "phase4b-subject-a",
                "picture": "javascript:window.__xss=1",
            },
        )

    _install_mock_http(monkeypatch, unsafe_picture)
    with pytest.raises(LinkedInOIDCError) as exc:
        client.fetch_userinfo(
            ACCESS_TOKEN,
            userinfo_endpoint=LINKEDIN_USERINFO_ENDPOINT,
        )
    assert exc.value.code == "provider_response_invalid"


def test_discovery_validation_rejects_wrong_issuer_and_insecure_endpoints():
    assert validate_discovery(DISCOVERY) == DISCOVERY
    with pytest.raises(LinkedInOIDCError) as exc:
        validate_discovery({**DISCOVERY, "issuer": "https://www.linkedin.com"})
    assert exc.value.code == "discovery_invalid"

    with pytest.raises(LinkedInOIDCError) as exc:
        validate_discovery(
            {
                **DISCOVERY,
                "token_endpoint": "http://www.linkedin.com/oauth/v2/accessToken",
            }
        )
    assert exc.value.code == "discovery_invalid"

    with pytest.raises(LinkedInOIDCError) as exc:
        validate_discovery(
            {
                **DISCOVERY,
                "id_token_signing_alg_values_supported": ["HS256"],
            }
        )
    assert exc.value.code == "discovery_invalid"


def test_audit_never_contains_tokens_codes_state_or_profile_values(fake_linkedin):
    workspace = _connected_workspace(fake_linkedin)
    profile_response = workspace["client"].get("/api/integrations/linkedin/profile")
    assert profile_response.status_code == 200
    with SessionLocal() as db:
        audits = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action.like("linkedin.%"),
            )
            .all()
        )
    assert audits
    serialized = "\n".join(audit.metadata_json or "" for audit in audits)
    for sensitive in (
        ACCESS_TOKEN,
        REFRESH_TOKEN,
        PROFILE_EMAIL,
        PROFILE_NAME,
        PICTURE_URL,
        "phase4b-code",
        "phase4b-subject-a",
        "expected-nonce",
    ):
        assert sensitive not in serialized
    assert "client_secret" not in serialized
