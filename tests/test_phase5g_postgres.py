"""Phase 5G PostgreSQL export and destructive-lifecycle tests."""

from __future__ import annotations

import datetime
import io
import uuid
import zipfile

import pytest

from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.exports.service import create_workspace_export
from backend.app.models.models import (
    Company,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.data_lifecycle import (
    execute_account_erasure,
    execute_workspace_deletion,
    request_account_deletion,
    request_workspace_deletion,
)


pytestmark = pytest.mark.usefixtures("postgresql_database")
PASSWORD = "CorrectHorseBatteryStaple!2026"


def _workspace():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        user = User(
            name=f"PG5G Owner {suffix}",
            email=f"pg5g-{suffix}@example.test",
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"PG5G Workspace {suffix}",
            slug=f"pg5g-{suffix}",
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
        company = Company(
            workspace_id=workspace.id,
            company_name="PG Export Co",
            company_description="PG5G-EXPORT-MARKER",
            created_by_user_id=user.id,
            version=1,
        )
        db.add(company)
        db.commit()
        return user.id, workspace.id, workspace.name


def test_postgres_workspace_export_round_trip_and_deletion(monkeypatch):
    user_id, workspace_id, workspace_name = _workspace()
    with SessionLocal() as db:
        user = db.get(User, user_id)
        workspace = db.get(Workspace, workspace_id)
        export = create_workspace_export(db, workspace=workspace, user=user)
        assert export.status == "completed"
        with SessionLocal() as check:
            assert check.get(Workspace, workspace_id) is not None

    monkeypatch.setattr(settings, "WORKSPACE_DELETION_ENABLED", True)
    monkeypatch.setattr(settings, "WORKSPACE_DELETION_GRACE_PERIOD_HOURS", 24)
    with SessionLocal() as db:
        workspace = db.get(Workspace, workspace_id)
        user = db.get(User, user_id)
        request_workspace_deletion(
            db,
            workspace=workspace,
            user=user,
            current_password=PASSWORD,
            confirm_workspace_name=workspace_name,
            reason="postgres deletion test",
        )
    with SessionLocal() as db:
        workspace = db.get(Workspace, workspace_id)
        from backend.app.models.models import DeletionRequest

        request = (
            db.query(DeletionRequest)
            .filter(
                DeletionRequest.workspace_id == workspace_id,
                DeletionRequest.status == "pending",
            )
            .one()
        )
        request.grace_until = utcnow() - datetime.timedelta(minutes=1)
        workspace.deletion_scheduled_for = utcnow() - datetime.timedelta(minutes=1)
        db.commit()
    with SessionLocal() as db:
        result = execute_workspace_deletion(
            db,
            workspace_id=workspace_id,
            confirm_workspace_name=workspace_name,
            operator_label="pg-test-operator",
            reason="postgres final deletion",
        )
        assert result["status"] == "completed"
        assert db.get(Workspace, workspace_id) is None
        assert db.query(Company).filter(Company.workspace_id == workspace_id).count() == 0


def test_postgres_account_erasure_preserves_shared_company(monkeypatch):
    owner_id, workspace_id, workspace_name = _workspace()
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        member = User(
            name=f"PG5G Member {suffix}",
            email=f"pg5g-member-{suffix}@example.test",
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(member)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace_id,
                user_id=member.id,
                role="Member",
                status="active",
                joined_at=utcnow(),
            )
        )
        company = Company(
            workspace_id=workspace_id,
            company_name="Shared PG Co",
            created_by_user_id=member.id,
            owner_id=member.id,
            version=1,
        )
        db.add(company)
        db.commit()
        member_id = member.id
        member_email = member.email
        company_id = company.id

    with SessionLocal() as db:
        member = db.get(User, member_id)
        request_account_deletion(
            db,
            user=member,
            current_password=PASSWORD,
            confirm_email=member_email,
            reason="postgres account deletion",
        )
    with SessionLocal() as db:
        from backend.app.models.models import DeletionRequest

        request = (
            db.query(DeletionRequest)
            .filter(
                DeletionRequest.target_user_id == member_id,
                DeletionRequest.status == "pending",
            )
            .one()
        )
        request.grace_until = utcnow() - datetime.timedelta(minutes=1)
        db.commit()
    monkeypatch.setattr(settings, "ACCOUNT_DELETION_ENABLED", True)
    monkeypatch.setattr(settings, "ACCOUNT_DELETION_GRACE_PERIOD_HOURS", 24)
    with SessionLocal() as db:
        result = execute_account_erasure(
            db,
            user_id=member_id,
            confirm_email=member_email,
            operator_label="pg-test-operator",
            reason="postgres account erasure",
        )
        assert result["status"] == "erased"
        assert db.get(Company, company_id) is not None
        assert db.get(User, member_id).anonymized_at is not None
