"""Phase 2B regression tests: truthful CRM data, provenance, audit and time.

These tests use the real migrated test database and the authenticated sample
workspace created by the application bootstrap. They do not mutate
``bd_copilot.db``.
"""

import datetime
import json
import uuid

import pytest

from backend.app.database import SessionLocal
from backend.app.models.models import (
    AuditEvent,
    Company,
    DataProvenance,
    Goal,
    Lead,
    Opportunity,
    Signal,
    Task,
    User,
    WorkspaceMembership,
    utcnow,
)
from backend.app.time_utils import (
    local_date_range_to_naive_utc,
    naive_utc,
    utc_iso,
)


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


def _create_company(client, *, prefix="Phase2B Account") -> dict:
    response = client.post(
        "/api/companies",
        json={"company_name": f"{prefix} {_suffix()}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _create_lead(client, company_id: int, *, prefix="Phase2B Contact") -> dict:
    response = client.post(
        "/api/leads",
        json={
            "first_name": prefix,
            "last_name": _suffix(),
            "designation": "Executive Producer",
            "company_id": company_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _create_secondary_member() -> int:
    with SessionLocal() as db:
        workspace_id = db.query(Company).order_by(Company.id).first().workspace_id
        user = User(
            name=f"Phase2B Member {_suffix()}",
            email=f"phase2b-{_suffix()}@example.test",
            designation="Producer",
            timezone="UTC",
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace_id,
                user_id=user.id,
                role="Member",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return user.id


def _audit_actions(entity_type: str, entity_id: int) -> list[AuditEvent]:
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


def _assert_utc_z(value: str) -> None:
    assert value.endswith("Z"), value
    datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_new_company_has_no_fabricated_commercial_defaults(auth_client):
    response = auth_client.post(
        "/api/companies",
        json={"company_name": f"Truthful Company {_suffix()}"},
    )
    assert response.status_code == 200, response.text
    company = response.json()

    for field in (
        "country",
        "city",
        "industry",
        "company_size",
        "estimated_revenue",
        "ownership",
        "target_tier",
        "priority",
        "relationship_status",
        "account_health_score",
        "founded_year",
        "outsourcing_model",
        "preferred_regions",
    ):
        assert company[field] is None, (field, company[field])
    assert company["provenance"][""] == "user_entered"
    _assert_utc_z(company["created_at"])

    with SessionLocal() as db:
        provenance = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == "company",
                DataProvenance.entity_id == company["id"],
                DataProvenance.field_name == "company_name",
            )
            .one()
        )
        assert provenance.source == "user_entered"


def test_new_lead_has_no_fabricated_defaults(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"])

    for field in (
        "department",
        "location",
        "relationship_stage",
        "priority",
        "email",
        "phone",
        "linkedin_url",
    ):
        assert lead[field] is None, (field, lead[field])
    assert lead["provenance"][""] == "user_entered"
    _assert_utc_z(lead["created_at"])


def test_new_opportunity_has_no_fabricated_defaults(auth_client):
    company = _create_company(auth_client)
    response = auth_client.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "opportunity_type": "Custom Service",
            "title": f"Truthful Opportunity {_suffix()}",
        },
    )
    assert response.status_code == 200, response.text
    opportunity = response.json()

    for field in (
        "estimated_value",
        "probability",
        "stage",
        "status",
        "fit_score",
        "confidence",
        "expected_close_date",
    ):
        assert opportunity[field] is None, (field, opportunity[field])
    assert opportunity["provenance"][""] == "user_entered"
    _assert_utc_z(opportunity["created_at"])


def test_company_validation_rejects_invalid_values(auth_client):
    invalid_payloads = [
        {"company_name": "Bad URL", "website": "ftp://example.test"},
        {"company_name": "Bad Priority", "priority": "Ultra"},
        {"company_name": "Bad Status", "relationship_status": "Unknown"},
        {"company_name": "Bad Tier", "target_tier": "Tier 9"},
        {"company_name": "Bad Health", "account_health_score": 101},
        {"company_name": "Bad Year", "founded_year": "99"},
    ]
    for payload in invalid_payloads:
        response = auth_client.post("/api/companies", json=payload)
        assert response.status_code == 422, (payload, response.text)


def test_lead_validation_rejects_invalid_values(auth_client):
    company = _create_company(auth_client)
    base = {
        "first_name": "Validation",
        "last_name": "Probe",
        "designation": "Producer",
        "company_id": company["id"],
    }
    invalid_payloads = [
        {**base, "relationship_stage": "Ghosted"},
        {**base, "priority": "Urgent"},
        {**base, "email": "not-an-email"},
        {**base, "linkedin_url": "ftp://example.test/profile"},
        {**base, "next_follow_up_at": "not-a-date"},
    ]
    for payload in invalid_payloads:
        response = auth_client.post("/api/leads", json=payload)
        assert response.status_code == 422, (payload, response.text)


def test_opportunity_validation_rejects_invalid_values(auth_client):
    company = _create_company(auth_client)
    base = {
        "company_id": company["id"],
        "opportunity_type": "Commercial VFX",
        "title": "Validation Opportunity",
    }
    invalid_payloads = [
        {**base, "stage": "Imaginary"},
        {**base, "status": "Maybe"},
        {**base, "confidence": "Certain"},
        {**base, "probability": 150},
        {**base, "fit_score": -1},
        {**base, "estimated_value": -5},
        {**base, "expected_close_date": "not-a-date"},
    ]
    for payload in invalid_payloads:
        response = auth_client.post("/api/opportunities", json=payload)
        assert response.status_code == 422, (payload, response.text)


def test_task_and_signal_validation_rejects_invalid_values(auth_client):
    company = _create_company(auth_client)
    invalid_tasks = [
        {"title": "Bad task", "status": "Unknown"},
        {"title": "Bad task", "priority": "Critical"},
        {"title": "Bad task", "task_type": "Cold call"},
        {"title": "Bad task", "due_date": "not-a-date"},
    ]
    for payload in invalid_tasks:
        response = auth_client.post("/api/tasks", json=payload)
        assert response.status_code == 422, (payload, response.text)

    invalid_signals = [
        {"company_id": company["id"], "signal_type": "Rumour", "title": "x", "description": "y"},
        {"company_id": company["id"], "signal_type": "Hiring", "title": "x", "description": "y", "relevance_score": 101},
        {"company_id": company["id"], "signal_type": "Hiring", "title": "x", "description": "y", "openings_count": -1},
        {"company_id": company["id"], "signal_type": "Hiring", "title": "x", "description": "y", "source_url": "ftp://example.test"},
    ]
    for payload in invalid_signals:
        response = auth_client.post("/api/intelligence/signals", json=payload)
        assert response.status_code == 422, (payload, response.text)


def test_company_assessment_is_evidence_based(auth_client):
    company = _create_company(auth_client)
    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    assert detail["assessment_status"] == "insufficient_data"
    assert detail["fit_matrix"] == []
    assert detail["top_opportunity_areas"] == []
    assert "Insufficient CRM evidence" in detail["assessment_note"]
    serialized = json.dumps(detail)
    assert "Legacy Studio" not in serialized
    assert "95%" not in serialized

    opportunity = auth_client.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "opportunity_type": "Phase2B Custom Service",
            "title": "Evidence-based opportunity",
            "stage": "Qualification",
            "status": "Active",
            "estimated_value": 1200,
            "currency": "USD",
        },
    )
    assert opportunity.status_code == 200, opportunity.text

    detail = auth_client.get(f"/api/companies/{company['id']}").json()
    assert detail["assessment_status"] == "rule_based"
    row = next(
        item
        for item in detail["fit_matrix"]
        if item["service"] == "Phase2B Custom Service"
    )
    assert row["opportunity_count"] == 1
    assert row["open_opportunity_count"] == 1
    assert row["pipeline_value"] == 1200
    assert detail["top_opportunity_areas"][0]["title"] == "Evidence-based opportunity"


def test_nova_uses_authenticated_identity_and_template_flag(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"])
    original_profile = auth_client.get("/api/settings").json()["profile"]
    try:
        update = auth_client.put(
            "/api/settings/profile",
            json={"name": "Phase Two Operator"},
        )
        assert update.status_code == 200, update.text

        response = auth_client.post(
            "/api/ai/outreach",
            json={
                "context_page": "relationships",
                "entity_id": lead["id"],
                "prompt_action": "connection_note",
            },
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["metadata"]["template_based"] is True
        assert data["metadata"]["provider"] == "template"
        assert "Phase Two Operator" in data["content"]
        assert "Legacy Owner" not in data["content"]
        assert "Legacy Studio" not in data["content"]
    finally:
        auth_client.put(
            "/api/settings/profile",
            json={"name": original_profile["name"]},
        )


def test_nova_company_intelligence_has_no_hardcoded_fit_scores(auth_client):
    company = _create_company(auth_client)
    response = auth_client.post(
        "/api/ai/company",
        json={
            "context_page": "accounts",
            "entity_id": company["id"],
            "prompt_action": "best_services",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["metadata"]["template_based"] is True
    assert "Insufficient CRM data" in data["content"]
    assert "95% Fit" not in data["content"]
    assert "Legacy Studio" not in data["content"]


def test_company_audit_is_workspace_scoped_and_redacted(auth_client):
    company = _create_company(auth_client)
    update = auth_client.put(
        f"/api/companies/{company['id']}",
        json={
            "priority": "Medium",
            "company_description": "confidential-account-detail",
            "ai_summary": "confidential-ai-summary",
        },
    )
    assert update.status_code == 200, update.text
    delete = auth_client.delete(f"/api/companies/{company['id']}")
    assert delete.status_code == 200, delete.text

    events = _audit_actions("company", company["id"])
    actions = [event.action for event in events]
    assert "company.created" in actions
    assert "company.updated" in actions
    assert "company.deleted" in actions
    for event in events:
        assert event.workspace_id is not None
        assert event.actor_user_id is not None
        assert "confidential-account-detail" not in (event.metadata_json or "")
        assert "confidential-ai-summary" not in (event.metadata_json or "")


def test_lead_audit_tracks_stage_and_assignment(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"])
    member_id = _create_secondary_member()

    stage_update = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={"relationship_stage": "Connected"},
    )
    assert stage_update.status_code == 200, stage_update.text
    assign_update = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={"owner_id": member_id},
    )
    assert assign_update.status_code == 200, assign_update.text

    events = _audit_actions("lead", lead["id"])
    actions = [event.action for event in events]
    assert "lead.created" in actions
    assert "lead.stage_changed" in actions
    assert "lead.reassigned" in actions
    stage_event = next(event for event in events if event.action == "lead.stage_changed")
    assert "Connected" in (stage_event.metadata_json or "")


def test_opportunity_audit_tracks_stage_outcome_and_assignment(auth_client):
    company = _create_company(auth_client)
    opportunity = auth_client.post(
        "/api/opportunities",
        json={
            "company_id": company["id"],
            "opportunity_type": "Commercial VFX",
            "title": "Audit opportunity",
        },
    ).json()
    member_id = _create_secondary_member()

    stage_update = auth_client.put(
        f"/api/opportunities/{opportunity['id']}",
        json={"stage": "Proposal Sent"},
    )
    assert stage_update.status_code == 200, stage_update.text
    update = auth_client.put(
        f"/api/opportunities/{opportunity['id']}",
        json={
            "status": "Won",
            "outcome_reason": "Signed pilot",
            "outcome_at": "2026-11-01T12:00:00Z",
            "estimated_value": 2500,
            "currency": "USD",
            "owner_id": member_id,
        },
    )
    assert update.status_code == 200, update.text

    events = _audit_actions("opportunity", opportunity["id"])
    actions = [event.action for event in events]
    assert "opportunity.created" in actions
    assert "opportunity.updated" in actions
    assert "opportunity.stage_changed" in actions
    assert "opportunity.won" in actions
    assert "opportunity.reassigned" in actions


def test_task_activity_goal_and_signal_audits(auth_client):
    company = _create_company(auth_client)
    lead = _create_lead(auth_client, company["id"])

    task = auth_client.post(
        "/api/tasks",
        json={
            "title": "Audit task",
            "task_type": "Follow-up",
            "priority": "High",
            "lead_id": lead["id"],
            "company_id": company["id"],
        },
    )
    assert task.status_code == 200, task.text
    task = task.json()
    completed = auth_client.put(
        f"/api/tasks/{task['id']}",
        json={"status": "Completed"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["completed_at"].endswith("Z")

    activity = auth_client.post(
        "/api/activities",
        json={
            "activity_type": "Meeting",
            "description": "Recorded meeting",
            "company_id": company["id"],
            "lead_id": lead["id"],
            "activity_date": "2026-03-01T10:00:00-05:00",
        },
    )
    assert activity.status_code == 200, activity.text
    assert activity.json()["activity_date"] == "2026-03-01T15:00:00Z"

    signal = auth_client.post(
        "/api/intelligence/signals",
        json={
            "company_id": company["id"],
            "signal_type": "Hiring",
            "title": "Recorded signal",
            "description": "Signal details",
            "relevance_score": 60,
        },
    )
    assert signal.status_code == 200, signal.text
    signal = signal.json()
    updated_signal = auth_client.put(
        f"/api/intelligence/signals/{signal['id']}",
        json={"relevance_score": 70},
    )
    assert updated_signal.status_code == 200, updated_signal.text

    with SessionLocal() as db:
        goal = db.query(Goal).order_by(Goal.id).first()
        goal_id = goal.id
    goal_update = auth_client.put(
        f"/api/goals/{goal_id}",
        json={"current_value": 12},
    )
    assert goal_update.status_code == 200, goal_update.text
    assert goal_update.json()["current_value_source"] == "user_entered"

    assert "task.created" in [e.action for e in _audit_actions("task", task["id"])]
    assert "task.status_changed" in [
        e.action for e in _audit_actions("task", task["id"])
    ]
    assert "activity.created" in [
        e.action for e in _audit_actions("activity", activity.json()["id"])
    ]
    assert "signal.created" in [e.action for e in _audit_actions("signal", signal["id"])]
    assert "signal.updated" in [e.action for e in _audit_actions("signal", signal["id"])]
    assert "goal.updated" in [e.action for e in _audit_actions("goal", goal_id)]


def test_goal_progress_labels_and_validation(auth_client):
    with SessionLocal() as db:
        goal_id = db.query(Goal).order_by(Goal.id).first().id

    goals = auth_client.get("/api/goals").json()
    target = next(goal for goal in goals if goal["id"] == goal_id)
    assert target["current_value_source"] in {"demonstration", "user_entered"}

    assert auth_client.put(
        f"/api/goals/{goal_id}",
        json={"target_value": -1},
    ).status_code == 422
    assert auth_client.put(
        f"/api/goals/{goal_id}",
        json={"period": "Fortnightly"},
    ).status_code == 422


def test_settings_truthful_defaults_and_audit(auth_client):
    original_workspace_id = auth_client.get("/api/workspaces/current").json()["workspace"]["id"]
    created = auth_client.post(
        "/api/workspaces",
        json={"name": f"Phase2B Empty {_suffix()}"},
    )
    assert created.status_code == 200, created.text
    created = created.json()
    try:
        settings = auth_client.get("/api/settings").json()
        original_timezone = settings["profile"]["timezone"]
        assert settings["target_markets"] == []
        assert settings["service_portfolio"] == []
        assert settings["pipeline_stages"] == []
        assert settings["nova_ai"] == {}
        assert settings["integrations"] == {}

        update = auth_client.put(
            "/api/settings/target_markets",
            json=["Test Market"],
        )
        assert update.status_code == 200, update.text
        audit = auth_client.get(f"/api/workspaces/{created['id']}/audit").json()
        assert any(event["action"] == "setting.created" for event in audit)

        rejected = auth_client.put(
            "/api/settings/integrations",
            json={"provider": {"api_key": "must-not-store"}},
        )
        assert rejected.status_code == 422

        invalid_timezone = auth_client.put(
            "/api/settings/profile",
            json={"timezone": "Mars/Olympus_Mons"},
        )
        assert invalid_timezone.status_code == 422
        valid_timezone = auth_client.put(
            "/api/settings/profile",
            json={"timezone": "UTC"},
        )
        assert valid_timezone.status_code == 200, valid_timezone.text
    finally:
        if original_timezone:
            auth_client.put(
                "/api/settings/profile",
                json={"timezone": original_timezone},
            )
        archived = auth_client.post(f"/api/workspaces/{created['id']}/archive")
        assert archived.status_code == 200, archived.text
        restored = auth_client.post(f"/api/workspaces/{original_workspace_id}/select")
        assert restored.status_code == 200, restored.text


def test_csv_import_export_audit_and_no_defaults(auth_client):
    company_name = f"Imported Truthful {_suffix()}"
    csv_data = f"company_name,company_code\n{company_name},IMP{_suffix()}\n"
    imported = auth_client.post(
        "/api/import-export/import/companies",
        files={"file": ("companies.csv", csv_data, "text/csv")},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported_count"] == 1

    exported = auth_client.get("/api/import-export/export/companies")
    assert exported.status_code == 200

    with SessionLocal() as db:
        company = (
            db.query(Company)
            .filter(Company.company_name == company_name)
            .one()
        )
        assert company.country is None
        assert company.priority is None
        assert company.account_health_score is None
        provenance = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == "company",
                DataProvenance.entity_id == company.id,
                DataProvenance.field_name == "company_name",
            )
            .one()
        )
        assert provenance.source == "imported"

        actions = [
            event.action
            for event in db.query(AuditEvent)
            .filter(AuditEvent.workspace_id == company.workspace_id)
            .all()
        ]
        assert "company.imported" in actions
        assert "crm.import.completed" in actions
        assert "crm.export.completed" in actions


def test_utc_serialization_and_timezone_boundaries(auth_client):
    naive = datetime.datetime(2026, 1, 15, 12, 30, 0)
    assert utc_iso(naive) == "2026-01-15T12:30:00Z"

    aware = datetime.datetime(
        2026,
        1,
        15,
        12,
        30,
        tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30)),
    )
    assert utc_iso(aware) == "2026-01-15T07:00:00Z"
    assert naive_utc(aware) == datetime.datetime(2026, 1, 15, 7, 0, 0)

    # US DST starts on 2026-03-08. A local inclusive day must span 23 hours in UTC.
    start, end = local_date_range_to_naive_utc(
        datetime.date(2026, 3, 8),
        datetime.date(2026, 3, 8),
        "America/New_York",
    )
    assert start == datetime.datetime(2026, 3, 8, 5, 0, 0)
    assert end == datetime.datetime(2026, 3, 9, 4, 0, 0)
    assert end - start == datetime.timedelta(hours=23)

    company = _create_company(auth_client)
    assert company["created_at"].endswith("Z")
    assert company["updated_at"].endswith("Z")
