"""Phase 3A provider architecture, credential security and usage tests."""

import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.ai.credentials import (
    CredentialDecryptionError,
    CredentialEncryptionUnavailable,
    decrypt_secret,
    encrypt_secret,
    encryption_status,
    redact_secret,
)
from backend.app.ai.errors import (
    AIProviderAdapterNotImplementedError,
    AIUnsupportedProviderError,
    AIVerificationUnavailableError,
)
from backend.app.ai.registry import get_adapter, provider_keys
from backend.app.ai.types import AIMessage, AIRequest
from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIProviderCredential,
    AIUsagePolicy,
    AuditEvent,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.ai_provider_service import record_usage

PASSWORD = "Phase3A-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_ALT_MODEL = "gemini-3.1-flash-lite"
SECRET = "gemini-test-credential-0123456789"
SECRET_TWO = "gemini-replacement-credential-9876543210"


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
    email = f"phase3a-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase3A Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase3A Workspace {suffix}",
            slug=f"phase3a-{suffix}",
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
            "owner_email": email,
            "client": _login(email),
        }


def _add_member(workspace_id: int, role: str) -> dict:
    suffix = _suffix()
    email = f"phase3a-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase3A {role} {suffix}",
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
        return {"user_id": user.id, "email": email, "client": _login(email)}


def _record_usage(**kwargs):
    with SessionLocal() as db:
        return record_usage(db, **kwargs)


def _configure_gemini(
    client: TestClient,
    *,
    secret: str = SECRET,
    models: list[str] | None = None,
    enabled: bool = True,
):
    response = client.put(
        "/api/ai/providers/gemini",
        json={
            "api_key": secret,
            "allowed_models": models or [GEMINI_MODEL],
            "is_enabled": enabled,
        },
    )
    assert response.status_code == 200, response.text
    return response


def test_credential_encryption_roundtrip_binding_and_redaction():
    suffix = _suffix()
    workspace_id = 900000 + int(suffix[:4], 16)
    provider_key = "gemini"
    ciphertext, key_version = encrypt_secret(
        SECRET,
        workspace_id=workspace_id,
        provider_key=provider_key,
    )
    assert SECRET not in ciphertext
    assert decrypt_secret(
        ciphertext,
        key_version=key_version,
        workspace_id=workspace_id,
        provider_key=provider_key,
    ) == SECRET

    with pytest.raises(CredentialDecryptionError):
        decrypt_secret(
            ciphertext,
            key_version=key_version,
            workspace_id=workspace_id + 1,
            provider_key=provider_key,
        )
    with pytest.raises(CredentialDecryptionError):
        decrypt_secret(
            ciphertext,
            key_version=key_version,
            workspace_id=workspace_id,
            provider_key="openai",
        )
    with pytest.raises(CredentialDecryptionError):
        decrypt_secret(
            ciphertext[:-4] + "AAAA",
            key_version=key_version,
            workspace_id=workspace_id,
            provider_key=provider_key,
        )
    assert redact_secret(SECRET) == "[redacted]"
    assert redact_secret("") == ""
    assert encryption_status()["configured"] is True


def test_provider_registry_excludes_local_inference_and_exposes_capabilities():
    assert provider_keys() == ("gemini", "openai", "anthropic")
    for key in provider_keys():
        adapter = get_adapter(key)
        assert adapter.models
        capabilities = adapter.capabilities(adapter.models[0].model_id)
        assert capabilities is not None
        assert capabilities.max_context_tokens > 0
        assert capabilities.max_output_tokens > 0
    with pytest.raises(AIUnsupportedProviderError):
        get_adapter("lmstudio")
    with pytest.raises(AIUnsupportedProviderError):
        get_adapter("ollama")

    adapter = get_adapter("openai")
    assert adapter.generation_available is True
    assert adapter.verification_available is True
    assert adapter.capabilities(adapter.models[0].model_id).reasoning is True

    adapter = get_adapter("anthropic")
    request = AIRequest(
        model=adapter.models[0].model_id,
        messages=[AIMessage(role="user", content="hello")],
    )
    with pytest.raises(AIProviderAdapterNotImplementedError):
        adapter.generate(request, SECRET)
    with pytest.raises(AIProviderAdapterNotImplementedError):
        adapter.stream(request, SECRET)
    with pytest.raises(AIVerificationUnavailableError):
        adapter.verify_connection(SECRET)


def test_owner_configures_replaces_and_removes_encrypted_credential():
    workspace = _new_workspace()
    client = workspace["client"]
    providers = client.get("/api/ai/providers")
    assert providers.status_code == 200, providers.text
    payload = providers.json()
    assert payload["encryption"]["configured"] is True
    gemini = next(item for item in payload["providers"] if item["provider_key"] == "gemini")
    assert gemini["status"] == "not_configured"
    assert gemini["can_manage"] is True
    assert gemini["verification_available"] is True
    assert "no automatic provider fallback" in payload["notice"].lower()

    configured = _configure_gemini(client, models=[GEMINI_MODEL])
    assert configured.status_code == 200
    body = configured.json()
    assert body["status"] == "configured_unverified"
    assert body["enabled"] is True
    assert body["allowed_models"] == [GEMINI_MODEL]
    assert SECRET not in configured.text
    assert "api_key" not in configured.text
    assert "encrypted_secret" not in configured.text
    assert "ciphertext" not in configured.text.lower()

    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        first_ciphertext = record.encrypted_secret
        assert first_ciphertext
        assert first_ciphertext != SECRET
        assert SECRET not in first_ciphertext
        assert record.is_enabled is True
        assert record.encryption_key_version is not None
        assert decrypt_secret(
            first_ciphertext,
            key_version=record.encryption_key_version,
            workspace_id=workspace["workspace_id"],
            provider_key="gemini",
        ) == SECRET
        events = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action.like("ai.provider.%"),
            )
            .all()
        )
        assert any(event.action == "ai.provider.credential_configured" for event in events)
        audit_text = " ".join(event.metadata_json or "" for event in events).lower()
        assert SECRET.lower() not in audit_text
        assert "api_key" not in audit_text
        assert "encrypted_secret" not in audit_text

    replaced = client.put(
        "/api/ai/providers/gemini",
        json={"api_key": SECRET_TWO},
    )
    assert replaced.status_code == 200, replaced.text
    replaced_body = replaced.json()
    assert replaced_body["status"] == "configured_unverified"
    assert replaced_body["allowed_models"] == [GEMINI_MODEL]
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.encrypted_secret != first_ciphertext
        assert decrypt_secret(
            record.encrypted_secret,
            key_version=record.encryption_key_version,
            workspace_id=workspace["workspace_id"],
            provider_key="gemini",
        ) == SECRET_TWO
        events = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "ai.provider.credential_replaced",
            )
            .count()
        )
        assert events >= 1
        audit_text = " ".join(
            event.metadata_json or ""
            for event in db.query(AuditEvent)
            .filter(AuditEvent.workspace_id == workspace["workspace_id"])
            .all()
        ).lower()
        assert SECRET_TWO.lower() not in audit_text

    removed = client.delete("/api/ai/providers/gemini/credential")
    assert removed.status_code == 200, removed.text
    assert removed.json()["provider"]["status"] == "not_configured"
    assert removed.json()["provider"]["enabled"] is False
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.encrypted_secret is None
        assert record.encryption_key_version is None
        assert record.is_enabled is False


def test_cross_workspace_credential_isolation():
    workspace_a = _new_workspace()
    workspace_b = _new_workspace()
    _configure_gemini(
        workspace_a["client"],
        secret=SECRET,
        models=[GEMINI_MODEL],
    )

    providers_b = workspace_b["client"].get("/api/ai/providers").json()
    gemini_b = next(
        item for item in providers_b["providers"] if item["provider_key"] == "gemini"
    )
    assert gemini_b["status"] == "not_configured"
    assert gemini_b["allowed_models"] == []

    configured_b = _configure_gemini(
        workspace_b["client"],
        secret=SECRET_TWO,
        models=[GEMINI_ALT_MODEL],
    )
    assert configured_b.status_code == 200
    providers_a = workspace_a["client"].get("/api/ai/providers").json()
    gemini_a = next(
        item for item in providers_a["providers"] if item["provider_key"] == "gemini"
    )
    assert gemini_a["allowed_models"] == [GEMINI_MODEL]

    with SessionLocal() as db:
        record_a = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace_a["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        record_b = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace_b["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record_a.encrypted_secret != record_b.encrypted_secret
        assert (
            decrypt_secret(
                record_a.encrypted_secret,
                key_version=record_a.encryption_key_version,
                workspace_id=workspace_a["workspace_id"],
                provider_key="gemini",
            )
            == SECRET
        )
        assert (
            decrypt_secret(
                record_b.encrypted_secret,
                key_version=record_b.encryption_key_version,
                workspace_id=workspace_b["workspace_id"],
                provider_key="gemini",
            )
            == SECRET_TWO
        )

    workspace_b["client"].delete("/api/ai/providers/gemini/credential")
    providers_a = workspace_a["client"].get("/api/ai/providers").json()
    gemini_a = next(
        item for item in providers_a["providers"] if item["provider_key"] == "gemini"
    )
    assert gemini_a["status"] == "configured_unverified"


def test_provider_management_permissions_and_member_visibility():
    workspace = _new_workspace()
    admin = _add_member(workspace["workspace_id"], "Admin")
    member = _add_member(workspace["workspace_id"], "Member")
    manager = _add_member(workspace["workspace_id"], "Manager")
    viewer = _add_member(workspace["workspace_id"], "Viewer")
    _configure_gemini(workspace["client"])

    admin_config = admin["client"].put(
        "/api/ai/providers/openai",
        json={
            "api_key": "openai-admin-credential-123456",
            "allowed_models": ["gpt-6.2-sol"],
            "is_enabled": True,
        },
    )
    assert admin_config.status_code == 200, admin_config.text
    assert admin_config.json()["status"] == "configured_unverified"

    member_view = member["client"].get("/api/ai/providers")
    assert member_view.status_code == 200
    member_payload = member_view.json()
    assert next(
        item for item in member_payload["providers"] if item["provider_key"] == "gemini"
    )["can_manage"] is False
    assert member["client"].put(
        "/api/ai/providers/gemini",
        json={"is_enabled": False},
    ).status_code == 403
    assert member["client"].delete(
        "/api/ai/providers/gemini/credential"
    ).status_code == 403
    assert member["client"].post(
        "/api/ai/providers/gemini/verify"
    ).status_code == 403
    assert member["client"].get("/api/ai/usage").status_code == 403
    assert manager["client"].put(
        "/api/ai/providers/openai",
        json={"allowed_models": ["gpt-6.2-sol"]},
    ).status_code == 403
    assert viewer["client"].get("/api/ai/providers").status_code == 403

    assert workspace["client"].get("/api/ai/usage").status_code == 200
    assert workspace["client"].post(
        "/api/ai/providers/anthropic/verify"
    ).status_code == 501


def test_model_allowlist_no_fallback_and_provider_state_transitions():
    workspace = _new_workspace()
    client = workspace["client"]
    _configure_gemini(client, models=[GEMINI_MODEL], enabled=True)

    allowed = client.post(
        "/api/ai/selection/validate",
        json={"provider": "gemini", "model": GEMINI_MODEL},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["model_id"] == GEMINI_MODEL
    assert allowed.json()["configuration_status"] == "configured_unverified"

    blocked = client.post(
        "/api/ai/selection/validate",
        json={"provider": "gemini", "model": GEMINI_ALT_MODEL},
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"]["code"] == "model_not_allowed"

    unknown = client.post(
        "/api/ai/selection/validate",
        json={"provider": "gemini", "model": "gemini-does-not-exist"},
    )
    assert unknown.status_code == 422
    assert unknown.json()["detail"]["code"] == "unsupported_model"

    unsupported = client.post(
        "/api/ai/selection/validate",
        json={"provider": "lmstudio", "model": "local-model"},
    )
    assert unsupported.status_code == 422

    disabled = client.put(
        "/api/ai/providers/gemini",
        json={"is_enabled": False},
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    after_disable = client.post(
        "/api/ai/selection/validate",
        json={"provider": "gemini", "model": GEMINI_MODEL},
    )
    assert after_disable.status_code == 409
    assert after_disable.json()["detail"]["code"] == "provider_disabled"

    client.delete("/api/ai/providers/gemini/credential")
    after_remove = client.post(
        "/api/ai/selection/validate",
        json={"provider": "gemini", "model": GEMINI_MODEL},
    )
    assert after_remove.status_code == 409
    assert after_remove.json()["detail"]["code"] == "provider_not_configured"


def test_missing_encryption_key_fails_closed_without_secret_leak(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_KEYS", "")
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION", 1)

    assert encryption_status()["configured"] is False
    with pytest.raises(CredentialEncryptionUnavailable):
        encrypt_secret(
            SECRET,
            workspace_id=workspace["workspace_id"],
            provider_key="gemini",
        )

    attempted = client.put(
        "/api/ai/providers/gemini",
        json={"api_key": SECRET, "allowed_models": [GEMINI_MODEL], "is_enabled": True},
    )
    assert attempted.status_code == 503, attempted.text
    assert attempted.json()["detail"]["code"] == "credential_encryption_unavailable"
    assert SECRET not in attempted.text
    with SessionLocal() as db:
        assert (
            db.query(AIProviderCredential)
            .filter(AIProviderCredential.workspace_id == workspace["workspace_id"])
            .count()
            == 0
        )

    still_safe = client.get("/api/ai/providers")
    assert still_safe.status_code == 200
    assert still_safe.json()["encryption"]["configured"] is False
    assert SECRET not in still_safe.text

    monkeypatch.setattr(
        settings,
        "AI_CREDENTIAL_ENCRYPTION_KEYS",
        "1:not-valid-base64",
    )
    assert encryption_status()["configured"] is False


def test_secret_format_errors_do_not_echo_the_secret():
    workspace = _new_workspace()
    client = workspace["client"]
    bad_secret = "short"
    response = client.put(
        "/api/ai/providers/gemini",
        json={"api_key": bad_secret, "allowed_models": [GEMINI_MODEL]},
    )
    assert response.status_code == 422
    assert bad_secret not in response.text
    assert "at least 8 characters" in response.json()["detail"]

    whitespace_secret = "valid-prefix secret-with-space"
    response = client.put(
        "/api/ai/providers/gemini",
        json={"api_key": whitespace_secret, "allowed_models": [GEMINI_MODEL]},
    )
    assert response.status_code == 422
    assert whitespace_secret not in response.text


def test_usage_records_summary_policy_and_workspace_isolation():
    workspace = _new_workspace()
    other = _new_workspace()
    client = workspace["client"]

    _record_usage(
        workspace_id=workspace["workspace_id"],
        user_id=workspace["owner_id"],
        provider_key="gemini",
        model_id=GEMINI_MODEL,
        input_tokens=100,
        output_tokens=50,
        total_tokens=150,
        estimated_cost_usd=0.0125,
        request_source="phase3a-test",
    )
    member = _add_member(workspace["workspace_id"], "Member")
    _record_usage(
        workspace_id=workspace["workspace_id"],
        user_id=member["user_id"],
        provider_key="openai",
        model_id="gpt-6.2-sol",
        input_tokens=20,
        output_tokens=10,
        total_tokens=30,
        estimated_cost_usd=0.001,
    )

    summary = client.get("/api/ai/usage")
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["totals"]["request_count"] == 2
    assert data["totals"]["total_tokens"] == 180
    assert data["enforcement_status"] == "not_enforced"
    assert {item["key"] for item in data["providers"]} == {"gemini", "openai"}
    assert any(item["label"] == "Google Gemini" for item in data["providers"])
    assert data["spending_policy"]["monthly_spending_limit_usd"] is None

    policy = client.put(
        "/api/ai/usage-policy",
        json={"monthly_spending_limit_usd": 25.5},
    )
    assert policy.status_code == 200, policy.text
    assert policy.json()["monthly_spending_limit_usd"] == 25.5
    assert policy.json()["enforced"] is False
    with SessionLocal() as db:
        stored = (
            db.query(AIUsagePolicy)
            .filter(AIUsagePolicy.workspace_id == workspace["workspace_id"])
            .one()
        )
        assert stored.monthly_spending_limit_usd == 25.5
        assert stored.hard_limit_enabled is False
        assert stored.currency == "USD"
        assert (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.action == "ai.usage_policy.updated",
            )
            .count()
            >= 1
        )

    other_summary = other["client"].get("/api/ai/usage")
    assert other_summary.status_code == 200
    assert other_summary.json()["totals"]["request_count"] == 0
    assert other_summary.json()["spending_policy"]["monthly_spending_limit_usd"] is None

    assert member["client"].get("/api/ai/usage").status_code == 403
    assert member["client"].put(
        "/api/ai/usage-policy",
        json={"monthly_spending_limit_usd": 999},
    ).status_code == 403


def test_usage_validation_rejects_invalid_tokens_and_models():
    workspace = _new_workspace()
    with pytest.raises(HTTPException) as missing_model:
        _record_usage(
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id="not-a-real-model",
            input_tokens=1,
            output_tokens=1,
        )
    assert missing_model.value.detail["code"] == "unsupported_model"

    with pytest.raises(HTTPException) as negative:
        _record_usage(
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id=GEMINI_MODEL,
            input_tokens=-1,
            output_tokens=1,
        )
    assert "cannot be negative" in negative.value.detail
