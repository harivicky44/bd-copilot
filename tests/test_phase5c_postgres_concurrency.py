"""Phase 5C PostgreSQL concurrency and application-level compatibility tests.

These tests exercise real connections and transactions against the isolated
PostgreSQL application test database. They are skipped on the SQLite run.
No external AI or LinkedIn request is made.
"""

from __future__ import annotations

import concurrent.futures
import datetime
import secrets
import threading
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.app.ai.types import AIMessage, AIRequest, AIUsage
from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIUsageRecord,
    AIUsageReservation,
    Company,
    Goal,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.ai_usage_service import (
    record_usage,
    reserve_request,
    settle_reservation,
)
from backend.app.services.invitation_service import (
    accept_invitation,
    hash_invitation_token,
)

PASSWORD = "Phase5C-Concurrency-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
GEMINI_MODEL = "gemini-4-hydrogen"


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


def _create_workspace(member_count: int = 0) -> dict:
    suffix = _suffix()
    email = f"phase5c-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase5C Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase5C Workspace {suffix}",
            slug=f"phase5c-{suffix}",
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
        for index in range(member_count):
            member_email = f"phase5c-member-{suffix}-{index}@example.test"
            member = User(
                name=f"Phase5C Member {suffix} {index}",
                email=member_email,
                designation="Producer",
                timezone="UTC",
                password_hash=PASSWORD_HASH,
                is_active=True,
            )
            db.add(member)
            db.flush()
            db.add(
                WorkspaceMembership(
                    workspace_id=workspace.id,
                    user_id=member.id,
                    role="Member",
                    status="active",
                    joined_at=utcnow(),
                )
            )
            members.append({"id": member.id, "email": member_email})
        db.commit()
        return {
            "workspace_id": workspace.id,
            "owner_id": owner.id,
            "owner_email": email,
            "members": members,
        }


def test_concurrent_versioned_updates_allow_one_winner(postgresql_database):
    workspace = _create_workspace()
    admin = _login(workspace["owner_email"])
    created = admin.post(
        "/api/companies",
        json={"company_name": f"Phase5C Original {_suffix()}"},
    )
    assert created.status_code == 200, created.text
    company = created.json()
    clients = [_login(workspace["owner_email"]), _login(workspace["owner_email"])]
    details = [
        client.get(f"/api/companies/{company['id']}").json()
        for client in clients
    ]
    assert [detail["version"] for detail in details] == [1, 1]
    barrier = threading.Barrier(2)

    def update(client, name):
        barrier.wait()
        return client.put(
            f"/api/companies/{company['id']}",
            json={"company_name": name, "expected_version": 1},
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda item: update(*item),
                [(clients[0], f"Phase5C Winner A {_suffix()}"),
                 (clients[1], f"Phase5C Winner B {_suffix()}")],
            )
        )
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["detail"]["code"] == "version_conflict"

    with SessionLocal() as db:
        stored = db.get(Company, company["id"])
        assert stored is not None
        assert stored.version == 2
        assert stored.company_name.startswith("Phase5C Winner")
    for client in clients:
        client.close()
    admin.close()


def test_concurrent_duplicate_goal_inserts_keep_one_row(postgresql_database):
    workspace = _create_workspace()
    goal_key = f"phase5c_dup_{_suffix()}"
    barrier = threading.Barrier(2)

    def insert(title: str):
        with SessionLocal() as db:
            db.add(
                Goal(
                    workspace_id=workspace["workspace_id"],
                    goal_key=goal_key,
                    title=title,
                    is_active=True,
                )
            )
            barrier.wait()
            try:
                db.commit()
                return "created"
            except IntegrityError:
                db.rollback()
                return "conflict"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(insert, ["First goal", "Second goal"]))
    assert sorted(results) == ["conflict", "created"]
    with SessionLocal() as db:
        assert (
            db.query(Goal)
            .filter(
                Goal.workspace_id == workspace["workspace_id"],
                Goal.goal_key == goal_key,
            )
            .count()
        ) == 1


def test_concurrent_invitation_redemption_is_single_use(postgresql_database):
    workspace = _create_workspace()
    invitee_email = f"phase5c-invitee-{_suffix()}@example.test"
    token = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        invitee = User(
            name="Phase5C Invitee",
            email=invitee_email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(invitee)
        db.flush()
        invitation = WorkspaceInvitation(
            workspace_id=workspace["workspace_id"],
            email_normalized=invitee_email,
            role="Member",
            token_hash=hash_invitation_token(token),
            invited_by_user_id=workspace["owner_id"],
            expires_at=utcnow() + datetime.timedelta(days=1),
        )
        db.add(invitation)
        db.commit()
        invitee_id = invitee.id
        invitation_id = invitation.id

    barrier = threading.Barrier(2)

    def redeem():
        with SessionLocal() as db:
            authenticated = db.get(User, invitee_id)
            barrier.wait()
            try:
                _, _, _, membership = accept_invitation(
                    db,
                    token=token,
                    authenticated_user=authenticated,
                    name=None,
                    password=None,
                )
                return ("accepted", membership.id)
            except HTTPException as exc:
                return ("rejected", exc.status_code)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: redeem(), range(2)))
    assert [status for status, _ in results].count("accepted") == 1
    assert [status for status, _ in results].count("rejected") == 1

    with SessionLocal() as db:
        memberships = (
            db.query(WorkspaceMembership)
            .filter(
                WorkspaceMembership.workspace_id == workspace["workspace_id"],
                WorkspaceMembership.user_id == invitee_id,
            )
            .all()
        )
        assert len(memberships) == 1
        stored_invitation = db.get(WorkspaceInvitation, invitation_id)
        assert stored_invitation.accepted_at is not None
        assert stored_invitation.accepted_by_user_id == invitee_id


def test_concurrent_ownership_transfer_keeps_single_owner(postgresql_database):
    workspace = _create_workspace(member_count=2)
    clients = [_login(workspace["owner_email"]), _login(workspace["owner_email"])]
    targets = [workspace["members"][0]["id"], workspace["members"][1]["id"]]
    barrier = threading.Barrier(2)

    def transfer(client, target_user_id):
        barrier.wait()
        return client.post(
            f"/api/workspaces/{workspace['workspace_id']}/transfer-ownership",
            json={"user_id": target_user_id},
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda item: transfer(*item),
                list(zip(clients, targets)),
            )
        )
    statuses = sorted(response.status_code for response in responses)
    assert statuses.count(200) == 1, [response.text for response in responses]
    assert all(status in {200, 403, 409} for status in statuses)

    with SessionLocal() as db:
        stored = db.get(Workspace, workspace["workspace_id"])
        owner_rows = (
            db.query(WorkspaceMembership)
            .filter(
                WorkspaceMembership.workspace_id == workspace["workspace_id"],
                WorkspaceMembership.role == "Owner",
            )
            .all()
        )
        assert len(owner_rows) == 1
        assert stored.owner_user_id == owner_rows[0].user_id
        old_owner = (
            db.query(WorkspaceMembership)
            .filter(
                WorkspaceMembership.workspace_id == workspace["workspace_id"],
                WorkspaceMembership.user_id == workspace["owner_id"],
            )
            .one()
        )
        assert old_owner.role == "Admin"
    for client in clients:
        client.close()


def test_concurrent_usage_settlement_records_one_usage(postgresql_database):
    workspace = _create_workspace()
    request = AIRequest(
        model=GEMINI_MODEL,
        messages=[
            AIMessage(role="system", content="Use only synthetic text."),
            AIMessage(role="user", content="Summarize the synthetic account."),
        ],
        max_output_tokens=500,
    )
    reservation = reserve_request(
        workspace_id=workspace["workspace_id"],
        user_id=workspace["owner_id"],
        provider_key="gemini",
        model_id=GEMINI_MODEL,
        request=request,
        request_source="nova",
        request_type="explicit_text",
    )
    barrier = threading.Barrier(2)

    def settle():
        barrier.wait()
        return settle_reservation(
            reservation["reservation_id"],
            usage=AIUsage(input_tokens=10, output_tokens=5, total_tokens=15),
            status="success",
            usage_recorder=record_usage,
            request_source="nova",
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: settle(), range(2)))
    assert results == [True, True]
    with SessionLocal() as db:
        usages = (
            db.query(AIUsageRecord)
            .filter(AIUsageRecord.reservation_id == reservation["reservation_id"])
            .all()
        )
        assert len(usages) == 1
        stored = db.get(AIUsageReservation, reservation["reservation_id"])
        assert stored.status == "settled"
        assert stored.usage_record_id == usages[0].id
