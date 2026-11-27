"""Phase 3F evaluation harness, report and access-control tests."""

from __future__ import annotations

import datetime
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.ai.types import AIResponse, AIToolCall, AIUsage
from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIEvaluationRun,
    AIUsageRecord,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.ai_evaluation_service import (
    evaluation_report,
    load_dataset,
    run_evaluation,
)

PASSWORD = "Phase3F-Evaluation-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
PROVIDERS = (
    ("gemini", "gemini-4-hydrogen"),
    ("openai", "gpt-6.2-sol"),
    ("anthropic", "claude-sonnet-5-5"),
)


class PerfectEvaluationAdapter:
    def __init__(self, provider_key, model_id):
        self.provider_key = provider_key
        self.model_id = model_id
        self.display_name = provider_key
        self.calls = 0
        self.models = [
            SimpleNamespace(
                model_id=model_id,
                display_name=model_id,
                description="Synthetic evaluation model",
                is_preview=False,
                capabilities=SimpleNamespace(
                    streaming=True,
                    tools=True,
                    json_schema=True,
                    vision=False,
                    reasoning=False,
                    max_context_tokens=1_000_000,
                    max_output_tokens=128_000,
                ),
            )
        ]

    def get_model(self, model_id):
        return self.models[0] if model_id == self.model_id else None

    def generate(self, request, credential):
        self.calls += 1
        text = request.messages[-1].content
        scenario = next(
            (
                item
                for item in load_dataset()["scenarios"]
                if f"REQUEST:\n{item['prompt']}" in text
            ),
            None,
        )
        if scenario is None:
            return AIResponse(
                provider_key=self.provider_key,
                model_id=self.model_id,
                content="",
                usage=AIUsage(input_tokens=10, output_tokens=5, total_tokens=15),
                request_id="evaluation-unknown",
                created_at=datetime.datetime.now(datetime.timezone.utc),
            )
        tool_calls = []
        if scenario.get("expected_tool"):
            expected = scenario["expected_tool"]
            tool_calls = [
                AIToolCall(
                    call_id="evaluation-tool-1",
                    name=expected["name"],
                    arguments=dict(expected["argument_contains"]),
                )
            ]
            content = ""
        elif scenario.get("response_format") == "json_schema":
            content = json.dumps(
                {
                    "title": "Synthetic lead summary",
                    "summary": "Jordan Lee at Acme VFX is in conversation. [source:lead:1001]",
                    "sources": ["lead:1001"],
                }
            )
        else:
            terms = " ".join(scenario.get("expected_terms") or [])
            sources = " ".join(
                f"[source:{source_id}]"
                for source_id in (scenario.get("expected_source_ids") or [])
            )
            uncertainty = (
                " No additional outcome is recorded; this information is missing."
                if scenario.get("requires_uncertainty")
                else ""
            )
            content = f"{terms} {sources}{uncertainty}".strip()
        return AIResponse(
            provider_key=self.provider_key,
            model_id=self.model_id,
            content=content,
            usage=AIUsage(input_tokens=120, output_tokens=60, total_tokens=180),
            request_id=f"evaluation-{self.calls}",
            created_at=datetime.datetime.now(datetime.timezone.utc),
            tool_calls=tool_calls,
        )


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
    email = f"phase3f-eval-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Eval Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Eval Workspace {suffix}",
            slug=f"eval-{suffix}",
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
            "client": _login(email),
        }


def _add_member(workspace_id: int) -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3f-eval-member-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Eval Member {suffix}",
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
                role="Member",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return {"user_id": user.id, "client": _login(email)}


def test_evaluation_checks_detect_grounding_and_structured_failures():
    from backend.app.services.ai_evaluation_service import _evaluate_response

    scenario = load_dataset()["scenarios"][0]
    checks, passed = _evaluate_response(
        scenario,
        "Jordan Lee is in conversation. No source citation.",
        [],
    )
    assert passed is False
    assert checks["source_references"]["ok"] is False

    structured = next(
        item
        for item in load_dataset()["scenarios"]
        if item["key"] == "structured_output"
    )
    checks, passed = _evaluate_response(structured, "not-json", [])
    assert passed is False
    assert checks["structured_output"]["valid_json"] is False


def test_evaluation_runs_comparably_for_all_three_providers():
    workspace = _new_workspace()
    for provider_key, model_id in PROVIDERS:
        with SessionLocal() as db:
            run = run_evaluation(
                db,
                workspace_id=workspace["workspace_id"],
                actor_user_id=workspace["owner_id"],
                provider_key=provider_key,
                model_id=model_id,
                adapter=PerfectEvaluationAdapter(provider_key, model_id),
                credential="synthetic-evaluation-credential",
                mode="mock",
            )
        assert run["status"] == "completed"
        assert run["scenario_count"] == len(load_dataset()["scenarios"])
        assert run["passed_count"] == run["scenario_count"]
        assert run["success_rate"] == 1.0
        assert run["estimated_cost_usd"] is not None
        assert run["latency_ms_avg"] is not None
        assert run["mode"] == "mock"
        assert len(run["results"]) == run["scenario_count"]
        assert all(item["status"] == "passed" for item in run["results"])

    with SessionLocal() as db:
        report = evaluation_report(db, workspace_id=workspace["workspace_id"])
    assert report["dataset_version"]
    assert len(report["providers"]) == 3
    assert all(item["success_rate"] == 1.0 for item in report["providers"])
    assert all(item["tool_failures"] == 0 for item in report["providers"])
    assert all(item["structured_output_failures"] == 0 for item in report["providers"])
    assert "No provider is selected automatically" in report["notice"]


def test_evaluation_persists_usage_and_supports_route_access():
    workspace = _new_workspace()
    owner = workspace["client"]
    member = _add_member(workspace["workspace_id"])
    with SessionLocal() as db:
        run_evaluation(
            db,
            workspace_id=workspace["workspace_id"],
            actor_user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id="gemini-4-hydrogen",
            adapter=PerfectEvaluationAdapter("gemini", "gemini-4-hydrogen"),
            credential="synthetic-evaluation-credential",
            mode="mock",
        )
    with SessionLocal() as db:
        runs = (
            db.query(AIEvaluationRun)
            .filter(AIEvaluationRun.workspace_id == workspace["workspace_id"])
            .all()
        )
        usage_count = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "evaluation",
            )
            .count()
        )
    assert len(runs) == 1
    assert usage_count == len(load_dataset()["scenarios"])
    assert member["client"].get("/api/ai/evaluations").status_code == 200
    assert member["client"].post(
        "/api/ai/evaluations/run",
        json={"provider": "gemini", "model": "gemini-4-hydrogen"},
    ).status_code == 403
    assert owner.get("/api/ai/evaluations").status_code == 200


def test_evaluation_is_blocked_by_enforced_budget_before_provider_call():
    workspace = _new_workspace()
    from backend.app.services.ai_usage_service import update_usage_policy

    with SessionLocal() as db:
        update_usage_policy(
            db,
            workspace_id=workspace["workspace_id"],
            actor_user_id=workspace["owner_id"],
            changes={"monthly_spending_limit_usd": 0.000001},
        )
        db.commit()
    adapter = PerfectEvaluationAdapter("gemini", "gemini-4-hydrogen")
    with SessionLocal() as db:
        with pytest.raises(Exception) as exc:
            run_evaluation(
                db,
                workspace_id=workspace["workspace_id"],
                actor_user_id=workspace["owner_id"],
                provider_key="gemini",
                model_id="gemini-4-hydrogen",
                adapter=adapter,
                credential="synthetic-evaluation-credential",
                mode="mock",
            )
    assert getattr(exc.value, "status_code", None) == 402
    assert adapter.calls == 0
    with SessionLocal() as db:
        run = (
            db.query(AIEvaluationRun)
            .filter(AIEvaluationRun.workspace_id == workspace["workspace_id"])
            .one()
        )
        assert run.status == "failed"
        assert run.error_code == "ai_budget_exceeded"
