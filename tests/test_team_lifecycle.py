import datetime
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.auth.throttle import login_throttle
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AuditEvent,
    Company,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services import dev_outbox

PASSWORD = "Team-Lifecycle-Test!2026"
PASSWORD_HASH = hash_password(PASSWORD)


def _user(db, label: str, suffix: str) -> User:
    user = User(
        name=f"{label} {suffix}",
        email=f"{label.lower().replace(' ', '-')}-{suffix}@example.test",
        password_hash=PASSWORD_HASH,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _workspace(db, label: str, suffix: str):
    owner = _user(db, f"{label} Owner", suffix)
    workspace = Workspace(
        name=f"{label} Workspace {suffix}",
        slug=f"{label.lower()}-{suffix}",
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
    db.flush()
    return workspace, owner


def _member(db, workspace, label: str, suffix: str, role: str) -> User:
    user = _user(db, f"{label} {role}", suffix)
    db.add(
        WorkspaceMembership(
            workspace_id=workspace.id,
            user_id=user.id,
            role=role,
            status="active",
            joined_at=utcnow(),
        )
    )
    db.flush()
    return user


@pytest.fixture
def team_data():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        workspace_a, owner_a = _workspace(db, "A", suffix)
        admin_a = _member(db, workspace_a, "A", suffix, "Admin")
        manager_a = _member(db, workspace_a, "A", suffix, "Manager")
        member_a = _member(db, workspace_a, "A", suffix, "Member")
        viewer_a = _member(db, workspace_a, "A", suffix, "Viewer")
        workspace_b, owner_b = _workspace(db, "B", suffix)

        no_membership = _user(db, "No Membership", suffix)
        multi = _user(db, "Multi Membership", suffix)
        db.add_all(
            [
                WorkspaceMembership(
                    workspace_id=workspace_a.id,
                    user_id=multi.id,
                    role="Member",
                    status="active",
                    joined_at=utcnow(),
                ),
                WorkspaceMembership(
                    workspace_id=workspace_b.id,
                    user_id=multi.id,
                    role="Member",
                    status="active",
                    joined_at=utcnow(),
                ),
            ]
        )
        db.commit()
        return {
            "suffix": suffix,
            "A": {
                "id": workspace_a.id,
                "owner": owner_a.email,
                "owner_id": owner_a.id,
                "admin": admin_a.email,
                "admin_id": admin_a.id,
                "manager": manager_a.email,
                "manager_id": manager_a.id,
                "member": member_a.email,
                "member_id": member_a.id,
                "viewer": viewer_a.email,
                "viewer_id": viewer_a.id,
            },
            "B": {
                "id": workspace_b.id,
                "owner": owner_b.email,
                "owner_id": owner_b.id,
            },
            "no_membership": no_membership.email,
            "multi": multi.email,
        }


@pytest.fixture(autouse=True)
def _reset_runtime_state():
    login_throttle.clear()
    dev_outbox.clear()
    yield
    login_throttle.clear()
    dev_outbox.clear()


def _client(email: str, csrf: bool = True) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    if csrf:
        client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _create_invitation(client: TestClient, workspace_id: int, email: str, role: str = "Member"):
    response = client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"email": email, "role": role},
    )
    invitation = response.json() if response.status_code == 200 else None
    token = dev_outbox.latest_token_for_invitation(invitation["id"]) if invitation else None
    return response, invitation, token


def test_workspace_creation_establishes_owner_membership(team_data):
    client = _client(team_data["no_membership"])
    response = client.post("/api/workspaces", json={"name": "Created Team Workspace"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["role"] == "Owner"
    assert data["is_current"] is True

    with SessionLocal() as db:
        workspace = db.get(Workspace, data["id"])
        owner = db.query(User).filter(User.email == team_data["no_membership"]).first()
        membership = db.query(WorkspaceMembership).filter(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == owner.id,
        ).first()
        assert workspace.owner_user_id == owner.id
        assert membership.role == "Owner"
        assert membership.status == "active"
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace.id,
            AuditEvent.action == "workspace.created",
        ).first() is not None

    listing = client.get("/api/workspaces").json()
    assert [item["id"] for item in listing] == [data["id"]]


def test_multi_workspace_listing_and_selection(team_data):
    client = _client(team_data["multi"])
    listing = client.get("/api/workspaces")
    assert listing.status_code == 200
    assert {item["id"] for item in listing.json()} == {team_data["A"]["id"], team_data["B"]["id"]}

    selected_a = client.post(
        f"/api/workspaces/{team_data['A']['id']}/select?workspace_id={team_data['B']['id']}",
        headers={"X-Workspace-Id": str(team_data["B"]["id"])},
    )
    assert selected_a.status_code == 200
    assert selected_a.json()["workspace"]["id"] == team_data["A"]["id"]
    assert client.get("/api/workspaces/current").json()["workspace"]["id"] == team_data["A"]["id"]

    selected_b = client.post(f"/api/workspaces/{team_data['B']['id']}/select")
    assert selected_b.status_code == 200
    assert client.get("/api/workspaces/current").json()["workspace"]["id"] == team_data["B"]["id"]
    with SessionLocal() as db:
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == team_data["A"]["id"],
            AuditEvent.action == "workspace.selected",
        ).first() is not None
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == team_data["B"]["id"],
            AuditEvent.action == "workspace.selected",
        ).first() is not None


def test_workspace_selection_rejects_foreign_and_archived_workspaces(team_data):
    owner_a = _client(team_data["A"]["owner"])
    assert owner_a.post(f"/api/workspaces/{team_data['B']['id']}/select").status_code == 404

    owner_b = _client(team_data["B"]["owner"])
    assert owner_b.post(f"/api/workspaces/{team_data['B']['id']}/archive").status_code == 200
    assert owner_b.post(f"/api/workspaces/{team_data['B']['id']}/select").status_code == 404
    assert owner_b.get("/api/workspaces").json() == []


def test_session_rotation_preserves_selected_workspace(team_data):
    client = _client(team_data["multi"])
    assert client.post(f"/api/workspaces/{team_data['B']['id']}/select").status_code == 200
    assert client.get("/api/workspaces/current").json()["workspace"]["id"] == team_data["B"]["id"]

    rotated = client.post("/api/auth/session/rotate")
    assert rotated.status_code == 200
    current = client.get("/api/workspaces/current")
    assert current.status_code == 200
    assert current.json()["workspace"]["id"] == team_data["B"]["id"]


def test_member_role_changes_and_forbidden_roles(team_data):
    owner = _client(team_data["A"]["owner"])
    manager = _client(team_data["A"]["manager"])
    member = _client(team_data["A"]["member"])
    viewer = _client(team_data["A"]["viewer"])

    target = team_data["A"]["member_id"]
    assert manager.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{target}",
        json={"role": "Manager"},
    ).status_code == 403
    assert member.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{target}",
        json={"role": "Viewer"},
    ).status_code == 403
    assert viewer.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{target}",
        json={"role": "Viewer"},
    ).status_code == 403

    changed = owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{target}",
        json={"role": "Manager"},
    )
    assert changed.status_code == 200
    assert changed.json()["role"] == "Manager"

    assert owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{target}",
        json={"role": "Owner"},
    ).status_code == 422


def test_membership_suspension_blocks_existing_session_and_reactivation_restores(team_data):
    owner = _client(team_data["A"]["owner"])
    member = _client(team_data["A"]["member"])
    assert member.get("/api/leads").status_code == 200

    suspended = owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}",
        json={"status": "suspended"},
    )
    assert suspended.status_code == 200
    assert member.get("/api/leads").status_code == 403

    reactivated = owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}",
        json={"status": "active"},
    )
    assert reactivated.status_code == 200
    assert member.get("/api/leads").status_code == 200

    with SessionLocal() as db:
        actions = {
            event.action
            for event in db.query(AuditEvent).filter(
                AuditEvent.workspace_id == team_data["A"]["id"],
            ).all()
        }
        assert "membership.suspended" in actions
        assert "membership.reactivated" in actions


def test_member_removal_and_last_owner_protection(team_data):
    owner = _client(team_data["A"]["owner"])
    admin = _client(team_data["A"]["admin"])
    member = _client(team_data["A"]["member"])

    assert owner.delete(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}"
    ).status_code == 200
    assert member.get("/api/leads").status_code == 403
    with SessionLocal() as db:
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == team_data["A"]["id"],
            AuditEvent.action == "membership.removed",
        ).first() is not None

    # The Owner cannot be demoted, suspended or removed through member routes.
    assert owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['owner_id']}",
        json={"role": "Admin"},
    ).status_code == 403
    assert owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['owner_id']}",
        json={"status": "suspended"},
    ).status_code == 403
    assert owner.delete(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['owner_id']}"
    ).status_code == 403
    # Admins cannot alter the Owner either.
    assert admin.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['owner_id']}",
        json={"role": "Member"},
    ).status_code == 403


def test_ownership_transfer_is_transactional_and_owner_only(team_data):
    owner = _client(team_data["A"]["owner"])
    admin = _client(team_data["A"]["admin"])

    assert admin.post(
        f"/api/workspaces/{team_data['A']['id']}/archive"
    ).status_code == 403
    assert admin.post(
        f"/api/workspaces/{team_data['A']['id']}/transfer-ownership",
        json={"user_id": team_data["A"]["admin_id"]},
    ).status_code == 403

    response = owner.post(
        f"/api/workspaces/{team_data['A']['id']}/transfer-ownership",
        json={"user_id": team_data["A"]["admin_id"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["owner_user_id"] == team_data["A"]["admin_id"]

    with SessionLocal() as db:
        workspace = db.get(Workspace, team_data["A"]["id"])
        old_owner = db.query(WorkspaceMembership).filter(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == team_data["A"]["owner_id"],
        ).first()
        new_owner = db.query(WorkspaceMembership).filter(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == team_data["A"]["admin_id"],
        ).first()
        assert workspace.owner_user_id == team_data["A"]["admin_id"]
        assert old_owner.role == "Admin"
        assert new_owner.role == "Owner"
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace.id,
            AuditEvent.action == "workspace.owner_transferred",
        ).first() is not None


def test_workspace_archive_is_non_destructive(team_data):
    owner = _client(team_data["A"]["owner"])
    created = owner.post(
        "/api/companies",
        json={"company_name": f"Archive Company {uuid.uuid4().hex[:6]}"},
    )
    assert created.status_code == 200
    company_id = created.json()["id"]

    assert owner.post(f"/api/workspaces/{team_data['A']['id']}/archive").status_code == 200
    with SessionLocal() as db:
        workspace = db.get(Workspace, team_data["A"]["id"])
        assert workspace is not None
        assert workspace.is_active is False
        assert workspace.deleted_at is not None
        assert db.get(Company, company_id) is not None
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == workspace.id,
            AuditEvent.action == "workspace.archived",
        ).first() is not None

    assert owner.get("/api/workspaces").json() == []
    assert owner.post(f"/api/workspaces/{team_data['A']['id']}/select").status_code == 404


def test_invitation_creation_role_and_delivery_security(team_data):
    owner = _client(team_data["A"]["owner"])
    manager = _client(team_data["A"]["manager"])
    email = f"invite-{uuid.uuid4().hex[:8]}@example.test"

    assert manager.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations",
        json={"email": email, "role": "Member"},
    ).status_code == 403
    assert owner.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations",
        json={"email": email, "role": "Owner"},
    ).status_code == 422

    response, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)
    assert response.status_code == 200
    assert invitation["email"] == email
    assert invitation["role"] == "Member"
    assert invitation["status"] == "pending"
    assert token
    assert token not in response.text

    with SessionLocal() as db:
        stored = db.get(WorkspaceInvitation, invitation["id"])
        assert stored.token_hash != token
        assert len(stored.token_hash) == 64
        assert token not in (stored.token_hash or "")

    messages = dev_outbox.read_messages()
    assert any(message["invitation_id"] == invitation["id"] and message["token"] == token for message in messages)


def test_duplicate_pending_invitation_and_existing_member_rejected(team_data):
    owner = _client(team_data["A"]["owner"])
    email = f"duplicate-{uuid.uuid4().hex[:8]}@example.test"
    first, _, _ = _create_invitation(owner, team_data["A"]["id"], email)
    assert first.status_code == 200
    second, _, _ = _create_invitation(owner, team_data["A"]["id"], email)
    assert second.status_code == 409
    existing, _, _ = _create_invitation(
        owner,
        team_data["A"]["id"],
        team_data["A"]["member"],
    )
    assert existing.status_code == 409


def test_expired_revoked_and_resent_invitations(team_data):
    owner = _client(team_data["A"]["owner"])
    email = f"expire-{uuid.uuid4().hex[:8]}@example.test"
    response, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)
    assert response.status_code == 200

    with SessionLocal() as db:
        stored = db.get(WorkspaceInvitation, invitation["id"])
        stored.expires_at = utcnow() - datetime.timedelta(seconds=1)
        db.commit()

    expired = owner.post(
        "/api/invitations/accept",
        json={"token": token, "name": "Expired User", "password": "Expired-Password!2026"},
    )
    assert expired.status_code == 410

    email2 = f"revoke-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation2, token2 = _create_invitation(owner, team_data["A"]["id"], email2)
    assert owner.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations/{invitation2['id']}/revoke"
    ).status_code == 200
    revoked = TestClient(app).post(
        "/api/invitations/accept",
        json={"token": token2, "name": "Revoked User", "password": "Revoked-Password!2026"},
    )
    assert revoked.status_code == 410
    with SessionLocal() as db:
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == team_data["A"]["id"],
            AuditEvent.action == "invitation.revoked",
        ).first() is not None

    email3 = f"resend-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation3, token3 = _create_invitation(owner, team_data["A"]["id"], email3)
    resent = owner.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations/{invitation3['id']}/resend"
    )
    assert resent.status_code == 200
    new_token = dev_outbox.latest_token_for_invitation(invitation3["id"])
    assert new_token and new_token != token3
    with SessionLocal() as db:
        assert db.query(AuditEvent).filter(
            AuditEvent.workspace_id == team_data["A"]["id"],
            AuditEvent.action == "invitation.resent",
        ).first() is not None

    old_attempt = owner.post(
        "/api/invitations/accept",
        json={"token": token3, "name": "Old Token", "password": "Old-Token-Password!2026"},
    )
    assert old_attempt.status_code == 404

    accepted = TestClient(app).post(
        "/api/invitations/accept",
        json={"token": new_token, "name": "Resent User", "password": "Resent-Password!2026"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["email"] == email3


def test_existing_user_can_accept_invitation(team_data):
    b_owner = _client(team_data["B"]["owner"])
    response, invitation, token = _create_invitation(
        b_owner,
        team_data["B"]["id"],
        team_data["A"]["owner"],
    )
    assert response.status_code == 200

    a_owner = _client(team_data["A"]["owner"])
    accepted = a_owner.post("/api/invitations/accept", json={"token": token})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["workspace_id"] == team_data["B"]["id"]
    assert accepted.json()["role"] == "Member"

    listing = a_owner.get("/api/workspaces").json()
    assert {item["id"] for item in listing} == {team_data["A"]["id"], team_data["B"]["id"]}


def test_new_user_account_through_invitation(team_data):
    owner = _client(team_data["A"]["owner"])
    email = f"new-invite-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)

    accepted = TestClient(app).post(
        "/api/invitations/accept",
        json={"token": token, "name": "New Invited User", "password": "New-Invited-Password!2026"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["email"] == email
    # Possession of the single-use invitation link sent to this exact address
    # is accepted as email-control evidence by Phase 5E.
    assert accepted.json()["email_verified"] is True

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        assert user is not None
        assert user.email_verified_at is not None
        assert user.password_hash.startswith("$argon2id$")
        membership = db.query(WorkspaceMembership).filter(
            WorkspaceMembership.workspace_id == team_data["A"]["id"],
            WorkspaceMembership.user_id == user.id,
        ).first()
        assert membership is not None
        assert membership.status == "active"

    login = TestClient(app).post(
        "/api/auth/login",
        json={"email": email, "password": "New-Invited-Password!2026"},
    )
    assert login.status_code == 200


def test_invitation_email_mismatch_and_unauthenticated_existing_user(team_data):
    b_owner = _client(team_data["B"]["owner"])
    _, invitation, token = _create_invitation(
        b_owner,
        team_data["B"]["id"],
        team_data["A"]["admin"],
    )
    a_owner = _client(team_data["A"]["owner"])
    mismatch = a_owner.post("/api/invitations/accept", json={"token": token})
    assert mismatch.status_code == 403

    unauthenticated = TestClient(app).post("/api/invitations/accept", json={"token": token})
    assert unauthenticated.status_code == 401


def test_concurrent_invitation_redemption_is_single_use(team_data):
    owner = _client(team_data["A"]["owner"])
    email = f"concurrent-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)

    def redeem():
        return TestClient(app).post(
            "/api/invitations/accept",
            json={
                "token": token,
                "name": "Concurrent User",
                "password": "Concurrent-Password!2026",
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: redeem(), range(2)))

    assert statuses.count(200) == 1, statuses
    assert all(status in {200, 409, 410} for status in statuses), statuses

    with SessionLocal() as db:
        users = db.query(User).filter(User.email == email).all()
        assert len(users) == 1
        memberships = db.query(WorkspaceMembership).filter(
            WorkspaceMembership.workspace_id == team_data["A"]["id"],
            WorkspaceMembership.user_id == users[0].id,
        ).all()
        assert len(memberships) == 1


def test_invitation_listing_and_unauthorized_inspection(team_data):
    owner = _client(team_data["A"]["owner"])
    manager = _client(team_data["A"]["manager"])
    viewer = _client(team_data["A"]["viewer"])
    b_owner = _client(team_data["B"]["owner"])
    email = f"listed-{uuid.uuid4().hex[:8]}@example.test"
    response, invitation, _ = _create_invitation(owner, team_data["A"]["id"], email)
    assert response.status_code == 200

    assert owner.get(f"/api/workspaces/{team_data['A']['id']}/invitations").status_code == 200
    assert manager.get(f"/api/workspaces/{team_data['A']['id']}/invitations").status_code == 403
    assert viewer.get(f"/api/workspaces/{team_data['A']['id']}/invitations").status_code == 403
    assert b_owner.get(f"/api/workspaces/{team_data['A']['id']}/invitations").status_code == 404
    assert b_owner.get(f"/api/workspaces/{team_data['A']['id']}/members").status_code == 404


def test_audit_events_are_created_and_workspace_scoped(team_data):
    owner = _client(team_data["A"]["owner"])
    admin = _client(team_data["A"]["admin"])
    manager = _client(team_data["A"]["manager"])
    b_owner = _client(team_data["B"]["owner"])
    email = f"audit-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)
    assert TestClient(app).post(
        "/api/invitations/accept",
        json={"token": token, "name": "Audit User", "password": "Audit-User-Password!2026"},
    ).status_code == 200
    assert owner.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}",
        json={"role": "Manager"},
    ).status_code == 200

    audit_a = owner.get(f"/api/workspaces/{team_data['A']['id']}/audit")
    assert audit_a.status_code == 200
    actions = {event["action"] for event in audit_a.json()}
    assert all(event["workspace_id"] == team_data["A"]["id"] for event in audit_a.json())
    assert "workspace.created" not in actions  # fixture-created directly, not via API
    assert "invitation.created" in actions
    assert "invitation.accepted" in actions
    assert "membership.activated" in actions
    assert "membership.role_changed" in actions
    assert token not in audit_a.text
    created_event = next(event for event in audit_a.json() if event["action"] == "invitation.created")
    assert created_event["workspace_id"] == team_data["A"]["id"]
    assert created_event["actor_user_id"] == team_data["A"]["owner_id"]
    assert created_event["entity_type"] == "workspace_invitation"
    assert created_event["entity_id"] == invitation["id"]
    assert created_event["created_at"]

    assert admin.get(f"/api/workspaces/{team_data['A']['id']}/audit").status_code == 200
    assert manager.get(f"/api/workspaces/{team_data['A']['id']}/audit").status_code == 403
    assert b_owner.get(f"/api/workspaces/{team_data['A']['id']}/audit").status_code == 404
    audit_b = b_owner.get(f"/api/workspaces/{team_data['B']['id']}/audit")
    assert audit_b.status_code == 200
    assert all(event["action"] != "invitation.accepted" for event in audit_b.json())


def test_csrf_is_required_on_workspace_and_member_operations(team_data):
    owner = _client(team_data["A"]["owner"])
    no_csrf = _client(team_data["A"]["owner"], csrf=False)
    _, invitation, _ = _create_invitation(
        owner,
        team_data["A"]["id"],
        f"csrf-{uuid.uuid4().hex[:6]}@example.test",
    )

    assert no_csrf.post("/api/workspaces", json={"name": "CSRF Workspace"}).status_code == 403
    assert no_csrf.post(f"/api/workspaces/{team_data['A']['id']}/select").status_code == 403
    assert no_csrf.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations",
        json={"email": f"csrf-{uuid.uuid4().hex[:6]}@example.test"},
    ).status_code == 403
    assert no_csrf.patch(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}",
        json={"role": "Manager"},
    ).status_code == 403
    assert no_csrf.delete(
        f"/api/workspaces/{team_data['A']['id']}/members/{team_data['A']['member_id']}"
    ).status_code == 403
    assert no_csrf.post(
        f"/api/workspaces/{team_data['A']['id']}/transfer-ownership",
        json={"user_id": team_data["A"]["admin_id"]},
    ).status_code == 403
    assert no_csrf.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations/{invitation['id']}/revoke"
    ).status_code == 403
    assert no_csrf.post(
        f"/api/workspaces/{team_data['A']['id']}/invitations/{invitation['id']}/resend"
    ).status_code == 403
    assert no_csrf.post(
        f"/api/workspaces/{team_data['A']['id']}/archive"
    ).status_code == 403

    assert owner.post("/api/workspaces", json={"name": "CSRF Workspace OK"}).status_code == 200


def test_new_user_invitation_password_policy_is_enforced(team_data):
    owner = _client(team_data["A"]["owner"])
    email = f"policy-{uuid.uuid4().hex[:8]}@example.test"
    _, invitation, token = _create_invitation(owner, team_data["A"]["id"], email)

    weak = TestClient(app).post(
        "/api/invitations/accept",
        json={"token": token, "name": "Weak Password", "password": "short"},
    )
    assert weak.status_code == 422

    strong = TestClient(app).post(
        "/api/invitations/accept",
        json={
            "token": token,
            "name": "Strong Password",
            "password": "Strong-Invitation-Password!2026",
        },
    )
    assert strong.status_code == 200, strong.text


def test_authenticated_invitation_acceptance_requires_csrf(team_data):
    b_owner = _client(team_data["B"]["owner"])
    _, invitation, token = _create_invitation(
        b_owner,
        team_data["B"]["id"],
        team_data["A"]["admin"],
    )
    no_csrf = _client(team_data["A"]["admin"], csrf=False)
    assert no_csrf.post("/api/invitations/accept", json={"token": token}).status_code == 403

    with_csrf = _client(team_data["A"]["admin"])
    accepted = with_csrf.post("/api/invitations/accept", json={"token": token})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["workspace_id"] == team_data["B"]["id"]


def test_invitation_delivery_is_unavailable_in_production(team_data, monkeypatch):
    owner = _client(team_data["A"]["owner"])
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    response, _, _ = _create_invitation(
        owner,
        team_data["A"]["id"],
        f"prod-{uuid.uuid4().hex[:6]}@example.test",
    )
    assert response.status_code == 503
    with SessionLocal() as db:
        assert db.query(WorkspaceInvitation).filter(
            WorkspaceInvitation.workspace_id == team_data["A"]["id"],
            WorkspaceInvitation.email_normalized.like("prod-%"),
        ).count() == 0
