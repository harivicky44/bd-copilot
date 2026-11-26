"""Phase 2C regression tests: contact/account lifecycle, duplicates and history."""

import uuid

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    Activity,
    AuditEvent,
    Company,
    DataProvenance,
    Lead,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)


PASSWORD = "Phase2C-Test-Password!2026"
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
        company = db.query(Company).order_by(Company.id).first()
        assert company is not None
        return company.workspace_id


def _member(role: str = "Member") -> tuple[int, str]:
    suffix = _suffix()
    email = f"phase2c-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase2C {role} {suffix}",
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


def _create_company(client, *, name: str | None = None, **extra) -> dict:
    payload = {"company_name": name or f"Phase2C Company {_suffix()}"}
    payload.update(extra)
    response = client.post("/api/companies", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _create_lead(client, company_id: int, *, first="Phase2C", last=None, **extra) -> dict:
    payload = {
        "first_name": first,
        "last_name": last or _suffix(),
        "designation": "Executive Producer",
        "company_id": company_id,
    }
    payload.update(extra)
    response = client.post("/api/leads", json=payload)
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


def _provenance(entity_type: str, entity_id: int) -> list[DataProvenance]:
    with SessionLocal() as db:
        return (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == entity_type,
                DataProvenance.entity_id == entity_id,
            )
            .all()
        )


def test_lead_crud_assignment_notes_and_history(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(
        auth_client,
        company["id"],
        email=f"lead-{_suffix()}@example.test",
        priority="Medium",
    )
    member_id, _ = _member()

    detail = auth_client.get(f"/api/leads/{lead['id']}").json()
    assert detail["owner_id"] == lead["owner_id"]
    assert detail["owner_name"]
    assert detail["created_by_name"]
    assert detail["provenance"][""] == "user_entered"

    assigned = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={"owner_id": member_id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["owner_id"] == member_id
    assert assigned.json()["owner_name"]

    updated = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={
            "relationship_stage": "Connected",
            "designation": "Head of Production",
            "next_follow_up_at": "2026-04-01T09:30:00Z",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["next_follow_up_at"].endswith("Z")

    note = auth_client.post(
        f"/api/leads/{lead['id']}/notes",
        json={"text": "Persistent note after reload."},
    )
    assert note.status_code == 200, note.text
    assert note.json()["activity_type"] == "Note"

    detail = auth_client.get(f"/api/leads/{lead['id']}").json()
    assert any(
        activity["description"] == "Persistent note after reload."
        for activity in detail["recent_activities"]
    )
    actions = [event.action for event in _events("lead", lead["id"])]
    assert "lead.created" in actions
    assert "lead.reassigned" in actions
    assert "lead.stage_changed" in actions
    assert "lead.note_added" in actions
    assert any(
        event.action == "lead.note_added"
        for event in _events("lead", lead["id"])
    )


def test_lead_duplicate_normalization_and_possible_match(auth_client):
    company = _create_company(auth_client)
    suffix = _suffix()
    lead = _create_lead(
        auth_client,
        company["id"],
        first="Duplicate",
        last=f"Person {suffix}",
        email=f"Duplicate.{suffix}@Example.Test",
        linkedin_url=f"https://www.linkedin.com/in/dup-{suffix}/",
    )

    duplicate_email = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Other",
            "last_name": "Person",
            "designation": "Producer",
            "company_id": company["id"],
            "email": f"duplicate.{suffix}@example.test",
        },
    )
    assert duplicate_email.status_code == 409
    check = duplicate_email.json()["detail"]["duplicate_check"]
    assert check["exact_matches"]
    assert "email" in check["exact_matches"][0]["matched_fields"]

    duplicate_linkedin = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Other",
            "last_name": "Person",
            "designation": "Producer",
            "company_id": company["id"],
            "linkedin_url": f"http://linkedin.com/in/dup-{suffix}?trk=profile",
        },
    )
    assert duplicate_linkedin.status_code == 409

    allowed = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Other",
            "last_name": "Person",
            "designation": "Producer",
            "company_id": company["id"],
            "email": f"duplicate.{suffix}@example.test",
            "allow_duplicate": True,
        },
    )
    assert allowed.status_code == 200, allowed.text

    possible = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Duplicate",
            "last_name": f"Person {suffix}",
            "designation": "Producer",
            "company_id": company["id"],
            "email": f"different-{suffix}@example.test",
        },
    )
    assert possible.status_code == 200, possible.text
    check = auth_client.get(
        "/api/leads/duplicates",
        params={
            "full_name": f"Duplicate Person {suffix}",
            "company_id": company["id"],
            "email": f"another-{suffix}@example.test",
        },
    ).json()
    assert check["possible_matches"]


def test_company_duplicate_normalization_domain_possible_and_code(auth_client):
    suffix = _suffix()
    company = _create_company(
        auth_client,
        name=f"Acme Holdings {suffix} Ltd",
        website=f"https://www.acme-{suffix}.test/about",
        company_code=f"ACME{suffix}",
    )

    exact_name = auth_client.post(
        "/api/companies",
        json={"company_name": f"  acme holdings {suffix} ltd  "},
    )
    assert exact_name.status_code == 409
    assert "company_name" in exact_name.json()["detail"]["duplicate_check"]["exact_matches"][0]["matched_fields"]

    exact_domain = auth_client.post(
        "/api/companies",
        json={
            "company_name": f"Different Name {suffix}",
            "website": f"http://acme-{suffix}.test",
        },
    )
    assert exact_domain.status_code == 409
    assert "website" in exact_domain.json()["detail"]["duplicate_check"]["exact_matches"][0]["matched_fields"]

    exact_code = auth_client.post(
        "/api/companies",
        json={
            "company_name": f"Another Name {suffix}",
            "company_code": f"acme{suffix}",
        },
    )
    assert exact_code.status_code == 409

    possible = auth_client.post(
        "/api/companies",
        json={"company_name": f"Acme Holdings {suffix} Limited"},
    )
    assert possible.status_code == 200, possible.text
    check = auth_client.get(
        "/api/companies/duplicates",
        params={"company_name": f"Acme Holdings {suffix} Limited"},
    ).json()
    assert check["possible_matches"]
    assert "company_name" in check["possible_matches"][0]["matched_fields"]


def test_company_assignment_associated_leads_and_filters(auth_client):
    suffix = _suffix()
    member_id, _ = _member()
    company = _create_company(
        auth_client,
        name=f"Phase2C Filtered Account {suffix}",
        priority="Medium",
        relationship_status="Prospect",
    )
    lead_a = _create_lead(
        auth_client,
        company["id"],
        first="Assigned",
        last=f"Lead {suffix}",
        owner_id=member_id,
        relationship_stage="Connected",
    )
    lead_b = _create_lead(
        auth_client,
        company["id"],
        first="Second",
        last=f"Lead {suffix}",
        relationship_stage="Follow-up",
    )

    assigned = auth_client.put(
        f"/api/companies/{company['id']}",
        json={"owner_id": member_id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["owner_name"]
    assert "company.reassigned" in [e.action for e in _events("company", company["id"])]

    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    assert {lead["id"] for lead in detail["decision_makers"]} == {lead_a["id"], lead_b["id"]}
    assert all(lead["owner_name"] for lead in detail["decision_makers"])

    by_owner = auth_client.get("/api/companies", params={"owner_id": member_id}).json()
    assert any(item["id"] == company["id"] for item in by_owner)
    by_status = auth_client.get(
        "/api/companies",
        params={"relationship_status": "Prospect", "priority": "Medium"},
    ).json()
    assert any(item["id"] == company["id"] for item in by_status)
    invalid_status = auth_client.get(
        "/api/companies",
        params={"relationship_status": "NotAStatus"},
    )
    assert invalid_status.status_code == 422

    by_stage = auth_client.get("/api/leads", params={"stage": "connected"}).json()
    assert any(item["id"] == lead_a["id"] for item in by_stage)
    assert all(item["relationship_stage"] == "Connected" for item in by_stage)
    by_lead_owner = auth_client.get("/api/leads", params={"owner_id": member_id}).json()
    assert any(item["id"] == lead_a["id"] for item in by_lead_owner)
    by_search = auth_client.get("/api/leads", params={"search": f"Assigned Lead {suffix}"}).json()
    assert any(item["id"] == lead_a["id"] for item in by_search)
    invalid_sort = auth_client.get("/api/leads", params={"sort_by": "password_hash"})
    assert invalid_sort.status_code == 422


def test_company_notes_history_and_deletion_impact(auth_client):
    suffix = _suffix()
    company = _create_company(auth_client, name=f"Phase2C Lifecycle Account {suffix}")
    lead = _create_lead(auth_client, company["id"], first="Lifecycle", last=f"Lead {suffix}")
    activity = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Meeting",
            "description": "Lifecycle meeting",
            "company_id": company["id"],
            "lead_id": lead["id"],
        },
    )
    assert activity.status_code == 200, activity.text
    task = auth_client.post(
        "/api/tasks",
        json={
            "title": "Lifecycle task",
            "task_type": "Follow-up",
            "company_id": company["id"],
            "lead_id": lead["id"],
        },
    )
    assert task.status_code == 200, task.text

    note = auth_client.post(
        f"/api/companies/{company['id']}/notes",
        json={"text": "Account note that survives reload."},
    )
    assert note.status_code == 200, note.text
    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    assert any(
        item["description"] == "Account note that survives reload."
        for item in detail["activities"]
    )
    actions = [event.action for event in _events("company", company["id"])]
    assert "company.note_added" in actions
    assert "company.created" in actions

    impact = auth_client.get(f"/api/companies/{company['id']}/deletion-impact").json()
    assert impact["requires_confirmation"] is True
    assert impact["counts"]["leads"] >= 1
    assert impact["counts"]["activities"] >= 1
    assert impact["counts"]["opportunities"] == 0

    without_confirm = auth_client.delete(f"/api/companies/{company['id']}")
    assert without_confirm.status_code == 409
    assert "impact" in without_confirm.json()["detail"]

    confirmed = auth_client.delete(f"/api/companies/{company['id']}?confirm=true")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["soft_delete"] is True
    assert auth_client.get(f"/api/companies/{company['id']}").status_code == 404
    assert auth_client.get(f"/api/leads/{lead['id']}").status_code == 404
    active_company_names = {
        item["company_name"] for item in auth_client.get("/api/companies").json()
    }
    assert company["company_name"] not in active_company_names
    company_export = auth_client.get("/api/import-export/export/companies")
    assert company_export.status_code == 200
    assert company["company_name"] not in company_export.text
    lead_export = auth_client.get("/api/import-export/export/leads")
    assert lead_export.status_code == 200
    assert lead["full_name"] not in lead_export.text

    with SessionLocal() as db:
        stored_company = db.query(Company).filter(Company.id == company["id"]).one()
        stored_lead = db.query(Lead).filter(Lead.id == lead["id"]).one()
        assert stored_company.deleted_at is not None
        assert stored_lead.deleted_at is not None
        assert db.query(Activity).filter(Activity.id == activity.json()["id"]).one()
        assert db.query(Task).filter(Task.id == task.json()["id"]).one()
        assert any(
            event.action == "company.deleted"
            for event in db.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == "company",
                AuditEvent.entity_id == company["id"],
            )
            .all()
        )


def test_lead_deletion_impact_and_provenance_preservation(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"], first="Soft", last=f"Delete {_suffix()}")
    note = auth_client.post(
        f"/api/leads/{lead['id']}/notes",
        json={"text": "Preserved note."},
    )
    assert note.status_code == 200
    impact = auth_client.get(f"/api/leads/{lead['id']}/deletion-impact").json()
    assert impact["requires_confirmation"] is True
    assert impact["counts"]["activities"] >= 1
    assert auth_client.delete(f"/api/leads/{lead['id']}").status_code == 409

    provenance_before = _provenance("lead", lead["id"])
    assert provenance_before
    confirmed = auth_client.delete(f"/api/leads/{lead['id']}?confirm=true")
    assert confirmed.status_code == 200, confirmed.text
    assert auth_client.get(f"/api/leads/{lead['id']}").status_code == 404
    assert _provenance("lead", lead["id"])
    assert "lead.deleted" in [event.action for event in _events("lead", lead["id"])]


def test_csv_duplicate_normalization_and_warnings(auth_client):
    suffix = _suffix()
    existing_company = _create_company(
        auth_client,
        name=f"CSV Existing Studio {suffix}",
        website=f"https://www.csv-{suffix}.test",
        company_code=f"CSV{suffix}",
    )
    existing_lead = _create_lead(
        auth_client,
        existing_company["id"],
        first="CSV",
        last=f"Existing {suffix}",
        email=f"csv-{suffix}@example.test",
    )
    assert existing_lead["id"]

    companies_csv = (
        "company_name,company_code,website\n"
        f"csv existing studio {suffix},NEW{suffix},https://other-{suffix}.test\n"
        f"Different Studio {suffix},DIFF{suffix},http://csv-{suffix}.test/path\n"
        f"CSV Existing Studio {suffix} Limited,LIM{suffix},\n"
    )
    response = auth_client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", companies_csv, "text/csv")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["skipped_duplicates_count"] == 2
    assert result["imported_count"] == 1
    assert result["warnings"]

    leads_csv = (
        "first_name,last_name,designation,email,company\n"
        f"CSV,Existing {suffix},Producer,CSV-{suffix}@EXAMPLE.TEST,{existing_company['company_name']}\n"
        f"New,Person {suffix},Producer,new-{suffix}@example.test,{existing_company['company_name']}\n"
    )
    response = auth_client.post(
        "/api/import-export/import/leads",
        files={"file": ("leads.csv", leads_csv, "text/csv")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["imported_count"] == 1
    assert result["skipped_duplicates_count"] == 1
    with SessionLocal() as db:
        imported = (
            db.query(Lead)
            .filter(Lead.email == f"new-{suffix}@example.test")
            .one()
        )
        assert imported.company_id == existing_company["id"]
        assert imported.workspace_id == _workspace_id()


def test_cross_workspace_access_and_duplicate_scope(auth_client):
    suffix = _suffix()
    with SessionLocal() as db:
        owner = User(
            name=f"Foreign Owner {suffix}",
            email=f"foreign-{suffix}@example.test",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Foreign Workspace {suffix}",
            slug=f"foreign-{suffix}",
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
        company = Company(
            workspace_id=workspace.id,
            company_name=f"Foreign Secret Company {suffix}",
            website=f"https://foreign-{suffix}.test",
            owner_id=owner.id,
            created_by_user_id=owner.id,
        )
        db.add(company)
        db.flush()
        lead = Lead(
            workspace_id=workspace.id,
            company_id=company.id,
            first_name="Foreign",
            last_name=f"Secret {suffix}",
            full_name=f"Foreign Secret {suffix}",
            designation="Producer",
            email=f"foreign-lead-{suffix}@example.test",
            owner_id=owner.id,
            created_by_user_id=owner.id,
        )
        db.add(lead)
        db.commit()
        foreign_company_id = company.id
        foreign_lead_id = lead.id

    assert auth_client.get(f"/api/companies/{foreign_company_id}").status_code == 404
    assert auth_client.put(
        f"/api/companies/{foreign_company_id}",
        json={"company_name": "Hijack"},
    ).status_code == 404
    assert auth_client.delete(f"/api/companies/{foreign_company_id}").status_code == 404
    assert auth_client.get(f"/api/leads/{foreign_lead_id}").status_code == 404
    assert auth_client.put(
        f"/api/leads/{foreign_lead_id}",
        json={"designation": "Hijack"},
    ).status_code == 404
    assert auth_client.delete(f"/api/leads/{foreign_lead_id}").status_code == 404

    foreign_duplicate = auth_client.get(
        "/api/companies/duplicates",
        params={"company_name": f"Foreign Secret Company {suffix}"},
    ).json()
    assert not foreign_duplicate["exact_matches"]
    assert not foreign_duplicate["possible_matches"]


def test_viewer_and_member_lifecycle_permissions(auth_client):
    owner_lead = _create_lead(
        auth_client,
        _create_company(auth_client)["id"],
        first="Permission",
        last=f"Owner {_suffix()}",
    )
    viewer_id, viewer_email = _member("Viewer")
    member_id, member_email = _member("Member")
    viewer = _login(viewer_email)
    member = _login(member_email)
    try:
        assert viewer.get("/api/leads").status_code == 200
        assert viewer.post(
            "/api/companies",
            json={"company_name": f"Viewer Blocked {_suffix()}"},
        ).status_code == 403
        assert viewer.put(
            f"/api/leads/{owner_lead['id']}",
            json={"designation": "Blocked"},
        ).status_code == 403
        assert viewer.delete(f"/api/leads/{owner_lead['id']}").status_code == 403

        assert member.put(
            f"/api/leads/{owner_lead['id']}",
            json={"designation": "Member Hijack"},
        ).status_code == 403
        assert member.put(
            f"/api/leads/{owner_lead['id']}",
            json={"owner_id": member_id},
        ).status_code == 403

        assigned = auth_client.put(
            f"/api/leads/{owner_lead['id']}",
            json={"owner_id": member_id},
        )
        assert assigned.status_code == 200, assigned.text
        assert member.put(
            f"/api/leads/{owner_lead['id']}",
            json={"designation": "Member Own Edit"},
        ).status_code == 200
        assert member.put(
            f"/api/leads/{owner_lead['id']}",
            json={"owner_id": viewer_id},
        ).status_code == 403
        assert member.delete(f"/api/leads/{owner_lead['id']}").status_code == 403
        assert member.post(
            f"/api/leads/{owner_lead['id']}/notes",
            json={"text": "Member note"},
        ).status_code == 200
    finally:
        viewer.close()
        member.close()


def test_last_write_wins_and_both_updates_are_audited(auth_client, sample_credentials):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"], first="Concurrent", last=f"Lead {_suffix()}")
    second_client = _login(
        sample_credentials["email"],
        sample_credentials["password"],
    )
    try:
        first = auth_client.put(
            f"/api/leads/{lead['id']}",
            json={"designation": "First writer"},
        )
        second = second_client.put(
            f"/api/leads/{lead['id']}",
            json={"designation": "Second writer"},
        )
        assert first.status_code == 200
        assert second.status_code == 200
        detail = auth_client.get(f"/api/leads/{lead['id']}").json()
        assert detail["designation"] == "Second writer"
        updated_events = [
            event for event in _events("lead", lead["id"]) if event.action == "lead.updated"
        ]
        assert len(updated_events) >= 2
    finally:
        second_client.close()


def test_company_history_contains_relationship_status_and_owner_changes(auth_client):
    company = _create_company(auth_client)
    member_id, _ = _member()
    response = auth_client.put(
        f"/api/companies/{company['id']}",
        json={
            "relationship_status": "Nurturing",
            "owner_id": member_id,
        },
    )
    assert response.status_code == 200, response.text
    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    actions = [event["action"] for event in detail["audit_events"]]
    assert "company.created" in actions
    assert "company.updated" in actions
    assert "company.reassigned" in actions
    assert "company.relationship_status_changed" in actions
