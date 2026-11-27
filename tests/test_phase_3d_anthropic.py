"""Phase 3D Anthropic Messages API, Nova and verification tests.

All Anthropic calls are mocked. No test reads a real API key or makes a live
request. Tests prove explicit-text-only context, hidden thinking, cache/thinking
usage capture, model allowlists, no fallback and credential redaction.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import uuid
from types import SimpleNamespace

import anthropic as anthropic_sdk
import httpx2
import pytest
from fastapi.testclient import TestClient

from backend.app.ai.anthropic_adapter import AnthropicAdapter
from backend.app.ai.anthropic_pricing import estimate_cost_usd as estimate_claude_cost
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


PASSWORD = "Phase3D-Test-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)
CLAUDE_MODEL = "claude-sonnet-5-5"
CLAUDE_ALT = "claude-opus-5-5"
CLAUDE_HAIKU = "claude-haiku-5-5"
SECRET = "sk-ant-phase3d-test-credential-0123456789"
SECRET_TWO = "sk-ant-phase3d-replacement-credential-9876543210"


class FakeUsage:
    def __init__(
        self,
        *,
        input_tokens=None,
        output_tokens=None,
        cache_creation=None,
        cache_read=None,
        thinking=None,
    ):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_creation_input_tokens = cache_creation
        self.cache_read_input_tokens = cache_read
        self.output_tokens_details = (
            SimpleNamespace(thinking_tokens=thinking)
            if thinking is not None
            else None
        )
        self.service_tier = "standard"
        self.speed = "standard"
        self.inference_geo = "global"
        self.cache_creation = (
            SimpleNamespace(
                ephemeral_5m_input_tokens=cache_creation or 0,
                ephemeral_1h_input_tokens=0,
            )
            if cache_creation is not None
            else None
        )

    def model_dump(self, exclude_none=True):
        data = {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "output_tokens_details": (
                {"thinking_tokens": self.output_tokens_details.thinking_tokens}
                if self.output_tokens_details
                else None
            ),
            "service_tier": self.service_tier,
            "speed": self.speed,
            "inference_geo": self.inference_geo,
        }
        return (
            {key: value for key, value in data.items() if value is not None}
            if exclude_none
            else data
        )


def _message(
    *,
    text="Claude draft response",
    stop_reason="end_turn",
    model=CLAUDE_MODEL,
    request_id="msg-phase3d-123",
    header_request_id="req-phase3d-123",
    usage=None,
    thinking_text="hidden reasoning",
):
    content = []
    if thinking_text is not None:
        content.append(
            SimpleNamespace(
                type="thinking",
                thinking=thinking_text,
                signature="sig_test",
            )
        )
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(
        id=request_id,
        _request_id=header_request_id,
        model=model,
        content=content,
        stop_reason=stop_reason,
        stop_sequence=None,
        stop_details=None,
        usage=usage,
        role="assistant",
        type="message",
    )


def _start_message(
    *,
    request_id="msg-stream-1",
    header_request_id="req-stream-1",
    usage=None,
):
    return _message(
        text=None,
        stop_reason=None,
        request_id=request_id,
        header_request_id=header_request_id,
        usage=usage,
        thinking_text=None,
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


class FakeMessages:
    def __init__(self, *, message=None, stream_events=None, error=None):
        self.message = message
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
        return self.message


class FakeAsyncMessages(FakeMessages):
    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if kwargs.get("stream"):
            self.stream = FakeAsyncStream(self.stream_events)
            return self.stream
        return self.message


class FakeClient:
    def __init__(self, *, message=None, stream_events=None, error=None):
        self.messages = FakeMessages(
            message=message,
            stream_events=stream_events,
            error=error,
        )
        self.closed = False

    def close(self):
        self.closed = True


class FakeAsyncClient:
    def __init__(self, *, message=None, stream_events=None, error=None):
        self.messages = FakeAsyncMessages(
            message=message,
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
    email = f"phase3d-owner-{suffix}@example.test"
    with SessionLocal() as db:
        owner = User(
            name=f"Phase3D Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase3D Workspace {suffix}",
            slug=f"phase3d-{suffix}",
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
    email = f"phase3d-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase3D {role} {suffix}",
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
        "/api/ai/providers/anthropic",
        json={
            "api_key": SECRET,
            "allowed_models": models or [CLAUDE_MODEL],
            "is_enabled": enabled,
        },
    )
    assert response.status_code == 200, response.text
    return response


def _install_clients(monkeypatch, fake_sync, fake_async=None):
    adapter = get_adapter("anthropic")
    monkeypatch.setattr(adapter, "client_factory", lambda credential: fake_sync)
    monkeypatch.setattr(
        adapter,
        "async_client_factory",
        lambda credential: fake_async or FakeAsyncClient(),
    )
    return adapter


def _request(**overrides):
    values = {
        "model": CLAUDE_MODEL,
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
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return httpx2.Response(status, request=request)


def _status_error(cls, status: int, body: dict):
    return cls(
        "simulated provider failure",
        response=_http_response(status),
        body=body,
    )


async def collect_async(adapter, request=None):
    return [
        event
        async for event in adapter.async_stream(request or _request(), SECRET)
    ]


def test_anthropic_catalog_uses_current_active_models():
    adapter = get_adapter("anthropic")
    model_ids = {model.model_id for model in adapter.models}
    assert model_ids == {
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    }
    assert adapter.recommended_default_model == CLAUDE_MODEL
    assert adapter.generation_available is True
    assert adapter.verification_available is True
    assert all(not model.is_preview for model in adapter.models)
    assert all(model.capabilities.reasoning for model in adapter.models)
    assert all(model.capabilities.streaming for model in adapter.models)
    assert all(model.capabilities.json_schema for model in adapter.models)
    assert all(model.capabilities.vision for model in adapter.models)
    assert "claude-sonnet-4-5-20250929" not in model_ids
    assert "claude-opus-4-5-20251101" not in model_ids
    assert "claude-mythos-preview" not in model_ids
    assert "claude-haiku-4-5-20251001" not in model_ids


def test_anthropic_sdk_clients_disable_automatic_retries():
    sync_client = AnthropicAdapter._make_client(SECRET)
    try:
        assert sync_client.max_retries == 0
        assert float(sync_client.timeout) == 120.0
    finally:
        sync_client.close()

    async_client = AnthropicAdapter._make_async_client(SECRET)
    try:
        assert async_client.max_retries == 0
        assert float(async_client.timeout) == 120.0
    finally:
        asyncio.run(async_client.close())


def test_anthropic_generate_uses_messages_api_and_extracts_usage():
    fake = FakeClient(
        message=_message(
            text="Hello from Claude",
            usage=FakeUsage(
                input_tokens=12,
                output_tokens=7,
                cache_creation=4,
                cache_read=3,
                thinking=2,
            ),
        )
    )
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
    response = adapter.generate(_request(), SECRET)

    assert response.content == "Hello from Claude"
    assert response.provider_key == "anthropic"
    assert response.model_id == CLAUDE_MODEL
    assert response.request_id == "req-phase3d-123"
    assert response.usage.input_tokens == 12
    assert response.usage.output_tokens == 7
    assert response.usage.cached_input_tokens == 3
    assert response.usage.cache_creation_input_tokens == 4
    assert response.usage.reasoning_tokens == 2
    assert response.usage.total_tokens == 26
    call = fake.messages.calls[0]
    assert call["model"] == CLAUDE_MODEL
    assert call["messages"] == [
        {"role": "user", "content": "Synthetic request text"}
    ]
    assert call["system"] == "System instructions"
    assert call["max_tokens"] == 100
    assert call["thinking"] == {"type": "adaptive", "display": "omitted"}
    assert call["output_config"] == {"effort": "low"}
    assert "tools" not in call
    assert "temperature" not in call
    assert "top_p" not in call
    assert "top_k" not in call
    assert fake.closed is True
    assert "hidden reasoning" not in response.content
    assert response.provider_metadata["message_id"] == "msg-phase3d-123"
    assert response.provider_metadata["api_request_id"] == "req-phase3d-123"


def test_anthropic_structured_output_uses_native_output_config():
    fake = FakeClient(
        message=_message(
            text='{"summary": "ok"}',
            usage=FakeUsage(input_tokens=10, output_tokens=5),
        )
    )
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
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
    output_config = fake.messages.calls[0]["output_config"]
    assert output_config["format"]["type"] == "json_schema"
    assert output_config["format"]["schema"]["required"] == ["summary"]
    assert output_config["effort"] == "low"


def test_anthropic_structured_output_rejects_unsupported_schemas_and_json_object():
    adapter = AnthropicAdapter(client_factory=lambda credential: FakeClient())
    unsupported_schemas = [
        {
            "type": "object",
            "properties": {"value": {"oneOf": [{"type": "string"}]}},
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {"value": {"type": "number", "minimum": 1}},
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "additionalProperties": True,
        },
        {
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["missing"],
            "additionalProperties": False,
        },
    ]
    for schema in unsupported_schemas:
        with pytest.raises(AIInvalidRequestError):
            adapter.generate(
                _request(response_format="json_schema", json_schema=schema),
                SECRET,
            )
    with pytest.raises(AIInvalidRequestError):
        adapter.generate(_request(response_format="json_object"), SECRET)


def test_anthropic_structured_output_missing_required_field_is_malformed():
    fake = FakeClient(
        message=_message(
            text='{"wrong": "shape"}',
            usage=FakeUsage(input_tokens=4, output_tokens=2),
        )
    )
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
    with pytest.raises(AIProviderMalformedResponseError):
        adapter.generate(
            _request(
                response_format="json_schema",
                json_schema={
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                    "additionalProperties": False,
                },
            ),
            SECRET,
        )


def test_anthropic_streaming_hides_thinking_and_emits_usage():
    fake = FakeClient(
        stream_events=[
            _event(
                "message_start",
                message=_start_message(
                    usage=FakeUsage(
                        input_tokens=5,
                        output_tokens=1,
                        cache_creation=4,
                        cache_read=3,
                        thinking=0,
                    )
                ),
            ),
            _event(
                "content_block_start",
                index=0,
                content_block=SimpleNamespace(type="thinking", thinking=""),
            ),
            _event(
                "content_block_delta",
                index=0,
                delta=SimpleNamespace(
                    type="thinking_delta",
                    thinking="hidden reasoning",
                ),
            ),
            _event(
                "content_block_start",
                index=1,
                content_block=SimpleNamespace(type="text", text=""),
            ),
            _event(
                "content_block_delta",
                index=1,
                delta=SimpleNamespace(type="text_delta", text="Hello "),
            ),
            _event(
                "content_block_delta",
                index=1,
                delta=SimpleNamespace(type="text_delta", text="Claude"),
            ),
            _event(
                "message_delta",
                delta=SimpleNamespace(stop_reason="end_turn"),
                usage=FakeUsage(
                    input_tokens=5,
                    output_tokens=2,
                    cache_creation=4,
                    cache_read=3,
                    thinking=1,
                ),
            ),
            _event("message_stop"),
        ]
    )
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)

    events = list(adapter.stream(_request(), SECRET))
    types = [event.type for event in events]
    assert types == ["start", "delta", "delta", "usage", "done"]
    assert "hidden reasoning" not in "".join(event.delta for event in events)
    assert events[1].delta == "Hello "
    assert events[2].delta == "Claude"
    assert events[3].usage.total_tokens == 14
    assert events[3].usage.cache_creation_input_tokens == 4
    assert events[3].usage.cached_input_tokens == 3
    assert events[3].usage.reasoning_tokens == 1
    assert events[4].request_id == "req-stream-1"
    assert fake.closed is True
    assert fake.messages.stream.closed is True

    fake_async = FakeAsyncClient(
        stream_events=[
            _event(
                "message_start",
                message=_start_message(),
            ),
            _event(
                "content_block_delta",
                index=0,
                delta=SimpleNamespace(type="text_delta", text="Async "),
            ),
            _event(
                "content_block_delta",
                index=0,
                delta=SimpleNamespace(type="text_delta", text="Claude"),
            ),
            _event(
                "message_delta",
                delta=SimpleNamespace(stop_reason="end_turn"),
                usage=FakeUsage(input_tokens=4, output_tokens=2),
            ),
            _event("message_stop"),
        ]
    )
    adapter_async = AnthropicAdapter(
        async_client_factory=lambda credential: fake_async
    )
    async_events = asyncio.run(collect_async(adapter_async))
    assert [event.type for event in async_events] == [
        "start",
        "delta",
        "delta",
        "usage",
        "done",
    ]
    assert fake_async.closed is True
    assert fake_async.messages.stream.closed is True


def test_anthropic_missing_usage_metadata_stays_unknown():
    fake = FakeClient(
        message=_message(text="No usage returned", usage=None)
    )
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
    response = adapter.generate(_request(), SECRET)
    assert response.content == "No usage returned"
    assert response.usage.input_tokens is None
    assert response.usage.output_tokens is None
    assert response.usage.cached_input_tokens is None
    assert response.usage.cache_creation_input_tokens is None
    assert response.usage.reasoning_tokens is None
    assert response.usage.total_tokens is None
    assert response.usage.provider_usage == {}


def test_anthropic_streaming_interruptions_and_refusal_are_normalized():
    interrupted = AnthropicAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event("message_start", message=_start_message()),
                _event(
                    "content_block_delta",
                    index=0,
                    delta=SimpleNamespace(type="text_delta", text="partial"),
                ),
            ]
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        asyncio.run(collect_async(interrupted))

    missing_stop_reason = AnthropicAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event("message_start", message=_start_message()),
                _event(
                    "content_block_delta",
                    index=0,
                    delta=SimpleNamespace(type="text_delta", text="partial"),
                ),
                _event("message_stop"),
            ]
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        asyncio.run(collect_async(missing_stop_reason))

    stream_error = AnthropicAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event("message_start", message=_start_message()),
                _event(
                    "error",
                    error=SimpleNamespace(
                        type="overloaded_error",
                        message="busy",
                    ),
                ),
            ]
        )
    )
    with pytest.raises(AIProviderUnavailableError):
        asyncio.run(collect_async(stream_error))

    refusal = AnthropicAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event("message_start", message=_start_message()),
                _event(
                    "message_delta",
                    delta=SimpleNamespace(stop_reason="refusal"),
                    usage=FakeUsage(input_tokens=2, output_tokens=1),
                ),
                _event("message_stop"),
            ]
        )
    )
    with pytest.raises(AIContentPolicyError):
        asyncio.run(collect_async(refusal))

    max_tokens = AnthropicAdapter(
        async_client_factory=lambda credential: FakeAsyncClient(
            stream_events=[
                _event("message_start", message=_start_message()),
                _event(
                    "content_block_delta",
                    index=0,
                    delta=SimpleNamespace(type="text_delta", text="partial"),
                ),
                _event(
                    "message_delta",
                    delta=SimpleNamespace(stop_reason="max_tokens"),
                    usage=FakeUsage(input_tokens=2, output_tokens=100),
                ),
                _event("message_stop"),
            ]
        )
    )
    with pytest.raises(AIContextLengthError):
        asyncio.run(collect_async(max_tokens))


@pytest.mark.parametrize(
    "error,expected",
    [
        (
            _status_error(
                anthropic_sdk.AuthenticationError,
                401,
                {"error": {"type": "authentication_error", "message": "bad key"}},
            ),
            AIAuthenticationError,
        ),
        (
            _status_error(
                anthropic_sdk.PermissionDeniedError,
                403,
                {"error": {"type": "permission_error", "message": "denied"}},
            ),
            AIPermissionDeniedError,
        ),
        (
            _status_error(
                anthropic_sdk.NotFoundError,
                404,
                {"error": {"type": "not_found_error", "message": "missing"}},
            ),
            AIModelUnavailableError,
        ),
        (
            _status_error(
                anthropic_sdk.RateLimitError,
                429,
                {"error": {"type": "rate_limit_error", "message": "slow"}},
            ),
            AIRateLimitError,
        ),
        (
            _status_error(
                anthropic_sdk.EnforcedSpendLimitReachedError,
                429,
                {
                    "error": {
                        "type": "rate_limit_error",
                        "message": "limit",
                        "details": {"error_code": "enforced_spend_limit_reached"},
                    }
                },
            ),
            AIQuotaExceededError,
        ),
        (
            _status_error(
                anthropic_sdk.APIStatusError,
                402,
                {
                    "error": {
                        "type": "billing_error",
                        "message": "billing",
                        "details": {
                            "error_code": "linked_organization_spend_limit_reached"
                        },
                    }
                },
            ),
            AIBillingRestrictionError,
        ),
        (
            _status_error(
                anthropic_sdk.ContentTooLargeError,
                413,
                {"error": {"type": "request_too_large", "message": "large"}},
            ),
            AIContextLengthError,
        ),
        (
            _status_error(
                anthropic_sdk.BadRequestError,
                400,
                {
                    "error": {
                        "type": "invalid_request_error",
                        "message": "prompt is too long",
                    }
                },
            ),
            AIContextLengthError,
        ),
        (
            _status_error(
                anthropic_sdk.BadRequestError,
                400,
                {
                    "error": {
                        "type": "invalid_request_error",
                        "message": "Schema is too complex for compilation",
                    }
                },
            ),
            AIInvalidRequestError,
        ),
        (
            _status_error(
                anthropic_sdk.InternalServerError,
                500,
                {"error": {"type": "api_error", "message": "down"}},
            ),
            AIProviderUnavailableError,
        ),
        (
            _status_error(
                anthropic_sdk.GatewayTimeoutError,
                504,
                {"error": {"type": "timeout_error", "message": "timeout"}},
            ),
            AITimeoutError,
        ),
        (
            _status_error(
                anthropic_sdk.OverloadedError,
                529,
                {"error": {"type": "overloaded_error", "message": "busy"}},
            ),
            AIProviderUnavailableError,
        ),
        (
            anthropic_sdk.APITimeoutError(
                request=httpx2.Request(
                    "POST", "https://api.anthropic.com/v1/messages"
                )
            ),
            AITimeoutError,
        ),
        (
            anthropic_sdk.APIConnectionError(
                request=httpx2.Request(
                    "POST", "https://api.anthropic.com/v1/messages"
                )
            ),
            AIProviderUnavailableError,
        ),
        (
            anthropic_sdk.APIResponseValidationError(
                response=_http_response(200),
                body={"unexpected": True},
            ),
            AIProviderMalformedResponseError,
        ),
        (asyncio.TimeoutError(), AITimeoutError),
    ],
)
def test_anthropic_errors_are_normalized(error, expected):
    adapter = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(error=error)
    )
    with pytest.raises(AIProviderError) as exc:
        adapter.generate(_request(), SECRET)
    assert isinstance(exc.value, expected)
    assert SECRET not in str(exc.value)


def test_anthropic_refusal_max_tokens_and_malformed_messages():
    refusal = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(
            message=_message(text=None, stop_reason="refusal")
        )
    )
    with pytest.raises(AIContentPolicyError):
        refusal.generate(_request(), SECRET)

    max_tokens = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(
            message=_message(
                text="partial",
                stop_reason="max_tokens",
                usage=FakeUsage(input_tokens=2, output_tokens=100),
            )
        )
    )
    with pytest.raises(AIContextLengthError):
        max_tokens.generate(_request(), SECRET)

    malformed = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(
            message=_message(text="", stop_reason="end_turn")
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        malformed.generate(_request(), SECRET)

    no_stop = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(
            message=_message(text="text", stop_reason=None)
        )
    )
    with pytest.raises(AIProviderMalformedResponseError):
        no_stop.generate(_request(), SECRET)


def test_anthropic_accepts_optional_provider_workspace_id():
    fake = FakeClient(message=_message(text="workspace-scoped response"))
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
    request = _request(metadata={"provider_workspace_id": "wrkspc_phase3d"})
    response = adapter.generate(request, SECRET)
    assert response.content == "workspace-scoped response"
    assert fake.messages.calls[0]["workspace_id"] == "wrkspc_phase3d"


def test_anthropic_tool_use_blocks_are_normalized():
    message = _message(text="", stop_reason="tool_use")
    message.content = [
        SimpleNamespace(
            type="tool_use",
            id="tool-claude-1",
            name="search_leads",
            input={"query": "Acme"},
        )
    ]
    adapter = AnthropicAdapter(
        client_factory=lambda credential: FakeClient(message=message)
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
    assert response.tool_calls[0].call_id == "tool-claude-1"


def test_anthropic_supports_tools_and_rejects_multi_turn_requests():
    fake = FakeClient(message=_message(text="tool-capable response"))
    adapter = AnthropicAdapter(client_factory=lambda credential: fake)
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
    call = fake.messages.calls[0]
    assert call["tools"][0]["name"] == "search_leads"
    assert call["tools"][0]["input_schema"]["required"] == ["query"]

    with pytest.raises(AIInvalidRequestError):
        adapter.generate(_request(tools=[{"description": "missing name"}]), SECRET)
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
        adapter.generate(_request(model="claude-deprecated-model"), SECRET)


def test_anthropic_verification_is_minimal_and_records_status(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        message=_message(
            text="OK",
            usage=FakeUsage(
                input_tokens=4,
                output_tokens=1,
                thinking=1,
            ),
            request_id="msg-verify-1",
            header_request_id="req-verify-1",
        )
    )
    _install_clients(monkeypatch, fake)
    response = client.post(
        f"/api/ai/providers/anthropic/verify?model={CLAUDE_MODEL}"
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "connected"
    assert body["verified"] is True
    assert body["model_id"] == CLAUDE_MODEL
    assert body["request_id"] == "req-verify-1"
    assert body["usage_recorded"] is True
    assert body["usage"]["reasoning_tokens"] == 1
    assert "incurred API usage charges" in body["message"]
    call = fake.messages.calls[0]
    assert call["messages"] == [
        {"role": "user", "content": "Reply with the single word OK."}
    ]
    assert call["max_tokens"] == 2048
    assert call["thinking"] == {"type": "adaptive", "display": "omitted"}
    assert call["output_config"] == {"effort": "low"}
    assert "tools" not in call
    assert "CRM" not in json.dumps(call["messages"])

    provider_list = client.get("/api/ai/providers").json()
    provider = next(
        item
        for item in provider_list["providers"]
        if item["provider_key"] == "anthropic"
    )
    assert provider["status"] == "connected"
    assert provider["generation_available"] is True
    assert provider["verification_status"] == "connected"
    assert provider["verification_model"] == CLAUDE_MODEL
    assert provider["verification_request_id"] == "req-verify-1"
    assert provider["verification_checked_at"] is not None

    with SessionLocal() as db:
        record = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace["workspace_id"],
                AIProviderCredential.provider_key == "anthropic",
            )
            .one()
        )
        assert record.verification_status == "connected"
        assert record.verification_request_id == "req-verify-1"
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
        assert usage.provider_request_id == "req-verify-1"
        audit_text = " ".join(
            event.metadata_json or ""
            for event in db.query(AuditEvent)
            .filter(AuditEvent.workspace_id == workspace["workspace_id"])
            .all()
        )
        assert SECRET not in audit_text
    assert SECRET not in response.text


def test_anthropic_verification_failure_is_recorded_without_secret(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    error = _status_error(
        anthropic_sdk.AuthenticationError,
        401,
        {"error": {"type": "authentication_error", "message": "bad key"}},
    )
    _install_clients(monkeypatch, FakeClient(error=error))
    response = client.post("/api/ai/providers/anthropic/verify")

    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "provider_authentication_failed"
    assert SECRET not in response.text
    provider_list = client.get("/api/ai/providers").json()
    provider = next(
        item
        for item in provider_list["providers"]
        if item["provider_key"] == "anthropic"
    )
    assert provider["status"] == "verification_failed"
    assert provider["verification_status"] == "failed"
    assert (
        provider["verification_error_code"]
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


def test_nova_anthropic_generation_uses_only_explicit_text(monkeypatch, caplog):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Claude CRM Only Company",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(company)
        db.flush()
        lead = Lead(
            workspace_id=workspace["workspace_id"],
            company_id=company.id,
            first_name="CLAUDE-CRMONLY",
            last_name="Hidden",
            full_name="CLAUDE-CRMONLY Hidden",
            designation="Producer",
            created_by_user_id=workspace["owner_id"],
            owner_id=workspace["owner_id"],
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    fake = FakeClient(
        message=_message(
            text="Claude synthetic draft",
            usage=FakeUsage(
                input_tokens=1_000,
                output_tokens=500,
                cache_creation=200,
                cache_read=100,
                thinking=50,
            ),
        )
    )
    _install_clients(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "relationships",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_MODEL,
            "prompt_action": "email_draft",
            "source_text": "Synthetic: Morgan is a producer at Example Studio.",
            "custom_message": "Write a short follow-up.",
            "entity_id": lead_id,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "provider"
    assert body["provider_key"] == "anthropic"
    assert body["model_id"] == CLAUDE_MODEL
    assert body["content"] == "Claude synthetic draft"
    assert body["usage_recorded"] is True
    assert body["metadata"]["data_scope"] == "explicit_request_only"
    call = fake.messages.calls[0]
    sent = json.dumps(call)
    assert "Morgan is a producer" in sent
    assert "CLAUDE-CRMONLY" not in sent
    assert "Hidden" not in sent
    assert call["max_tokens"] == 4_096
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
        assert usage.cache_creation_input_tokens == 200
        assert usage.cached_input_tokens == 100
        assert usage.reasoning_tokens == 50
        assert usage.total_tokens == 1_800
        assert usage.provider_request_id == "req-phase3d-123"
        expected = (
            1000 * 2.0
            + 100 * 0.10
            + 200 * 2.50
            + 500 * 10.0
        ) / 1_000_000
        assert usage.estimated_cost_usd == pytest.approx(expected)
        metadata = json.loads(usage.usage_metadata_json)
        assert metadata["pricing_catalog_version"] == "anthropic-pricing-2026-11-27"
        assert (
            metadata["provider_usage"]["cache_creation_input_tokens"] == 200
        )
    assert SECRET not in caplog.text
    assert "Morgan is a producer" not in caplog.text


def test_nova_anthropic_structured_output_request_uses_native_schema(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        message=_message(
            text='{"summary": "structured"}',
            usage=FakeUsage(input_tokens=10, output_tokens=5),
        )
    )
    _install_clients(monkeypatch, fake)
    response = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_MODEL,
            "custom_message": "Summarize the supplied text.",
            "response_format": "json_schema",
            "json_schema": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            },
        },
    )
    assert response.status_code == 200, response.text
    assert json.loads(response.json()["content"]) == {"summary": "structured"}
    call = fake.messages.calls[0]
    assert call["output_config"]["format"]["type"] == "json_schema"


def test_nova_anthropic_model_allowlist_and_no_provider_fallback(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client, models=[CLAUDE_MODEL])
    fake = FakeClient(message=_message(text="should not be used"))
    _install_clients(monkeypatch, fake)

    blocked = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_ALT,
            "custom_message": "Hello",
        },
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"]["code"] == "model_not_allowed"
    assert fake.messages.calls == []

    unsupported = client.post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": "claude-deprecated-model",
            "custom_message": "Hello",
        },
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["detail"]["code"] == "unsupported_model"
    assert fake.messages.calls == []

    other_workspace = _new_workspace()
    unconfigured = other_workspace["client"].post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_MODEL,
            "custom_message": "Hello",
        },
    )
    assert unconfigured.status_code == 409
    assert unconfigured.json()["detail"]["code"] == "provider_not_configured"
    assert "Template mode" not in unconfigured.text


def test_member_can_use_only_approved_anthropic_models(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client, models=[CLAUDE_MODEL])
    member = _add_member(workspace["workspace_id"], "Member")
    fake = FakeClient(message=_message(text="Member Claude draft"))
    _install_clients(monkeypatch, fake)

    assert member["client"].get("/api/ai/providers").status_code == 200
    assert member["client"].put(
        "/api/ai/providers/anthropic",
        json={"allowed_models": [CLAUDE_MODEL]},
    ).status_code == 403
    assert member["client"].post(
        "/api/ai/providers/anthropic/verify"
    ).status_code == 403

    allowed = member["client"].post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_MODEL,
            "custom_message": "Synthetic member request.",
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["content"] == "Member Claude draft"

    blocked = member["client"].post(
        "/api/ai/chat",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_ALT,
            "custom_message": "Synthetic member request.",
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "model_not_allowed"


def test_anthropic_streaming_route_emits_sse_and_records_usage(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake_async = FakeAsyncClient(
        stream_events=[
            _event(
                "message_start",
                message=_start_message(
                    usage=FakeUsage(
                        input_tokens=6,
                        output_tokens=1,
                        cache_creation=4,
                        cache_read=3,
                    )
                ),
            ),
            _event(
                "content_block_delta",
                index=0,
                delta=SimpleNamespace(
                    type="thinking_delta",
                    thinking="hidden reasoning",
                ),
            ),
            _event(
                "content_block_delta",
                index=1,
                delta=SimpleNamespace(type="text_delta", text="Streamed "),
            ),
            _event(
                "content_block_delta",
                index=1,
                delta=SimpleNamespace(type="text_delta", text="Claude draft"),
            ),
            _event(
                "message_delta",
                delta=SimpleNamespace(stop_reason="end_turn"),
                usage=FakeUsage(
                    input_tokens=6,
                    output_tokens=3,
                    cache_creation=4,
                    cache_read=3,
                    thinking=2,
                ),
            ),
            _event("message_stop"),
        ]
    )
    _install_clients(monkeypatch, FakeClient(), fake_async)
    response = client.post(
        "/api/ai/chat/stream",
        json={
            "context_page": "mission_control",
            "mode": "provider",
            "provider": "anthropic",
            "model": CLAUDE_MODEL,
            "custom_message": "Stream a synthetic Claude draft.",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: delta" in body
    assert "Streamed " in body
    assert "Claude draft" in body
    assert "hidden reasoning" not in body
    assert "event: done" in body
    call = fake_async.messages.calls[0]
    assert "Stream a synthetic Claude draft." in json.dumps(call["messages"])
    assert call["max_tokens"] == 4_096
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
        assert usage.total_tokens == 16
        assert usage.cache_creation_input_tokens == 4
        assert usage.cached_input_tokens == 3
        assert usage.reasoning_tokens == 2
        assert usage.provider_request_id == "req-stream-1"


def test_anthropic_stream_cancellation_closes_upstream_and_records_cancelled():
    class BlockingAdapter:
        def __init__(self):
            self.closed = False

        async def async_stream(self, request, credential):
            try:
                yield SimpleNamespace(
                    type="start",
                    request_id="claude-cancel",
                    delta="",
                    usage=None,
                    error=None,
                )
                yield SimpleNamespace(
                    type="delta",
                    request_id="claude-cancel",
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
        "provider_key": "anthropic",
        "model_id": CLAUDE_MODEL,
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


def test_nova_anthropic_usage_persistence_failure_is_reported(monkeypatch):
    workspace = _new_workspace()
    client = workspace["client"]
    _configure(client)
    fake = FakeClient(
        message=_message(
            text="Draft survives Claude usage failure",
            usage=FakeUsage(input_tokens=3, output_tokens=1),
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
                "provider": "anthropic",
                "model": CLAUDE_MODEL,
                "custom_message": "Synthetic request.",
            },
        )
    finally:
        nova_service.record_usage = original_record_usage

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"] == "Draft survives Claude usage failure"
    assert body["usage_recorded"] is False
    assert body["metadata"]["usage_recorded"] is False


def test_anthropic_pricing_is_versioned_and_handles_cache_and_haiku_tiers():
    at_november = datetime.date(2026, 11, 30)
    short = estimate_claude_cost(
        CLAUDE_MODEL,
        input_tokens=1_000,
        output_tokens=500,
        cached_input_tokens=100,
        cache_creation_input_tokens=200,
        at=at_november,
    )
    assert short["estimated_cost_usd"] == pytest.approx(0.00751)
    assert short["pricing_catalog_version"] == "anthropic-pricing-2026-11-27"
    haiku_short = estimate_claude_cost(
        CLAUDE_HAIKU,
        input_tokens=100_000,
        output_tokens=1_000,
        at=at_november,
    )
    assert haiku_short["estimated_cost_usd"] == pytest.approx(0.0105)
    haiku_long = estimate_claude_cost(
        CLAUDE_HAIKU,
        input_tokens=100_001,
        output_tokens=1_000,
        at=at_november,
    )
    assert haiku_long["estimated_cost_usd"] == pytest.approx(0.0525005)
    assert estimate_claude_cost(
        "claude-unknown",
        input_tokens=1,
        output_tokens=1,
        at=at_november,
    ) is None
    assert estimate_claude_cost(
        CLAUDE_MODEL,
        input_tokens=None,
        output_tokens=1,
        at=at_november,
    ) is None
    assert estimate_claude_cost(
        CLAUDE_MODEL,
        input_tokens=10,
        output_tokens=1,
        cache_creation_input_tokens=-1,
        at=at_november,
    ) is None


def test_anthropic_usage_unknown_tokens_and_cache_write_are_recorded():
    workspace = _new_workspace()
    with SessionLocal() as db:
        usage = record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="anthropic",
            model_id=CLAUDE_MODEL,
            input_tokens=None,
            output_tokens=None,
            cached_input_tokens=None,
            cache_creation_input_tokens=None,
            reasoning_tokens=None,
            status="failed",
            request_source="test",
        )
        assert usage.input_tokens is None
        assert usage.output_tokens is None
        assert usage.cached_input_tokens is None
        assert usage.cache_creation_input_tokens is None
        assert usage.reasoning_tokens is None
        assert usage.total_tokens is None
        assert usage.estimated_cost_usd is None

        recorded = record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="anthropic",
            model_id=CLAUDE_MODEL,
            input_tokens=10,
            output_tokens=2,
            cached_input_tokens=50,
            cache_creation_input_tokens=25,
            reasoning_tokens=1,
            total_tokens=87,
            request_source="test",
            commit=False,
        )
        assert recorded.cached_input_tokens == 50
        assert recorded.cache_creation_input_tokens == 25
        db.rollback()


def test_usage_summary_includes_anthropic_cache_write_totals():
    workspace = _new_workspace()
    with SessionLocal() as db:
        record_usage(
            db,
            workspace_id=workspace["workspace_id"],
            user_id=workspace["owner_id"],
            provider_key="anthropic",
            model_id=CLAUDE_MODEL,
            input_tokens=100,
            output_tokens=50,
            cached_input_tokens=20,
            cache_creation_input_tokens=10,
            reasoning_tokens=5,
            total_tokens=185,
            request_source="test",
        )
    summary = workspace["client"].get("/api/ai/usage")
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["totals"]["cache_creation_input_tokens"] == 10
    assert data["totals"]["cached_input_tokens"] == 20
    assert data["totals"]["reasoning_tokens"] == 5
    provider = next(
        item for item in data["providers"] if item["key"] == "anthropic"
    )
    assert provider["cache_creation_input_tokens"] == 10
    assert provider["reasoning_tokens"] == 5


def test_anthropic_cross_workspace_credentials_and_models_are_isolated():
    workspace_a = _new_workspace()
    workspace_b = _new_workspace()
    _configure(workspace_a["client"], models=[CLAUDE_MODEL])
    providers_b = workspace_b["client"].get("/api/ai/providers").json()
    anthropic_b = next(
        item
        for item in providers_b["providers"]
        if item["provider_key"] == "anthropic"
    )
    assert anthropic_b["status"] == "not_configured"
    assert anthropic_b["allowed_models"] == []

    _configure(workspace_b["client"], models=[CLAUDE_HAIKU])
    providers_a = workspace_a["client"].get("/api/ai/providers").json()
    anthropic_a = next(
        item
        for item in providers_a["providers"]
        if item["provider_key"] == "anthropic"
    )
    assert anthropic_a["allowed_models"] == [CLAUDE_MODEL]
    assert SECRET not in json.dumps(providers_a)

    with SessionLocal() as db:
        record_a = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace_a["workspace_id"],
                AIProviderCredential.provider_key == "anthropic",
            )
            .one()
        )
        record_b = (
            db.query(AIProviderCredential)
            .filter(
                AIProviderCredential.workspace_id == workspace_b["workspace_id"],
                AIProviderCredential.provider_key == "anthropic",
            )
            .one()
        )
        assert record_a.encrypted_secret != record_b.encrypted_secret
        assert record_a.allowed_models_json == json.dumps([CLAUDE_MODEL])
        assert record_b.allowed_models_json == json.dumps([CLAUDE_HAIKU])


def test_existing_gemini_and_openai_providers_remain_registered():
    gemini = get_adapter("gemini")
    openai = get_adapter("openai")
    assert gemini.generation_available is True
    assert gemini.verification_available is True
    assert gemini.recommended_default_model == "gemini-4-hydrogen"
    assert openai.generation_available is True
    assert openai.verification_available is True
    assert openai.recommended_default_model == "gpt-6.2-sol"
    assert "gemini-4-hydrogen" in {model.model_id for model in gemini.models}
    assert "gpt-6.2-sol" in {model.model_id for model in openai.models}
