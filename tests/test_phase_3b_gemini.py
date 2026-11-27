"""Phase 3B Gemini adapter, Nova generation and streaming tests."""

from __future__ import annotations

import asyncio
import datetime
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.ai.adapters import GeminiAdapter
from backend.app.ai.errors import (
    AIAuthenticationError,
    AIContentPolicyError,
    AIInvalidRequestError,
    AIModelUnavailableError,
    AIPermissionDeniedError,
    AIProviderError,
    AIProviderMalformedResponseError,
    AIProviderUnavailableError,
    AIQuotaExceededError,
    AIRateLimitError,
    AITimeoutError,
)
from backend.app.ai.pricing import estimate_cost_usd
from backend.app.ai.registry import get_adapter
from backend.app.ai.types import AIMessage, AIRequest
from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AIProviderCredential,
    AIUsageRecord,
    AuditEvent,
    Company,
    Lead,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.ai_provider_service import record_usage
from backend.app.services.nova_provider_service import stream_nova

import google.genai as genai

PASSWORD = "Phase3B-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_ALT = "gemini-3.1-flash-lite"
SECRET = "gemini-phase3b-test-credential-0123456789"


class FakeUsage:
    def __init__(self, **values):
        self.total_input_tokens = values.get("input")
        self.total_output_tokens = values.get("output")
        self.total_cached_tokens = values.get("cached")
        self.total_tokens = values.get("total")
        self.total_thought_tokens = values.get("thought")
        self.total_tool_use_tokens = values.get("tool")
        self._values = values

    def model_dump(self, exclude_none=True):
        return {
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_cached_tokens": self.total_cached_tokens,
            "total_tokens": self.total_tokens,
            "total_thought_tokens": self.total_thought_tokens,
            "total_tool_use_tokens": self.total_tool_use_tokens,
        }


def _interaction(
    *,
    text="Draft response",
    status="completed",
    request_id="interaction-test-123",
    usage=None,
    errors=None,
):
    return SimpleNamespace(
        id=request_id,
        status=status,
        model=GEMINI_MODEL,
        output_text=text,
        usage=usage,
        errors=errors or [],
        service_tier="standard",
    )


def _event(event_type, **values):
    return SimpleNamespace(event_type=event_type, **values)


class FakeSyncStream:
    def __init__(self, events):
        self.events = iter(events)
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        return next(self.events)

    def close(self):
        self.closed = True


class FakeAsyncStream:
    def __init__(self, events):
        self.events = iter(events)
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self.events)
        except StopIteration as exc:
            raise StopAsyncIteration from exc

    async def close(self):
        self.closed = True


class FakeInteractions:
    def __init__(self, *, interaction=None, stream_events=None, error=None):
        self.interaction = interaction
        self.stream_events = stream_events or []
        self.error = error
        self.calls = []
        self.stream = None

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if kwargs.get("stream"):
            self.stream = FakeSyncStream(self.stream_events)
            return self.stream
        return self.interaction


class FakeAsyncInteractions(FakeInteractions):
    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if kwargs.get("stream"):
            self.stream = FakeAsyncStream(self.stream_events)
            return self.stream
        return self.interaction


class FakeClient:
    def __init__(self, *, interaction=None, stream_events=None, error=None):
        self.interactions = FakeInteractions(
            interaction=interaction,
            stream_events=stream_events,
            error=error,
        )
        self.async_interactions = FakeAsyncInteractions(
            interaction=interaction,
            stream_events=stream_events,
            error=error,
        )
        self.aio = SimpleNamespace(
            interactions=self.async_interactions,
            aclose=self._aclose,
        )
        self.closed = False

    async def _aclose(self):
        self.closed = True

    def close(self):
        self.closed = True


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
    email = f"phase3b-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase3B Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase3B Workspace {suffix}",
            slug=f"phase3b-{suffix}",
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


def _configure(client: TestClient, models=None, enabled=True):
    response = client.put(
        "/api/ai/providers/gemini",
        json={
            "api_key": SECRET,
            "allowed_models": models or [GEMINI_MODEL],
            "is_enabled": enabled,
        },
    )
    assert response.status_code == 200, response.text
    return response


def _use_client(monkeypatch, fake_client):
    adapter = get_adapter("gemini")
    monkeypatch.setattr(adapter, "client_factory", lambda credential: fake_client)
    return adapter


def _request(**overrides):
    values = {
        "model": GEMINI_MODEL,
        "messages": [
            AIMessage(role="system", content="System instructions"),
            AIMessage(role="user", content="Synthetic request text"),
        ],
        "max_output_tokens": 100,
        "thinking_level": "low",
    }
    values.update(overrides)
    return AIRequest(**values)


def test_gemini_catalog_tracks_stable_preview_and_recommended_default():
    adapter = get_adapter("gemini")
    model_ids = {model.model_id for model in adapter.models}
    assert adapter.recommended_default_model == GEMINI_MODEL
    assert adapter.recommended_default_model in model_ids
    assert "gemini-3.1-pro-preview" in model_ids
    assert "gemini-3-flash-preview" in model_ids
    assert "gemini-2.5-pro" not in model_ids
    assert "gemini-3.5-flash" not in model_ids
    assert next(
        model for model in adapter.models if model.model_id == GEMINI_MODEL
    ).is_preview is False
    assert next(
        model for model in adapter.models if model.model_id == "gemini-3.1-pro-preview"
    ).is_preview is True


def test_gemini_generate_uses_interactions_and_extracts_usage():
    fake = FakeClient(
        interaction=_interaction(
            text="Hello from Gemini",
            usage=FakeUsage(input=12, output=7, cached=2, total=19, thought=3),
        )
    )
    adapter = GeminiAdapter(client_factory=lambda credential: fake)
    response = adapter.generate(_request(), SECRET)

    assert response.content == "Hello from Gemini"
    assert response.provider_key == "gemini"
    assert response.model_id == GEMINI_MODEL
    assert response.request_id == "interaction-test-123"
    assert response.usage.input_tokens == 12
    assert response.usage.output_tokens == 7
    assert response.usage.cached_input_tokens == 2
    assert response.usage.total_tokens == 19
    assert response.usage.provider_usage["total_thought_tokens"] == 3
    call = fake.interactions.calls[0]
    assert call["model"] == GEMINI_MODEL
    assert call["store"] is False
    assert call["automatic_continuation"] is False
    assert call["generation_config"]["max_output_tokens"] == 100
    assert call["generation_config"]["thinking_level"] == "low"
    assert "System instructions" in call["system_instruction"]
    assert call["input"] == "Synthetic request text"
    assert "temperature" not in call.get("generation_config", {})
    assert fake.closed is True


def test_gemini_structured_output_and_missing_usage_are_not_guessed():
    fake = FakeClient(
        interaction=_interaction(text='{"summary": "ok"}', usage=None)
    )
    adapter = GeminiAdapter(client_factory=lambda credential: fake)
    request = _request(
        response_format="json_schema",
        json_schema={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
    )
    response = adapter.generate(request, SECRET)
    assert json.loads(response.content) == {"summary": "ok"}
    assert response.usage.input_tokens is None
    assert response.usage.output_tokens is None
    assert response.usage.total_tokens is None
    call = fake.interactions.calls[0]
    assert call["response_format"]["mime_type"] == "application/json"
    assert call["response_format"]["schema"]["required"] == ["summary"]


def test_gemini_streaming_hides_thoughts_and_emits_usage():
    fake = FakeClient(
        stream_events=[
            _event(
                "interaction.created",
                interaction=SimpleNamespace(id="stream-123", status="in_progress"),
            ),
            _event("step.start", index=0, step=SimpleNamespace(type="thought")),
            _event(
                "step.delta",
                index=0,
                delta=SimpleNamespace(
                    type="thought_summary",
                    content=SimpleNamespace(type="text", text="hidden reasoning"),
                ),
            ),
            _event(
                "step.delta",
                index=1,
                delta=SimpleNamespace(type="text", text="Hello "),
            ),
            _event(
                "step.delta",
                index=1,
                delta=SimpleNamespace(type="text", text="world"),
            ),
            _event(
                "interaction.completed",
                interaction=SimpleNamespace(
                    id="stream-123",
                    status="completed",
                    model=GEMINI_MODEL,
                    usage=FakeUsage(input=5, output=2, total=7),
                ),
            ),
        ]
    )
    adapter = GeminiAdapter(client_factory=lambda credential: fake)

    async def collect():
        return [event async for event in adapter.async_stream(_request(), SECRET)]

    events = asyncio.run(collect())
    types = [event.type for event in events]
    assert types == ["start", "delta", "delta", "usage", "done"]
    assert "hidden reasoning" not in "".join(event.delta for event in events)
    assert events[1].delta == "Hello "
    assert events[2].delta == "world"
    assert events[3].usage.total_tokens == 7
    assert events[4].request_id == "stream-123"
    assert fake.closed is True
    assert fake.async_interactions.stream.closed is True


def test_gemini_stream_error_and_interruption_are_normalized():
    error_fake = FakeClient(
        stream_events=[
            _event(
                "error",
                error=SimpleNamespace(
                    code="service_unavailable",
                    message="Provider down",
                ),
            )
        ]
    )
    adapter = GeminiAdapter(client_factory=lambda credential: error_fake)

    async def collect_error():
        return [event async for event in adapter.async_stream(_request(), SECRET)]

    error_events = asyncio.run(collect_error())
    assert error_events[-1].type == "error"
    assert error_events[-1].error.code == "provider_unavailable"

    interrupted_fake = FakeClient(stream_events=[])
    interrupted = GeminiAdapter(
        client_factory=lambda credential: interrupted_fake
    )
    with pytest.raises(AIProviderMalformedResponseError):
        asyncio.run(
            interrupted.async_stream(_request(), SECRET).__anext__()
        )


@pytest.mark.parametrize(
    "error,expected",
    [
        (
            genai.errors.ClientError(
                401,
                {"error": {"code": "authentication", "message": "bad key"}},
            ),
            AIAuthenticationError,
        ),
        (
            genai.errors.ClientError(
                403,
                {"error": {"code": "permission_denied", "message": "denied"}},
            ),
            AIPermissionDeniedError,
        ),
        (
            genai.errors.ClientError(
                404,
                {"error": {"code": "model_not_found", "message": "missing"}},
            ),
            AIModelUnavailableError,
        ),
        (
            genai.errors.ClientError(
                429,
                {"error": {"code": "rate_limit_exceeded", "message": "slow down"}},
            ),
            AIRateLimitError,
        ),
        (
            genai.errors.ClientError(
                429,
                {"error": {"code": "quota_exceeded", "message": "no quota"}},
            ),
            AIQuotaExceededError,
        ),
        (
            genai.errors.ServerError(
                503,
                {"error": {"code": "service_unavailable", "message": "down"}},
            ),
            AIProviderUnavailableError,
        ),
        (asyncio.TimeoutError(), AITimeoutError),
    ],
)
def test_gemini_errors_are_normalized(error, expected):
    adapter = GeminiAdapter(
        client_factory=lambda credential: FakeClient(error=error)
    )
    with pytest.raises(AIProviderError) as exc:
        adapter.generate(_request(), SECRET)
    assert isinstance(exc.value, expected)


def test_gemini_permission_and_safety_and_malformed_errors():
    permission_adapter = GeminiAdapter(
        client_factory=lambda credential: FakeClient(
            error=genai.errors.ClientError(
                403,
                {"error": {"code": "permission_denied", "message": "denied"}},
            )
        )
    )
    with pytest.raises(AIProviderError) as permission:
        permission_adapter.generate(_request(), SECRET)
    assert permission.value.code == "provider_permission_denied"

    safety_adapter = GeminiAdapter(
        client_factory=lambda credential: FakeClient(
            interaction=_interaction(status="failed", text=None, errors=[SimpleNamespace(code="safety")])
        )
    )
    with pytest.raises(AIContentPolicyError):
        safety_adapter.generate(_request(), SECRET)

    malformed_adapter = GeminiAdapter(
        client_factory=lambda credential: FakeClient(
            interaction=_interaction(text=None)
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        malformed_adapter.generate(_request(), SECRET)


def test_gemini_function_call_steps_are_normalized():
    interaction = _interaction(text="")
    interaction.steps = [
        SimpleNamespace(
            type="function_call",
            id="call-gemini-1",
            name="search_leads",
            arguments={"query": "Acme"},
        )
    ]
    adapter = GeminiAdapter(
        client_factory=lambda credential: FakeClient(interaction=interaction)
    )
    response = adapter.generate(
        _request(
            tools=[
                {
                    "name": "search_leads",
                    "description": "Search",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                }
            ]
        ),
        SECRET,
    )
    assert response.tool_calls[0].name == "search_leads"
    assert response.tool_calls[0].arguments == {"query": "Acme"}
    assert response.tool_calls[0].call_id == "call-gemini-1"


def test_gemini_supports_tools_and_rejects_multi_turn_requests():
    fake = FakeClient(interaction=_interaction(text="tool-capable response"))
    adapter = GeminiAdapter(client_factory=lambda credential: fake)
    tool = {
        "name": "search_leads",
        "description": "Search leads",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    }
    request = _request(tools=[tool])
    response = adapter.generate(request, SECRET)
    assert response.content == "tool-capable response"
    call = fake.interactions.calls[0]
    assert call["tools"][0]["type"] == "function"
    assert call["tools"][0]["name"] == "search_leads"

    with pytest.raises(AIInvalidRequestError):
        adapter.generate(_request(tools=[{"type": "function"}]), SECRET)
    with pytest.raises(AIInvalidRequestError):
        adapter.generate(
            _request(
                messages=[
                    AIMessage(role="user", content="one"),
                    AIMessage(role="user", content="two"),
                ]
            ),
            SECRET,
        )


def test_verification_performs_a_minimal_generation_and_records_status():
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        interaction=_interaction(
            text="OK",
            usage=FakeUsage(input=4, output=1, total=5),
        )
    )
    adapter = get_adapter("gemini")
    original = adapter.client_factory
    adapter.client_factory = lambda credential: fake
    try:
        response = client.post(
            f"/api/ai/providers/gemini/verify?model={GEMINI_MODEL}"
        )
    finally:
        adapter.client_factory = original

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "connected"
    assert body["verified"] is True
    assert body["model_id"] == GEMINI_MODEL
    assert body["request_id"] == "interaction-test-123"
    assert body["usage_recorded"] is True
    assert "may have consumed" in body["message"]
    provider_list = client.get("/api/ai/providers").json()
    gemini = next(
        item for item in provider_list["providers"] if item["provider_key"] == "gemini"
    )
    assert gemini["status"] == "connected"
    assert gemini["verification_status"] == "connected"
    assert gemini["verification_model"] == GEMINI_MODEL
    call = fake.interactions.calls[0]
    assert call["input"] == "Reply with the single word OK."
    assert call["store"] is False
    assert "CRM" not in call["input"]

    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "gemini",
            )
            .one()
        )
        assert record.verification_status == "connected"
        assert record.verification_checked_at is not None
        assert record.verification_model == GEMINI_MODEL
        assert record.verification_request_id == "interaction-test-123"
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "verification",
            )
            .one()
        )
        assert usage.status == "success"
        assert usage.input_tokens == 4
        assert usage.output_tokens == 1
        assert usage.total_tokens == 5
        assert usage.provider_request_id == "interaction-test-123"
        assert usage.estimated_cost_usd is not None
        audit_text = " ".join(
            event.metadata_json or ""
            for event in db.query(AuditEvent)
            .filter(AuditEvent.workspace_id == workspace["workspace_id"])
            .all()
        )
        assert SECRET not in audit_text
        assert SECRET not in response.text

    changed_models = client.put(
        "/api/ai/providers/gemini",
        json={"allowed_models": [GEMINI_ALT]},
    )
    assert changed_models.status_code == 200
    assert changed_models.json()["status"] == "configured_unverified"
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(AIProviderCredential.workspace_id == workspace["workspace_id"])
            .one()
        )
        assert record.verification_status == "unverified"
        assert record.verification_model is None


def test_verification_failure_is_recorded_without_secret():
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        error=genai.errors.ClientError(
            401,
            {"error": {"code": "authentication", "message": "bad key"}},
        )
    )
    adapter = get_adapter("gemini")
    original = adapter.client_factory
    adapter.client_factory = lambda credential: fake
    try:
        response = client.post(f"/api/ai/providers/gemini/verify")
    finally:
        adapter.client_factory = original

    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "provider_authentication_failed"
    assert SECRET not in response.text
    provider_list = client.get("/api/ai/providers").json()
    gemini = next(
        item for item in provider_list["providers"] if item["provider_key"] == "gemini"
    )
    assert gemini["status"] == "verification_failed"
    assert gemini["verification_status"] == "failed"
    assert gemini["verification_error_code"] == "provider_authentication_failed"
    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(AIProviderCredential.workspace_id == workspace["workspace_id"])
            .one()
        )
        assert record.verification_status == "failed"
        assert record.verification_error_code == "provider_authentication_failed"
        assert record.verification_checked_at is not None
        failed = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "verification",
            )
            .one()
        )
        assert failed.status == "failed"
        assert failed.input_tokens is None
        assert failed.output_tokens is None
        assert failed.usage_measurement == "uncertain"
        assert failed.estimated_cost_usd is not None


def test_nova_provider_generation_uses_only_explicit_text(monkeypatch, caplog):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="CRM Only Company Name",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(company)
        db.flush()
        lead = Lead(
            workspace_id=workspace["workspace_id"],
            company_id=company.id,
            first_name="CRMONLY",
            last_name="Hidden",
            full_name="CRMONLY Hidden",
            designation="Producer",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    fake = FakeClient(
        interaction=_interaction(
            text="Synthetic draft",
            usage=FakeUsage(input=9, output=4, total=13),
        )
    )
    adapter = _use_client(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "relationships",
            "mode": "provider",
            "provider": "gemini",
            "model": GEMINI_MODEL,
            "prompt_action": "email_draft",
            "source_text": "Synthetic: Jordan is a producer at Example Studio.",
            "custom_message": "Write a short follow-up.",
            "entity_id": lead_id,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "provider"
    assert body["provider_key"] == "gemini"
    assert body["model_id"] == GEMINI_MODEL
    assert body["content"] == "Synthetic draft"
    assert body["usage_recorded"] is True
    call = fake.interactions.calls[0]
    assert "Jordan is a producer" in call["input"]
    assert "CRMONLY" not in call["input"]
    assert "Hidden" not in call["input"]
    assert SECRET not in response.text

    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "nova",
            )
            .one()
        )
        assert usage.user_id == workspace["owner_id"]
        assert usage.status == "success"
        assert usage.total_tokens == 13
        assert usage.provider_request_id == "interaction-test-123"
        assert usage.estimated_cost_usd is not None
        metadata = json.loads(usage.usage_metadata_json)
        assert metadata["provider_usage"]["total_input_tokens"] == 9
        assert "pricing_catalog_version" in metadata
    assert SECRET not in caplog.text
    assert "Jordan is a producer" not in caplog.text


def test_nova_template_mode_is_explicit_and_does_not_call_provider(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        interaction=_interaction(text="Provider should not be called")
    )
    _use_client(monkeypatch, fake)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Template Company",
            created_by_user_id=workspace["owner_id"],
        )
        db.add(company)
        db.flush()
        lead = Lead(
            workspace_id=workspace["workspace_id"],
            company_id=company.id,
            first_name="Template",
            last_name="Contact",
            full_name="Template Contact",
            designation="Producer",
            created_by_user_id=workspace["owner_id"],
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "relationships",
            "mode": "template",
            "entity_id": lead_id,
            "prompt_action": "follow_up",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "template"
    assert fake.interactions.calls == []


def test_nova_provider_rejects_disallowed_models_and_unconfigured_providers(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(interaction=_interaction(text="should not be used"))
    _use_client(monkeypatch, fake)

    blocked = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "gemini",
            "model": GEMINI_ALT,
            "custom_message": "Hello",
        },
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"]["code"] == "model_not_allowed"
    assert fake.interactions.calls == []

    anthropic = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": "claude-sonnet-5-5",
            "custom_message": "Hello",
        },
    )
    assert anthropic.status_code == 409
    assert anthropic.json()["detail"]["code"] == "provider_not_configured"
    assert fake.interactions.calls == []


def test_gemini_provider_error_in_nova_records_failed_usage(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        error=genai.errors.ClientError(
            429,
            {"error": {"code": "rate_limit_exceeded", "message": "slow"}},
        )
    )
    _use_client(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "gemini",
            "model": GEMINI_MODEL,
            "custom_message": "Synthetic request only.",
        },
    )
    assert response.status_code == 429, response.text
    assert response.json()["detail"]["code"] == "provider_rate_limited"
    assert "Template mode response" not in response.text
    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "nova",
            )
            .one()
        )
        assert usage.status == "failed"
        assert usage.input_tokens is None
        assert usage.output_tokens is None


def test_usage_persistence_failure_is_reported_not_hidden(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        interaction=_interaction(
            text="Draft survives usage failure",
            usage=FakeUsage(input=3, output=1, total=4),
        )
    )
    _use_client(monkeypatch, fake)

    import backend.app.services.nova_provider_service as nova_service
    original_record_usage = nova_service.record_usage

    def failing_record_usage(*args, **kwargs):
        raise RuntimeError("simulated usage persistence failure")

    monkeypatch.setattr(nova_service, "record_usage", failing_record_usage)
    try:
        response = client.post(
            "/api/ai/chat",
            json={
                "context_page": "mission_control",
                "mode": "provider",
                "provider": "gemini",
                "model": GEMINI_MODEL,
                "custom_message": "Synthetic request.",
            },
        )
    finally:
        nova_service.record_usage = original_record_usage

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"] == "Draft survives usage failure"
    assert body["usage_recorded"] is False
    assert body["metadata"]["usage_recorded"] is False


def test_streaming_route_emits_sse_and_records_usage(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        stream_events=[
            _event(
                "interaction.created",
                interaction=SimpleNamespace(id="stream-nova-1", status="in_progress"),
            ),
            _event(
                "step.delta",
                index=0,
                delta=SimpleNamespace(type="text", text="Streamed "),
            ),
            _event(
                "step.delta",
                index=0,
                delta=SimpleNamespace(type="text", text="draft"),
            ),
            _event(
                "interaction.completed",
                interaction=SimpleNamespace(
                    id="stream-nova-1",
                    status="completed",
                    model=GEMINI_MODEL,
                    usage=FakeUsage(input=6, output=3, total=9),
                ),
            ),
        ]
    )
    _use_client(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat/stream",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "gemini",
            "model": GEMINI_MODEL,
            "custom_message": "Stream a synthetic draft.",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: delta" in body
    assert "Streamed " in body
    assert "event: done" in body
    assert "hidden reasoning" not in body
    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "nova",
            )
            .one()
        )
        assert usage.status == "success"
        assert usage.total_tokens == 9
        assert usage.provider_request_id == "stream-nova-1"


def test_stream_cancellation_records_cancelled_and_closes_upstream():
    class BlockingAdapter:
        def __init__(self):
            self.closed = False

        async def async_stream(self, request, credential):
            try:
                yield SimpleNamespace(
                    type="start",
                    request_id="cancel-1",
                    delta="",
                    usage=None,
                    error=None,
                )
                yield SimpleNamespace(
                    type="delta",
                    request_id="cancel-1",
                    delta="partial",
                    usage=None,
                    error=None,
                )
                await asyncio.sleep(10)
            finally:
                self.closed = True

    workspace = _new_workspace()
    adapter = BlockingAdapter()
    prepared = {
        "adapter": adapter,
        "request": _request(),
        "credential": SECRET,
        "provider_key": "gemini",
        "model_id": GEMINI_MODEL,
        "workspace_id": workspace["workspace_id"],
        "user_id": workspace["owner_id"],
    }

    async def consume_and_cancel():
        event_stream = stream_nova(prepared)
        assert (await anext(event_stream)).type == "start"
        assert (await anext(event_stream)).type == "delta"
        async def next_event():
            return await anext(event_stream)

        pending = asyncio.create_task(next_event())
        await asyncio.sleep(0.05)
        pending.cancel()
        try:
            await pending
        except asyncio.CancelledError:
            pass
        await event_stream.aclose()

    asyncio.run(consume_and_cancel())
    assert adapter.closed is True
    with SessionLocal() as db:
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "nova",
            )
            .one()
        )
        assert usage.status == "cancelled"
        assert usage.input_tokens is None
        assert usage.estimated_cost_usd is None


def test_pricing_catalog_is_versioned_and_does_not_invent_unknown_prices():
    at_november = datetime.date(2026, 11, 30)
    at_december = datetime.date(2026, 12, 1)
    assert estimate_cost_usd(
        "gemini-4-carbon",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        at=at_november,
    )["estimated_cost_usd"] == 12.0
    assert estimate_cost_usd(
        "gemini-4-carbon",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        at=at_december,
    )["estimated_cost_usd"] == 24.0
    assert estimate_cost_usd(
        "gemini-unknown-model",
        input_tokens=1,
        output_tokens=1,
        at=at_november,
    ) is None
    assert estimate_cost_usd(
        "gemini-4-hydrogen",
        input_tokens=None,
        output_tokens=1,
        at=at_november,
    ) is None


def test_usage_record_stores_unknown_tokens_and_no_cost_when_missing():
    workspace = _new_workspace()
    with SessionLocal() as db:
        usage = record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="gemini",
            model_id=GEMINI_MODEL,
            input_tokens=None,
            output_tokens=None,
            status="failed",
            request_source="test",
        )
        assert usage.input_tokens is None
        assert usage.output_tokens is None
        assert usage.total_tokens is None
        assert usage.estimated_cost_usd is None
