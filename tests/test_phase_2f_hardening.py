"""Phase 2F regression tests: scale, concurrency, audit, recovery and CSV."""

import csv
import datetime
import io
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import event

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal, engine
from backend.app.main import app
from backend.app.models.models import (
    Activity,
    AuditEvent,
    Company,
    Goal,
    Lead,
    Opportunity,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)

PASSWORD = "Phase2F-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
UTC = datetime.timezone.utc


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
    email = f"phase2f-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase2F Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase2F Workspace {suffix}",
            slug=f"phase2f-{suffix}",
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
    email = f"phase2f-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase2F {role} {suffix}",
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


def _company(client: TestClient, **extra) -> dict:
    payload = {
        "company_name": f"Phase2F Company {_suffix()}",
        "company_code": f"P2F{_suffix()[:4].upper()}",
        "country": "United Kingdom",
    }
    payload.update(extra)
    response = client.post("/api/companies", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _lead(client: TestClient, company_id: int, **extra) -> dict:
    payload = {
        "first_name": "Phase2F",
        "last_name": f"Lead {_suffix()}",
        "designation": "Producer",
        "company_id": company_id,
        "relationship_stage": "In Conversation",
    }
    payload.update(extra)
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _bulk_leads(workspace_id: int, owner_id: int, company_id: int, count: int) -> None:
    fixed = datetime.datetime(2026, 11, 1, 12, 0, 0)
    with SessionLocal() as db:
        db.add_all(
            [
                Lead(
                    workspace_id=workspace_id,
                    company_id=company_id,
                    first_name="Bulk",
                    last_name=f"Lead {index:04d}",
                    full_name=f"Bulk Lead {index:04d}",
                    designation="Producer",
                    relationship_stage="Connected",
                    owner_id=owner_id,
                    created_by_user_id=owner_id,
                    created_at=fixed,
                    updated_at=fixed,
                )
                for index in range(count)
            ]
        )
        db.commit()


def _goal(client: TestClient, **extra) -> dict:
    payload = {
        "goal_key": "intro_meetings",
        "title": f"Phase2F Goal {_suffix()}",
        "target_value": 2,
        "period": "Monthly",
        "unit": "count",
    }
    payload.update(extra)
    response = client.post("/api/goals", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _assert_paginated(payload):
    assert set(payload) == {"items", "total", "page", "page_size", "total_pages"}
    assert isinstance(payload["items"], list)
    assert payload["page"] >= 1
    assert payload["page_size"] >= 1


def test_pagination_contract_filtering_and_validation():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    _bulk_leads(workspace["workspace_id"], workspace["owner_id"], company["id"], 30)

    response = client.get("/api/leads", params={"page": 2, "page_size": 10})
    assert response.status_code == 200, response.text
    payload = response.json()
    _assert_paginated(payload)
    assert payload["total"] == 30
    assert payload["total_pages"] == 3
    assert len(payload["items"]) == 10
    assert response.headers["X-Total-Count"] == "30"
    assert len({item["id"] for item in payload["items"]}) == 10

    page_one = client.get("/api/leads", params={"page": 1, "page_size": 10}).json()
    page_three = client.get("/api/leads", params={"page": 3, "page_size": 10}).json()
    first_ids = [item["id"] for item in page_one["items"]]
    third_ids = [item["id"] for item in page_three["items"]]
    assert first_ids == sorted(first_ids, reverse=True)
    assert third_ids == sorted(third_ids, reverse=True)
    assert min(first_ids) > max(third_ids)

    filtered = client.get(
        "/api/leads",
        params={"search": "Bulk Lead 0000", "page": 1, "page_size": 25},
    ).json()
    assert filtered["total"] == 1

    assert client.get("/api/leads", params={"page": 0}).status_code == 422
    assert client.get("/api/leads", params={"page_size": 101}).status_code == 422
    assert client.get("/api/leads", params={"sort_by": "password_hash"}).status_code == 422
    beyond = client.get("/api/leads", params={"page": 99, "page_size": 10}).json()
    assert beyond["items"] == []
    assert beyond["total"] == 30

    other = _new_workspace()
    assert other["client"].get("/api/leads", params={"page": 1, "page_size": 10}).json()["total"] == 0


def test_archived_records_are_excluded_and_restorable():
    workspace = _new_workspace()
    client = workspace["client"]
    viewer = _add_member(workspace["workspace_id"], "Viewer")
    company = _company(client)
    lead = _lead(client, company["id"])

    archived = client.delete(f"/api/leads/{lead['id']}", params={"confirm": "true"})
    assert archived.status_code == 200, archived.text
    active = client.get("/api/leads", params={"page": 1, "page_size": 25}).json()
    assert active["total"] == 0
    archived_page = client.get(
        "/api/leads",
        params={"archived_only": "true", "page": 1, "page_size": 25},
    ).json()
    assert archived_page["total"] == 1
    assert archived_page["items"][0]["id"] == lead["id"]
    assert viewer["client"].get(
        "/api/leads", params={"archived_only": "true"}
    ).status_code == 403
    archived_history = client.get(f"/api/audit/entity/lead/{lead['id']}")
    assert archived_history.status_code == 200, archived_history.text
    assert any(
        event["action"] == "lead.deleted"
        for event in archived_history.json()["audit_events"]
    )
    assert viewer["client"].get(
        f"/api/audit/entity/lead/{lead['id']}"
    ).status_code == 404

    restored = client.post(f"/api/leads/{lead['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["record"]["id"] == lead["id"]
    active = client.get("/api/leads", params={"page": 1, "page_size": 25}).json()
    assert active["total"] == 1
    assert active["items"][0]["id"] == lead["id"]

    with SessionLocal() as db:
        actions = [
            row.action
            for row in db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.entity_id == lead["id"],
                AuditEvent.entity_type == "lead",
            )
            .order_by(AuditEvent.id)
            .all()
        ]
    assert "lead.deleted" in actions
    assert "lead.restored" in actions


def test_restore_duplicate_collision_requires_explicit_review():
    workspace = _new_workspace()
    client = workspace["client"]
    name = f"Collision Company {_suffix()}"
    original = _company(client, company_name=name)
    assert (
        client.delete(
            f"/api/companies/{original['id']}",
            params={"confirm": "true"},
        ).status_code
        == 200
    )
    replacement = _company(client, company_name=name)
    assert replacement["id"] != original["id"]

    blocked = client.post(f"/api/companies/{original['id']}/restore")
    assert blocked.status_code == 409, blocked.text
    detail = blocked.json()["detail"]
    assert detail["duplicate_check"]["exact_matches"]
    assert "allow_duplicate=true" in detail["message"]

    restored = client.post(
        f"/api/companies/{original['id']}/restore",
        params={"allow_duplicate": "true"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["record"]["id"] == original["id"]
    with SessionLocal() as db:
        active = (
            db.query(Company)
            .filter(
                Company.workspace_id == workspace["workspace_id"],
                Company.company_name == name,
                Company.deleted_at.is_(None),
            )
            .all()
        )
    assert {row.id for row in active} == {original["id"], replacement["id"]}
    with SessionLocal() as db:
        actions = [
            row.action
            for row in db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == workspace["workspace_id"],
                AuditEvent.entity_id == original["id"],
                AuditEvent.entity_type == "company",
            )
            .order_by(AuditEvent.id)
            .all()
        ]
    assert "company.restored" in actions


def test_optimistic_concurrency_rejects_stale_updates_and_recovers():
    workspace = _new_workspace()
    owner = workspace["client"]
    manager = _add_member(workspace["workspace_id"], "Manager")
    company = _company(owner)
    lead = _lead(owner, company["id"])
    assert lead["version"] == 1

    first = owner.put(
        f"/api/leads/{lead['id']}",
        json={"designation": "Head of Production", "expected_version": 1},
    )
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 2

    retry = owner.put(
        f"/api/leads/{lead['id']}",
        json={"designation": "Head of Production", "expected_version": 1},
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["version"] == 2

    stale = manager["client"].put(
        f"/api/leads/{lead['id']}",
        json={"designation": "Executive Producer", "expected_version": 1},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"]["code"] == "version_conflict"
    assert stale.json()["detail"]["current_version"] == 2

    latest = manager["client"].get(f"/api/leads/{lead['id']}").json()
    assert latest["version"] == 2
    recovered = manager["client"].put(
        f"/api/leads/{lead['id']}",
        json={"designation": "Executive Producer", "expected_version": latest["version"]},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["version"] == 3
    assert recovered.json()["designation"] == "Executive Producer"

    opportunity = owner.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_type": "Commercial VFX",
            "title": f"Phase2F Opportunity {_suffix()}",
            "stage": "Qualification",
            "status": "Active",
        },
    ).json()
    assert opportunity["version"] == 1
    stage_first = owner.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "Discovery", "expected_version": 1},
    )
    assert stage_first.status_code == 200, stage_first.text
    stage_stale = owner.post(
        f"/api/opportunities/{opportunity['id']}/stage",
        json={"stage": "In Discussion", "expected_version": 1},
    )
    assert stage_stale.status_code == 409


def test_csv_preview_partial_failure_and_explicit_duplicates():
    workspace = _new_workspace()
    client = workspace["client"]
    suffix = _suffix()
    existing_name = f"Existing CSV Company {suffix}"
    existing = _company(client, company_name=existing_name)
    csv_text = (
        "company_name,company_code,website\n"
        f"{existing_name},P2F{suffix[:4]},https://existing-{suffix}.test\n"
        f"Valid CSV Company {suffix},P2F{suffix[:4]}V,https://valid-{suffix}.test\n"
        ",P2FEMPTY,https://empty-{suffix}.test\n"
        f"Bad URL Company {suffix},P2FBAD,not-a-url\n"
    )

    preview = client.post(
        "/api/import-export/import/companies?preview=true",
        files={"file": ("companies.csv", csv_text, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["preview"] is True
    assert preview_data["imported_count"] == 0
    assert preview_data["would_import_count"] == 1
    assert preview_data["skipped_duplicates_count"] == 1
    assert preview_data["failed_count"] == 2
    assert len(preview_data["row_errors"]) == 2
    with SessionLocal() as db:
        assert (
            db.query(Company)
            .filter(Company.workspace_id == workspace["workspace_id"])
            .count()
            == 1
        )

    committed = client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", csv_text, "text/csv")},
    ).json()
    assert committed["imported_count"] == 1
    assert committed["failed_count"] == 2
    assert committed["success"] is False
    assert committed["status"] == "completed_with_errors"

    duplicate_import = client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", csv_text, "text/csv")},
    ).json()
    assert duplicate_import["imported_count"] == 0
    assert duplicate_import["skipped_duplicates_count"] == 2

    allowed = client.post(
        "/api/import-export/import/companies?allow_duplicates=true",
        files={"file": ("companies.csv", csv_text, "text/csv")},
    ).json()
    assert allowed["imported_count"] == 2

    invalid_encoding = client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", b"\xff\xfe", "text/csv")},
    )
    assert invalid_encoding.status_code == 422

    too_many_rows = "company_name\n" + "\n".join(
        f"Bulk CSV Company {index}" for index in range(2001)
    )
    limited = client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", too_many_rows, "text/csv")},
    )
    assert limited.status_code == 200
    assert limited.json()["success"] is False
    assert "maximum" in limited.json()["errors"][0]
    assert existing["id"]


def test_audit_filters_record_history_and_permissions():
    workspace = _new_workspace()
    owner = workspace["client"]
    member = _add_member(workspace["workspace_id"], "Member")
    company = _company(owner)
    lead = _lead(owner, company["id"])
    for index in range(4):
        response = owner.put(
            f"/api/leads/{lead['id']}",
            json={"designation": f"Producer {index}", "expected_version": lead["version"] + index},
        )
        assert response.status_code == 200, response.text

    audit = owner.get(
        f"/api/workspaces/{workspace['workspace_id']}/audit",
        params={
            "page": 1,
            "page_size": 2,
            "entity_type": "lead",
            "action": "lead.",
            "date_from": datetime.date.today().isoformat(),
            "date_to": datetime.date.today().isoformat(),
        },
    )
    assert audit.status_code == 200, audit.text
    payload = audit.json()
    _assert_paginated(payload)
    assert payload["total"] >= 4
    assert len(payload["items"]) == 2
    assert all(item["entity_type"] == "lead" for item in payload["items"])
    assert all("lead." in item["action"] for item in payload["items"])

    actor_filtered = owner.get(
        f"/api/workspaces/{workspace['workspace_id']}/audit",
        params={"actor_user_id": workspace["owner_id"], "page": 1, "page_size": 10},
    ).json()
    assert actor_filtered["total"] >= 1

    history = member["client"].get(
        f"/api/audit/entity/lead/{lead['id']}",
        params={"page": 1, "page_size": 5},
    )
    assert history.status_code == 200, history.text
    history_payload = history.json()
    assert history_payload["entity"]["id"] == lead["id"]
    assert history_payload["pagination"]["total"] >= 4
    assert history_payload["audit_events"]

    assert member["client"].get(
        f"/api/workspaces/{workspace['workspace_id']}/audit"
    ).status_code == 403
    other = _new_workspace()
    assert other["client"].get(
        f"/api/audit/entity/lead/{lead['id']}"
    ).status_code == 404

    serialized = lead
    assert "password" not in str(history_payload).lower()
    assert "token" not in str(history_payload).lower()
    assert serialized["id"] == lead["id"]


def test_restore_parent_integrity_and_goal_recovery():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(client, company["id"])
    opportunity = client.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_type": "Commercial VFX",
            "title": f"Phase2F Restore Opp {_suffix()}",
            "stage": "Qualification",
            "status": "Active",
        },
    ).json()
    task = client.post(
        "/api/tasks",
        json={
            "title": f"Phase2F Restore Task {_suffix()}",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_id": opportunity["id"],
        },
    ).json()
    activity = client.post(
        "/api/activities",
        json={
            "activity_type": "Meeting",
            "description": "Restore fixture",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "opportunity_id": opportunity["id"],
        },
    ).json()
    goal = _goal(client)

    for path in (
        f"/api/tasks/{task['id']}",
        f"/api/activities/{activity['id']}",
        f"/api/goals/{goal['id']}",
        f"/api/opportunities/{opportunity['id']}",
    ):
        assert client.delete(path).status_code == 200
    assert client.delete(f"/api/companies/{company['id']}", params={"confirm": "true"}).status_code == 200

    assert client.post(f"/api/leads/{lead['id']}/restore").status_code == 409
    company_restore = client.post(f"/api/companies/{company['id']}/restore")
    assert company_restore.status_code == 200, company_restore.text
    assert company_restore.json()["linked_leads_restored"] == 0
    assert client.post(f"/api/leads/{lead['id']}/restore").status_code == 200
    assert client.post(f"/api/opportunities/{opportunity['id']}/restore").status_code == 200
    assert client.post(f"/api/tasks/{task['id']}/restore").status_code == 200
    assert client.post(f"/api/activities/{activity['id']}/restore").status_code == 200
    assert client.post(f"/api/goals/{goal['id']}/restore").status_code == 200

    with SessionLocal() as db:
        restored_goal = db.query(Goal).filter(Goal.id == goal["id"]).one()
        assert restored_goal.is_active is True
        assert restored_goal.archived_at is None
        restored_company = db.query(Company).filter(Company.id == company["id"]).one()
        assert restored_company.deleted_at is None


def test_collection_query_count_and_generated_scale():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    _bulk_leads(workspace["workspace_id"], workspace["owner_id"], company["id"], 500)
    for index in range(100):
        client.post(
            "/api/companies",
            json={
                "company_name": f"Scale Company {index:03d} {_suffix()}",
                "company_code": f"SC{index:03d}{_suffix()[:2]}",
            },
        )

    statements = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        started = time.perf_counter()
        lead_response = client.get("/api/leads", params={"page": 1, "page_size": 25})
        lead_elapsed = time.perf_counter() - started
        lead_queries = len(statements)
        statements.clear()
        started = time.perf_counter()
        company_response = client.get("/api/companies", params={"page": 1, "page_size": 25})
        company_elapsed = time.perf_counter() - started
        company_queries = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)

    assert lead_response.status_code == 200
    assert company_response.status_code == 200
    assert lead_response.json()["total"] == 500
    assert company_response.json()["total"] >= 101
    assert lead_queries <= 12, f"lead list used {lead_queries} queries"
    assert company_queries <= 12, f"company list used {company_queries} queries"
    assert lead_elapsed < 3.0
    assert company_elapsed < 3.0
    print(
        f"PHASE2F_PERF leads={lead_elapsed:.4f}s/{lead_queries}q "
        f"companies={company_elapsed:.4f}s/{company_queries}q leads_total=500"
    )


def test_concurrent_duplicate_creation_is_not_silently_merged():
    workspace = _new_workspace()
    manager = _add_member(workspace["workspace_id"], "Manager")
    company_name = f"Concurrent Duplicate {_suffix()}"
    payload = {"company_name": company_name, "company_code": f"CD{_suffix()[:4]}"}

    def create(client):
        return client.post("/api/companies", json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                create,
                [workspace["client"], manager["client"]],
            )
        )
    assert all(response.status_code in {200, 409} for response in responses)
    success_count = len([response for response in responses if response.status_code == 200])
    with SessionLocal() as db:
        stored_count = (
            db.query(Company)
            .filter(
                Company.workspace_id == workspace["workspace_id"],
                Company.company_name == company_name,
            )
            .count()
        )
    assert stored_count == success_count
