"""Phase 2E regression tests: goals, reports, analytics and intelligence."""

import datetime
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    Lead,
    Opportunity,
    OpportunityHistory,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.analytics_service import resolve_period

PASSWORD = "Phase2E-Test-Password!2026"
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


def _new_workspace(*, is_demo: bool = False, timezone: str = "UTC") -> dict:
    suffix = _suffix()
    email = f"phase2e-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase2E Owner {suffix}",
            email=email,
            designation="Producer",
            timezone=timezone,
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase2E Workspace {suffix}",
            slug=f"phase2e-{suffix}",
            owner_user_id=owner.id,
            is_demo=is_demo,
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
    email = f"phase2e-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase2E {role} {suffix}",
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
        return {
            "user_id": user.id,
            "email": email,
            "client": _login(email),
        }


def _company(client: TestClient, country: str = "United Kingdom", **extra) -> dict:
    payload = {
        "company_name": f"Phase2E Company {_suffix()}",
        "company_code": f"P2E{_suffix()[:4].upper()}",
        "country": country,
    }
    payload.update(extra)
    response = client.post("/api/companies", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _lead(client: TestClient, company_id: int, **extra) -> dict:
    payload = {
        "first_name": "Phase2E",
        "last_name": f"Lead {_suffix()}",
        "designation": "Producer",
        "company_id": company_id,
        "relationship_stage": "In Conversation",
        "location": "London, United Kingdom",
    }
    payload.update(extra)
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _activity(
    client: TestClient,
    company_id: int,
    *,
    activity_type: str = "Meeting",
    channel: str = "Email",
    lead_id: int | None = None,
    activity_date: str | None = None,
) -> dict:
    payload = {
        "activity_type": activity_type,
        "channel": channel,
        "subject": f"Phase2E {activity_type} {_suffix()}",
        "description": "Phase 2E deterministic activity.",
        "company_id": company_id,
        "lead_id": lead_id,
    }
    if activity_date:
        payload["activity_date"] = activity_date
    response = client.post("/api/activities", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _opportunity(
    client: TestClient,
    company_id: int,
    *,
    lead_id: int | None = None,
    **extra,
) -> dict:
    payload = {
        "company_id": company_id,
        "lead_id": lead_id,
        "opportunity_type": "Commercial VFX",
        "title": f"Phase2E Opportunity {_suffix()}",
        "stage": "Qualification",
        "status": "Active",
    }
    payload.update(extra)
    response = client.post("/api/opportunities", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _outcome(
    client: TestClient,
    opportunity_id: int,
    *,
    status: str = "Won",
    outcome_at: str | None = None,
) -> dict:
    response = client.post(
        f"/api/opportunities/{opportunity_id}/outcome",
        json={
            "status": status,
            "outcome_reason": f"Phase2E {status} outcome",
            "outcome_at": outcome_at or datetime.datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _task(client: TestClient, **extra) -> dict:
    payload = {
        "title": f"Phase2E Task {_suffix()}",
        "task_type": "Follow-up",
        "priority": "High",
        "status": "Pending",
    }
    payload.update(extra)
    response = client.post("/api/tasks", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _goal(client: TestClient, **extra) -> dict:
    payload = {
        "goal_key": "intro_meetings",
        "title": f"Phase2E Goal {_suffix()}",
        "target_value": 2,
        "period": "Weekly",
        "unit": "count",
    }
    payload.update(extra)
    response = client.post("/api/goals", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _iso(days: int = 0, *, now: datetime.datetime | None = None) -> str:
    current = now or datetime.datetime.now(UTC)
    return (current + datetime.timedelta(days=days)).isoformat()


def test_period_resolution_uses_local_dates_and_exclusive_utc_bounds():
    fixed = datetime.datetime(2026, 11, 27, 23, 30, tzinfo=UTC)
    period = resolve_period("This Month", "America/New_York", now=fixed)
    assert period.start_date == datetime.date(2026, 11, 1)
    assert period.end_date == datetime.date(2026, 11, 27)
    assert period.start_utc == datetime.datetime(2026, 11, 1, 4, 0)
    assert period.end_utc == datetime.datetime(2026, 11, 28, 5, 0)

    custom = resolve_period(
        "Custom",
        "Asia/Tokyo",
        start_date=datetime.date(2026, 11, 1),
        end_date=datetime.date(2026, 11, 3),
        now=fixed,
    )
    assert custom.start_utc == datetime.datetime(2026, 10, 31, 15, 0)
    assert custom.end_utc == datetime.datetime(2026, 11, 3, 15, 0)

    last_month = resolve_period("Last Month", "UTC", now=fixed)
    assert last_month.start_date == datetime.date(2026, 10, 1)
    assert last_month.end_date == datetime.date(2026, 10, 31)

    with pytest.raises(ValueError):
        resolve_period("Fortnightly", "UTC", now=fixed)
    with pytest.raises(ValueError):
        resolve_period("Custom", "UTC", now=fixed)
    with pytest.raises(ValueError):
        resolve_period(
            "Custom",
            "UTC",
            start_date=datetime.date(2026, 11, 5),
            end_date=datetime.date(2026, 11, 1),
            now=fixed,
        )


def test_goal_progress_is_calculated_and_legacy_current_value_is_ignored():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(client, company["id"])
    _activity(client, company["id"], lead_id=lead["id"])

    goal = _goal(
        client,
        goal_key="intro_meetings",
        target_value=2,
        period="Weekly",
        unit="count",
        current_value=999,
    )
    assert goal["current_value"] == 999
    assert goal["current_value_source"] == "user_entered"

    goals = client.get("/api/goals").json()
    stored = next(item for item in goals if item["id"] == goal["id"])
    assert stored["actual_available"] is True
    assert stored["actual_value"] == 1
    assert stored["progress_percentage"] == 50.0
    assert stored["current_value"] == 999
    assert stored["actual_source"] == "Meeting Activity.activity_date"
    assert stored["calculation_period"]["key"] == "this_week"

    _activity(client, company["id"], lead_id=lead["id"])
    goals = client.get("/api/goals").json()
    stored = next(item for item in goals if item["id"] == goal["id"])
    assert stored["actual_value"] == 2
    assert stored["progress_percentage"] == 100.0
    assert stored["is_complete"] is True
    assert stored["status"] == "completed"

    with SessionLocal() as db:
        from backend.app.models.models import Goal

        db_goal = db.query(Goal).filter(Goal.id == goal["id"]).one()
        db_goal.current_value = 9999
        db.commit()
    goals = client.get("/api/goals").json()
    stored = next(item for item in goals if item["id"] == goal["id"])
    assert stored["actual_value"] == 2
    assert stored["current_value"] == 9999


def test_reports_separate_currencies_and_apply_period_filters():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(client, company["id"])

    usd = _opportunity(
        client,
        company["id"],
        lead_id=lead["id"],
        estimated_value=1000,
        currency="USD",
        stage="Proposal Sent",
    )
    eur = _opportunity(
        client,
        company["id"],
        lead_id=lead["id"],
        estimated_value=2000,
        currency="EUR",
        stage="Proposal Sent",
    )
    _outcome(client, usd["id"], status="Won")
    _outcome(client, eur["id"], status="Won")

    last_month_date = (
        datetime.datetime.now(UTC).replace(day=1) - datetime.timedelta(days=2)
    ).replace(hour=12, minute=0, second=0, microsecond=0)
    gbp = _opportunity(
        client,
        company["id"],
        lead_id=lead["id"],
        estimated_value=500,
        currency="GBP",
        stage="Proposal Sent",
    )
    _outcome(client, gbp["id"], status="Won", outcome_at=last_month_date.isoformat())

    _goal(
        client,
        goal_key="monthly_revenue",
        title="Phase2E USD revenue",
        target_value=5000,
        period="Monthly",
        unit="USD",
    )

    current = client.get("/api/reports", params={"period": "This Month"}).json()
    assert current["month_overview"]["revenue_current"] == 1000
    assert current["month_overview"]["revenue_target"] == 5000
    assert current["month_overview"]["revenue_currency"] == "USD"
    assert current["currency_values"]["won_value"] == {"USD": 1000, "EUR": 2000}
    assert current["currency_values"]["won_mixed_currency"] is True
    assert current["metrics"]["won_opportunities"]["actual"] == 2

    previous = client.get("/api/reports", params={"period": "Last Month"}).json()
    assert previous["currency_values"]["won_value"] == {"GBP": 500}
    assert previous["month_overview"]["revenue_current"] == 500
    assert previous["month_overview"]["revenue_currency"] == "GBP"
    assert previous["month_overview"]["revenue_target"] is None
    assert "no goal target matches this period" in previous["month_overview"]["revenue_source"]

    goals = client.get("/api/goals").json()
    revenue_goal = next(item for item in goals if item["goal_key"] == "monthly_revenue")
    assert revenue_goal["actual_value"] == 1000
    assert revenue_goal["actual_currency"] == "USD"


def test_new_clients_uses_first_won_and_marks_incomplete_history():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(client, company["id"])

    first = _opportunity(client, company["id"], lead_id=lead["id"], stage="Proposal Sent")
    second = _opportunity(client, company["id"], lead_id=lead["id"], stage="Proposal Sent")
    _outcome(client, first["id"], status="Won")
    _outcome(client, second["id"], status="Won")

    report = client.get("/api/reports", params={"period": "This Month"}).json()
    assert report["metrics"]["won_opportunities"]["actual"] == 2
    assert report["metrics"]["new_clients"]["actual"] == 1
    assert report["opportunity_analytics"]["history_incomplete"] is False

    extra = _opportunity(client, company["id"], lead_id=lead["id"])
    with SessionLocal() as db:
        db.add(
            OpportunityHistory(
                workspace_id=workspace["workspace_id"],
                opportunity_id=extra["id"],
                event_type="legacy_snapshot",
                from_stage=None,
                to_stage="Qualification",
                from_status=None,
                to_status="Active",
                note="Phase2E legacy snapshot fixture",
                occurred_at=utcnow(),
                actor_user_id=workspace["owner_id"],
            )
        )
        db.commit()

    report = client.get("/api/reports", params={"period": "This Month"}).json()
    assert report["opportunity_analytics"]["history_incomplete"] is True
    assert report["opportunity_analytics"]["legacy_snapshot_count"] >= 1
    assert "No stage or outcome transition is inferred" in report["opportunity_analytics"]["history_note"]


def test_dashboard_periods_and_goal_results_reconcile():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(client, company["id"])
    _activity(client, company["id"], lead_id=lead["id"])
    _goal(
        client,
        goal_key="intro_meetings",
        title="Weekly meetings",
        target_value=2,
        period="Weekly",
        unit="count",
    )
    task = _task(
        client,
        company_id=company["id"],
        lead_id=lead["id"],
        due_date=_iso(-1),
    )

    dashboard = client.get("/api/dashboard", params={"period": "Today"}).json()
    assert dashboard["metrics"]["intro_meetings"]["actual"] == 1
    assert dashboard["today_mission"]["intro_calls_scheduled"] == 1
    goal = next(item for item in dashboard["business_goals"] if item["goal_key"] == "intro_meetings")
    assert goal["actual_value"] == 1
    action = next(item for item in dashboard["action_items"] if item["item_type"] == "overdue_followup")
    assert action["count"] >= 1
    assert dashboard["today_mission"]["estimated_focus_time"].endswith("25m")

    previous = client.get("/api/dashboard", params={"period": "Last Month"}).json()
    assert previous["metrics"]["intro_meetings"]["actual"] == 0
    assert previous["business_goals"][0]["actual_value"] == 1

    assert client.get("/api/dashboard", params={"period": "Fortnightly"}).status_code == 422
    assert client.get(
        "/api/dashboard",
        params={"period": "Custom", "start_date": "2026-11-01", "end_date": "2026-11-02"},
    ).status_code == 200

    completed = client.put(f"/api/tasks/{task['id']}", json={"status": "Completed"})
    assert completed.status_code == 200


def test_goal_crud_custom_period_individual_visibility_and_archive():
    workspace = _new_workspace()
    owner = workspace["client"]
    member = _add_member(workspace["workspace_id"], "Member")
    other_member = _add_member(workspace["workspace_id"], "Member")
    manager = _add_member(workspace["workspace_id"], "Manager")

    shared = _goal(
        owner,
        goal_key="intro_meetings",
        title="Shared intro goal",
        target_value=2,
        period="Monthly",
        unit="count",
    )
    individual = _goal(
        owner,
        goal_key="intro_meetings",
        title="Member intro goal",
        target_value=1,
        period="Monthly",
        unit="count",
        owner_user_id=member["user_id"],
    )
    assert individual["owner_user_id"] == member["user_id"]

    duplicate_shared = owner.post(
        "/api/goals",
        json={
            "goal_key": "intro_meetings",
            "title": "Duplicate shared",
            "target_value": 1,
            "period": "Monthly",
            "unit": "count",
        },
    )
    assert duplicate_shared.status_code == 409

    member_goals = member["client"].get("/api/goals").json()
    member_ids = {item["id"] for item in member_goals}
    assert shared["id"] in member_ids
    assert individual["id"] in member_ids

    other_goals = other_member["client"].get("/api/goals").json()
    other_ids = {item["id"] for item in other_goals}
    assert shared["id"] in other_ids
    assert individual["id"] not in other_ids

    manager_goals = manager["client"].get("/api/goals").json()
    assert individual["id"] in {item["id"] for item in manager_goals}

    assert member["client"].post(
        "/api/goals",
        json={
            "goal_key": "new_leads",
            "title": "Member cannot create",
            "target_value": 1,
            "period": "Monthly",
            "unit": "count",
        },
    ).status_code == 403
    assert member["client"].put(
        f"/api/goals/{shared['id']}", json={"target_value": 3}
    ).status_code == 403

    custom = _goal(
        owner,
        goal_key="new_leads",
        title="Custom new leads",
        target_value=1,
        period="Custom",
        unit="count",
        start_date=f"{datetime.date.today().isoformat()}T00:00:00Z",
        end_date=f"{datetime.date.today().isoformat()}T00:00:00Z",
    )
    assert custom["calculation_period"]["key"] == "custom"

    archived = owner.delete(f"/api/goals/{shared['id']}")
    assert archived.status_code == 200
    assert owner.get("/api/goals").json()
    active_goals = owner.get("/api/goals").json()
    assert shared["id"] not in {item["id"] for item in active_goals}
    archived_goals = owner.get(
        "/api/goals", params={"include_archived": "true", "workspace_only": "true"}
    ).json()
    archived_goal = next(item for item in archived_goals if item["id"] == shared["id"])
    assert archived_goal["status"] == "archived"
    assert archived_goal["archived_at"] is not None

    reactivated = owner.put(f"/api/goals/{shared['id']}", json={"is_active": True})
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["status"] == "active"
    assert reactivated.json()["archived_at"] is None

    assert owner.post(
        "/api/goals",
        json={
            "goal_key": "new_leads",
            "title": "Invalid target",
            "target_value": 0,
            "period": "Monthly",
            "unit": "count",
        },
    ).status_code == 422
    assert owner.post(
        "/api/goals",
        json={
            "goal_key": "not_a_metric",
            "title": "Invalid metric",
            "target_value": 1,
            "period": "Monthly",
            "unit": "count",
        },
    ).status_code == 422
    assert owner.post(
        "/api/goals",
        json={
            "goal_key": "won_value",
            "title": "Wrong unit",
            "target_value": 100,
            "period": "Monthly",
            "unit": "count",
        },
    ).status_code == 422
    assert owner.post(
        "/api/goals",
        json={
            "goal_key": "new_leads",
            "title": "Missing custom dates",
            "target_value": 1,
            "period": "Custom",
            "unit": "count",
        },
    ).status_code == 422


def test_intelligence_is_evidence_backed_deduplicated_and_resolves():
    workspace = _new_workspace()
    client = workspace["client"]
    company = _company(client)
    lead = _lead(
        client,
        company["id"],
        next_follow_up_at=_iso(-2),
    )
    opportunity = _opportunity(
        client,
        company["id"],
        lead_id=lead["id"],
        expected_close_date=_iso(-1),
        estimated_value=None,
        currency=None,
    )
    task = _task(
        client,
        company_id=company["id"],
        lead_id=lead["id"],
        due_date=_iso(-1),
    )

    data = client.get("/api/intelligence").json()
    active = data["active_signals"]
    keys = [item["dedupe_key"] for item in active]
    assert len(keys) == len(set(keys))
    types = {item["signal_type"] for item in active}
    assert {
        "overdue_task",
        "lead_followup_overdue",
        "opportunity_close_overdue",
        "opportunity_inactive",
        "opportunity_missing_data",
    } <= types
    for item in active:
        assert item["reason"]
        assert item["suggested_action"]
        assert item["action_route"].startswith("#")
        assert isinstance(item["evidence"], dict)

    radar = next(
        item for item in data["opportunity_radar"] if item["company_id"] == company["id"]
    )
    assert radar["score"] is None
    assert radar["evidence"]["stored_fit_score"] is None
    assert radar["next_action"] == f"#accounts?id={company['id']}"
    assert data["smart_recommendations"] == data["active_signals"][:10]

    client.put(f"/api/tasks/{task['id']}", json={"status": "Completed"})
    updated = client.get("/api/intelligence").json()
    assert f"overdue_task:{task['id']}" not in {
        item["dedupe_key"] for item in updated["active_signals"]
    }
    resolved = [
        item for item in updated["resolved_signals"] if item["entity_id"] == task["id"]
    ]
    assert resolved
    assert resolved[0]["status"] == "resolved"


def test_search_is_deterministic_workspace_scoped_and_filter_aware():
    workspace_a = _new_workspace()
    workspace_b = _new_workspace()
    suffix = _suffix()
    company_a = _company(
        workspace_a["client"],
        country="United Kingdom",
        company_name=f"Northwind{suffix}",
    )
    company_b = _company(
        workspace_b["client"],
        country="United States",
        company_name=f"Contoso{suffix}",
    )
    lead_a = _lead(workspace_a["client"], company_a["id"])

    response = workspace_a["client"].get(
        "/api/intelligence/search", params={"q": company_b["company_name"]}
    )
    assert response.status_code == 200
    assert response.json()["matched_companies"] == []

    response = workspace_a["client"].get(
        "/api/intelligence/search", params={"q": company_a["company_name"]}
    )
    assert company_a["id"] in {item["id"] for item in response.json()["matched_companies"]}
    assert response.json()["deterministic"] is True

    signal = workspace_a["client"].post(
        "/api/intelligence/signals",
        json={
            "company_id": company_a["id"],
            "signal_type": "Hiring",
            "title": f"Hiring compositors {_suffix()}",
            "description": "Recorded hiring signal for the test workspace.",
            "position_role": "Compositor",
            "signal_date": _iso(-1),
        },
    )
    assert signal.status_code == 200, signal.text
    hiring = workspace_a["client"].get(
        "/api/intelligence/search", params={"q": "hiring"}
    ).json()
    assert any(item["id"] == signal.json()["id"] for item in hiring["matched_signals"])
    assert "recorded Hiring signals" in hiring["ai_interpretation"]

    with SessionLocal() as db:
        stored_lead = db.query(Lead).filter(Lead.id == lead_a["id"]).one()
        stored_lead.created_at = utcnow() - datetime.timedelta(days=45)
        stored_lead.last_activity_at = None
        db.commit()
    inactive = workspace_a["client"].get(
        "/api/intelligence/search", params={"q": "inactive 30 days"}
    ).json()
    assert lead_a["id"] in {item["id"] for item in inactive["matched_leads"]}

    closing = _opportunity(
        workspace_a["client"],
        company_a["id"],
        lead_id=lead_a["id"],
        expected_close_date=_iso(5),
    )
    closing_result = workspace_a["client"].get(
        "/api/intelligence/search", params={"q": "closing soon"}
    ).json()
    assert closing["id"] in {item["id"] for item in closing_result["matched_opportunities"]}
    assert "expected close within 14 days" in closing_result["ai_interpretation"]


def test_demo_report_export_is_labeled_and_goal_archive_is_idempotent():
    workspace = _new_workspace(is_demo=True)
    client = workspace["client"]
    company = _company(client)
    _goal(
        client,
        goal_key="intro_meetings",
        title="Demo intro goal",
        target_value=1,
        period="Weekly",
        unit="count",
    )
    report = client.get("/api/reports").json()
    assert report["data_notes"]["demo_workspace"] is True
    assert "sample" in report["data_notes"]["demo_data"].lower()

    export = client.get("/api/import-export/export/reports")
    assert export.status_code == 200
    assert "Sample/demonstration data" in export.text
    assert workspace["workspace_id"] is not None

    goal = _goal(
        client,
        goal_key="new_leads",
        title="Demo new-leads goal",
        target_value=1,
        period="Weekly",
        unit="count",
    )
    first = client.delete(f"/api/goals/{goal['id']}")
    second = client.delete(f"/api/goals/{goal['id']}")
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["already_archived"] is True
