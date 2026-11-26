import json
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.auth.throttle import login_throttle
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    Activity,
    Company,
    Goal,
    Lead,
    Opportunity,
    Setting,
    Signal,
    Task,
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    utcnow,
)

PASSWORD = "Isolation-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)


def _user(db, name: str, suffix: str) -> User:
    user = User(
        name=f"{name} {suffix}",
        email=f"{name.lower().replace(' ', '-')}-{suffix}@example.test",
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
        is_demo=True,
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


def _records(db, workspace, owner, member, label: str, suffix: str, extra_member_lead: bool):
    company = Company(
        workspace_id=workspace.id,
        company_name=f"{label} Studio {suffix}",
        company_code=f"{label}{suffix[:4]}",
        owner_id=owner.id,
        created_by_user_id=owner.id,
        country="United Kingdom" if label == "A" else "United States",
        account_health_score=80 if label == "A" else 90,
    )
    db.add(company)
    db.flush()

    lead_owner = Lead(
        workspace_id=workspace.id,
        company_id=company.id,
        first_name=f"{label}Owner",
        last_name="Lead",
        full_name=f"{label}Owner Lead {suffix}",
        designation="Producer",
        owner_id=owner.id,
        created_by_user_id=owner.id,
        relationship_stage="In Conversation",
        email=f"lead-owner-{label.lower()}-{suffix}@example.test",
    )
    db.add(lead_owner)
    db.flush()

    lead_member = None
    if extra_member_lead:
        lead_member = Lead(
            workspace_id=workspace.id,
            company_id=company.id,
            first_name=f"{label}Member",
            last_name="Lead",
            full_name=f"{label}Member Lead {suffix}",
            designation="Head of Production",
            owner_id=member.id,
            created_by_user_id=member.id,
            relationship_stage="Follow-up",
            email=f"lead-member-{label.lower()}-{suffix}@example.test",
        )
        db.add(lead_member)
        db.flush()

    activity = Activity(
        workspace_id=workspace.id,
        company_id=company.id,
        lead_id=lead_owner.id,
        activity_type="Meeting",
        channel="LinkedIn",
        subject=f"{label} intro",
        description=f"{label} workspace meeting",
        created_by=owner.name,
        created_by_user_id=owner.id,
        activity_date=utcnow(),
    )
    opportunity = Opportunity(
        workspace_id=workspace.id,
        company_id=company.id,
        lead_id=lead_owner.id,
        opportunity_type="Commercial VFX",
        title=f"{label} Opportunity {suffix}",
        stage="Proposal Sent",
        status="Active",
        estimated_value=1000 if label == "A" else 2000,
        owner_id=owner.id,
        created_by_user_id=owner.id,
    )
    task = Task(
        workspace_id=workspace.id,
        company_id=company.id,
        lead_id=lead_owner.id,
        title=f"{label} Follow-up {suffix}",
        task_type="Follow-up",
        status="Pending",
        due_date=utcnow(),
        owner_id=owner.id,
        created_by_user_id=owner.id,
    )
    goal = Goal(
        workspace_id=workspace.id,
        goal_key="monthly_revenue",
        title="Monthly Revenue",
        target_value=1000 if label == "A" else 5000,
        current_value=500 if label == "A" else 100,
        created_by_user_id=owner.id,
    )
    signal = Signal(
        workspace_id=workspace.id,
        company_id=company.id,
        signal_type="Hiring",
        title=f"{label} Hiring Signal {suffix}",
        description=f"{label} workspace signal",
        relevance_score=90 if label == "A" else 80,
        signal_date=utcnow(),
        created_by_user_id=owner.id,
    )
    setting = Setting(
        workspace_id=workspace.id,
        key="target_markets",
        value_json=json.dumps(["A"] if label == "A" else ["B"]),
        updated_by_user_id=owner.id,
    )
    db.add_all([activity, opportunity, task, goal, signal, setting])
    db.flush()
    return {
        "company_id": company.id,
        "lead_id": lead_owner.id,
        "member_lead_id": lead_member.id if lead_member else None,
        "activity_id": activity.id,
        "opportunity_id": opportunity.id,
        "task_id": task.id,
        "goal_id": goal.id,
        "signal_id": signal.id,
        "setting_id": setting.id,
        "company_name": company.company_name,
        "lead_name": lead_owner.full_name,
        "member_lead_name": lead_member.full_name if lead_member else None,
    }


@pytest.fixture
def workspace_data():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        workspace_a, owner_a = _workspace(db, "A", suffix)
        admin_a = _member(db, workspace_a, "A", suffix, "Admin")
        manager_a = _member(db, workspace_a, "A", suffix, "Manager")
        member_a = _member(db, workspace_a, "A", suffix, "Member")
        viewer_a = _member(db, workspace_a, "A", suffix, "Viewer")
        workspace_b, owner_b = _workspace(db, "B", suffix)

        no_membership = _user(db, "No Membership", suffix)
        multi_membership = _user(db, "Multi Membership", suffix)
        db.add_all(
            [
                WorkspaceMembership(
                    workspace_id=workspace_a.id,
                    user_id=multi_membership.id,
                    role="Member",
                    status="active",
                    joined_at=utcnow(),
                ),
                WorkspaceMembership(
                    workspace_id=workspace_b.id,
                    user_id=multi_membership.id,
                    role="Member",
                    status="active",
                    joined_at=utcnow(),
                ),
            ]
        )

        records_a = _records(db, workspace_a, owner_a, member_a, "A", suffix, True)
        records_b = _records(db, workspace_b, owner_b, owner_b, "B", suffix, False)
        db.commit()

        def email(user):
            return user.email

        return {
            "A": {
                "workspace_id": workspace_a.id,
                "owner": email(owner_a),
                "admin": email(admin_a),
                "manager": email(manager_a),
                "member": email(member_a),
                "viewer": email(viewer_a),
                **records_a,
            },
            "B": {
                "workspace_id": workspace_b.id,
                "owner": email(owner_b),
                **records_b,
            },
            "no_membership": email(no_membership),
            "multi_membership": email(multi_membership),
        }


@pytest.fixture(autouse=True)
def _clear_login_throttle():
    login_throttle.clear()
    yield
    login_throttle.clear()


def _client(email: str) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _lead_ids(client: TestClient):
    response = client.get("/api/leads")
    assert response.status_code == 200, response.text
    return [lead["id"] for lead in response.json()]


def test_workspace_reads_are_isolated(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    leads_a = client_a.get("/api/leads").json()
    leads_b = client_b.get("/api/leads").json()
    names_a = {lead["full_name"] for lead in leads_a}
    names_b = {lead["full_name"] for lead in leads_b}

    assert workspace_data["A"]["lead_name"] in names_a
    assert workspace_data["A"]["member_lead_name"] in names_a
    assert workspace_data["B"]["lead_name"] not in names_a
    assert workspace_data["B"]["lead_name"] in names_b
    assert workspace_data["A"]["lead_name"] not in names_b

    companies_a = client_a.get("/api/companies").json()
    companies_b = client_b.get("/api/companies").json()
    assert {company["company_name"] for company in companies_a} == {workspace_data["A"]["company_name"]}
    assert {company["company_name"] for company in companies_b} == {workspace_data["B"]["company_name"]}


def test_cross_workspace_detail_update_and_delete_are_404(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    assert client_a.get(f"/api/leads/{workspace_data['B']['lead_id']}").status_code == 404
    assert client_a.put(
        f"/api/leads/{workspace_data['B']['lead_id']}",
        json={"designation": "Hijacked"},
    ).status_code == 404
    assert client_a.delete(f"/api/leads/{workspace_data['B']['lead_id']}").status_code == 404

    assert client_a.get(f"/api/companies/{workspace_data['B']['company_id']}").status_code == 404
    assert client_a.put(
        f"/api/companies/{workspace_data['B']['company_id']}",
        json={"company_name": "Hijacked"},
    ).status_code == 404
    assert client_a.delete(f"/api/companies/{workspace_data['B']['company_id']}").status_code == 404

    assert client_b.get(f"/api/leads/{workspace_data['A']['lead_id']}").status_code == 404

    assert client_a.put(
        f"/api/tasks/{workspace_data['B']['task_id']}",
        json={"status": "Completed"},
    ).status_code == 404
    assert client_a.delete(f"/api/tasks/{workspace_data['B']['task_id']}").status_code == 404
    assert client_a.put(
        f"/api/opportunities/{workspace_data['B']['opportunity_id']}",
        json={"stage": "Won"},
    ).status_code == 404
    assert client_a.delete(f"/api/opportunities/{workspace_data['B']['opportunity_id']}").status_code == 404
    assert client_a.put(
        f"/api/goals/{workspace_data['B']['goal_id']}",
        json={"target_value": 1},
    ).status_code == 404


def test_relationship_history_is_scoped(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    detail_a = client_a.get(f"/api/leads/{workspace_data['A']['lead_id']}").json()
    assert detail_a["company_name"] == workspace_data["A"]["company_name"]
    assert all("B workspace" not in activity["description"] for activity in detail_a["recent_activities"])

    company_a = client_a.get(f"/api/companies/{workspace_data['A']['company_id']}").json()
    assert workspace_data["B"]["lead_name"] not in {
        lead["full_name"] for lead in company_a["decision_makers"]
    }
    assert workspace_data["B"]["company_name"] != company_a["company_name"]

    detail_b = client_b.get(f"/api/leads/{workspace_data['B']['lead_id']}").json()
    assert detail_b["company_name"] == workspace_data["B"]["company_name"]
    assert all("A workspace" not in activity["description"] for activity in detail_b["recent_activities"])


def test_cross_workspace_relationship_references_are_rejected(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    b_company = workspace_data["B"]["company_id"]
    b_lead = workspace_data["B"]["lead_id"]
    a_company = workspace_data["A"]["company_id"]

    assert client_a.post(
        "/api/activities",
        json={"company_id": b_company, "activity_type": "Note", "description": "foreign"},
    ).status_code == 404
    assert client_a.post(
        "/api/activities",
        json={"company_id": a_company, "lead_id": b_lead, "activity_type": "Note", "description": "foreign"},
    ).status_code == 404
    assert client_a.post(
        "/api/tasks",
        json={"title": "Foreign task", "lead_id": b_lead},
    ).status_code == 404
    assert client_a.post(
        "/api/opportunities",
        json={"company_id": b_company, "title": "Foreign opportunity", "opportunity_type": "Commercial VFX"},
    ).status_code == 404
    assert client_a.post(
        "/api/leads",
        json={"first_name": "Foreign", "last_name": "Lead", "company_id": b_company, "designation": "Producer"},
    ).status_code == 404
    assert client_a.put(
        f"/api/leads/{workspace_data['A']['lead_id']}",
        json={"company_id": b_company},
    ).status_code == 404
    assert client_a.post(
        "/api/tasks",
        json={"title": "Mismatched task", "company_id": a_company, "lead_id": b_lead},
    ).status_code == 404


def test_assignment_is_workspace_and_role_scoped(workspace_data):
    member = _client(workspace_data["A"]["member"])
    manager = _client(workspace_data["A"]["manager"])
    b_owner_id = None
    with SessionLocal() as db:
        b_owner = db.query(User).filter(User.email == workspace_data["B"]["owner"]).first()
        b_owner_id = b_owner.id

    base = {"first_name": "Assign", "last_name": "Probe", "company_id": workspace_data["A"]["company_id"], "designation": "Producer"}
    assert member.post(
        "/api/leads",
        json={**base, "owner_id": b_owner_id},
    ).status_code == 422

    # Member cannot assign to another member in the same workspace.
    with SessionLocal() as db:
        manager_id = db.query(User).filter(User.email == workspace_data["A"]["manager"]).first().id
        member_id = db.query(User).filter(User.email == workspace_data["A"]["member"]).first().id
    assert member.post(
        "/api/leads",
        json={**base, "owner_id": manager_id},
    ).status_code == 403

    # Manager may assign to an active member in the same workspace.
    assigned = manager.post(
        "/api/leads",
        json={**base, "owner_id": member_id},
    )
    assert assigned.status_code == 200, assigned.text

    with SessionLocal() as db:
        lead = db.get(Lead, assigned.json()["id"])
        assert lead.workspace_id == workspace_data["A"]["workspace_id"]
        assert lead.owner_id == member_id


def test_browser_workspace_override_is_ignored(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    b_workspace = workspace_data["B"]["workspace_id"]

    response = client_a.get(f"/api/leads?workspace_id={b_workspace}")
    assert response.status_code == 200
    assert {lead["full_name"] for lead in response.json()} == {
        workspace_data["A"]["lead_name"],
        workspace_data["A"]["member_lead_name"],
    }

    response = client_a.get(
        "/api/leads",
        headers={"X-Workspace-Id": str(b_workspace)},
    )
    assert response.status_code == 200
    assert all(
        lead["full_name"] != workspace_data["B"]["lead_name"]
        for lead in response.json()
    )

    company_name = f"Override Probe {uuid.uuid4().hex[:6]}"
    created = client_a.post(
        "/api/companies",
        json={"company_name": company_name, "workspace_id": b_workspace},
    )
    assert created.status_code == 200, created.text

    with SessionLocal() as db:
        company = db.query(Company).filter(Company.company_name == company_name).first()
        assert company is not None
        assert company.workspace_id == workspace_data["A"]["workspace_id"]


def test_dashboard_metrics_are_workspace_specific(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    dashboard_a = client_a.get("/api/dashboard").json()
    dashboard_b = client_b.get("/api/dashboard").json()

    assert dashboard_a["total_leads"] == 2
    assert dashboard_b["total_leads"] == 1
    pipeline_a = {item["stage_key"]: item["count"] for item in dashboard_a["pipeline_snapshot"]}
    pipeline_b = {item["stage_key"]: item["count"] for item in dashboard_b["pipeline_snapshot"]}
    assert pipeline_a["total_leads"] == 2
    assert pipeline_b["total_leads"] == 1
    assert pipeline_a["in_conversation"] == 1
    assert pipeline_b["in_conversation"] == 1
    assert dashboard_a["business_goals"][0]["target_value"] == 1000
    assert dashboard_b["business_goals"][0]["target_value"] == 5000


def test_csv_exports_are_workspace_scoped(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    companies_a = client_a.get("/api/import-export/export/companies").text
    companies_b = client_b.get("/api/import-export/export/companies").text
    leads_a = client_a.get("/api/import-export/export/leads").text
    leads_b = client_b.get("/api/import-export/export/leads").text

    assert workspace_data["A"]["company_name"] in companies_a
    assert workspace_data["B"]["company_name"] not in companies_a
    assert workspace_data["B"]["company_name"] in companies_b
    assert workspace_data["A"]["company_name"] not in companies_b
    assert workspace_data["A"]["lead_name"] in leads_a
    assert workspace_data["B"]["lead_name"] not in leads_a
    assert workspace_data["B"]["lead_name"] in leads_b
    assert workspace_data["A"]["lead_name"] not in leads_b


def test_csv_imports_cannot_inject_foreign_workspace(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])
    imported_company = f"Imported A {uuid.uuid4().hex[:6]}"

    companies_csv = f"company_name,company_code\n{imported_company},IMP{uuid.uuid4().hex[:4]}\n"
    response = client_a.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", companies_csv, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported_count"] == 1

    leads_csv = (
        "first_name,last_name,designation,company\n"
        f"Imported,Person,Producer,{imported_company}\n"
    )
    response = client_a.post(
        "/api/import-export/import/leads",
        files={"file": ("leads.csv", leads_csv, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported_count"] == 1

    with SessionLocal() as db:
        imported = db.query(Lead).filter(Lead.full_name == "Imported Person").order_by(Lead.id.desc()).first()
        assert imported is not None
        assert imported.workspace_id == workspace_data["A"]["workspace_id"]

    foreign_attempt = (
        "first_name,last_name,designation,company\n"
        f"Foreign,Person,Producer,{workspace_data['A']['company_name']}\n"
    )
    response = client_b.post(
        "/api/import-export/import/leads",
        files={"file": ("leads.csv", foreign_attempt, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["imported_count"] == 0
    assert response.json()["errors"]

    with SessionLocal() as db:
        assert db.query(Lead).filter(Lead.full_name == "Foreign Person").first() is None


def test_search_reports_and_settings_are_workspace_specific(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    assert client_a.get(f"/api/search?q={workspace_data['B']['company_name']}").json() == []
    assert client_b.get(f"/api/search?q={workspace_data['A']['company_name']}").json() == []

    reports_a = client_a.get("/api/reports").json()
    reports_b = client_b.get("/api/reports").json()
    assert reports_a["month_overview"]["revenue_target"] == 1000
    assert reports_b["month_overview"]["revenue_target"] == 5000
    assert reports_a["pipeline_funnel"][0]["count"] == 2
    assert reports_b["pipeline_funnel"][0]["count"] == 1
    assert workspace_data["B"]["company_name"] not in json.dumps(reports_a)
    assert workspace_data["A"]["company_name"] not in json.dumps(reports_b)

    settings_a = client_a.get("/api/settings").json()
    settings_b = client_b.get("/api/settings").json()
    assert settings_a["target_markets"] == ["A"]
    assert settings_b["target_markets"] == ["B"]


def test_profile_endpoints_use_the_authenticated_user(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    client_b = _client(workspace_data["B"]["owner"])

    profile_a = client_a.get("/api/settings").json()["profile"]
    profile_b = client_b.get("/api/settings").json()["profile"]
    assert profile_a["email"] == workspace_data["A"]["owner"]
    assert profile_b["email"] == workspace_data["B"]["owner"]

    updated_name = f"Profile A {uuid.uuid4().hex[:6]}"
    response = client_a.put("/api/settings/profile", json={"name": updated_name})
    assert response.status_code == 200
    assert client_a.get("/api/settings").json()["profile"]["name"] == updated_name
    assert client_b.get("/api/settings").json()["profile"]["email"] == workspace_data["B"]["owner"]


def test_role_matrix_and_record_level_updates(workspace_data):
    member = _client(workspace_data["A"]["member"])
    viewer = _client(workspace_data["A"]["viewer"])
    manager = _client(workspace_data["A"]["manager"])

    assert member.get("/api/leads").status_code == 200
    created = member.post(
        "/api/leads",
        json={
            "first_name": "Member",
            "last_name": "Created",
            "company_id": workspace_data["A"]["company_id"],
            "designation": "Producer",
        },
    )
    assert created.status_code == 200, created.text
    with SessionLocal() as db:
        created_lead = db.get(Lead, created.json()["id"])
        assert created_lead.workspace_id == workspace_data["A"]["workspace_id"]
        member_user = db.query(User).filter(User.email == workspace_data["A"]["member"]).first()
        assert created_lead.owner_id == member_user.id
    assert viewer.get("/api/leads").status_code == 200
    assert viewer.post("/api/leads", json={"first_name": "Viewer", "last_name": "Blocked", "company_id": workspace_data["A"]["company_id"], "designation": "Producer"}).status_code == 403
    assert viewer.put(f"/api/leads/{workspace_data['A']['lead_id']}", json={"designation": "Blocked"}).status_code == 403
    assert viewer.delete(f"/api/leads/{workspace_data['A']['lead_id']}").status_code == 403

    # Member cannot edit a lead owned/created by another user.
    assert member.put(
        f"/api/leads/{workspace_data['A']['lead_id']}",
        json={"designation": "Member Edit"},
    ).status_code == 403

    # Member can edit the lead assigned to them.
    assert member.put(
        f"/api/leads/{workspace_data['A']['member_lead_id']}",
        json={"designation": "Member Own Edit"},
    ).status_code == 200

    # Member cannot delete, but a manager can update any workspace record.
    assert member.delete(f"/api/leads/{workspace_data['A']['member_lead_id']}").status_code == 403
    assert manager.put(
        f"/api/leads/{workspace_data['A']['lead_id']}",
        json={"designation": "Manager Edit"},
    ).status_code == 200


def test_company_delete_refuses_cross_workspace_children(workspace_data):
    client_a = _client(workspace_data["A"]["owner"])
    with SessionLocal() as db:
        b_owner = db.query(User).filter(User.email == workspace_data["B"]["owner"]).first()
        malformed = Lead(
            workspace_id=workspace_data["B"]["workspace_id"],
            company_id=workspace_data["A"]["company_id"],
            first_name="Cross",
            last_name="Child",
            full_name=f"Cross Child {uuid.uuid4().hex[:6]}",
            designation="Producer",
            owner_id=b_owner.id,
            created_by_user_id=b_owner.id,
        )
        db.add(malformed)
        db.commit()

    response = client_a.delete(f"/api/companies/{workspace_data['A']['company_id']}")
    assert response.status_code == 409
    assert "outside the active workspace" in response.json()["detail"]


def test_unauthenticated_no_membership_and_ambiguous_membership(workspace_data):
    anonymous = TestClient(app)
    assert anonymous.get("/api/leads").status_code == 401
    assert anonymous.get("/api/dashboard").status_code == 401

    no_membership = _client(workspace_data["no_membership"])
    assert no_membership.get("/api/leads").status_code == 403

    multi = _client(workspace_data["multi_membership"])
    response = multi.get("/api/leads")
    assert response.status_code == 409
    assert "Workspace selection" in response.json()["detail"]


def test_multi_membership_uses_server_session_workspace_selection(workspace_data):
    multi = _client(workspace_data["multi_membership"])
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == workspace_data["multi_membership"]).first()
        session = (
            db.query(UserSession)
            .filter(UserSession.user_id == user.id)
            .order_by(UserSession.id.desc())
            .first()
        )
        session.active_workspace_id = workspace_data["B"]["workspace_id"]
        db.commit()

    leads_b = multi.get("/api/leads").json()
    assert {lead["full_name"] for lead in leads_b} == {workspace_data["B"]["lead_name"]}

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == workspace_data["multi_membership"]).first()
        session = (
            db.query(UserSession)
            .filter(UserSession.user_id == user.id)
            .order_by(UserSession.id.desc())
            .first()
        )
        session.active_workspace_id = workspace_data["A"]["workspace_id"]
        db.commit()

    leads_a = multi.get("/api/leads").json()
    assert {lead["full_name"] for lead in leads_a} == {
        workspace_data["A"]["lead_name"],
        workspace_data["A"]["member_lead_name"],
    }


def test_permissions_for_settings_goals_exports_and_ai(workspace_data):
    admin = _client(workspace_data["A"]["admin"])
    manager = _client(workspace_data["A"]["manager"])
    member = _client(workspace_data["A"]["member"])
    viewer = _client(workspace_data["A"]["viewer"])

    # Exports: manager-and-above only.
    assert viewer.get("/api/import-export/export/companies").status_code == 403
    assert member.get("/api/import-export/export/companies").status_code == 403
    assert manager.get("/api/import-export/export/companies").status_code == 200

    # Workspace settings: admin for general settings, manager for pipeline.
    assert viewer.put("/api/settings/target_markets", json=["Blocked"]).status_code == 403
    assert manager.put("/api/settings/target_markets", json=["Blocked"]).status_code == 403
    assert manager.put(
        "/api/settings/pipeline_stages",
        json=[{"key": "connected", "label": "Connected"}],
    ).status_code == 200
    assert admin.put("/api/settings/target_markets", json=["AdminMarket"]).status_code == 200
    assert admin.get("/api/settings").json()["target_markets"] == ["AdminMarket"]

    # Goals: manager-and-above.
    assert member.put(
        f"/api/goals/{workspace_data['A']['goal_id']}",
        json={"target_value": 2000},
    ).status_code == 403
    assert manager.put(
        f"/api/goals/{workspace_data['A']['goal_id']}",
        json={"target_value": 2000},
    ).status_code == 200

    # Viewer cannot use Nova; Member can.
    assert viewer.post(
        "/api/ai/chat",
        json={"context_page": "mission_control"},
    ).status_code == 403
    assert member.post(
        "/api/ai/chat",
        json={"context_page": "mission_control"},
    ).status_code == 200

    # Admin can edit any record; manager can delete.
    assert admin.put(
        f"/api/leads/{workspace_data['A']['lead_id']}",
        json={"designation": "Admin Edit"},
    ).status_code == 200
    assert manager.delete(
        f"/api/leads/{workspace_data['A']['member_lead_id']}"
    ).status_code == 200
