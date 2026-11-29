"""Phase 5D account lifecycle, password and session tests."""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password, verify_password
from backend.app.auth.throttle import login_throttle
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    LinkedInConnection,
    PlatformSecurityEvent,
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.account_lifecycle import (
    AccountLifecycleError,
    deactivate_account,
    inspect_account,
    reactivate_account,
    reset_account_password,
)

PASSWORD = "Phase5D-Account-Password!2026"
NEW_PASSWORD = "Phase5D-Changed-Password!2026"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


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


def _workspace_with_members(roles: list[str]) -> dict:
    suffix = _suffix()
    owner_email = f"phase5d-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase5D Owner {suffix}",
            email=owner_email,
            password_hash=hash_password(PASSWORD),
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase5D Workspace {suffix}",
            slug=f"phase5d-{suffix}",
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
        members = []
        for index, role in enumerate(roles):
            email = f"phase5d-{role.lower()}-{suffix}-{index}@example.test"
            user = User(
                name=f"Phase5D {role} {suffix}",
                email=email,
                password_hash=hash_password(PASSWORD),
                is_active=True,
            )
            db.add(user)
            db.flush()
            db.add(
                WorkspaceMembership(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    role=role,
                    status="active",
                    joined_at=utcnow(),
                )
            )
            members.append({"id": user.id, "email": email, "role": role})
        db.commit()
        return {
            "workspace_id": workspace.id,
            "owner_id": owner.id,
            "owner_email": owner_email,
            "members": members,
        }


def _events(event_type: str, target_user_id: int | None = None):
    with SessionLocal() as db:
        query = db.query(PlatformSecurityEvent).filter(
            PlatformSecurityEvent.event_type == event_type
        )
        if target_user_id is not None:
            query = query.filter(
                PlatformSecurityEvent.target_user_id == target_user_id
            )
        return query.order_by(PlatformSecurityEvent.id.asc()).all()


def test_password_change_revokes_all_sessions_and_records_event():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    first = _login(member["email"])
    second = _login(member["email"])
    try:
        response = first.post(
            "/api/auth/password",
            json={
                "current_password": PASSWORD,
                "new_password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["reauth_required"] is True
        assert first.get("/api/auth/me").status_code == 401
        assert second.get("/api/auth/me").status_code == 401

        old_login = TestClient(app).post(
            "/api/auth/login",
            json={"email": member["email"], "password": PASSWORD},
        )
        assert old_login.status_code == 401

        with SessionLocal() as db:
            stored = db.get(User, member["id"])
            assert verify_password(NEW_PASSWORD, stored.password_hash)
            assert not verify_password(PASSWORD, stored.password_hash)
            assert db.query(UserSession).filter(
                UserSession.user_id == member["id"],
                UserSession.revoked_at.is_(None),
            ).count() == 0

        new_login = _login(member["email"], NEW_PASSWORD)
        new_login.close()

        events = _events("account.password_changed", member["id"])
        assert events
        event = events[-1]
        assert event.actor_type == "user"
        assert event.actor_user_id == member["id"]
        metadata = event.metadata_json or ""
        assert PASSWORD not in metadata
        assert NEW_PASSWORD not in metadata
        assert "$argon2id$" not in metadata
    finally:
        first.close()
        second.close()


def test_password_change_validation_and_reuse():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    client = _login(member["email"])
    try:
        wrong = client.post(
            "/api/auth/password",
            json={
                "current_password": "Definitely-Wrong-Password!2026",
                "new_password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD,
            },
        )
        assert wrong.status_code == 400
        assert "Current password is incorrect" in wrong.text

        mismatch = client.post(
            "/api/auth/password",
            json={
                "current_password": PASSWORD,
                "new_password": NEW_PASSWORD,
                "confirm_password": "Different-Password!2026",
            },
        )
        assert mismatch.status_code == 422

        reuse = client.post(
            "/api/auth/password",
            json={
                "current_password": PASSWORD,
                "new_password": PASSWORD,
                "confirm_password": PASSWORD,
            },
        )
        assert reuse.status_code == 422

        weak = client.post(
            "/api/auth/password",
            json={
                "current_password": PASSWORD,
                "new_password": "short",
                "confirm_password": "short",
            },
        )
        assert weak.status_code == 422
        assert client.get("/api/auth/me").status_code == 200
    finally:
        client.close()


def test_revoke_other_sessions_is_scoped_to_current_user():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    first = _login(member["email"])
    second = _login(member["email"])
    unrelated = _login(workspace["owner_email"])
    try:
        response = first.post("/api/auth/sessions/revoke-others")
        assert response.status_code == 200, response.text
        assert response.json()["revoked_count"] >= 1
        assert first.get("/api/auth/me").status_code == 200
        assert second.get("/api/auth/me").status_code == 401
        assert second.get("/api/workspaces").status_code == 401
        assert unrelated.get("/api/auth/me").status_code == 200

        events = _events("account.other_sessions_revoked", member["id"])
        assert events
        assert events[-1].actor_type == "user"
    finally:
        first.close()
        second.close()
        unrelated.close()


def test_password_change_rate_limiting(monkeypatch):
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    monkeypatch.setattr(settings, "LOGIN_THROTTLE_ATTEMPTS", 2)
    login_throttle.clear()
    client = _login(member["email"])
    try:
        for _ in range(2):
            response = client.post(
                "/api/auth/password",
                json={
                    "current_password": "Wrong-Password!2026",
                    "new_password": NEW_PASSWORD,
                    "confirm_password": NEW_PASSWORD,
                },
            )
            assert response.status_code == 400
        blocked = client.post(
            "/api/auth/password",
            json={
                "current_password": "Wrong-Password!2026",
                "new_password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD,
            },
        )
        assert blocked.status_code == 429
    finally:
        login_throttle.clear()
        client.close()


def test_deactivation_denies_existing_sessions_and_reactivation_does_not_restore_them():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    with SessionLocal() as db:
        db.add(
            LinkedInConnection(
                workspace_id=workspace["workspace_id"],
                user_id=member["id"],
                provider_subject=f"subject-{_suffix()}",
                scopes="openid profile email",
                access_token_encrypted="ciphertext",
                access_token_key_version=1,
                consent_version="v1",
                consented_at=utcnow(),
                connected_at=utcnow(),
            )
        )
        db.commit()

    client = _login(member["email"])
    try:
        with SessionLocal() as db:
            result = deactivate_account(
                db,
                email=member["email"],
                operator_label="ops-shift-a",
                reason="security investigation",
            )
        assert result["status"] == "deactivated"
        assert result["revoked_sessions"] >= 1

        for path in (
            "/api/auth/me",
            "/api/dashboard",
            "/api/ai/providers",
            "/api/integrations/linkedin/status",
            "/api/integrations/linkedin/publishing/status",
            "/api/import-export/export/companies",
        ):
            assert client.get(path).status_code == 401, path
        assert client.post(
            "/api/integrations/linkedin/publishing/posts",
            json={"content": "Inactive account must not publish.", "visibility": "PUBLIC"},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": member["email"], "password": PASSWORD},
        ).status_code == 401

        with SessionLocal() as db:
            stored = db.get(User, member["id"])
            assert stored.is_active is False
            assert db.query(WorkspaceMembership).filter(
                WorkspaceMembership.user_id == member["id"]
            ).count() == 1
            assert db.query(LinkedInConnection).filter(
                LinkedInConnection.user_id == member["id"]
            ).count() == 1
            assert db.query(UserSession).filter(
                UserSession.user_id == member["id"],
                UserSession.revoked_at.is_(None),
            ).count() == 0

        with SessionLocal() as db:
            result = reactivate_account(
                db,
                email=member["email"],
                operator_label="ops-shift-b",
                reason="investigation resolved",
            )
        assert result["status"] == "reactivated"
        assert client.get("/api/auth/me").status_code == 401
        renewed = _login(member["email"])
        renewed.close()
        with SessionLocal() as db:
            assert inspect_account(db, member["email"])["is_active"] is True

        assert _events("account.deactivated", member["id"])
        assert _events("account.reactivated", member["id"])
    finally:
        client.close()


def test_last_owner_protection_across_workspaces():
    first = _workspace_with_members([])
    second = _workspace_with_members([])
    with SessionLocal() as db:
        user = db.get(User, first["owner_id"])
        db.add(
            WorkspaceMembership(
                workspace_id=second["workspace_id"],
                user_id=user.id,
                role="Owner",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()

    with SessionLocal() as db:
        with pytest.raises(AccountLifecycleError, match="primary Owner"):
            deactivate_account(
                db,
                email=first["owner_email"],
                operator_label="ops-shift-a",
                reason="attempted deactivation",
            )
    with SessionLocal() as db:
        assert db.get(User, first["owner_id"]).is_active is True

    # A non-primary Owner can be deactivated when another active Owner remains.
    workspace = _workspace_with_members(["Owner"])
    co_owner = workspace["members"][0]
    with SessionLocal() as db:
        stored_workspace = db.get(Workspace, workspace["workspace_id"])
        stored_workspace.owner_user_id = co_owner["id"]
        db.commit()
    with SessionLocal() as db:
        result = deactivate_account(
            db,
            email=workspace["owner_email"],
            operator_label="ops-shift-b",
            reason="transfer completed",
        )
    assert result["status"] == "deactivated"
    with SessionLocal() as db:
        owners = (
            db.query(WorkspaceMembership)
            .join(User, User.id == WorkspaceMembership.user_id)
            .filter(
                WorkspaceMembership.workspace_id == workspace["workspace_id"],
                WorkspaceMembership.role == "Owner",
                User.is_active.is_(True),
            )
            .all()
        )
        assert len(owners) == 1
        assert owners[0].user_id == co_owner["id"]


def test_operator_password_reset_revokes_sessions_and_audits_redacted():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    first = _login(member["email"])
    second = _login(member["email"])
    try:
        with SessionLocal() as db:
            result = reset_account_password(
                db,
                email=member["email"],
                new_password=NEW_PASSWORD,
                operator_label="ops-shift-c",
                reason="user requested operator reset",
            )
        assert result["status"] == "password_reset"
        assert result["revoked_sessions"] >= 2
        assert first.get("/api/auth/me").status_code == 401
        assert second.get("/api/auth/me").status_code == 401
        old = TestClient(app).post(
            "/api/auth/login",
            json={"email": member["email"], "password": PASSWORD},
        )
        assert old.status_code == 401
        renewed = _login(member["email"], NEW_PASSWORD)
        renewed.close()

        events = _events("account.operator_password_reset", member["id"])
        assert events
        event = events[-1]
        assert event.actor_type == "operator"
        assert event.operator_label == "ops-shift-c"
        assert event.actor_user_id is None
        metadata = event.metadata_json or ""
        assert NEW_PASSWORD not in metadata
        assert PASSWORD not in metadata
        assert "$argon2id$" not in metadata
    finally:
        first.close()
        second.close()


def test_concurrent_ownership_transfer_and_deactivation_keep_active_owner(
    postgresql_database,
):
    workspace = _workspace_with_members(["Admin"])
    co_owner = workspace["members"][0]
    owner_client = _login(workspace["owner_email"])
    barrier = threading.Barrier(2)

    def transfer():
        barrier.wait()
        return owner_client.post(
            f"/api/workspaces/{workspace['workspace_id']}/transfer-ownership",
            json={"user_id": co_owner["id"]},
        )

    def deactivate():
        barrier.wait()
        with SessionLocal() as db:
            try:
                deactivate_account(
                    db,
                    email=workspace["owner_email"],
                    operator_label="race-operator",
                    reason="concurrent lifecycle test",
                )
                return "deactivated"
            except AccountLifecycleError:
                return "refused"

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            transfer_future = pool.submit(transfer)
            deactivate_future = pool.submit(deactivate)
            transfer_response = transfer_future.result()
            deactivation_result = deactivate_future.result()
        assert transfer_response.status_code in {200, 403, 409}
        assert deactivation_result in {"deactivated", "refused"}
        with SessionLocal() as db:
            stored_workspace = db.get(Workspace, workspace["workspace_id"])
            owners = (
                db.query(WorkspaceMembership)
                .join(User, User.id == WorkspaceMembership.user_id)
                .filter(
                    WorkspaceMembership.workspace_id == workspace["workspace_id"],
                    WorkspaceMembership.role == "Owner",
                    WorkspaceMembership.status == "active",
                    User.is_active.is_(True),
                )
                .all()
            )
            assert len(owners) == 1
            assert stored_workspace.owner_user_id == owners[0].user_id
    finally:
        owner_client.close()


def test_operator_cli_inspect_deactivate_reactivate_and_reset():
    workspace = _workspace_with_members(["Member"])
    member = workspace["members"][0]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)

    def run(*args: str, input_text: str | None = None):
        return subprocess.run(
            [sys.executable, "-m", "backend.app.cli", *args],
            input=input_text,
            text=True,
            capture_output=True,
            cwd=PROJECT_ROOT,
            env=env,
        )

    inspected = run("inspect-account", "--email", member["email"])
    assert inspected.returncode == 0, inspected.stderr
    assert member["email"] in inspected.stdout
    assert "Password" not in inspected.stdout

    deactivated = run(
        "deactivate-account",
        "--email",
        member["email"],
        "--operator",
        "cli-ops",
        "--reason",
        "test deactivation",
    )
    assert deactivated.returncode == 0, deactivated.stderr
    with SessionLocal() as db:
        assert db.get(User, member["id"]).is_active is False

    reactivated = run(
        "reactivate-account",
        "--email",
        member["email"],
        "--operator",
        "cli-ops",
        "--reason",
        "test reactivation",
    )
    assert reactivated.returncode == 0, reactivated.stderr
    with SessionLocal() as db:
        assert db.get(User, member["id"]).is_active is True

    reset = run(
        "reset-account-password",
        "--email",
        member["email"],
        "--operator",
        "cli-ops",
        "--reason",
        "test reset",
        "--password-stdin",
        input_text=f"{NEW_PASSWORD}\n",
    )
    assert reset.returncode == 0, reset.stderr
    assert PASSWORD not in reset.stdout
    assert NEW_PASSWORD not in reset.stdout
    assert NEW_PASSWORD not in reset.stderr
    assert "$argon2id$" not in reset.stdout
    with SessionLocal() as db:
        user = db.get(User, member["id"])
        assert verify_password(NEW_PASSWORD, user.password_hash)

    with SessionLocal() as db:
        events = (
            db.query(PlatformSecurityEvent)
            .filter(
                PlatformSecurityEvent.target_user_id == member["id"],
                PlatformSecurityEvent.operator_label == "cli-ops",
            )
            .all()
        )
    assert {event.event_type for event in events} >= {
        "account.deactivated",
        "account.reactivated",
        "account.operator_password_reset",
    }
