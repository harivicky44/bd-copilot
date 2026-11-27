"""OpenAI Responses API adapter for the provider-neutral Nova contract.

Phase 3C uses the OpenAI Responses API only. The adapter sends a single explicit
user turn, disables response storage and SDK retries, and never executes tools.
It is intentionally stateless: no ``previous_response_id`` or conversation
state is used, so a later retry cannot silently continue a billed response.
"""

from __future__ import annotations

import asyncio
import datetime
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any, Optional

import openai as openai_sdk

from backend.app.ai.adapters import AIProviderAdapter, model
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
from backend.app.ai.types import (
    AIMessage,
    AIToolCall,
    AIProviderVerification,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    AIUsage,
)


OPENAI_REQUEST_TIMEOUT_SECONDS = 60.0
OPENAI_MAX_RETRIES = 0
OPENAI_VERIFICATION_MAX_OUTPUT_TOKENS = 256
OPENAI_VERIFICATION_PROMPT = "Reply with the single word OK."

_BILLING_CODES = {
    "billing_hard_limit_reached",
    "billing_not_active",
    "credit_balance_exhausted",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
}
_QUOTA_CODES = {"insufficient_quota", "quota_exceeded"}
_SAFETY_CODES = {
    "content_filter",
    "content_filter_finish_reason",
    "content_policy_violation",
    "moderation_blocked",
    "refusal",
    "safety",
    "safety_violation",
}
_CONTEXT_CODES = {
    "context_length_exceeded",
    "max_tokens_exceeded",
    "string_above_max_length",
    "too_many_tokens",
}
_TIMEOUT_CODES = {"deadline_exceeded", "timeout", "request_timeout"}


class OpenAIAdapter(AIProviderAdapter):
    provider_key = "openai"
    display_name = "OpenAI"
    description = "OpenAI through the Responses API. Cloud-hosted only."
    credential_format_hint = "Paste an OpenAI API key."
    verification_available = True
    generation_available = True
    recommended_default_model = "gpt-6.2-sol"
    verification_note = (
        "Verification performs one minimal OpenAI Responses request. It may incur "
        "API charges. store=false avoids application-state storage but does not "
        "guarantee zero retention; OpenAI abuse-monitoring logs may be retained for "
        "up to 30 days under the default project controls. No CRM data is sent."
    )
    verification_success_message = (
        "OpenAI responded successfully to a minimal verification request. "
        "The request may have incurred API usage charges."
    )
    models = (
        model(
            provider_key=provider_key,
            model_id="gpt-6.2-astra",
            display_name="GPT-6.2 Astra",
            description="Stable flagship model for demanding reasoning and agentic work.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6.2-sol",
            display_name="GPT-6.2 Sol",
            description="Stable general-purpose model for everyday professional work.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6.1-terra",
            display_name="GPT-6.1 Terra",
            description="Stable efficient model for writing and visual reasoning.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6-luna",
            display_name="GPT-6 Luna",
            description="Stable cost-efficient model for focused, high-volume work.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
    )

    def __init__(self, client_factory=None, async_client_factory=None):
        self.client_factory = client_factory or self._make_client
        self.async_client_factory = async_client_factory or self._make_async_client

    @staticmethod
    def _make_client(credential: str):
        return openai_sdk.OpenAI(
            api_key=credential,
            timeout=OPENAI_REQUEST_TIMEOUT_SECONDS,
            max_retries=OPENAI_MAX_RETRIES,
        )

    @staticmethod
    def _make_async_client(credential: str):
        return openai_sdk.AsyncOpenAI(
            api_key=credential,
            timeout=OPENAI_REQUEST_TIMEOUT_SECONDS,
            max_retries=OPENAI_MAX_RETRIES,
        )

    def _model_or_error(self, model_id: str):
        selected = self.get_model(model_id)
        if selected is None:
            raise AIModelUnavailableError(
                "The selected OpenAI model is not in the Phase 3C catalog.",
                provider_key=self.provider_key,
            )
        return selected

    @staticmethod
    def _reasoning_effort(level: Optional[str]) -> Optional[str]:
        return {
            "minimal": "minimal",
            "low": "low",
            "medium": "medium",
            "high": "high",
            "xhigh": "xhigh",
        }.get(level or "")

    def _build_params(self, request: AIRequest) -> dict[str, Any]:
        selected = self._model_or_error(request.model)
        system_parts = [
            message.content
            for message in request.messages
            if message.role.value == "system" and message.content.strip()
        ]
        user_messages = [
            message for message in request.messages if message.role.value != "system"
        ]
        if len(user_messages) != 1 or user_messages[0].role.value != "user":
            raise AIInvalidRequestError(
                "Phase 3C OpenAI requests support a single user turn.",
                provider_key=self.provider_key,
            )
        content = user_messages[0].content.strip()
        if not content:
            raise AIInvalidRequestError(
                "The OpenAI generation request was empty.",
                provider_key=self.provider_key,
            )
        params: dict[str, Any] = {
            "model": selected.model_id,
            "input": [{"role": "user", "content": content}],
            # Disable Responses application-state storage. This does not override
            # OpenAI's abuse-monitoring retention or a project's ZDR settings.
            "store": False,
        }
        if system_parts:
            params["instructions"] = "\n\n".join(system_parts)
        if request.tools:
            mapped_tools = []
            for tool in request.tools:
                name = tool.get("name") if isinstance(tool, dict) else None
                if not isinstance(name, str) or not name.strip():
                    raise AIInvalidRequestError(
                        "An OpenAI tool definition is missing a valid name.",
                        provider_key=self.provider_key,
                    )
                mapped_tools.append(
                    {
                        "type": "function",
                        "name": name,
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters")
                        or {"type": "object", "properties": {}},
                    }
                )
            params["tools"] = mapped_tools
        if request.max_output_tokens is not None:
            params["max_output_tokens"] = min(
                int(request.max_output_tokens),
                selected.capabilities.max_output_tokens,
            )
        effort = self._reasoning_effort(request.thinking_level)
        if effort:
            params["reasoning"] = {"effort": effort}
        if request.response_format == "json_schema":
            if not request.json_schema:
                raise AIInvalidRequestError(
                    "JSON schema output requires a schema.",
                    provider_key=self.provider_key,
                )
            params["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "nova_output",
                    "strict": True,
                    "schema": request.json_schema,
                }
            }
        elif request.response_format == "json_object":
            params["text"] = {"format": {"type": "json_object"}}
        return params

    @staticmethod
    def _usage_from_sdk(usage) -> AIUsage:
        provider_usage: dict[str, Any] = {}
        if usage is not None:
            if hasattr(usage, "model_dump"):
                try:
                    provider_usage = usage.model_dump(exclude_none=True)
                except Exception:
                    provider_usage = {}
            elif isinstance(usage, dict):
                provider_usage = usage
        input_details = getattr(usage, "input_tokens_details", None) if usage else None
        output_details = getattr(usage, "output_tokens_details", None) if usage else None
        return AIUsage(
            input_tokens=getattr(usage, "input_tokens", None) if usage else None,
            output_tokens=getattr(usage, "output_tokens", None) if usage else None,
            cached_input_tokens=(
                getattr(input_details, "cached_tokens", None)
                if input_details is not None
                else None
            ),
            reasoning_tokens=(
                getattr(output_details, "reasoning_tokens", None)
                if output_details is not None
                else None
            ),
            total_tokens=getattr(usage, "total_tokens", None) if usage else None,
            provider_usage=provider_usage,
        )

    @staticmethod
    def _refusal_text(response) -> Optional[str]:
        for item in getattr(response, "output", None) or []:
            for content in getattr(item, "content", None) or []:
                if getattr(content, "type", None) == "refusal":
                    refusal = getattr(content, "refusal", None)
                    if isinstance(refusal, str) and refusal.strip():
                        return refusal.strip()
        return None

    @staticmethod
    def _request_id(response) -> Optional[str]:
        response_id = getattr(response, "id", None)
        if isinstance(response_id, str) and response_id:
            return response_id
        header_id = getattr(response, "_request_id", None)
        if isinstance(header_id, str) and header_id:
            return header_id
        return None

    @staticmethod
    def _api_request_id(response) -> Optional[str]:
        header_id = getattr(response, "_request_id", None)
        return header_id if isinstance(header_id, str) and header_id else None

    @staticmethod
    def _error_payload(exc: Exception) -> tuple[Optional[str], Optional[str], Optional[int]]:
        body = getattr(exc, "body", None)
        error = body.get("error") if isinstance(body, dict) else body
        code = None
        error_type = None
        if isinstance(error, dict):
            if isinstance(error.get("code"), str):
                code = error["code"]
            if isinstance(error.get("type"), str):
                error_type = error["type"]
        direct_code = getattr(exc, "code", None)
        if code is None and isinstance(direct_code, str):
            code = direct_code
        status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        try:
            status = int(status) if status is not None else None
        except (TypeError, ValueError):
            status = None
        return code, error_type, status

    def _error_for(
        self,
        status: Optional[int],
        code: Optional[str],
        error_type: Optional[str] = None,
    ) -> AIProviderError:
        normalized_code = (code or "").lower()
        normalized_type = (error_type or "").lower()
        if (
            normalized_code in _BILLING_CODES
            or normalized_type in _BILLING_CODES
            or status == 402
        ):
            return AIBillingRestrictionError(
                "The OpenAI account has a billing or spend-limit restriction.",
                provider_key=self.provider_key,
            )
        if normalized_code in _QUOTA_CODES or normalized_type in _QUOTA_CODES:
            return AIQuotaExceededError(
                "The OpenAI account has exhausted its available quota or credits.",
                provider_key=self.provider_key,
            )
        if normalized_code in _SAFETY_CODES or normalized_type in _SAFETY_CODES:
            return AIContentPolicyError(
                "OpenAI refused the request under its safety or content policy.",
                provider_key=self.provider_key,
            )
        if status == 401:
            return AIAuthenticationError(
                "OpenAI rejected the workspace credential. Check the API key.",
                provider_key=self.provider_key,
            )
        if status == 403:
            return AIPermissionDeniedError(
                "The OpenAI project does not permit this request.",
                provider_key=self.provider_key,
            )
        if status == 404:
            return AIModelUnavailableError(
                "The selected OpenAI model is unavailable for this project.",
                provider_key=self.provider_key,
            )
        if normalized_code in _TIMEOUT_CODES or status in {408, 504}:
            return AITimeoutError(
                "OpenAI did not respond before the configured timeout.",
                provider_key=self.provider_key,
            )
        if status == 429:
            return AIRateLimitError(
                "OpenAI rate limit reached. Wait before retrying.",
                provider_key=self.provider_key,
            )
        if status == 400:
            if normalized_code in _CONTEXT_CODES:
                return AIContextLengthError(
                    "The OpenAI request exceeded the model context or output limit.",
                    provider_key=self.provider_key,
                )
            if "model" in normalized_code and "not" in normalized_code:
                return AIModelUnavailableError(
                    "The selected OpenAI model is unavailable for this project.",
                    provider_key=self.provider_key,
                )
            return AIInvalidRequestError(
                "OpenAI rejected the request parameters.",
                provider_key=self.provider_key,
            )
        if status == 409:
            return AIInvalidRequestError(
                "OpenAI rejected the request because of a conflicting state.",
                provider_key=self.provider_key,
            )
        if status is not None and status >= 500:
            return AIProviderUnavailableError(
                "OpenAI is temporarily unavailable. Retry later.",
                provider_key=self.provider_key,
            )
        if normalized_code in {"rate_limit_exceeded", "slow_down"}:
            return AIRateLimitError(
                "OpenAI rate limit reached. Wait before retrying.",
                provider_key=self.provider_key,
            )
        if normalized_code in {
            "invalid_request_error",
            "invalid_value",
            "unsupported_value",
        }:
            return AIInvalidRequestError(
                "OpenAI rejected the request parameters.",
                provider_key=self.provider_key,
            )
        return AIProviderUnavailableError(
            "The OpenAI request failed safely.",
            provider_key=self.provider_key,
        )

    def _raise_normalized(self, exc: Exception) -> None:
        if isinstance(exc, AIProviderError):
            raise exc
        if isinstance(exc, openai_sdk.APITimeoutError):
            raise AITimeoutError(
                "OpenAI did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.APIConnectionError):
            raise AIProviderUnavailableError(
                "OpenAI could not be reached. Check connectivity and retry.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.APIResponseValidationError):
            raise AIProviderMalformedResponseError(
                "OpenAI returned a malformed response.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.ContentFilterFinishReasonError):
            raise AIContentPolicyError(
                "OpenAI refused the request under its safety or content policy.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.LengthFinishReasonError):
            raise AIContextLengthError(
                "The OpenAI request exceeded the model output limit.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.AuthenticationError):
            raise self._error_for(401, None) from exc
        if isinstance(exc, openai_sdk.PermissionDeniedError):
            raise self._error_for(403, None) from exc
        if isinstance(exc, openai_sdk.NotFoundError):
            raise self._error_for(404, None) from exc
        if isinstance(exc, openai_sdk.RateLimitError):
            code, error_type, _ = self._error_payload(exc)
            raise self._error_for(429, code, error_type) from exc
        if isinstance(exc, openai_sdk.BadRequestError):
            code, error_type, _ = self._error_payload(exc)
            raise self._error_for(400, code, error_type) from exc
        if isinstance(exc, openai_sdk.InternalServerError):
            raise self._error_for(503, None) from exc
        if isinstance(exc, openai_sdk.APIStatusError):
            code, error_type, status = self._error_payload(exc)
            raise self._error_for(status, code, error_type) from exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            raise AITimeoutError(
                "OpenAI did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, openai_sdk.APIError):
            code, error_type, status = self._error_payload(exc)
            raise self._error_for(status, code, error_type) from exc
        raise AIProviderUnavailableError(
            "The OpenAI request failed safely.",
            provider_key=self.provider_key,
        ) from exc

    def _raise_response_error(self, response) -> None:
        error = getattr(response, "error", None)
        if error is not None:
            raise self._error_for(
                None,
                getattr(error, "code", None),
                getattr(error, "type", None),
            )
        status = getattr(response, "status", None)
        if status in {"failed", "cancelled"}:
            raise self._error_for(None, status, None)
        if status == "incomplete":
            reason = getattr(
                getattr(response, "incomplete_details", None), "reason", None
            )
            if reason in {"max_output_tokens", "max_tokens"}:
                raise AIContextLengthError(
                    "The OpenAI response reached the configured output limit.",
                    provider_key=self.provider_key,
                )
            if reason in {"content_filter", "safety"}:
                raise AIContentPolicyError(
                    "OpenAI refused the request under its safety or content policy.",
                    provider_key=self.provider_key,
                )
            raise AIProviderMalformedResponseError(
                "OpenAI returned an incomplete response.",
                provider_key=self.provider_key,
            )

    @staticmethod
    def _validate_structured_text(content: str, request: AIRequest) -> None:
        if request.response_format in {"json_object", "json_schema"}:
            try:
                json.loads(content)
            except (TypeError, ValueError) as exc:
                raise AIProviderMalformedResponseError(
                    "OpenAI returned malformed JSON.",
                    provider_key=OpenAIAdapter.provider_key,
                ) from exc

    def _completed_stream_text(
        self,
        response,
        request: AIRequest,
        streamed_text: str,
    ) -> Optional[str]:
        if streamed_text.strip():
            self._validate_structured_text(streamed_text, request)
            return None
        fallback = self._response_from_sdk(response, request)
        return fallback.content

    def _response_from_sdk(self, response, request: AIRequest) -> AIResponse:
        self._raise_response_error(response)
        content = getattr(response, "output_text", None)
        if not isinstance(content, str):
            content = ""
        tool_calls: list[AIToolCall] = []
        for index, item in enumerate(getattr(response, "output", None) or []):
            if getattr(item, "type", None) != "function_call":
                continue
            name = getattr(item, "name", None)
            if not isinstance(name, str) or not name:
                raise AIProviderMalformedResponseError(
                    "OpenAI returned a tool call without a name.",
                    provider_key=self.provider_key,
                )
            raw_arguments = getattr(item, "arguments", "{}")
            try:
                arguments = (
                    json.loads(raw_arguments)
                    if isinstance(raw_arguments, str)
                    else raw_arguments
                )
            except (TypeError, ValueError) as exc:
                raise AIProviderMalformedResponseError(
                    "OpenAI returned malformed tool arguments.",
                    provider_key=self.provider_key,
                ) from exc
            if not isinstance(arguments, dict):
                raise AIProviderMalformedResponseError(
                    "OpenAI returned malformed tool arguments.",
                    provider_key=self.provider_key,
                )
            call_id = (
                getattr(item, "call_id", None)
                or getattr(item, "id", None)
                or f"openai-call-{index}"
            )
            tool_calls.append(
                AIToolCall(
                    call_id=str(call_id),
                    name=name,
                    arguments=arguments,
                )
            )
        if not content.strip() and not tool_calls:
            if self._refusal_text(response):
                raise AIContentPolicyError(
                    "OpenAI refused the request under its safety or content policy.",
                    provider_key=self.provider_key,
                )
            raise AIProviderMalformedResponseError(
                "OpenAI returned no usable text.",
                provider_key=self.provider_key,
            )
        if (
            content.strip()
            and request.response_format in {"json_object", "json_schema"}
            and not tool_calls
        ):
            try:
                json.loads(content)
            except (TypeError, ValueError) as exc:
                raise AIProviderMalformedResponseError(
                    "OpenAI returned malformed JSON.",
                    provider_key=self.provider_key,
                ) from exc
        created_at = datetime.datetime.now(datetime.timezone.utc)
        created_raw = getattr(response, "created_at", None)
        if isinstance(created_raw, (int, float)):
            created_at = datetime.datetime.fromtimestamp(
                created_raw, tz=datetime.timezone.utc
            )
        status = getattr(response, "status", None)
        return AIResponse(
            provider_key=self.provider_key,
            model_id=getattr(response, "model", None) or request.model,
            content=content,
            finish_reason=status,
            usage=self._usage_from_sdk(getattr(response, "usage", None)),
            request_id=self._request_id(response),
            created_at=created_at,
            provider_metadata={
                "status": status,
                "service_tier": getattr(response, "service_tier", None),
                "incomplete_reason": getattr(
                    getattr(response, "incomplete_details", None), "reason", None
                ),
                "api_request_id": self._api_request_id(response),
            },
            tool_calls=tool_calls,
        )

    @staticmethod
    def _close_sync(client) -> None:
        try:
            close = getattr(client, "close", None)
            if callable(close):
                close()
        except Exception:
            pass

    @staticmethod
    async def _close_async(client) -> None:
        try:
            close = getattr(client, "close", None)
            if callable(close):
                result = close()
                if hasattr(result, "__await__"):
                    await result
        except Exception:
            pass

    @staticmethod
    def _close_stream(stream) -> None:
        try:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        except Exception:
            pass

    @staticmethod
    async def _close_async_stream(stream) -> None:
        try:
            close = getattr(stream, "close", None)
            if callable(close):
                result = close()
                if hasattr(result, "__await__"):
                    await result
        except Exception:
            pass

    def generate(self, request: AIRequest, credential: str) -> AIResponse:
        self._model_or_error(request.model)
        client = None
        try:
            params = self._build_params(request)
            client = self.client_factory(credential)
            response = client.responses.create(**params)
            return self._response_from_sdk(response, request)
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if client is not None:
                self._close_sync(client)

    def _stream_event(self, event, request_id: Optional[str]) -> Optional[AIStreamEvent]:
        event_type = getattr(event, "type", None)
        if event_type == "response.output_text.delta":
            delta = getattr(event, "delta", "")
            if delta:
                return AIStreamEvent(
                    type="delta",
                    delta=delta,
                    request_id=request_id,
                )
            return None
        if event_type == "response.refusal.done":
            raise AIContentPolicyError(
                "OpenAI refused the request under its safety or content policy.",
                provider_key=self.provider_key,
            )
        if event_type in {"response.incomplete", "response.failed"}:
            response = getattr(event, "response", None)
            if response is None:
                raise AIProviderMalformedResponseError(
                    "OpenAI streamed a terminal event without a response.",
                    provider_key=self.provider_key,
                )
            self._raise_response_error(response)
        if event_type == "error":
            raise self._error_for(
                None,
                getattr(event, "code", None),
                "error",
            )
        return None

    def stream(self, request: AIRequest, credential: str) -> Iterator[AIStreamEvent]:
        self._model_or_error(request.model)
        if request.tools:
            raise AIInvalidRequestError(
                "OpenAI streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        request_id = None
        streamed_parts: list[str] = []
        try:
            params = self._build_params(request)
            client = self.client_factory(credential)
            stream = client.responses.create(**params, stream=True)
            for event in stream:
                event_type = getattr(event, "type", None)
                if event_type == "response.created":
                    response = getattr(event, "response", None)
                    request_id = self._request_id(response)
                    yield AIStreamEvent(type="start", request_id=request_id)
                    continue
                if event_type == "response.completed":
                    response = getattr(event, "response", None)
                    self._raise_response_error(response)
                    request_id = self._request_id(response) or request_id
                    fallback = self._completed_stream_text(
                        response,
                        request,
                        "".join(streamed_parts),
                    )
                    if fallback is not None:
                        streamed_parts.append(fallback)
                        yield AIStreamEvent(
                            type="delta",
                            delta=fallback,
                            request_id=request_id,
                        )
                    usage = self._usage_from_sdk(getattr(response, "usage", None))
                    completed = True
                    yield AIStreamEvent(type="usage", usage=usage, request_id=request_id)
                    yield AIStreamEvent(type="done", request_id=request_id)
                    return
                stream_event = self._stream_event(event, request_id)
                if stream_event is not None:
                    if stream_event.type == "delta":
                        streamed_parts.append(stream_event.delta)
                    yield stream_event
            if not completed:
                raise AIProviderMalformedResponseError(
                    "OpenAI streaming ended without a completion event.",
                    provider_key=self.provider_key,
                )
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if stream is not None:
                self._close_stream(stream)
            if client is not None:
                self._close_sync(client)

    async def async_stream(
        self,
        request: AIRequest,
        credential: str,
    ) -> AsyncIterator[AIStreamEvent]:
        self._model_or_error(request.model)
        if request.tools:
            raise AIInvalidRequestError(
                "OpenAI streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        request_id = None
        streamed_parts: list[str] = []
        try:
            params = self._build_params(request)
            client = self.async_client_factory(credential)
            stream = await client.responses.create(**params, stream=True)
            async for event in stream:
                event_type = getattr(event, "type", None)
                if event_type == "response.created":
                    response = getattr(event, "response", None)
                    request_id = self._request_id(response)
                    yield AIStreamEvent(type="start", request_id=request_id)
                    continue
                if event_type == "response.completed":
                    response = getattr(event, "response", None)
                    self._raise_response_error(response)
                    request_id = self._request_id(response) or request_id
                    fallback = self._completed_stream_text(
                        response,
                        request,
                        "".join(streamed_parts),
                    )
                    if fallback is not None:
                        streamed_parts.append(fallback)
                        yield AIStreamEvent(
                            type="delta",
                            delta=fallback,
                            request_id=request_id,
                        )
                    usage = self._usage_from_sdk(getattr(response, "usage", None))
                    completed = True
                    yield AIStreamEvent(type="usage", usage=usage, request_id=request_id)
                    yield AIStreamEvent(type="done", request_id=request_id)
                    return
                stream_event = self._stream_event(event, request_id)
                if stream_event is not None:
                    if stream_event.type == "delta":
                        streamed_parts.append(stream_event.delta)
                    yield stream_event
            if not completed:
                raise AIProviderMalformedResponseError(
                    "OpenAI streaming ended without a completion event.",
                    provider_key=self.provider_key,
                )
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if stream is not None:
                await self._close_async_stream(stream)
            if client is not None:
                await self._close_async(client)

    def verify_connection(
        self,
        credential: str,
        model_id: Optional[str] = None,
        provider_workspace_id: Optional[str] = None,
    ) -> AIProviderVerification:
        selected = model_id or self.recommended_default_model
        if selected is None:
            raise AIModelUnavailableError(
                "No OpenAI verification model is configured.",
                provider_key=self.provider_key,
            )
        self._model_or_error(selected)
        response = self.generate(
            AIRequest(
                model=selected,
                messages=[
                    AIMessage(
                        role="user",
                        content=OPENAI_VERIFICATION_PROMPT,
                    )
                ],
                max_output_tokens=OPENAI_VERIFICATION_MAX_OUTPUT_TOKENS,
                thinking_level="minimal",
                response_format="text",
            ),
            credential,
        )
        return AIProviderVerification(
            provider_key=self.provider_key,
            model_id=selected,
            status="connected",
            request_id=response.request_id,
            usage=response.usage,
            checked_at=datetime.datetime.now(datetime.timezone.utc),
        )
