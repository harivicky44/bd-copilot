"""Phase 3F atomic AI budget, reservation and usage accounting tests."""

from __future__ import annotations

import concurrent.futures
import datetime
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.ai.types import AIMessage, AIRequest, AIUsage
from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIUsageRecord,
    AIUsageReservation,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.ai_usage_service import (
    MEASUREMENT_PROVIDER_REPORTED,
    MEASUREMENT_UNCERTAIN,
    expire_stale_reservations,
    record_usage,
    release_reservation,
    reserve_request,
    settle_reservation,
    update_usage_policy,
    usage_summary,
)

PASSWORD = "Phase3F-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
GEMINI_MODEL = "gemini-4-hydrogen"
OPENAI_MODEL = "gpt-6.2-sol"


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
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3f-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase3F Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase3F Workspace {suffix}",
            slug=f"phase3f-{suffix}",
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
            "email": email,
            "client": _login(email),
        }


def _add_member(workspace_id: int, role: str) -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3f-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase3F {role} {suffix}",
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
        return {"user_id": user.id, "client": _login(email)}


def _request(model: str = GEMINI_MODEL, max_output_tokens: int = 2_000) -> AIRequest:
    return AIRequest(
        model=model,
        messages=[
            AIMessage(role="system", content="Use only the supplied synthetic text."),
            AIMessage(role="user", content="Summarize the synthetic account."),
        ],
        max_output_tokens=max_output_tokens,
    )


def _set_policy(workspace_id: int, owner_id: int, **changes):
    with SessionLocal() as db:
        policy = update_usage_policy(
            db,
            workspace_id=workspace_id,
            actor_user_id=owner_id,
            changes=changes,
        )
        db.commit()
        db.refresh(policy)
        return policy


def _reserve(workspace: dict, *, model: str = GEMINI_MODEL, output: int = 2_000):
    return reserve_request(
        workspace_id=workspace["workspace_id"],
        user_id=workspace["owner_id"],
        provider_key="gemini" if model == GEMINI_MODEL else "openai",
        model_id=model,
        request=_request(model, output),
        request_source="nova",
        request_type="explicit_text",
    )


def test_usage_policy_is_enforced_and_member_cannot_change_it():
    workspace = _new_workspace()
    owner = workspace["client"]
    member = _add_member(workspace["workspace_id"], "Member")
    response = owner.put(
        "/api/ai/usage-policy",
        json={
            "monthly_spending_limit_usd": 25.0,
            "provider_limits_usd": {"gemini": 10.0},
            "per_user_monthly_limit_usd": 5.0,
            "daily_spending_limit_usd": 2.0,
            "monthly_token_limit": 100000,
            "monthly_request_limit": 50,
            "daily_request_limit": 10,
            "per_request_output_token_cap": 2000,
            "warning_threshold_percent": 70,
            "critical_threshold_percent": 90,
        },
    )
    assert response.status_code == 200, response.text
    policy = response.json()
    assert policy["hard_limit_enabled"] is True
    assert policy["enforced"] is True
    assert policy["enforcement_status"] == "enforced"
    assert policy["provider_limits_usd"] == {"gemini": 10.0}
    assert policy["per_request_output_token_cap"] == 2000
    assert member["client"].put(
        "/api/ai/usage-policy",
        json={"monthly_spending_limit_usd": 9999},
    ).status_code == 403


def test_reservation_settles_once_with_provider_reported_usage():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    usage = AIUsage(input_tokens=100, output_tokens=50, total_tokens=150)
    assert settle_reservation(
        reservation["reservation_id"],
        usage=usage,
        status="success",
        usage_recorder=record_usage,
        request_source="nova",
    ) is True
    assert settle_reservation(
        reservation["reservation_id"],
        usage=usage,
        status="success",
        usage_recorder=record_usage,
        request_source="nova",
    ) is True
    with SessionLocal() as db:
        stored = (
            db.query(AIUsageRecord)
            .filter(AIUsageRecord.reservation_id == reservation["reservation_id"])
            .all()
        )
        assert len(stored) == 1
        assert stored[0].usage_measurement == MEASUREMENT_PROVIDER_REPORTED
        assert stored[0].total_tokens == 150
        reservation_row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        assert reservation_row.status == "settled"
        assert reservation_row.usage_record_id == stored[0].id


def test_reservation_rejects_exposure_above_monthly_limit():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=0.000001,
    )
    with pytest.raises(Exception) as exc:
        _reserve(workspace)
    assert getattr(exc.value, "status_code", None) == 402
    assert exc.value.detail["code"] == "ai_budget_exceeded"


def test_concurrent_reservations_cannot_exceed_limit():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=0.025,
        per_request_output_token_cap=2000,
    )

    def attempt():
        try:
            result = _reserve(workspace)
            return ("reserved", result["reservation_id"])
        except Exception as exc:
            return ("blocked", getattr(exc, "status_code", None))

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    statuses = [status for status, _ in results]
    assert statuses.count("reserved") == 1
    assert statuses.count("blocked") == 1
    assert any(value == 402 for status, value in results if status == "blocked")
    with SessionLocal() as db:
        active = (
            db.query(AIUsageReservation)
            .filter(
                AIUsageReservation.workspace_id == workspace["workspace_id"],
                AIUsageReservation.status == "reserved",
            )
            .count()
        )
        assert active == 1


def test_provider_user_and_request_limits_block_before_provider_call():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        provider_limits_usd={"gemini": 0.000001},
    )
    with pytest.raises(Exception) as provider_error:
        _reserve(workspace)
    assert getattr(provider_error.value, "status_code", None) == 402

    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        provider_limits_usd={},
        per_user_monthly_limit_usd=0.000001,
    )
    with pytest.raises(Exception) as user_error:
        _reserve(workspace)
    assert getattr(user_error.value, "status_code", None) == 402

    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        per_user_monthly_limit_usd=None,
        monthly_request_limit=1,
    )
    first = _reserve(workspace)
    assert first["reservation_id"]
    with pytest.raises(Exception) as request_error:
        _reserve(workspace)
    assert getattr(request_error.value, "status_code", None) == 402


def test_daily_limit_and_monthly_reset_boundary():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        daily_request_limit=1,
    )
    assert _reserve(workspace)["reservation_id"]
    with pytest.raises(Exception) as daily_error:
        _reserve(workspace)
    assert getattr(daily_error.value, "status_code", None) == 402

    other = _new_workspace()
    previous_month = utcnow().replace(day=1) - datetime.timedelta(days=3)
    with SessionLocal() as db:
        db.add(
            AIUsageRecord(
                workspace_id=other["workspace_id"],
                user_id=other["owner_id"],
                provider_key="gemini",
                model_id=GEMINI_MODEL,
                request_source="test",
                estimated_cost_usd=1000.0,
                total_tokens=1_000_000,
                status="success",
                created_at=previous_month,
            )
        )
        db.commit()
    _set_policy(
        other["workspace_id"],
        other["owner_id"],
        monthly_spending_limit_usd=1.0,
    )
    assert _reserve(other)["reservation_id"]


def test_failed_request_keeps_reserved_exposure_as_uncertain():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    assert settle_reservation(
        reservation["reservation_id"],
        usage=None,
        status="failed",
        usage_recorder=record_usage,
        error_code="provider_timeout",
        request_source="nova",
        request_type="explicit_text",
    ) is True
    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(AIUsageRecord.reservation_id == reservation["reservation_id"])
            .one()
        )
        assert usage.status == "failed"
        assert usage.usage_measurement == MEASUREMENT_UNCERTAIN
        assert usage.input_tokens is None
        assert usage.output_tokens is None
        assert usage.estimated_cost_usd is not None
        row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        assert row.status == "uncertain"
    summary = usage_summary(SessionLocal(), workspace_id=workspace["workspace_id"])
    assert summary["totals"]["uncertain_request_count"] == 1
    assert summary["totals"]["uncertain_estimated_cost_usd"] > 0


def test_released_reservation_does_not_consume_usage():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    assert release_reservation(reservation["reservation_id"]) is True
    with SessionLocal() as db:
        usage_count = (
            db.query(AIUsageRecord)
            .filter(AIUsageRecord.workspace_id == workspace["workspace_id"])
            .count()
        )
        row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        assert usage_count == 0
        assert row.status == "released"
    summary = usage_summary(SessionLocal(), workspace_id=workspace["workspace_id"])
    assert summary["totals"]["reserved_cost_usd"] == 0


def test_expired_reservation_is_conservatively_marked_uncertain():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    with SessionLocal() as db:
        row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        row.expires_at = utcnow() - datetime.timedelta(seconds=1)
        db.commit()
    assert expire_stale_reservations(workspace["workspace_id"]) == 1
    with SessionLocal() as db:
        row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        assert row.status == "uncertain"
        assert row.usage_record_id is not None


def test_usage_summary_reports_policy_reserved_unknown_and_breakdowns():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=10.0,
        warning_threshold_percent=50,
        critical_threshold_percent=90,
    )
    summary = usage_summary(SessionLocal(), workspace_id=workspace["workspace_id"])
    assert summary["spending_policy"]["enforced"] is True
    assert summary["totals"]["reserved_cost_usd"] > 0
    assert summary["budget"]["remaining_estimated_usd"] is not None
    assert summary["providers"] == []
    assert summary["pricing_assumptions"]
    assert summary["notice"]
    assert reservation["reservation_id"]


def test_nova_chat_rejects_before_adapter_when_budget_is_exhausted(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    response = client.put(
        "/api/ai/providers/gemini",
        json={
            "api_key": "phase3f-gemini-credential-0123456789",
            "allowed_models": [GEMINI_MODEL],
            "is_enabled": True,
        },
    )
    assert response.status_code == 200, response.text
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=0.000001,
    )
    import backend.app.services.nova_provider_service as nova_service

    calls = []
    class NoCallAdapter:
        provider_key = "gemini"
        display_name = "NoCall"
        def capabilities(self, model_id):
            return type("C", (), {"tools": False, "max_output_tokens": 1000})()
        def generate(self, request, credential):
            calls.append(request)
            raise AssertionError("adapter must not be called")

    monkeypatch.setattr(nova_service, "get_adapter", lambda key: NoCallAdapter())
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "gemini",
            "model": GEMINI_MODEL,
            "custom_message": "Summarize this synthetic request.",
        },
    )
    assert response.status_code == 402, response.text
    assert response.json()["detail"]["code"] == "ai_budget_exceeded"
    assert calls == []


def test_verification_is_budget_blocked_before_provider_call(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    response = client.put(
        "/api/ai/providers/gemini",
        json={
            "api_key": "phase3f-verify-credential-0123456789",
            "allowed_models": [GEMINI_MODEL],
            "is_enabled": True,
        },
    )
    assert response.status_code == 200, response.text
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=0.000001,
    )
    from backend.app.ai.registry import get_adapter

    calls = []
    adapter = get_adapter("gemini")
    monkeypatch.setattr(
        adapter,
        "verify_connection",
        lambda *args, **kwargs: calls.append(args) or (_ for _ in ()).throw(
            AssertionError("verification must not run")
        ),
    )
    response = client.post("/api/ai/providers/gemini/verify")
    assert response.status_code == 402, response.text
    assert response.json()["detail"]["code"] == "ai_budget_exceeded"
    assert calls == []


def test_cancelled_request_without_usage_stays_uncertain():
    workspace = _new_workspace()
    reservation = _reserve(workspace)
    assert settle_reservation(
        reservation["reservation_id"],
        usage=None,
        status="cancelled",
        usage_recorder=record_usage,
        request_source="nova",
        error_code="client_cancelled",
    ) is True
    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(AIUsageRecord.reservation_id == reservation["reservation_id"])
            .one()
        )
        assert usage.status == "cancelled"
        assert usage.usage_measurement == MEASUREMENT_UNCERTAIN
        assert usage.estimated_cost_usd is not None


def test_output_cap_is_returned_for_request_clamping():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        per_request_output_token_cap=123,
    )
    reservation = _reserve(workspace, output=2000)
    assert reservation["max_output_tokens"] == 123
    with SessionLocal() as db:
        row = (
            db.query(AIUsageReservation)
            .filter(AIUsageReservation.id == reservation["reservation_id"])
            .one()
        )
        assert row.reserved_output_tokens == 123


def test_unknown_pricing_blocks_enforced_limit(monkeypatch):
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=1.0,
    )
    import backend.app.services.ai_usage_service as usage_service

    monkeypatch.setattr(usage_service, "_pricing", lambda *args, **kwargs: None)
    with pytest.raises(Exception) as exc:
        _reserve(workspace)
    assert getattr(exc.value, "status_code", None) == 402
    assert exc.value.detail["code"] == "ai_pricing_unavailable"


def test_threshold_alerts_are_created_once_per_period():
    workspace = _new_workspace()
    _set_policy(
        workspace["workspace_id"],
        workspace["owner_id"],
        monthly_spending_limit_usd=1.0,
        warning_threshold_percent=40,
        critical_threshold_percent=90,
    )
    with SessionLocal() as db:
        record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id=GEMINI_MODEL,
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=0.5,
            request_source="test",
        )
        record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id=GEMINI_MODEL,
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=0.5,
            request_source="test",
        )
    summary = usage_summary(SessionLocal(), workspace_id=workspace["workspace_id"])
    thresholds = sorted(alert["threshold_percent"] for alert in summary["alerts"])
    assert thresholds == [40, 90]
    assert summary["budget"]["utilization_percent"] == 100.0


def test_usage_record_keeps_pricing_provenance():
    workspace = _new_workspace()
    with SessionLocal() as db:
        usage = record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="openai",
            model_id=OPENAI_MODEL,
            input_tokens=1000,
            output_tokens=500,
            total_tokens=1500,
            request_source="test",
        )
    assert usage.usage_measurement == MEASUREMENT_PROVIDER_REPORTED
    assert usage.pricing_catalog_version == "openai-pricing-2026-11-27"
    assert usage.pricing_effective_date
    assert usage.estimated_cost_usd is not None
