"""Phase 5E transactional email, verification and recovery tests."""

from __future__ import annotations

import concurrent.futures
import datetime
import smtplib
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from backend.app.auth.passwords import hash_password, verify_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.email.crypto import decrypt_email_payload
from backend.app.email.outbox import enqueue_email
from backend.app.email.templates import EmailContent, verification_email
from backend.app.email.transport import (
    EmailConfigurationError,
    EmailTransportError,
    SMTPConfig,
    SMTPEmailTransport,
)
from backend.app.email.worker import claim_batch, process_batch
from backend.app.email.workflows import (
    EmailWorkflowError,
    hash_token,
    request_email_change,
    request_email_verification,
    request_password_reset,
    confirm_password_reset,
    verify_email_token,
)
from backend.app.main import app
from backend.app.models.models import (
    EmailOutbox,
    User,
    UserSession,
    UserToken,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services import dev_outbox
from backend.app.services.invitation_service import create_invitation

PASSWORD = "Phase5E-Email-Password!2026"
NEW_PASSWORD = "Phase5E-Reset-Password!2026"


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


def _login(email: str, password: str = PASSWORD) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _new_user(*, verified: bool = False, active: bool = True) -> dict:
    suffix = _suffix()
    email = f"phase5e-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase5E User {suffix}",
            email=email,
            password_hash=hash_password(PASSWORD),
            is_active=active,
            email_verified_at=utcnow() if verified else None,
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Phase5E Workspace {suffix}",
            slug=f"phase5e-{suffix}",
            owner_user_id=user.id,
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
        return {
            "user_id": user.id,
            "email": email,
            "workspace_id": workspace.id,
        }


def _latest_outbox(email: str) -> EmailOutbox | None:
    with SessionLocal() as db:
        return (
            db.query(EmailOutbox)
            .filter(EmailOutbox.recipient_email == email)
            .order_by(EmailOutbox.id.desc())
            .first()
        )


class FakeTransport:
    def __init__(self):
        self.sent = []
        self.fail_with = None

    def send(self, recipient, content):
        if self.fail_with:
            raise self.fail_with
        self.sent.append((recipient, content))


class FakeSMTP:
    instances = []
    auth_error = None

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.calls = []
        FakeSMTP.instances.append(self)

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, context=None):
        self.calls.append(("starttls", context is not None))

    def login(self, username, password):
        if FakeSMTP.auth_error:
            raise FakeSMTP.auth_error
        self.calls.append(("login", username))

    def send_message(self, message):
        self.calls.append(("send", message["To"]))

    def quit(self):
        self.calls.append("quit")

    def close(self):
        pass


def test_smtp_configuration_and_success(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.auth_error = None
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    config = SMTPConfig(
        host="smtp.example.test",
        port=587,
        username="user",
        password="password",
        security="starttls",
        timeout_seconds=5,
        from_address="noreply@example.test",
        from_name="BD Copilot",
    )
    content = EmailContent("Subject", "Text", "<p>HTML</p>")
    SMTPEmailTransport(config).send("person@example.test", content)
    instance = FakeSMTP.instances[0]
    assert instance.kwargs["timeout"] == 5
    assert ("starttls", True) in instance.calls
    assert ("login", "user") in instance.calls
    assert ("send", "person@example.test") in instance.calls


def test_smtp_auth_failure_is_safe(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.auth_error = smtplib.SMTPAuthenticationError(535, b"bad credentials")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    transport = SMTPEmailTransport(
        SMTPConfig(
            host="smtp.example.test",
            port=587,
            username="user",
            password="super-secret-password",
            security="starttls",
            timeout_seconds=5,
            from_address="noreply@example.test",
            from_name="BD Copilot",
        )
    )
    with pytest.raises(EmailTransportError) as exc:
        transport.send("person@example.test", EmailContent("S", "T", "<p>H</p>"))
    assert exc.value.category == "smtp_auth"
    assert "super-secret-password" not in str(exc.value)


def test_missing_smtp_configuration_is_clear():
    config = SMTPConfig(
        host="",
        port=587,
        username="",
        password="",
        security="starttls",
        timeout_seconds=5,
        from_address="",
        from_name="BD Copilot",
    )
    with pytest.raises(EmailConfigurationError):
        config.validate()


def test_outbox_payload_is_encrypted_at_rest():
    workspace = _new_user()
    with SessionLocal() as db:
        message = enqueue_email(
            db,
            recipient_email=workspace["email"],
            template_type="test_message",
            content=EmailContent("Secret subject", "Bearer TOKEN-XYZ", "<p>TOKEN-XYZ</p>"),
            context={"token": "TOKEN-XYZ"},
        )
        db.commit()
        message_id = message.id
        encrypted = message.encrypted_payload
    assert "TOKEN-XYZ" not in (encrypted or "")
    with SessionLocal() as db:
        row = db.get(EmailOutbox, message_id)
        payload = decrypt_email_payload(
            row.encrypted_payload,
            purpose=row.template_type,
            object_id=row.id,
            key_version=row.encryption_key_version,
        )
        assert payload["context"]["token"] == "TOKEN-XYZ"
        assert payload["text"] == "Bearer TOKEN-XYZ"


def test_email_verification_request_and_confirmation(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user()
    client = _login(user["email"])
    try:
        requested = client.post("/api/auth/email-verification/request")
        assert requested.status_code == 200, requested.text
        assert requested.json()["email_verified"] is False
        token = dev_outbox.latest_email_token("email_verification", user["email"])
        assert token
        confirmed = client.post(
            "/api/auth/email-verification/confirm",
            json={"token": token},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["email_verified"] is True
        replay = client.post(
            "/api/auth/email-verification/confirm",
            json={"token": token},
        )
        assert replay.status_code == 400
        with SessionLocal() as db:
            stored = db.get(User, user["user_id"])
            assert stored.email_verified_at is not None
    finally:
        client.close()


def test_password_reset_is_neutral_and_revokes_sessions(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user(verified=True)
    first = _login(user["email"])
    second = _login(user["email"])
    unknown = TestClient(app)
    try:
        neutral = unknown.post(
            "/api/auth/password-reset/request",
            json={"email": f"unknown-{_suffix()}@example.test"},
        )
        assert neutral.status_code == 200
        assert "if an eligible account exists" in neutral.json()["message"].lower()

        requested = unknown.post(
            "/api/auth/password-reset/request",
            json={"email": user["email"]},
        )
        assert requested.status_code == 200
        token = dev_outbox.latest_email_token("password_reset", user["email"])
        assert token
        reset = unknown.post(
            "/api/auth/password-reset/confirm",
            json={
                "token": token,
                "new_password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD,
            },
        )
        assert reset.status_code == 200, reset.text
        assert first.get("/api/auth/me").status_code == 401
        assert second.get("/api/auth/me").status_code == 401
        renewed = _login(user["email"], NEW_PASSWORD)
        renewed.close()
        replay = unknown.post(
            "/api/auth/password-reset/confirm",
            json={
                "token": token,
                "new_password": "Another-Password!2026",
                "confirm_password": "Another-Password!2026",
            },
        )
        assert replay.status_code == 400
    finally:
        unknown.close()
        first.close()
        second.close()


def test_email_change_promotes_only_after_confirmation(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user(verified=True)
    client = _login(user["email"])
    new_email = f"changed-{_suffix()}@example.test"
    try:
        wrong = client.post(
            "/api/auth/email-change/request",
            json={"new_email": new_email, "current_password": "wrong"},
        )
        assert wrong.status_code == 400
        requested = client.post(
            "/api/auth/email-change/request",
            json={"new_email": new_email, "current_password": PASSWORD},
        )
        assert requested.status_code == 200, requested.text
        assert requested.json()["pending_email"] == new_email
        with SessionLocal() as db:
            stored = db.get(User, user["user_id"])
            assert stored.email == user["email"]
            assert stored.pending_email == new_email
        token = dev_outbox.latest_email_token("email_change_verification", new_email)
        assert token
        confirmed = TestClient(app).post(
            "/api/auth/email-verification/confirm",
            json={"token": token},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["promoted"] is True
        with SessionLocal() as db:
            stored = db.get(User, user["user_id"])
            assert stored.email == new_email
            assert stored.pending_email is None
            assert stored.email_verified_at is not None
            assert db.query(UserSession).filter(
                UserSession.user_id == user["user_id"],
                UserSession.revoked_at.is_(None),
            ).count() == 0
        renewed = _login(new_email)
        renewed.close()
    finally:
        client.close()


def test_invitation_outbox_encryption_and_worker_delivery():
    user = _new_user()
    with SessionLocal() as db:
        workspace = db.get(Workspace, user["workspace_id"])
        invitation, token = create_invitation(
            db,
            workspace=workspace,
            email=f"invite-{_suffix()}@example.test",
            role="Member",
            invited_by_user_id=user["user_id"],
        )
        invitation_id = invitation.id
        recipient = invitation.email_normalized
    row = _latest_outbox(recipient)
    assert row is not None
    assert row.status == "pending"
    assert token not in (row.encrypted_payload or "")
    transport = FakeTransport()
    result = process_batch(limit=1000, transport=transport)
    assert result["sent"] >= 1
    assert any(recipient == item[0] for item in transport.sent)
    with SessionLocal() as db:
        stored = db.query(EmailOutbox).filter(
            EmailOutbox.invitation_id == invitation_id
        ).one()
        assert stored.status == "sent"
        assert stored.encrypted_payload is None
        assert stored.sent_at is not None


def test_concurrent_worker_claims_are_disjoint(database_backend):
    recipients = [f"claim-{_suffix()}@example.test" for _ in range(6)]
    with SessionLocal() as db:
        for recipient in recipients:
            enqueue_email(
                db,
                recipient_email=recipient,
                template_type="test_claim",
                content=EmailContent("Subject", "Text", "<p>Text</p>"),
            )
        db.commit()
    barrier = threading.Barrier(2)

    def take():
        barrier.wait()
        return claim_batch(limit=3)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: take(), range(2)))
    assert not (set(first) & set(second))
    assert first or second
    with SessionLocal() as db:
        for message_id in set(first) | set(second):
            assert db.get(EmailOutbox, message_id).status == "processing"


def test_resend_cancels_stale_invitation_message(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user()
    with SessionLocal() as db:
        workspace = db.get(Workspace, user["workspace_id"])
        invitation, old_token = create_invitation(
            db,
            workspace=workspace,
            email=f"resend-{_suffix()}@example.test",
            role="Member",
            invited_by_user_id=user["user_id"],
        )
        invitation_id = invitation.id
        recipient = invitation.email_normalized
    with SessionLocal() as db:
        old_row = (
            db.query(EmailOutbox)
            .filter(EmailOutbox.invitation_id == invitation_id)
            .one()
        )
        old_id = old_row.id
    from backend.app.services.invitation_service import resend_invitation

    with SessionLocal() as db:
        invitation = db.get(WorkspaceInvitation, invitation_id)
        _, new_token = resend_invitation(
            db,
            invitation=invitation,
            actor_user_id=user["user_id"],
        )
    assert new_token != old_token
    with SessionLocal() as db:
        old = db.get(EmailOutbox, old_id)
        assert old.status == "cancelled"
        assert old.encrypted_payload is None
        current = (
            db.query(EmailOutbox)
            .filter(
                EmailOutbox.invitation_id == invitation_id,
                EmailOutbox.status == "pending",
            )
            .one()
        )
        assert current.id != old_id
    transport = FakeTransport()
    process_batch(limit=1000, transport=transport)
    with SessionLocal() as db:
        old = db.get(EmailOutbox, old_id)
        current = (
            db.query(EmailOutbox)
            .filter(EmailOutbox.invitation_id == invitation_id)
            .order_by(EmailOutbox.id.desc())
            .first()
        )
        assert old.status == "cancelled"
        assert current.status == "sent"


def test_invitation_requests_share_a_database_cooldown(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 60)
    user = _new_user()
    with SessionLocal() as db:
        workspace = db.get(Workspace, user["workspace_id"])
        invitation, _ = create_invitation(
            db,
            workspace=workspace,
            email=f"cooldown-{_suffix()}@example.test",
            role="Member",
            invited_by_user_id=user["user_id"],
        )
        invitation_id = invitation.id
    from backend.app.services.invitation_service import resend_invitation

    with SessionLocal() as db:
        invitation = db.get(WorkspaceInvitation, invitation_id)
        with pytest.raises(HTTPException) as exc:
            resend_invitation(
                db,
                invitation=invitation,
                actor_user_id=user["user_id"],
            )
        assert exc.value.status_code == 429


def test_verification_rejects_expired_wrong_purpose_and_wrong_email(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user()
    client = _login(user["email"])
    try:
        assert client.post("/api/auth/email-verification/request").status_code == 200
        token = dev_outbox.latest_email_token("email_verification", user["email"])
        with SessionLocal() as db:
            token_row = db.query(UserToken).filter(UserToken.email_normalized == user["email"]).one()
            token_row.expires_at = utcnow() - datetime.timedelta(seconds=1)
            db.commit()
        expired = client.post("/api/auth/email-verification/confirm", json={"token": token})
        assert expired.status_code == 400

        wrong_purpose = f"wrong-purpose-{_suffix()}"
        with SessionLocal() as db:
            db.add(
                UserToken(
                    user_id=user["user_id"],
                    purpose="password_reset",
                    token_hash=hash_token(wrong_purpose),
                    email_normalized=user["email"],
                    expires_at=utcnow() + datetime.timedelta(minutes=5),
                )
            )
            db.commit()
        assert client.post(
            "/api/auth/email-verification/confirm",
            json={"token": wrong_purpose},
        ).status_code == 400

        wrong_email = f"wrong-email-{_suffix()}"
        with SessionLocal() as db:
            db.add(
                UserToken(
                    user_id=user["user_id"],
                    purpose="email_verification",
                    token_hash=hash_token(wrong_email),
                    email_normalized=f"other-{_suffix()}@example.test",
                    expires_at=utcnow() + datetime.timedelta(minutes=5),
                )
            )
            db.commit()
        assert client.post(
            "/api/auth/email-verification/confirm",
            json={"token": wrong_email},
        ).status_code == 400
    finally:
        client.close()


def test_password_reset_does_not_email_unverified_or_inactive(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    unverified = _new_user(verified=False)
    inactive = _new_user(verified=True, active=False)
    client = TestClient(app)
    try:
        for account in (unverified, inactive):
            response = client.post(
                "/api/auth/password-reset/request",
                json={"email": account["email"]},
            )
            assert response.status_code == 200
            assert "if an eligible account exists" in response.json()["message"].lower()
            assert dev_outbox.latest_email_token("password_reset", account["email"]) is None
    finally:
        client.close()


def test_email_change_rejects_existing_address(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    first = _new_user(verified=True)
    second = _new_user(verified=True)
    client = _login(first["email"])
    try:
        response = client.post(
            "/api/auth/email-change/request",
            json={
                "new_email": second["email"],
                "current_password": PASSWORD,
            },
        )
        assert response.status_code == 409
        with SessionLocal() as db:
            assert db.get(User, first["user_id"]).pending_email is None
    finally:
        client.close()


def test_email_readiness_requires_complete_configuration(monkeypatch):
    from backend.app.health import email_readiness_status

    monkeypatch.setattr(settings, "EMAIL_DELIVERY_ENABLED", False)
    assert email_readiness_status()["state"] == "disabled"
    monkeypatch.setattr(settings, "EMAIL_DELIVERY_ENABLED", True)
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert email_readiness_status()["configured"] is False
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "EMAIL_FROM_ADDRESS", "noreply@example.test")
    monkeypatch.setattr(settings, "EMAIL_ENCRYPTION_KEYS", settings.EMAIL_ENCRYPTION_KEYS)
    assert email_readiness_status()["configured"] is True


def test_email_configuration_validation_and_production_rules():
    from pydantic import ValidationError
    from backend.app.config import Settings

    with pytest.raises(ValidationError, match="required configuration"):
        Settings(
            EMAIL_DELIVERY_ENABLED=True,
            SMTP_HOST="",
            EMAIL_FROM_ADDRESS="",
            EMAIL_ENCRYPTION_KEYS="",
        )
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="p" * 48,
            SESSION_COOKIE_SECURE=True,
            TRUSTED_HOSTS="app.example.com",
            CORS_ORIGINS="https://app.example.com",
            PUBLIC_APP_BASE_URL="http://app.example.com",
            DATABASE_URL="postgresql+psycopg://app:secret@db.example.com/app",
            LINKEDIN_CLIENT_ID="",
            LINKEDIN_CLIENT_SECRET="",
            LINKEDIN_REDIRECT_URI="",
        )


def test_email_verification_rejects_token_for_different_user():
    first = _new_user()
    second = _new_user()
    raw_token = f"wrong-user-{_suffix()}"
    with SessionLocal() as db:
        db.add(
            UserToken(
                user_id=second["user_id"],
                purpose="email_verification",
                token_hash=hash_token(raw_token),
                email_normalized=first["email"],
                expires_at=utcnow() + datetime.timedelta(minutes=5),
            )
        )
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(EmailWorkflowError):
            verify_email_token(db, raw_token)


def test_concurrent_password_reset_is_single_use(postgresql_database, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user(verified=True)
    raw_token = f"concurrent-reset-{_suffix()}"
    with SessionLocal() as db:
        db.add(
            UserToken(
                user_id=user["user_id"],
                purpose="password_reset",
                token_hash=hash_token(raw_token),
                email_normalized=user["email"],
                expires_at=utcnow() + datetime.timedelta(minutes=30),
            )
        )
        db.commit()
    barrier = threading.Barrier(2)
    passwords = ["Concurrent-Reset-A!2026", "Concurrent-Reset-B!2026"]

    def reset(password):
        barrier.wait()
        with SessionLocal() as db:
            try:
                confirm_password_reset(
                    db,
                    token=raw_token,
                    new_password=password,
                    confirm_password=password,
                )
                return "success"
            except EmailWorkflowError:
                return "rejected"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reset, passwords))
    assert sorted(results) == ["rejected", "success"]
    with SessionLocal() as db:
        row = db.query(UserToken).filter(UserToken.token_hash == hash_token(raw_token)).one()
        assert row.used_at is not None


def test_concurrent_email_verification_is_single_use(postgresql_database):
    user = _new_user()
    raw_token = f"concurrent-verify-{_suffix()}"
    with SessionLocal() as db:
        db.add(
            UserToken(
                user_id=user["user_id"],
                purpose="email_verification",
                token_hash=hash_token(raw_token),
                email_normalized=user["email"],
                expires_at=utcnow() + datetime.timedelta(minutes=30),
            )
        )
        db.commit()
    barrier = threading.Barrier(2)

    def verify():
        barrier.wait()
        with SessionLocal() as db:
            try:
                verify_email_token(db, raw_token)
                return "verified"
            except EmailWorkflowError:
                return "rejected"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: verify(), range(2)))
    assert sorted(results) == ["rejected", "verified"]


def test_concurrent_email_change_same_pending_address(database_backend, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    first = _new_user(verified=True)
    second = _new_user(verified=True)
    target = f"shared-pending-{_suffix()}@example.test"
    barrier = threading.Barrier(2)

    def change(account):
        barrier.wait()
        with SessionLocal() as db:
            user = db.get(User, account["user_id"])
            try:
                request_email_change(
                    db,
                    user=user,
                    new_email=target,
                    current_password=PASSWORD,
                )
                return "accepted"
            except EmailWorkflowError:
                return "rejected"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change, [first, second]))
    assert sorted(results) == ["accepted", "rejected"]
    with SessionLocal() as db:
        assert (
            db.query(User)
            .filter(User.pending_email == target)
            .count()
        ) == 1


def test_worker_retry_and_permanent_failure(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_REQUEST_COOLDOWN_SECONDS", 0)
    user = _new_user(verified=True)
    raw_token = f"valid-reset-{_suffix()}"
    with SessionLocal() as db:
        db.add(
            UserToken(
                user_id=user["user_id"],
                purpose="password_reset",
                token_hash=hash_token(raw_token),
                email_normalized=user["email"],
                expires_at=utcnow() + datetime.timedelta(minutes=30),
                created_at=utcnow(),
            )
        )
        message = enqueue_email(
            db,
            recipient_email=user["email"],
            template_type="password_reset",
            content=EmailContent("Subject", "Text", "<p>Text</p>"),
            target_user_id=user["user_id"],
            max_attempts=1,
            context={
                "user_id": user["user_id"],
                "email": user["email"],
                "token": raw_token,
            },
        )
        db.commit()
        message_id = message.id
    transport = FakeTransport()
    transport.fail_with = EmailTransportError("smtp_timeout", retryable=True)
    process_batch(limit=1000, transport=transport)
    with SessionLocal() as db:
        stored = db.get(EmailOutbox, message_id)
        assert stored.status == "failed"
        assert stored.attempt_count == 1
        assert stored.last_error_category == "smtp_timeout"
        assert stored.encrypted_payload is None
