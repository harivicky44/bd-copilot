"""Phase 3C OpenAI Responses API, Nova and verification tests.

All OpenAI calls are mocked. No test reads a real API key or makes a live
request. Tests prove that explicit request text is the only CRM-adjacent data
sent, that retries/storage are disabled, and that provider failures are
normalized without leaking credentials.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import uuid
from types import SimpleNamespace

import httpx2
import openai as openai_sdk
import pytest
from fastapi.testclient import TestClient

from backend.app.ai.errors import (
    AIAuthenticationError,
    AIBillingRestrictionError,
    AIContentPolicyError,
    AIContextLengthError,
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
from backend.app.ai.openai_adapter import OpenAIAdapter
from backend.app.ai.openai_pricing import estimate_cost_usd as estimate_openai_cost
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


PASSWORD = "Phase3C-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
OPENAI_MODEL = "gpt-6.2-sol"
OPENAI_ALT = "gpt-6.2-astra"
OPENAI_CHEAP = "gpt-6-luna"
SECRET = "sk-phase3c-test-credential-0123456789"


class FakeUsage:
    def __init__(
        self,
        *,
        input_tokens=None,
        output_tokens=None,
        cached_tokens=None,
        reasoning_tokens=None,
        total_tokens=None,
    ):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.total_tokens = total_tokens
        self.input_tokens_details = (
            SimpleNamespace(cached_tokens=cached_tokens)
            if cached_tokens is not None
            else None
        )
        self.output_tokens_details = (
            SimpleNamespace(reasoning_tokens=reasoning_tokens)
            if reasoning_tokens is not None
            else None
        )

    def model_dump(self, exclude_none=True):
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "input_tokens_details": (
                {"cached_tokens": self.input_tokens_details.cached_tokens}
                if self.input_tokens_details
                else None
            ),
            "output_tokens_details": (
                {"reasoning_tokens": self.output_tokens_details.reasoning_tokens}
                if self.output_tokens_details
                else None
            ),
        }


def _response(
    *,
    text="OpenAI draft response",
    status="completed",
    request_id="resp-test-123",
    model=OPENAI_MODEL,
    usage=None,
    error=None,
    incomplete_reason=None,
    refusal=None,
):
    output = []
    if refusal:
        output = [
            SimpleNamespace(
                content=[SimpleNamespace(type="refusal", refusal=refusal)]
            )
        ]
    return SimpleNamespace(
        id=request_id,
        _request_id=f"req_header_{request_id}",
        status=status,
        model=model,
        output_text=text,
        output=output,
        usage=usage,
        error=error,
        incomplete_details=(
            SimpleNamespace(reason=incomplete_reason)
            if incomplete_reason
            else None
        ),
        service_tier="default",
        created_at=int(datetime.datetime.now(datetime.timezone.utc).timestamp()),
    )


def _event(event_type, **values):
    return SimpleNamespace(type=event_type, **values)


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


class FakeResponses:
    def __init__(self, *, response=None, stream_events=None, error=None):
        self.response = response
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
        return self.response


class FakeAsyncResponses(FakeResponses):
    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if kwargs.get("stream"):
            self.stream = FakeAsyncStream(self.stream_events)
            return self.stream
        return self.response


class FakeClient:
    def __init__(self, *, response=None, stream_events=None, error=None):
        self.responses = FakeResponses(
            response=response,
            stream_events=stream_events,
            error=error,
        )
        self.closed = False

    def close(self):
        self.closed = True


class FakeAsyncClient:
    def __init__(self, *, response=None, stream_events=None, error=None):
        self.responses = FakeAsyncResponses(
            response=response,
            stream_events=stream_events,
            error=error,
        )
        self.closed = False

    async def close(self):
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
    email = f"phase3c-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase3C Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase3C Workspace {suffix}",
            slug=f"phase3c-{suffix}",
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


def _add_member(workspace_id: int, role: str) -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"phase3c-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase3C {role} {suffix}",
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


def _configure(client: TestClient, models=None, enabled=True):
    response = client.put(
        "/api/ai/providers/openai",
        json={
            "api_key": SECRET,
            "allowed_models": models or [OPENAI_MODEL],
            "is_enabled": enabled,
        },
    )
    assert response.status_code == 200, response.text
    return response


def _install_clients(monkeypatch, fake_sync, fake_async=None):
    adapter = get_adapter("openai")
    monkeypatch.setattr(adapter, "client_factory", lambda credential: fake_sync)
    monkeypatch.setattr(
        adapter,
        "async_client_factory",
        lambda credential: fake_async or FakeAsyncClient(),
    )
    return adapter


def _request(**overrides):
    values = {
        "model": OPENAI_MODEL,
        "messages": [
            AIMessage(role="system", content="System instructions"),
            AIMessage(role="user", content="Synthetic request text"),
        ],
        "max_output_tokens": 100,
        "thinking_level": "low",
    }
    values.update(overrides)
    return AIRequest(**values)


def _http_response(status: int = 400):
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    return httpx2.Response(status, request=request)


def _status_error(cls, status: int, body: dict):
    return cls(
        "simulated provider failure",
        response=_http_response(status),
        body=body,
    )


def test_openai_sdk_clients_disable_automatic_retries():
    sync_client = OpenAIAdapter._make_client(SECRET)
    try:
        assert sync_client.max_retries == 0
        assert float(sync_client.timeout) == 60.0
    finally:
        sync_client.close()

    async_client = OpenAIAdapter._make_async_client(SECRET)
    try:
        assert async_client.max_retries == 0
        assert float(async_client.timeout) == 60.0
    finally:
        asyncio.run(async_client.close())


def test_openai_catalog_recommended_models_and_reasoning_flags():
    adapter = get_adapter("openai")
    model_ids = {model.model_id for model in adapter.models}
    assert model_ids == {
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6.1-terra",
        "gpt-6-luna",
    }
    assert adapter.recommended_default_model == OPENAI_MODEL
    assert adapter.generation_available is True
    assert adapter.verification_available is True
    assert all(not model.is_preview for model in adapter.models)
    assert all(model.capabilities.reasoning for model in adapter.models)
    assert all(model.capabilities.streaming for model in adapter.models)
    assert all(model.capabilities.json_schema for model in adapter.models)
    assert adapter.get_model("gpt-5.5") is None


def test_openai_generate_uses_responses_api_and_extracts_usage():
    fake = FakeClient(
        response=_response(
            text="Hello from OpenAI",
            usage=FakeUsage(
                input_tokens=12,
                output_tokens=7,
                cached_tokens=2,
                reasoning_tokens=3,
                total_tokens=19,
            ),
        )
    )
    adapter = OpenAIAdapter(client_factory=lambda credential: fake)
    response = adapter.generate(_request(), SECRET)

    assert response.content == "Hello from OpenAI"
    assert response.provider_key == "openai"
    assert response.model_id == OPENAI_MODEL
    assert response.request_id == "resp-test-123"
    assert response.usage.input_tokens == 12
    assert response.usage.output_tokens == 7
    assert response.usage.cached_input_tokens == 2
    assert response.usage.reasoning_tokens == 3
    assert response.usage.total_tokens == 19
    assert response.usage.provider_usage["input_tokens_details"]["cached_tokens"] == 2
    call = fake.responses.calls[0]
    assert call["model"] == OPENAI_MODEL
    assert call["store"] is False
    assert call["input"] == [{"role": "user", "content": "Synthetic request text"}]
    assert call["instructions"] == "System instructions"
    assert call["max_output_tokens"] == 100
    assert call["reasoning"] == {"effort": "low"}
    assert "previous_response_id" not in call
    assert "stream" not in call
    assert fake.closed is True


def test_openai_structured_output_uses_text_format_and_rejects_bad_json():
    fake = FakeClient(response=_response(text='{"summary": "ok"}'))
    adapter = OpenAIAdapter(client_factory=lambda credential: fake)
    request = _request(
        response_format="json_schema",
        json_schema={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
    )
    response = adapter.generate(request, SECRET)
    assert json.loads(response.content) == {"summary": "ok"}
    call = fake.responses.calls[0]
    assert call["text"]["format"]["type"] == "json_schema"
    assert call["text"]["format"]["strict"] is True
    assert call["text"]["format"]["schema"]["required"] == ["summary"]

    malformed = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(
            response=_response(text="not-json")
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        malformed.generate(request, SECRET)

    json_fake = FakeClient(response=_response(text='{"summary": "ok"}'))
    json_object = OpenAIAdapter(client_factory=lambda credential: json_fake)
    json_object.generate(
        _request(response_format="json_object"),
        SECRET,
    )
    assert json_fake.responses.calls[0]["text"] == {
        "format": {"type": "json_object"}
    }


def test_openai_streaming_hides_reasoning_and_emits_usage():
    fake = FakeClient(
        stream_events=[
            _event(
                "response.created",
                response=SimpleNamespace(id="resp-stream-1"),
            ),
            _event(
                "response.reasoning_summary_text.delta",
                delta="hidden reasoning",
            ),
            _event("response.output_text.delta", delta="Hello "),
            _event("response.output_text.delta", delta="OpenAI"),
            _event(
                "response.completed",
                response=_response(
                    request_id="resp-stream-1",
                    text="Hello OpenAI",
                    usage=FakeUsage(
                        input_tokens=5,
                        output_tokens=2,
                        reasoning_tokens=4,
                        total_tokens=7,
                    ),
                ),
            ),
        ]
    )
    adapter = OpenAIAdapter(client_factory=lambda credential: fake)

    events = list(adapter.stream(_request(), SECRET))
    types = [event.type for event in events]
    assert types == ["start", "delta", "delta", "usage", "done"]
    assert "hidden reasoning" not in "".join(event.delta for event in events)
    assert events[1].delta == "Hello "
    assert events[3].usage.total_tokens == 7
    assert events[3].usage.reasoning_tokens == 4
    assert events[4].request_id == "resp-stream-1"
    assert fake.closed is True
    assert fake.responses.stream.closed is True

    fake_async = FakeAsyncClient(
        stream_events=[
            _event(
                "response.created",
                response=SimpleNamespace(id="resp-stream-1"),
            ),
            _event("response.output_text.delta", delta="Async "),
            _event("response.output_text.delta", delta="draft"),
            _event(
                "response.completed",
                response=_response(
                    request_id="resp-stream-1",
                    usage=FakeUsage(input_tokens=4, output_tokens=2, total_tokens=6),
                ),
            ),
        ]
    )
    adapter_async = OpenAIAdapter(
        async_client_factory=lambda credential: fake_async
    )
    async_events = asyncio.run(
        collect_async(adapter_async)
    )
    assert [event.type for event in async_events] == [
        "start",
        "delta",
        "delta",
        "usage",
        "done",
    ]
    assert fake_async.closed is True
    assert fake_async.responses.stream.closed is True


async def collect_async(adapter):
    return [event async for event in adapter.async_stream(_request(), SECRET)]


def test_openai_stream_interruptions_refusal_and_failed_events_are_normalized():
    interrupted = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "response.created",
                    response=SimpleNamespace(id="resp-interrupted"),
                ),
                _event("response.output_text.delta", delta="partial"),
            ]
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        asyncio.run(collect_async(interrupted))

    empty_completed = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "response.created",
                    response=SimpleNamespace(id="resp-empty"),
                ),
                _event(
                    "response.completed",
                    response=_response(request_id="resp-empty", text=""),
                ),
            ]
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        asyncio.run(collect_async(empty_completed))

    fallback = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "response.created",
                    response=SimpleNamespace(id="resp-fallback"),
                ),
                _event(
                    "response.completed",
                    response=_response(
                        request_id="resp-fallback",
                        text="Fallback text",
                        usage=FakeUsage(input_tokens=2, output_tokens=2, total_tokens=4),
                    ),
                ),
            ]
        )
    )
    fallback_events = asyncio.run(collect_async(fallback))
    assert [event.type for event in fallback_events] == [
        "start",
        "delta",
        "usage",
        "done",
    ]
    assert fallback_events[1].delta == "Fallback text"

    failed = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "response.failed",
                    response=_response(
                        status="failed",
                        error=SimpleNamespace(
                            code="server_error",
                            type="server_error",
                        ),
                    ),
                )
            ]
        )
    )
    with pytest.raises(AIProviderUnavailableError):
        asyncio.run(collect_async(failed))

    error_event = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "error",
                    code="rate_limit_exceeded",
                    message="slow down",
                )
            ]
        )
    )
    with pytest.raises(AIRateLimitError):
        asyncio.run(collect_async(error_event))

    refusal = OpenAIAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event(
                    "response.refusal.done",
                    refusal="I cannot help with that.",
                )
            ]
        )
    )
    with pytest.raises(AIContentPolicyError):
        asyncio.run(collect_async(refusal))


@pytest.mark.parametrize(
    "error,expected",
    [
        (
            _status_error(
                openai_sdk.AuthenticationError,
                401,
                {"error": {"code": "invalid_api_key", "type": "invalid_request_error"}},
            ),
            AIAuthenticationError,
        ),
        (
            _status_error(
                openai_sdk.PermissionDeniedError,
                403,
                {"error": {"code": "permission_denied", "type": "permission_error"}},
            ),
            AIPermissionDeniedError,
        ),
        (
            _status_error(
                openai_sdk.NotFoundError,
                404,
                {"error": {"code": "model_not_found", "type": "invalid_request_error"}},
            ),
            AIModelUnavailableError,
        ),
        (
            _status_error(
                openai_sdk.RateLimitError,
                429,
                {"error": {"code": "rate_limit_exceeded", "type": "rate_limit_error"}},
            ),
            AIRateLimitError,
        ),
        (
            _status_error(
                openai_sdk.RateLimitError,
                429,
                {"error": {"code": "insufficient_quota", "type": "insufficient_quota"}},
            ),
            AIQuotaExceededError,
        ),
        (
            _status_error(
                openai_sdk.APIStatusError,
                402,
                {"error": {"code": "billing_hard_limit_reached", "type": "billing_error"}},
            ),
            AIBillingRestrictionError,
        ),
        (
            _status_error(
                openai_sdk.BadRequestError,
                400,
                {"error": {"code": "context_length_exceeded", "type": "invalid_request_error"}},
            ),
            AIContextLengthError,
        ),
        (
            _status_error(
                openai_sdk.BadRequestError,
                400,
                {"error": {"code": "invalid_value", "type": "invalid_request_error"}},
            ),
            AIInvalidRequestError,
        ),
        (
            _status_error(
                openai_sdk.InternalServerError,
                500,
                {"error": {"code": "server_error", "type": "server_error"}},
            ),
            AIProviderUnavailableError,
        ),
        (
            openai_sdk.APITimeoutError(
                request=httpx2.Request("POST", "https://api.openai.com/v1/responses")
            ),
            AITimeoutError,
        ),
        (
            openai_sdk.APIConnectionError(
                request=httpx2.Request("POST", "https://api.openai.com/v1/responses")
            ),
            AIProviderUnavailableError,
        ),
        (
            openai_sdk.APIResponseValidationError(
                response=_http_response(200),
                body={"unexpected": True},
            ),
            AIProviderMalformedResponseError,
        ),
        (asyncio.TimeoutError(), AITimeoutError),
    ],
)
def test_openai_errors_are_normalized(error, expected):
    adapter = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(error=error)
    )
    with pytest.raises(AIProviderError) as exc:
        adapter.generate(_request(), SECRET)
    assert isinstance(exc.value, expected)
    assert SECRET not in str(exc.value)


def test_openai_safety_refusal_malformed_and_incomplete_responses():
    refusal = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(
            response=_response(text="", refusal="I cannot help with that.")
        )
    )
    with pytest.raises(AIContentPolicyError):
        refusal.generate(_request(), SECRET)

    malformed = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(
            response=_response(text="")
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        malformed.generate(_request(), SECRET)

    incomplete = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(
            response=_response(
                text="partial",
                status="incomplete",
                incomplete_reason="max_output_tokens",
            )
        )
    )
    with pytest.raises(AIContextLengthError):
        incomplete.generate(_request(), SECRET)

    filtered = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(
            response=_response(
                text="",
                status="incomplete",
                incomplete_reason="content_filter",
            )
        )
    )
    with pytest.raises(AIContentPolicyError):
        filtered.generate(_request(), SECRET)


def test_openai_function_call_items_are_normalized():
    response = _response(text="", usage=FakeUsage(input_tokens=2, output_tokens=1))
    response.output = [
        SimpleNamespace(
            type="function_call",
            name="search_leads",
            arguments='{"query": "Acme"}',
            call_id="call-openai-1",
        )
    ]
    adapter = OpenAIAdapter(
        client_factory=lambda credential: FakeClient(response=response)
    )
    result = adapter.generate(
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
    assert result.tool_calls[0].name == "search_leads"
    assert result.tool_calls[0].arguments == {"query": "Acme"}
    assert result.tool_calls[0].call_id == "call-openai-1"


def test_openai_supports_tools_and_rejects_multi_turn_requests():
    fake = FakeClient(response=_response(text="tool-capable response"))
    adapter = OpenAIAdapter(client_factory=lambda credential: fake)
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
    response = adapter.generate(_request(tools=[tool]), SECRET)
    assert response.content == "tool-capable response"
    call = fake.responses.calls[0]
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
    with pytest.raises(AIModelUnavailableError):
        adapter.generate(_request(model="gpt-5.5"), SECRET)


def test_openai_verification_is_minimal_and_records_status(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        response=_response(
            text="OK",
            usage=FakeUsage(
                input_tokens=4,
                output_tokens=1,
                reasoning_tokens=1,
                total_tokens=5,
            ),
        )
    )
    _install_clients(monkeypatch, fake)
    response = client.post(
        f"/api/ai/providers/openai/verify?model={OPENAI_MODEL}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "connected"
    assert body["verified"] is True
    assert body["model_id"] == OPENAI_MODEL
    assert body["request_id"] == "resp-test-123"
    assert body["usage_recorded"] is True
    assert body["usage"]["reasoning_tokens"] == 1
    assert "incurred API usage charges" in body["message"]
    call = fake.responses.calls[0]
    assert call["input"] == [
        {"role": "user", "content": "Reply with the single word OK."}
    ]
    assert call["store"] is False
    assert call["max_output_tokens"] == 256
    assert call["reasoning"] == {"effort": "minimal"}
    assert "CRM" not in json.dumps(call["input"])

    provider_list = client.get("/api/ai/providers").json()
    openai_provider = next(
        item
        for item in provider_list["providers"]
        if item["provider_key"] == "openai"
    )
    assert openai_provider["status"] == "connected"
    assert openai_provider["generation_available"] is True
    assert openai_provider["verification_status"] == "connected"
    assert openai_provider["verification_model"] == OPENAI_MODEL
    assert openai_provider["verification_request_id"] == "resp-test-123"
    assert openai_provider["verification_checked_at"] is not None

    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "openai",
            )
            .one()
        )
        assert record.verification_status == "connected"
        assert record.verification_request_id == "resp-test-123"
        usage = (
            db.query(AIUsageRecord)
            .filter(
                AIUsageRecord.workspace_id == workspace["workspace_id"],
                AIUsageRecord.request_source == "verification",
            )
            .one()
        )
        assert usage.status == "success"
        assert usage.reasoning_tokens == 1
        assert usage.estimated_cost_usd is not None
        assert usage.provider_request_id == "resp-test-123"
        audit_text = " ".join(
            event.metadata_json or ""
            for event in db.query(AuditEvent)
            .filter(AuditEvent.workspace_id == workspace["workspace_id"])
            .all()
        )
        assert SECRET not in audit_text
    assert SECRET not in response.text


def test_openai_verification_failure_is_recorded_without_secret(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    error = _status_error(
        openai_sdk.AuthenticationError,
        401,
        {"error": {"code": "invalid_api_key", "type": "invalid_request_error"}},
    )
    _install_clients(monkeypatch, FakeClient(error=error))
    response = client.post("/api/ai/providers/openai/verify")

    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "provider_authentication_failed"
    assert SECRET not in response.text
    provider_list = client.get("/api/ai/providers").json()
    openai_provider = next(
        item
        for item in provider_list["providers"]
        if item["provider_key"] == "openai"
    )
    assert openai_provider["status"] == "verification_failed"
    assert openai_provider["verification_status"] == "failed"
    assert (
        openai_provider["verification_error_code"]
        == "provider_authentication_failed"
    )
    with SessionLocal() as db:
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


def test_nova_openai_generation_uses_only_explicit_text(monkeypatch, caplog):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="OpenAI CRM Only Company",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(company)
        db.flush()
        lead = Lead(
            workspace_id=workspace["workspace_id"],
            company_id=company.id,
            first_name="OPENAI-CRMONLY",
            last_name="Hidden",
            full_name="OPENAI-CRMONLY Hidden",
            designation="Producer",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    fake = FakeClient(
        response=_response(
            text="OpenAI synthetic draft",
            usage=FakeUsage(
                input_tokens=1_000,
                output_tokens=500,
                cached_tokens=100,
                reasoning_tokens=50,
                total_tokens=1_500,
            ),
        )
    )
    _install_clients(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "relationships",
            "mode": "provider",
            "provider": "openai",
            "model": OPENAI_MODEL,
            "prompt_action": "email_draft",
            "source_text": "Synthetic: Casey is a producer at Example Studio.",
            "custom_message": "Write a short follow-up.",
            "entity_id": lead_id,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "provider"
    assert body["provider_key"] == "openai"
    assert body["model_id"] == OPENAI_MODEL
    assert body["content"] == "OpenAI synthetic draft"
    assert body["usage_recorded"] is True
    assert body["metadata"]["data_scope"] == "explicit_request_only"
    call = fake.responses.calls[0]
    sent = json.dumps(call["input"])
    assert "Casey is a producer" in sent
    assert "OPENAI-CRMONLY" not in sent
    assert "Hidden" not in sent
    assert call["store"] is False
    assert call["max_output_tokens"] == 4_096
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
        assert usage.reasoning_tokens == 50
        assert usage.total_tokens == 1_500
        assert usage.provider_request_id == "resp-test-123"
        expected = (900 * 2.0 + 100 * 0.10 + 500 * 10.0) / 1_000_000
        assert usage.estimated_cost_usd == pytest.approx(expected)
        metadata = json.loads(usage.usage_metadata_json)
        assert metadata["pricing_catalog_version"] == "openai-pricing-2026-11-27"
        assert metadata["provider_usage"]["output_tokens_details"]["reasoning_tokens"] == 50
    assert SECRET not in caplog.text
    assert "Casey is a producer" not in caplog.text


def test_nova_openai_model_allowlist_and_no_substitution(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client, models=[OPENAI_MODEL])
    fake = FakeClient(response=_response(text="should not be used"))
    _install_clients(monkeypatch, fake)

    blocked = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "openai",
            "model": OPENAI_ALT,
            "custom_message": "Hello",
        },
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"]["code"] == "model_not_allowed"
    assert fake.responses.calls == []

    unsupported = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "openai",
            "model": "gpt-5.5",
            "custom_message": "Hello",
        },
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["detail"]["code"] == "unsupported_model"
    assert fake.responses.calls == []


def test_member_can_use_only_approved_openai_models(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client, models=[OPENAI_MODEL])
    member = _add_member(workspace["workspace_id"], "Member")
    fake = FakeClient(response=_response(text="Member OpenAI draft"))
    _install_clients(monkeypatch, fake)

    assert member["client"].get("/api/ai/providers").status_code == 200
    assert member["client"].put(
        "/api/ai/providers/openai",
        json={"allowed_models": [OPENAI_MODEL]},
    ).status_code == 403
    assert member["client"].post(
        "/api/ai/providers/openai/verify"
    ).status_code == 403

    allowed = member["client"].post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "openai",
            "model": OPENAI_MODEL,
            "custom_message": "Synthetic member request.",
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["content"] == "Member OpenAI draft"

    blocked = member["client"].post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "openai",
            "model": OPENAI_ALT,
            "custom_message": "Synthetic member request.",
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "model_not_allowed"


def test_openai_streaming_route_emits_sse_and_records_usage(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake_async = FakeAsyncClient(
        stream_events=[
            _event(
                "response.created",
                response=SimpleNamespace(id="resp-route-stream"),
            ),
            _event(
                "response.reasoning_text.delta",
                delta="hidden reasoning",
            ),
            _event("response.output_text.delta", delta="Streamed "),
            _event("response.output_text.delta", delta="OpenAI draft"),
            _event(
                "response.completed",
                response=_response(
                    request_id="resp-route-stream",
                    usage=FakeUsage(
                        input_tokens=6,
                        output_tokens=3,
                        reasoning_tokens=2,
                        total_tokens=9,
                    ),
                ),
            ),
        ]
    )
    _install_clients(monkeypatch, FakeClient(), fake_async)
    response = client.post(
        "/api/ai/chat/stream",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "openai",
            "model": OPENAI_MODEL,
            "custom_message": "Stream a synthetic OpenAI draft.",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: delta" in body
    assert "Streamed " in body
    assert "OpenAI draft" in body
    assert "hidden reasoning" not in body
    assert "event: done" in body
    call = fake_async.responses.calls[0]
    assert call["store"] is False
    assert "Stream a synthetic OpenAI draft." in json.dumps(call["input"])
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
        assert usage.reasoning_tokens == 2
        assert usage.provider_request_id == "resp-route-stream"


def test_openai_stream_cancellation_closes_upstream_and_records_cancelled(monkeypatch):
    class BlockingAdapter:
        def __init__(self):
            self.closed = False

        async def async_stream(self, request, credential):
            try:
                yield SimpleNamespace(
                    type="start",
                    request_id="openai-cancel",
                    delta="",
                    usage=None,
                    error=None,
                )
                yield SimpleNamespace(
                    type="delta",
                    request_id="openai-cancel",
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
        "provider_key": "openai",
        "model_id": OPENAI_MODEL,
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


def test_nova_openai_usage_persistence_failure_is_reported(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        response=_response(
            text="Draft survives OpenAI usage failure",
            usage=FakeUsage(input_tokens=3, output_tokens=1, total_tokens=4),
        )
    )
    _install_clients(monkeypatch, fake)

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
                "provider": "openai",
                "model": OPENAI_MODEL,
                "custom_message": "Synthetic request.",
            },
        )
    finally:
        nova_service.record_usage = original_record_usage

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"] == "Draft survives OpenAI usage failure"
    assert body["usage_recorded"] is False
    assert body["metadata"]["usage_recorded"] is False


def test_openai_pricing_is_versioned_and_handles_long_context():
    at_november = datetime.date(2026, 11, 30)
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=1_000_000,
        output_tokens=0,
        at=at_november,
    )["estimated_cost_usd"] == 4.0
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=272_000,
        output_tokens=0,
        at=at_november,
    )["estimated_cost_usd"] == 0.544
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=272_001,
        output_tokens=0,
        at=at_november,
    )["estimated_cost_usd"] == pytest.approx(1.088004)
    assert estimate_openai_cost(
        "gpt-6.2-astra",
        input_tokens=1_000_000,
        output_tokens=0,
        at=at_november,
    )["estimated_cost_usd"] == 16.0
    assert estimate_openai_cost(
        OPENAI_CHEAP,
        input_tokens=1_000_000,
        output_tokens=0,
        at=at_november,
    )["estimated_cost_usd"] == 0.20
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=1,
        output_tokens=1_000_000,
        at=at_november,
    )["estimated_cost_usd"] == pytest.approx(10.000002)
    assert estimate_openai_cost(
        "gpt-unknown",
        input_tokens=1,
        output_tokens=1,
        at=at_november,
    ) is None
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=None,
        output_tokens=1,
        at=at_november,
    ) is None
    assert estimate_openai_cost(
        OPENAI_MODEL,
        input_tokens=10,
        output_tokens=1,
        cached_input_tokens=11,
        at=at_november,
    ) is None


def test_openai_usage_unknown_tokens_stay_null():
    workspace = _new_workspace()
    with SessionLocal() as db:
        usage = record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="openai",
            model_id=OPENAI_MODEL,
            input_tokens=None,
            output_tokens=None,
            reasoning_tokens=None,
            status="failed",
            request_source="test",
        )
        assert usage.input_tokens is None
        assert usage.output_tokens is None
        assert usage.reasoning_tokens is None
        assert usage.total_tokens is None
        assert usage.estimated_cost_usd is None


def test_openai_cross_workspace_credentials_are_isolated():
    workspace_a = _new_workspace()
    workspace_b = _new_workspace()
    _configure(workspace_a["client"])
    providers_b = workspace_b["client"].get("/api/ai/providers").json()
    openai_b = next(
        item
        for item in providers_b["providers"]
        if item["provider_key"] == "openai"
    )
    assert openai_b["status"] == "not_configured"
    assert openai_b["allowed_models"] == []

    _configure(workspace_b["client"], models=[OPENAI_ALT])
    providers_a = workspace_a["client"].get("/api/ai/providers").json()
    openai_a = next(
        item
        for item in providers_a["providers"]
        if item["provider_key"] == "openai"
    )
    assert openai_a["allowed_models"] == [OPENAI_MODEL]
    assert SECRET not in json.dumps(providers_a)
