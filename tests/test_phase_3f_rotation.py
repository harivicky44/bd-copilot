"""Phase 3F credential key-version inventory and re-encryption tests."""

from __future__ import annotations

import base64
import json
import secrets
import uuid

from fastapi.testclient import TestClient

from backend.app.ai.credentials import decrypt_secret
from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIProviderCredential,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)

PASSWORD = "Phase3F-Rotation-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
SECRET = "phase3f-rotation-credential-0123456789"
GEMINI_MODEL = "gemini-4-hydrogen"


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
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3f-rotate-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Rotation Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Rotation Workspace {suffix}",
            slug=f"rotation-{suffix}",
            owner_user_id=owner.id,
            is_demo=False,
            is_active=True,
        )
        db.add(workspace)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=owner.id,
                role="Owner",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return {
            "workspace_id": workspace.id,
            "owner_id": owner.id,
            "client": _login(email),
        }


def _add_member(workspace_id: int, role: str) -> TestClient:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3f-rotate-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Rotation {role} {suffix}",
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
        return _login(email)


def _configure(client: TestClient):
    response = client.put(
        "/api/ai/providers/gemini",
        json={
            "api_key": SECRET,
            "allowed_models": [GEMINI_MODEL],
            "is_enabled": True,
        },
    )
    assert response.status_code == 200, response.text


def test_reencrypts_credentials_to_active_key_version(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.encryption_key_version == 1
    original_keys = settings.AI_CREDENTIAL_ENCRYPTION_KEYS
    new_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setattr(
        settings,
        "AI_CREDENTIAL_ENCRYPTION_KEYS",
        f"{original_keys},2:{new_key}",
    )
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION", 2)

    providers = client.get("/api/ai/providers")
    assert providers.status_code == 200, providers.text
    encryption = providers.json()["encryption"]
    assert encryption["active_key_version"] == 2
    assert {"version": 1, "credential_count": 1} in encryption["key_versions_in_use"]

    response = client.post("/api/ai/encryption/reencrypt")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reencrypted_count"] == 1
    assert body["active_key_version"] == 2
    assert {"version": 2, "credential_count": 1} in body["key_versions_in_use"]
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.encryption_key_version == 2
        assert SECRET not in (record.encrypted_secret or "")
        assert decrypt_secret(
            record.encrypted_secret,
            key_version=2,
            workspace_id=workspace["workspace_id"],
            provider_key="gemini",
        ) == SECRET

    # The old key can now be removed and the credential remains usable.
    monkeypatch.setattr(
        settings,
        "AI_CREDENTIAL_ENCRYPTION_KEYS",
        f"2:{new_key}",
    )
    assert client.get("/api/ai/providers").status_code == 200


def test_missing_old_key_fails_closed_without_silent_replacement(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    original_keys = settings.AI_CREDENTIAL_ENCRYPTION_KEYS
    new_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setattr(
        settings,
        "AI_CREDENTIAL_ENCRYPTION_KEYS",
        f"2:{new_key}",
    )
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION", 2)
    response = client.post("/api/ai/encryption/reencrypt")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "credential_rotation_key_unavailable"
    assert SECRET not in response.text
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.encryption_key_version == 1
        events = (
            db.query(AIProviderCredential)
            .filter(AIProviderCredential.workspace_id == workspace["workspace_id"])
            .count()
        )
        assert events == 1
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_KEYS", original_keys)
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION", 1)


def test_member_cannot_trigger_reencryption():
    workspace = _new_workspace()
    _configure(workspace["client"])
    member = _add_member(workspace["workspace_id"], "Member")
    response = member.post("/api/ai/encryption/reencrypt")
    assert response.status_code == 403
