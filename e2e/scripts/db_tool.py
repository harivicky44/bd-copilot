#!/usr/bin/env python
"""Test-only database controls for time-based E2E scenarios.

This is not exposed through the application and is only executable against the
disposable database selected by BD_E2E_RUN_DIR.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

RUN_DIR = Path(os.environ["BD_E2E_RUN_DIR"])
DATABASE = RUN_DIR / "bd_copilot_e2e.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE.as_posix()}"
os.environ["ENVIRONMENT"] = "test"

from backend.app.auth.passwords import hash_password  # noqa: E402
from backend.app.database import SessionLocal  # noqa: E402
from backend.app.models.models import (  # noqa: E402
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    WorkspaceInvitation,
    utcnow,
)

E2E_PASSWORD = "E2E!Passw0rd2026"


def expire_sessions(email: str) -> int:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email.lower()).first()
        if user is None:
            return 0
        sessions = db.query(UserSession).filter(UserSession.user_id == user.id).all()
        past = utcnow() - timedelta(minutes=1)
        for session in sessions:
            session.expires_at = past
            session.last_seen_at = past - timedelta(hours=2)
        db.commit()
        return len(sessions)


def expire_invitation(email: str) -> int:
    with SessionLocal() as db:
        invitations = (
            db.query(WorkspaceInvitation)
            .filter(
                WorkspaceInvitation.email_normalized == email.lower(),
                WorkspaceInvitation.accepted_at.is_(None),
                WorkspaceInvitation.revoked_at.is_(None),
            )
            .all()
        )
        past = utcnow() - timedelta(minutes=1)
        for invitation in invitations:
            invitation.expires_at = past
        db.commit()
        return len(invitations)


def create_user(email: str, *, verified: bool = False) -> int:
    with SessionLocal() as db:
        workspace = (
            db.query(Workspace)
            .filter(Workspace.name == "1F Alpha Studio")
            .one()
        )
        user = User(
            name="Account Lifecycle E2E",
            email=email.lower(),
            password_hash=hash_password(E2E_PASSWORD),
            is_active=True,
            email_verified_at=utcnow() if verified else None,
        )
        db.add(user)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role="Member",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return user.id


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "expire-sessions",
            "expire-invitation",
            "create-user",
            "create-verified-user",
        ],
    )
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.command == "expire-sessions":
        count = expire_sessions(args.email)
    elif args.command == "expire-invitation":
        count = expire_invitation(args.email)
    else:
        count = create_user(
            args.email,
            verified=args.command == "create-verified-user",
        )
    print(f"{args.command}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
