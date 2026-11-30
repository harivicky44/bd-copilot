"""Phase 5G export, deletion, retention and hold tests."""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.exports.crypto import export_encryption_status
from backend.app.exports.errors import (
    DataLifecycleError,
    DeletionBlockedError,
    ExportExpiredError,
    ExportForbiddenError,
    HoldBlockedError,
)
from backend.app.exports.service import (
    cleanup_exports,
    create_account_export,
    create_workspace_export,
    get_export,
    prepare_download,
)
from backend.app.main import app
from backend.app.models.models import (
    AuditEvent,
    Company,
    DataExport,
    DataHold,
    DeletionRequest,
    EmailOutbox,
    EmailRequestCooldown,
    RetentionPolicy,
    User,
    UserSession,
    UserToken,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.data_lifecycle import (
    create_hold,
    execute_account_erasure,
    execute_workspace_deletion,
    release_hold,
    request_account_deletion,
    request_workspace_deletion,
    workspace_deletion_preview,
)
from backend.app.services.retention import (
    retention_status,
    run_retention,
    set_retention_policy,
)


PASSWORD = "CorrectHorseBatteryStaple!2026"


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


def _login(email: str, password: str = PASSWORD) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _user_and_workspace(role: str = "Owner"):
    suffix = _suffix()
    email = f"phase5g-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase5G {role} {suffix}",
            email=email,
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Phase5G Workspace {suffix}",
            slug=f"phase5g-{suffix}",
            owner_user_id=user.id,
            is_active=True,
        )
        db.add(workspace)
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
        db.commit()
        return user.id, workspace.id, email


def _add_member(workspace_id: int, role: str = "Member") -> tuple[int, str]:
    suffix = _suffix()
    email = f"phase5g-member-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase5G Member {suffix}",
            email=email,
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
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
        return user.id, email


def _zip_names(payload: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return archive.namelist()


def test_workspace_export_is_complete_encrypted_and_owner_only(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    member_id, member_email = _add_member(workspace_id)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace_id,
            company_name="Export Co",
            company_description="EXPORT-CRM-MARKER",
            created_by_user_id=owner_id,
            version=1,
        )
        archived = Company(
            workspace_id=workspace_id,
            company_name="Archived Export Co",
            created_by_user_id=owner_id,
            version=1,
            deleted_at=utcnow(),
        )
        db.add(company)
        db.add(archived)
        db.commit()
        company_id = company.id
    owner = _login(owner_email)
    member = _login(member_email)
    try:
        denied = member.post("/api/exports/workspace")
        assert denied.status_code == 403
        response = owner.post("/api/exports/workspace")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["scope"] == "workspace"
        assert data["status"] == "completed"
        assert data["counts"]["companies"] >= 1

        download = owner.get(f"/api/exports/{data['export_id']}/download")
        assert download.status_code == 200, download.text
        assert download.headers["content-type"] == "application/zip"
        assert "no-store" in download.headers["cache-control"]
        names = _zip_names(download.content)
        assert "manifest.json" in names
        assert "json/companies.json" in names
        assert "csv/companies.csv" in names
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            companies = json.loads(archive.read("json/companies.json"))
            assert manifest["export_id"] == data["export_id"]
            assert manifest["counts"]["companies"] >= 2
            assert any(row.get("deleted_at") for row in companies["records"])
            assert company_id in {row["id"] for row in companies["records"]}
            assert "created_by_user_id" in companies["records"][0]
            assert "password_hash" not in archive.read("json/workspace_memberships.json").decode()
            csv_text = archive.read("csv/companies.csv").decode("utf-8")
            assert csv_text.count("\n") - 1 == manifest["counts"]["companies"]

        member_download = member.get(f"/api/exports/{data['export_id']}/download")
        assert member_download.status_code == 403
    finally:
        owner.close()
        member.close()


def test_account_export_is_self_only_and_excludes_shared_crm(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    member_id, member_email = _add_member(workspace_id)
    with SessionLocal() as db:
        db.add(
            Company(
                workspace_id=workspace_id,
                company_name="Private Shared Co",
                company_description="ACCOUNT-EXPORT-CRM-MARKER",
                version=1,
            )
        )
        db.add(
            AuditEvent(
                workspace_id=workspace_id,
                actor_user_id=member_id,
                action="crm.company.updated",
                entity_type="company",
                entity_id=1,
                metadata_json='{"note":"shared content"}',
            )
        )
        db.commit()
    member = _login(member_email)
    owner = _login(owner_email)
    try:
        response = member.post("/api/exports/account")
        assert response.status_code == 200, response.text
        export_id = response.json()["export_id"]
        download = member.get(f"/api/exports/{export_id}/download")
        assert download.status_code == 200
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            names = archive.namelist()
            assert "json/profile.json" in names
            assert "json/audit_activity.json" in names
            assert not any("companies" in name for name in names)
            profile = json.loads(archive.read("json/profile.json"))
            assert "password_hash" not in profile
            assert "ACCOUNT-EXPORT-CRM-MARKER" not in archive.read("json/audit_activity.json").decode()
        # A different account cannot download it.
        forbidden = owner.get(f"/api/exports/{export_id}/download")
        assert forbidden.status_code == 403
    finally:
        member.close()
        owner.close()


def test_workspace_deletion_lifecycle_preserves_audit_and_requires_policy(
    monkeypatch, tmp_path
):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    with SessionLocal() as db:
        db.add(
            Company(
                workspace_id=workspace_id,
                company_name="Delete Me Co",
                created_by_user_id=owner_id,
                version=1,
            )
        )
        db.commit()
    owner = _login(owner_email)
    try:
        preview = owner.get("/api/data-lifecycle/workspace/deletion/preview")
        assert preview.status_code == 200
        assert preview.json()["counts"]["companies"] == 1
        workspace_name = preview.json()["workspace_name"]
        monkeypatch.setattr(settings, "WORKSPACE_DELETION_ENABLED", True)
        monkeypatch.setattr(settings, "WORKSPACE_DELETION_GRACE_PERIOD_HOURS", 24)
        response = owner.post(
            "/api/data-lifecycle/workspace/deletion/request",
            json={
                "current_password": PASSWORD,
                "confirm_workspace_name": workspace_name,
                "reason": "test deletion",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending"
        denied = owner.get("/api/workspaces/current")
        assert denied.status_code in {403, 404}
        with SessionLocal() as db:
            workspace = db.get(Workspace, workspace_id)
            request = (
                db.query(DeletionRequest)
                .filter(DeletionRequest.workspace_id == workspace_id)
                .one()
            )
            assert workspace.is_active is False
            request.grace_until = utcnow() - datetime.timedelta(minutes=1)
            workspace.deletion_scheduled_for = utcnow() - datetime.timedelta(minutes=1)
            db.commit()
        result = execute_workspace_deletion(
            SessionLocal(),
            workspace_id=workspace_id,
            confirm_workspace_name=workspace_name,
            operator_label="test-operator",
            reason="test execution",
        )
        assert result["status"] == "completed"
        with SessionLocal() as db:
            assert db.get(Workspace, workspace_id) is None
            assert db.query(Company).filter(Company.workspace_id == workspace_id).count() == 0
            preserved = (
                db.query(AuditEvent)
                .filter(
                    AuditEvent.workspace_id.is_(None),
                    AuditEvent.action == "workspace.deletion_requested",
                )
                .count()
            )
            assert preserved >= 1
    finally:
        owner.close()


def test_account_deletion_preserves_shared_records_and_anonymizes(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    member_id, member_email = _add_member(workspace_id)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace_id,
            company_name="Shared Member Co",
            created_by_user_id=member_id,
            owner_id=member_id,
            version=1,
        )
        db.add(company)
        db.add(
            AuditEvent(
                workspace_id=workspace_id,
                actor_user_id=member_id,
                action="crm.company.created",
                entity_type="company",
                entity_id=1,
            )
        )
        db.commit()
        company_id = company.id
    member = _login(member_email)
    try:
        response = member.post(
            "/api/data-lifecycle/account/deletion/request",
            json={
                "current_password": PASSWORD,
                "confirm_email": member_email,
                "reason": "test account deletion",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending"
    finally:
        member.close()
    with SessionLocal() as db:
        user = db.get(User, member_id)
        assert user.is_active is False
        request = (
            db.query(DeletionRequest)
            .filter(DeletionRequest.target_user_id == member_id, DeletionRequest.status == "pending")
            .one()
        )
        request.grace_until = utcnow() - datetime.timedelta(minutes=1)
        db.commit()
    monkeypatch.setattr(settings, "ACCOUNT_DELETION_ENABLED", True)
    monkeypatch.setattr(settings, "ACCOUNT_DELETION_GRACE_PERIOD_HOURS", 24)
    # The original request was created while disabled; set a valid grace window
    # through the service's allowed recheck for this test.
    with SessionLocal() as db:
        request = (
            db.query(DeletionRequest)
            .filter(DeletionRequest.target_user_id == member_id, DeletionRequest.status == "pending")
            .one()
        )
        request.grace_until = utcnow() - datetime.timedelta(minutes=1)
        db.commit()
        result = execute_account_erasure(
            db,
            user_id=member_id,
            confirm_email=member_email,
            operator_label="test-operator",
            reason="test erase",
        )
        assert result["status"] == "erased"
        assert db.get(Company, company_id) is not None
        assert db.get(User, member_id).anonymized_at is not None
        assert db.query(UserSession).filter(UserSession.user_id == member_id).count() == 0
        assert db.query(UserToken).filter(UserToken.user_id == member_id).count() == 0
        assert db.query(AuditEvent).filter(AuditEvent.actor_user_id == member_id).count() >= 1


def test_export_expiry_cross_workspace_and_hold_protection(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    other_id, other_workspace_id, other_email = _user_and_workspace()
    owner = _login(owner_email)
    other = _login(other_email)
    try:
        response = owner.post("/api/exports/account")
        assert response.status_code == 200
        export_id = response.json()["export_id"]
        with SessionLocal() as db:
            job = db.query(DataExport).filter(DataExport.export_id == export_id).one()
            job.expires_at = utcnow() - datetime.timedelta(minutes=1)
            db.commit()
        expired = owner.get(f"/api/exports/{export_id}/download")
        assert expired.status_code == 410

        with SessionLocal() as db:
            job = db.query(DataExport).filter(DataExport.export_id == export_id).one()
            job.expires_at = utcnow() + datetime.timedelta(hours=1)
            job.status = "completed"
            db.commit()
        # An account export cannot be downloaded by another account.
        assert other.get(f"/api/exports/{export_id}/download").status_code == 403

        # A workspace export cannot be downloaded while switched to another
        # workspace, even by an Owner of that other workspace.
        with SessionLocal() as db:
            workspace_export = create_workspace_export(
                db,
                workspace=db.get(Workspace, workspace_id),
                user=db.get(User, owner_id),
            )
            workspace_export_id = workspace_export.export_id
        assert other.get(f"/api/exports/{workspace_export_id}/download").status_code == 403

        with SessionLocal() as db:
            create_hold(
                db,
                scope="workspace",
                workspace_id=workspace_id,
                reason="retention hold test",
                operator_label="test-operator",
            )
            db.add(
                EmailOutbox(
                    workspace_id=workspace_id,
                    recipient_email="old@example.test",
                    template_type="workspace_invitation",
                    status="cancelled",
                    attempt_count=1,
                    max_attempts=1,
                    created_at=utcnow() - datetime.timedelta(days=400),
                    updated_at=utcnow() - datetime.timedelta(days=400),
                )
            )
            db.commit()
        set_retention_policy(
            SessionLocal(),
            category="cancelled_email_outbox",
            enabled=True,
            retention_days=30,
            minimum_retained=0,
        )
        with SessionLocal() as db:
            report = run_retention(db, category="cancelled_email_outbox", execute=False)
        assert report["eligible"] == 0
    finally:
        owner.close()
        other.close()


def test_workspace_deletion_blocked_by_active_export_and_account_owner(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    owner = _login(owner_email)
    try:
        with SessionLocal() as db:
            db.add(
                DataExport(
                    export_id="blocking-export",
                    scope="workspace",
                    workspace_id=workspace_id,
                    requested_by_user_id=owner_id,
                    status="processing",
                    format_version="1.0",
                    created_at=utcnow(),
                )
            )
            db.commit()
        monkeypatch.setattr(settings, "WORKSPACE_DELETION_ENABLED", True)
        monkeypatch.setattr(settings, "WORKSPACE_DELETION_GRACE_PERIOD_HOURS", 24)
        with SessionLocal() as db:
            workspace_name = db.get(Workspace, workspace_id).name
        response = owner.post(
            "/api/data-lifecycle/workspace/deletion/request",
            json={
                "current_password": PASSWORD,
                "confirm_workspace_name": workspace_name,
                "reason": "blocked",
            },
        )
        assert response.status_code == 409
        # Account deletion requires ownership transfer.
        account = owner.post(
            "/api/data-lifecycle/account/deletion/request",
            json={
                "current_password": PASSWORD,
                "confirm_email": owner_email,
                "reason": "blocked owner",
            },
        )
        assert account.status_code == 409
    finally:
        owner.close()


def test_export_encryption_rejects_wrong_identity_and_tampering(monkeypatch, tmp_path):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    with SessionLocal() as db:
        user = db.get(User, owner_id)
        workspace = db.get(Workspace, workspace_id)
        job = create_workspace_export(db, workspace=workspace, user=user)
        artifact = Path(settings.EXPORT_STORAGE_PATH) / f"{job.export_id}.bdcx"
        original = artifact.read_bytes()
        artifact.write_bytes(original[:150] + bytes([original[150] ^ 0xFF]) + original[151:])
        with pytest.raises(Exception):
            prepare_download(
                db,
                get_export(db, job.export_id),
                user=user,
            )
        artifact.write_bytes(original)
        # The original artifact still decrypts and verifies.
        zip_path, _filename, work_dir = prepare_download(
            db,
            get_export(db, job.export_id),
            user=user,
        )
        assert zipfile.is_zipfile(zip_path)
        import shutil

        shutil.rmtree(work_dir, ignore_errors=True)


def test_original_database_cannot_be_opened_by_application_engine():
    from backend.app.backup.snapshots import LEGACY_ORIGINAL_DATABASE
    from backend.app.database import build_engine

    if not LEGACY_ORIGINAL_DATABASE.exists():
        pytest.skip("original protected database is not present in this sanitized checkout")
    before = hashlib.sha256(LEGACY_ORIGINAL_DATABASE.read_bytes()).hexdigest()
    engine = build_engine(f"sqlite:///{LEGACY_ORIGINAL_DATABASE.as_posix()}")
    try:
        with pytest.raises(RuntimeError, match="immutable"):
            engine.connect()
    finally:
        engine.dispose()
    after = hashlib.sha256(LEGACY_ORIGINAL_DATABASE.read_bytes()).hexdigest()
    assert before == after
    if after.upper() != "C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C":
        pytest.skip("checkout does not contain the historical original database fixture")


def test_hold_blocks_deletion_and_retention_is_default_disabled(monkeypatch):
    owner_id, workspace_id, owner_email = _user_and_workspace()
    with SessionLocal() as db:
        db.query(RetentionPolicy).delete(synchronize_session=False)
        db.commit()
    with SessionLocal() as db:
        hold = create_hold(
            db,
            scope="workspace",
            workspace_id=workspace_id,
            reason="preservation test",
            operator_label="test-operator",
        )
        assert hold["status"] == "active"
        with pytest.raises(HoldBlockedError):
            request_workspace_deletion(
                db,
                workspace=db.get(Workspace, workspace_id),
                user=db.get(User, owner_id),
                current_password=PASSWORD,
                confirm_workspace_name=db.get(Workspace, workspace_id).name,
                reason="blocked",
            )
        release_hold(
            db,
            hold_id=hold["hold_id"],
            operator_label="test-operator",
            reason="released",
        )
        policies = {
            item["category"]: item for item in retention_status(db)
        }
        assert all(not item["enabled"] for item in policies.values())
        with pytest.raises(ValueError):
            run_retention(db, category="expired_sessions", execute=False)
        set_retention_policy(
            db,
            category="expired_sessions",
            enabled=True,
            retention_days=1,
            minimum_retained=0,
        )
        old = UserSession(
            user_id=owner_id,
            token_hash=f"old-session-{uuid.uuid4().hex}",
            csrf_token_hash=f"old-csrf-{uuid.uuid4().hex}",
            expires_at=utcnow() - datetime.timedelta(days=2),
            revoked_at=utcnow() - datetime.timedelta(days=2),
            created_at=utcnow() - datetime.timedelta(days=2),
        )
        db.add(old)
        db.commit()
        dry = run_retention(db, category="expired_sessions", execute=False)
        assert dry["eligible"] >= 1
        executed = run_retention(
            db,
            category="expired_sessions",
            execute=True,
            operator_label="test-operator",
        )
        assert executed["deleted"] >= 1
