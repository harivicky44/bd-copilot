"""Phase 5G CLI safety tests."""

from __future__ import annotations

import uuid

from backend.app.auth.passwords import hash_password
from backend.app.cli import main
from backend.app.database import SessionLocal
from backend.app.models.models import (
    RetentionPolicy,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.data_lifecycle import create_hold


PASSWORD = "CorrectHorseBatteryStaple!2026"


def _workspace():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        user = User(
            name=f"CLI5G {suffix}",
            email=f"cli5g-{suffix}@example.test",
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"CLI5G Workspace {suffix}",
            slug=f"cli5g-{suffix}",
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
        return workspace.id, workspace.name


def test_cli_retention_hold_export_cleanup_and_safe_deletion(capsys):
    workspace_id, workspace_name = _workspace()
    with SessionLocal() as db:
        db.query(RetentionPolicy).delete(synchronize_session=False)
        db.commit()

    assert main(["retention", "status"]) == 0
    assert "expired_sessions" in capsys.readouterr().out
    assert (
        main(
            [
                "retention",
                "policy",
                "--category",
                "expired_sessions",
                "--enable",
                "--days",
                "30",
                "--minimum-retained",
                "1",
            ]
        )
        == 0
    )
    assert main(["retention", "cleanup", "--category", "expired_sessions"]) == 0
    assert "Dry run only" in capsys.readouterr().out
    assert (
        main(
            [
                "retention",
                "cleanup",
                "--category",
                "expired_sessions",
                "--execute",
            ]
        )
        == 2
    )

    assert (
        main(
            [
                "hold",
                "create",
                "--scope",
                "workspace",
                "--workspace-id",
                str(workspace_id),
                "--reason",
                "CLI hold",
                "--operator",
                "cli-operator",
            ]
        )
        == 0
    )
    assert main(["hold", "list", "--scope", "workspace"]) == 0
    hold_output = capsys.readouterr().out
    assert "CLI hold" in hold_output
    hold_id = hold_output.split('"hold_id": "', 1)[1].split('"', 1)[0]
    assert (
        main(
            [
                "hold",
                "release",
                "--hold-id",
                hold_id,
                "--operator",
                "cli-operator",
                "--reason",
                "released by test",
            ]
        )
        == 0
    )

    assert main(["exports", "status"]) == 0
    assert main(["exports", "cleanup"]) == 0
    assert main(["exports", "cleanup", "--execute"]) == 2

    assert (
        main(
            [
                "deletion",
                "preview",
                "--scope",
                "workspace",
                "--workspace-id",
                str(workspace_id),
            ]
        )
        == 0
    )
    preview = capsys.readouterr().out
    assert workspace_name in preview
    assert (
        main(
            [
                "deletion",
                "execute-workspace",
                "--workspace-id",
                str(workspace_id),
                "--confirm-name",
                workspace_name,
                "--operator",
                "cli-operator",
                "--reason",
                "should be disabled",
            ]
        )
        == 2
    )
    assert "disabled" in capsys.readouterr().err.lower()
