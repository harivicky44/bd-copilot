"""Phase 2D regression tests: opportunity, task and activity workflows."""

import datetime
import uuid
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    Activity,
    AuditEvent,
    Company,
    Lead,
    Opportunity,
    OpportunityHistory,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.time_utils import task_due_state


PASSWORD = "Phase2D-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)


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


def _workspace_id() -> int:
    with SessionLocal() as db:
        return db.query(Company).order_by(Company.id).first().workspace_id


def _member(role: str = "Member") -> tuple[int, str]:
    suffix = _suffix()
    email = f"phase2d-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase2D {role} {suffix}",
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
                workspace_id=_workspace_id(),
                user_id=user.id,
                role=role,
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return user.id, email


def _company(client) -> dict:
    response = client.post(
        "/api/companies",
        json={"company_name": f"Phase2D Company {_suffix()}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _lead(client, company_id: int) -> dict:
    response = client.post(
        "/api/leads",
        json={
            "first_name": "Phase2D",
            "last_name": _suffix(),
            "designation": "Producer",
            "company_id": company_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _opportunity(client, company_id: int, lead_id=None, **extra) -> dict:
    payload = {
        "company_id": company_id,
        "lead_id": lead_id,
        "opportunity_type": "Commercial VFX",
        "title": f"Phase2D Opportunity {_suffix()}",
        "stage": "Qualification",
        "status": "Active",
    }
    payload.update(extra)
    response = client.post("/api/opportunities", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _events(entity_type: str, entity_id: int) -> list[AuditEvent]:
    with SessionLocal() as db:
        return (
            db.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == entity_type,
                AuditEvent.entity_id == entity_id,
            )
            .order_by(AuditEvent.id.asc())
            .all()
        )


def _history(opportunity_id: int) -> list[OpportunityHistory]:
    with SessionLocal() as db:
        return (
            db.query(OpportunityHistory)
            .filter(OpportunityHistory.opportunity_id == opportunity_id)
            .order_by(OpportunityHistory.id.asc())
            .all()
        )


def test_opportunity_crud_filters_archive_and_provenance(auth_client):
    company = _company(auth_client)
    lead = _lead(auth_client, company["id"])
    owner_id, _ = _member()
    create = auth_client.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "lead_id": lead["id"],
            "title": f"Phase2D Lifecycle {_suffix()}",
            "opportunity_type": "Commercial VFX",
            "estimated_value": 5000,
            "currency": "gbp",
            "probability": 40,
            "stage": "Qualification",
            "status": "Active",
            "expected_close_date": "2026-06-15T12:00:00-04:00",
            "owner_id": owner_id,
        },
    )
    assert create.status_code == 200, create.text
    opportunity = create.json()
    assert opportunity["currency"] == "GBP"
    assert opportunity["owner_name"]
    assert opportunity["provenance"]["currency"] == "user_entered"

    detail = auth_client.get(f"/api/opportunities/{opportunity['id']}").json()
    assert detail["company_name"] == company["company_name"]
    assert detail["lead_name"] == lead["full_name"]
    assert detail["stage_history"][0]["event_type"] == "created"
    assert detail["stage_history"][0]["to_stage"] == "Qualification"

    update = auth_client.put(
        f"/api/opportunities/{opportunity['id']}",
        json={
            "title": "Updated lifecycle opportunity",
            "description": "Updated description",
            "probability": 60,
            "expected_close_date": "2026-07-01T09:00:00Z",
        },
    )
    assert update.status_code == 200, update.text
    assert update.json()["title"] == "Updated lifecycle opportunity"
    assert update.json()["probability"] == 60

    by_company = auth_client.get(
        "/api/opportunities",
        params={"company_id": company["id"]},
    ).json()
    assert any(item["id"] == opportunity["id"] for item in by_company)
    by_currency = auth_client.get(
        "/api/opportunities",
        params={"currency": "GBP", "owner_id": owner_id},
    ).json()
    assert any(item["id"] == opportunity["id"] for item in by_currency)
    by_search = auth_client.get(
        "/api/opportunities",
        params={"search": "Updated lifecycle"},
    ).json()
    assert any(item["id"] == opportunity["id"] for item in by_search)
    assert auth_client.get(
        "/api/opportunities",
        params={"sort_by": "password_hash"},
    ).status_code == 422
    assert auth_client.get(
        "/api/opportunities",
        params={"currency": "ZZZ"},
    ).status_code == 422

    archived = auth_client.delete(f"/api/opportunities/{opportunity['id']}")
    assert archived.status_code == 200, archived.text
    assert archived.json()["soft_delete"] is True
    assert auth_client.get(f"/api/opportunities/{opportunity['id']}").status_code == 404
    assert all(
        item["id"] != opportunity["id"]
        for item in auth_client.get("/api/opportunities").json()
    )
    with SessionLocal() as db:
        stored = db.query(Opportunity).filter(Opportunity.id == opportunity["id"]).one()
        assert stored.deleted_at is not None
    assert "opportunity.deleted" in [event.action for event in _events("opportunity", opportunity["id"])]


def test_opportunity_currency_validation_and_zero_value(auth_client):
    company = _company(auth_client)
    base = {
        "company_id": company["id"],
        "opportunity_type": "Commercial VFX",
        "title": f"Currency Probe {_suffix()}",
    }
    assert auth_client.post(
        "/api/opportunities",
        json={**base, "estimated_value": 100},
    ).status_code == 422
    assert auth_client.post(
        "/api/opportunities",
        json={**base, "currency": "USD"},
    ).status_code == 422
    assert auth_client.post(
        "/api/opportunities",
        json={**base, "estimated_value": -1, "currency": "USD"},
    ).status_code == 422
    assert auth_client.post(
        "/api/opportunities",
        json={**base, "estimated_value": 100, "currency": "ZZZ"},
    ).status_code == 422
    zero = auth_client.post(
        "/api/opportunities",
        json={**base, "estimated_value": 0, "currency": "USD"},
    )
    assert zero.status_code == 200, zero.text
    assert zero.json()["estimated_value"] == 0
    assert zero.json()["currency"] == "USD"

    missing = auth_client.post(
        "/api/opportunities",
        json=base,
    )
    assert missing.status_code == 200, missing.text
    assert missing.json()["estimated_value"] is None
    assert missing.json()["currency"] is None

    update_missing_currency = auth_client.put(
        f"/api/opportunities/{missing.json()['id']}",
        json={"estimated_value": 50},
    )
    assert update_missing_currency.status_code == 422


def test_opportunity_stage_transitions_and_history(auth_client):
    company = _company(auth_client)
    opportunity = _opportunity(auth_client, company["id"])

    discovery = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Discovery", "note": "Discovery call booked"},
    )
    assert discovery.status_code == 200, discovery.text
    assert discovery.json()["stage"] == "Discovery"

    discussion = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "In Discussion"},
    )
    assert discussion.status_code == 200, discussion.text
    proposal = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Proposal Sent"},
    )
    assert proposal.status_code == 200, proposal.text
    pilot = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Pilot/Test"},
    )
    assert pilot.status_code == 200, pilot.text

    invalid_backward = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Qualification"},
    )
    assert invalid_backward.status_code == 422

    invalid_outcome_via_stage = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Won"},
    )
    assert invalid_outcome_via_stage.status_code == 422

    before_count = len(_history(opportunity["id"]))
    same = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Pilot/Test"},
    )
    assert same.status_code == 200
    assert len(_history(opportunity["id"])) == before_count

    detail = auth_client.get(f"/api/opportunities/{opportunity['id']}").json()
    stages = [event["to_stage"] for event in detail["stage_history"]]
    assert "Discovery" in stages
    assert "Proposal Sent" in stages
    assert "Pilot/Test" in stages
    assert all(event["actor_user_id"] for event in detail["stage_history"])
    actions = [event.action for event in _events("opportunity", opportunity["id"])]
    assert actions.count("opportunity.stage_changed") == 4


def test_opportunity_outcome_requires_reason_and_preserves_value(auth_client):
    company = _company(auth_client)
    opportunity = _opportunity(
        auth_client,
        company["id"],
        estimated_value=7500,
        currency="EUR",
        stage="Proposal Sent",
    )
    missing_reason = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/outcome",
        json={
            "status": "Won",
            "outcome_at": "2026-11-01T12:00:00Z",
        },
    )
    assert missing_reason.status_code == 422
    future = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/outcome",
        json={
            "status": "Won",
            "outcome_reason": "Future close",
            "outcome_at": "2099-01-01T12:00:00Z",
        },
    )
    assert future.status_code == 422

    won = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/outcome",
        json={
            "status": "Won",
            "outcome_reason": "Signed pilot agreement",
            "outcome_at": "2026-11-02T15:30:00Z",
        },
    )
    assert won.status_code == 200, won.text
    data = won.json()
    assert data["status"] == "Won"
    assert data["stage"] == "Won"
    assert data["outcome_reason"] == "Signed pilot agreement"
    assert data["outcome_at"].startswith("2026-11-02T15:30:00")
    assert data["estimated_value"] == 7500
    assert data["currency"] == "EUR"
    assert data["outcome_by_user_id"] == data["owner_id"] or data["outcome_by_name"]

    history = _history(opportunity["id"])
    assert history[-1].event_type == "outcome"
    assert history[-1].outcome_reason == "Signed pilot agreement"
    assert history[-1].from_stage == "Proposal Sent"
    assert history[-1].to_stage == "Won"
    assert "opportunity.won" in [event.action for event in _events("opportunity", opportunity["id"])]

    lost_after_won = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/outcome",
        json={
            "status": "Lost",
            "outcome_reason": "Changed mind",
            "outcome_at": "2026-11-03T12:00:00Z",
        },
    )
    assert lost_after_won.status_code == 422
    stage_after_closed = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "In Discussion"},
    )
    assert stage_after_closed.status_code == 422


def test_task_crud_due_states_and_status_transitions(auth_client):
    company = _company(auth_client)
    owner_id, _ = _member()
    create = auth_client.post(
        "/api/tasks",
        json={
            "title": f"Phase2D Task {_suffix()}",
            "task_type": "Follow-up",
            "company_id": company["id"],
            "due_date": "2020-01-01T09:00:00Z",
            "owner_id": owner_id,
        },
    )
    assert create.status_code == 200, create.text
    task = create.json()
    assert task["due_state"] == "overdue"
    assert task["is_overdue"] is True
    assert task["owner_name"]

    detail = auth_client.get(f"/api/tasks/{task['id']}").json()
    assert detail["company_name"] == company["company_name"]
    assert detail["audit_events"]

    completed = auth_client.put(
        f"/api/tasks/{task['id']}",
        json={"status": "Completed"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["completed_at"].endswith("Z")
    assert completed.json()["due_state"] == "completed"
    assert completed.json()["is_overdue"] is False

    reopened = auth_client.put(
        f"/api/tasks/{task['id']}",
        json={"status": "Pending"},
    )
    assert reopened.status_code == 200
    assert reopened.json()["completed_at"] is None

    cancelled = auth_client.put(
        f"/api/tasks/{task['id']}",
        json={"status": "Cancelled"},
    )
    assert cancelled.status_code == 200
    invalid = auth_client.put(
        f"/api/tasks/{task['id']}",
        json={"status": "Completed"},
    )
    assert invalid.status_code == 422

    overdue = auth_client.get("/api/tasks", params={"due": "overdue"}).json()
    assert all(item["id"] != task["id"] for item in overdue)
    cancelled_filter = auth_client.get("/api/tasks", params={"due": "cancelled"}).json()
    assert any(item["id"] == task["id"] for item in cancelled_filter)
    assert auth_client.get("/api/tasks", params={"sort_by": "password_hash"}).status_code == 422


def test_task_due_today_timezone_and_dst_helpers(auth_client):
    company = _company(auth_client)
    tz = ZoneInfo("America/New_York")
    local_now = datetime.datetime.now(tz)
    due_local = local_now.replace(hour=min(local_now.hour + 2, 23), minute=30, second=0, microsecond=0)
    due_utc = due_local.astimezone(datetime.timezone.utc).isoformat()
    task = auth_client.post(
        "/api/tasks",
        json={
            "title": f"Due today {_suffix()}",
            "company_id": company["id"],
            "due_date": due_utc,
        },
    )
    assert task.status_code == 200, task.text
    assert task.json()["due_state"] in {"due_today", "overdue"}

    # DST transition: a local 23-hour day remains one local calendar day.
    start, end = (
        datetime.datetime(2026, 3, 8, 5, 0, 0),
        datetime.datetime(2026, 3, 9, 4, 0, 0),
    )
    assert end - start == datetime.timedelta(hours=23)
    assert task_due_state(
        datetime.datetime(2026, 3, 8, 6, 0),
        "Pending",
        "America/New_York",
        now=datetime.datetime(2026, 3, 8, 7, 0),
    ) == "overdue"


def test_task_associations_and_cross_workspace_rejection(auth_client):
    company = _company(auth_client)
    lead = _lead(auth_client, company["id"])
    opportunity = _opportunity(auth_client, company["id"], lead["id"])
    task = auth_client.post(
        "/api/tasks",
        json={
            "title": f"Linked task {_suffix()}",
            "opportunity_id": opportunity["id"],
            "lead_id": lead["id"],
        },
    )
    assert task.status_code == 200, task.text
    data = task.json()
    assert data["company_id"] == company["id"]
    assert data["lead_id"] == lead["id"]
    assert data["opportunity_id"] == opportunity["id"]
    assert data["opportunity_name"] == opportunity["title"]

    other_company = _company(auth_client)
    mismatch = auth_client.post(
        "/api/tasks",
        json={
            "title": "Mismatch task",
            "company_id": other_company["id"],
            "opportunity_id": opportunity["id"],
        },
    )
    assert mismatch.status_code == 422

    with SessionLocal() as db:
        foreign_workspace = Workspace(
            name=f"Foreign Task Workspace {_suffix()}",
            slug=f"foreign-task-{_suffix()}",
            owner_user_id=db.query(User).first().id,
            is_demo=False,
            is_active=True,
        )
        db.add(foreign_workspace)
        db.flush()
        foreign_company = Company(
            workspace_id=foreign_workspace.id,
            company_name=f"Foreign Task Company {_suffix()}",
        )
        db.add(foreign_company)
        db.flush()
        foreign_opportunity = Opportunity(
            workspace_id=foreign_workspace.id,
            company_id=foreign_company.id,
            opportunity_type="Commercial VFX",
            title="Foreign opportunity",
            stage="Qualification",
            status="Active",
        )
        db.add(foreign_opportunity)
        db.commit()
        foreign_id = foreign_opportunity.id
    assert auth_client.post(
        "/api/tasks",
        json={"title": "Cross workspace task", "opportunity_id": foreign_id},
    ).status_code == 404


def test_task_role_permissions_and_soft_delete(auth_client):
    company = _company(auth_client)
    task = auth_client.post(
        "/api/tasks",
        json={"title": f"Permission task {_suffix()}", "company_id": company["id"]},
    ).json()
    viewer_id, viewer_email = _member("Viewer")
    member_id, member_email = _member("Member")
    viewer = _login(viewer_email)
    member = _login(member_email)
    try:
        assert viewer.put(f"/api/tasks/{task['id']}", json={"title": "No"}).status_code == 403
        assert viewer.delete(f"/api/tasks/{task['id']}").status_code == 403
        assert member.put(f"/api/tasks/{task['id']}", json={"title": "No"}).status_code == 403
        assigned = auth_client.put(
            f"/api/tasks/{task['id']}",
            json={"owner_id": member_id},
        )
        assert assigned.status_code == 200
        assert member.put(
            f"/api/tasks/{task['id']}",
            json={"title": "Own task edit"},
        ).status_code == 200
        assert member.put(
            f"/api/tasks/{task['id']}",
            json={"owner_id": viewer_id},
        ).status_code == 403
    finally:
        viewer.close()
        member.close()

    archived = auth_client.delete(f"/api/tasks/{task['id']}")
    assert archived.status_code == 200
    assert archived.json()["soft_delete"] is True
    assert auth_client.get(f"/api/tasks/{task['id']}").status_code == 404
    with SessionLocal() as db:
        stored = db.query(Task).filter(Task.id == task["id"]).one()
        assert stored.deleted_at is not None
    assert "task.deleted" in [event.action for event in _events("task", task["id"])]


def test_activity_crud_multiple_parents_and_soft_delete(auth_client):
    company = _company(auth_client)
    lead = _lead(auth_client, company["id"])
    opportunity = _opportunity(auth_client, company["id"], lead["id"])
    create = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Call",
            "channel": "Phone",
            "subject": "Discovery call",
            "description": "Discussed the pilot scope.",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_id": opportunity["id"],
            "activity_date": "2026-04-01T10:00:00-04:00",
        },
    )
    assert create.status_code == 200, create.text
    activity = create.json()
    assert activity["opportunity_id"] == opportunity["id"]
    assert activity["opportunity_name"] == opportunity["title"]
    assert activity["activity_date"] == "2026-04-01T14:00:00Z"

    detail = auth_client.get(f"/api/activities/{activity['id']}").json()
    assert detail["audit_events"]
    updated = auth_client.put(
        f"/api/activities/{activity['id']}",
        json={"subject": "Updated call", "description": "Updated notes."},
    )
    assert updated.status_code == 200
    assert updated.json()["subject"] == "Updated call"
    assert "activity.updated" in [
        event.action for event in _events("activity", activity["id"])
    ]

    invalid_type = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Carrier Pigeon",
            "description": "Invalid",
            "company_id": company["id"],
        },
    )
    assert invalid_type.status_code == 422

    deleted = auth_client.delete(f"/api/activities/{activity['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["soft_delete"] is True
    assert auth_client.get(f"/api/activities/{activity['id']}").status_code == 404
    with SessionLocal() as db:
        stored = db.query(Activity).filter(Activity.id == activity["id"]).one()
        assert stored.deleted_at is not None
    assert "activity.deleted" in [
        event.action for event in _events("activity", activity["id"])
    ]


def test_note_compatibility_and_archived_opportunity_activity_rejection(auth_client):
    company = _company(auth_client)
    lead = _lead(auth_client, company["id"])
    note = auth_client.post(
        f"/api/leads/{lead['id']}/notes",
        json={"text": "Persistent phase 2D note."},
    )
    assert note.status_code == 200
    note_id = note.json()["id"]
    edited = auth_client.put(
        f"/api/activities/{note_id}",
        json={"description": "Persistent phase 2D note, edited."},
    )
    assert edited.status_code == 200
    detail = auth_client.get(f"/api/leads/{lead['id']}").json()
    assert any(
        activity["description"] == "Persistent phase 2D note, edited."
        for activity in detail["recent_activities"]
    )

    opportunity = _opportunity(auth_client, company["id"], lead["id"])
    assert auth_client.delete(f"/api/opportunities/{opportunity['id']}").status_code == 200
    rejected = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Meeting",
            "description": "Should fail",
            "company_id": company["id"],
            "opportunity_id": opportunity["id"],
        },
    )
    assert rejected.status_code == 404


def test_complete_opportunity_activity_task_workflow(auth_client):
    company = _company(auth_client)
    lead = _lead(auth_client, company["id"])
    opportunity = _opportunity(auth_client, company["id"], lead["id"])
    activity = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Proposal",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_id": opportunity["id"],
            "subject": "Proposal sent",
            "description": "Proposal shared with the client.",
        },
    )
    assert activity.status_code == 200
    task = auth_client.post(
        "/api/tasks",
        json={
            "title": "Follow up on proposal",
            "task_type": "Follow-up",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_id": opportunity["id"],
            "due_date": "2026-12-01T09:00:00Z",
        },
    )
    assert task.status_code == 200
    stage = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "In Discussion"},
    )
    assert stage.status_code == 200
    stage = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Proposal Sent"},
    )
    assert stage.status_code == 200
    outcome = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/outcome",
        json={
            "status": "Won",
            "outcome_reason": "Proposal approved",
            "outcome_at": "2026-11-20T12:00:00Z",
        },
    )
    assert outcome.status_code == 200
    assert outcome.json()["status"] == "Won"
    detail = auth_client.get(f"/api/opportunities/{opportunity['id']}").json()
    assert any(item["id"] == activity.json()["id"] for item in detail["activities"])
    assert any(item["id"] == task.json()["id"] for item in detail["tasks"])
    assert detail["stage_history"][-1]["event_type"] == "outcome"


def test_duplicate_stage_submission_is_idempotent(auth_client):
    company = _company(auth_client)
    opportunity = _opportunity(auth_client, company["id"])
    first = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Discovery"},
    )
    assert first.status_code == 200
    before = len(_history(opportunity["id"]))
    second = auth_client.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Discovery"},
    )
    assert second.status_code == 200
    assert len(_history(opportunity["id"])) == before
    assert second.json()["stage"] == "Discovery"


def test_opportunity_role_permissions(auth_client):
    company = _company(auth_client)
    opportunity = _opportunity(auth_client, company["id"])
    viewer_id, viewer_email = _member("Viewer")
    member_id, member_email = _member("Member")
    viewer = _login(viewer_email)
    member = _login(member_email)
    try:
        assert viewer.post(
            f"/api/opportunities/{opportunity['id']}/stage",
            json={"stage": "Discovery"},
        ).status_code == 403
        assert viewer.delete(f"/api/opportunities/{opportunity['id']}").status_code == 403
        assert member.post(
            f"/api/opportunities/{opportunity['id']}/stage",
            json={"stage": "Discovery"},
        ).status_code == 403
        assigned = auth_client.put(
            f"/api/opportunities/{opportunity['id']}",
            json={"owner_id": member_id},
        )
        assert assigned.status_code == 200
        assert member.post(
            f"/api/opportunities/{opportunity['id']}/stage",
            json={"stage": "Discovery"},
        ).status_code == 200
        assert member.post(
            f"/api/opportunities/{opportunity['id']}/stage",
            json={"stage": "Won"},
        ).status_code == 422
        assert member.put(
            f"/api/opportunities/{opportunity['id']}",
            json={"owner_id": viewer_id},
        ).status_code == 403
    finally:
        viewer.close()
        member.close()


def test_report_mixed_currency_does_not_aggregate(auth_client):
    suffix = _suffix()
    company = _company(auth_client)
    first = _opportunity(
        auth_client,
        company["id"],
        title=f"Mixed USD {suffix}",
        estimated_value=1000,
        currency="USD",
        stage="Proposal Sent",
    )
    second = _opportunity(
        auth_client,
        company["id"],
        title=f"Mixed EUR {suffix}",
        estimated_value=2000,
        currency="EUR",
        stage="Proposal Sent",
    )
    for opportunity in (first, second):
        outcome = auth_client.post(
            f"/api/opportunities/{opportunity['id']}/outcome",
            json={
                "status": "Won",
                "outcome_reason": "Won for reporting test",
                "outcome_at": "2026-11-20T12:00:00Z",
            },
        )
        assert outcome.status_code == 200, outcome.text
    _opportunity(
        auth_client,
        company["id"],
        title=f"Mixed open USD {suffix}",
        estimated_value=300,
        currency="USD",
        stage="Qualification",
    )
    _opportunity(
        auth_client,
        company["id"],
        title=f"Mixed open EUR {suffix}",
        estimated_value=400,
        currency="EUR",
        stage="Qualification",
    )
    report = auth_client.get("/api/reports").json()
    assert report["monthly_trend"]
    assert any(point["mixed_currency"] for point in report["monthly_trend"])
    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    assert detail["fit_matrix"]
    assert any(row["pipeline_mixed_currency"] for row in detail["fit_matrix"])
