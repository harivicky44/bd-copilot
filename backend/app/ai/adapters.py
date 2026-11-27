"""Common provider adapter contract for Nova.

Gemini, OpenAI and Anthropic implement generation, streaming and verification
through the same typed interface. Every adapter is registered centrally so route,
policy and UI code stay provider-neutral.
"""

from __future__ import annotations

import asyncio
import datetime
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any, Optional, Sequence

from google import genai
from google.genai import types as genai_types

from backend.app.ai.credentials import validate_secret_input
from backend.app.ai.errors import (
    AIAuthenticationError,
    AIContentPolicyError,
    AIContextLengthError,
    AIInvalidRequestError,
    AIModelUnavailableError,
    AIPermissionDeniedError,
    AIProviderAdapterNotImplementedError,
    AIProviderError,
    AIProviderMalformedResponseError,
    AIProviderUnavailableError,
    AIQuotaExceededError,
    AIRateLimitError,
    AITimeoutError,
    AIVerificationUnavailableError,
)
from backend.app.ai.types import (
    AIMessage,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    AIModelCapabilities,
    AIModelDescriptor,
    AIProviderVerification,
    AIToolCall,
    AIUsage,
    ProviderErrorInfo,
)

try:  # The SDK defaults to httpx2 in version 3, but retain compatibility.
    import httpx2 as _httpx
except ImportError:  # pragma: no cover - exercised by alternate SDK installs
    try:
        import httpx as _httpx
    except ImportError:  # pragma: no cover
        _httpx = None


class AIProviderAdapter:
    provider_key: str
    display_name: str
    description: str
    credential_format_hint: str = ""
    verification_available: bool = False
    generation_available: bool = False
    verification_note: str = (
        "Connection verification is unavailable until the corresponding provider "
        "adapter is implemented."
    )
    verification_success_message: str = ""
    recommended_default_model: Optional[str] = None
    models: Sequence[AIModelDescriptor] = ()

    def get_model(self, model_id: str) -> Optional[AIModelDescriptor]:
        for model in self.models:
            if model.model_id == model_id:
                return model
        return None

    def capabilities(self, model_id: str) -> Optional[AIModelCapabilities]:
        model = self.get_model(model_id)
        return model.capabilities if model else None

    def validate_credential(self, secret: str) -> str:
        return validate_secret_input(secret)

    def generate(self, request: AIRequest, credential: str) -> AIResponse:
        raise AIProviderAdapterNotImplementedError(
            f"{self.display_name} generation is not implemented.",
            provider_key=self.provider_key,
        )

    def stream(self, request: AIRequest, credential: str) -> Iterator[AIStreamEvent]:
        raise AIProviderAdapterNotImplementedError(
            f"{self.display_name} streaming is not implemented.",
            provider_key=self.provider_key,
        )

    def verify_connection(
        self,
        credential: str,
        model_id: Optional[str] = None,
        provider_workspace_id: Optional[str] = None,
    ) -> AIProviderVerification:
        raise AIVerificationUnavailableError(
            f"{self.display_name} connection verification is unavailable.",
            provider_key=self.provider_key,
        )


def model(
    *,
    provider_key: str,
    model_id: str,
    display_name: str,
    description: str,
    max_context_tokens: int,
    max_output_tokens: int,
    is_preview: bool = False,
    streaming: bool = True,
    tools: bool = True,
    json_schema: bool = True,
    vision: bool = True,
    reasoning: bool = False,
) -> AIModelDescriptor:
    return AIModelDescriptor(
        provider_key=provider_key,
        model_id=model_id,
        display_name=display_name,
        description=description,
        is_preview=is_preview,
        capabilities=AIModelCapabilities(
            streaming=streaming,
            tools=tools,
            json_schema=json_schema,
            vision=vision,
            reasoning=reasoning,
            max_context_tokens=max_context_tokens,
            max_output_tokens=max_output_tokens,
        ),
    )


class GeminiAdapter(AIProviderAdapter):
    provider_key = "gemini"
    display_name = "Google Gemini"
    description = "Google Gemini through the Interactions API. Cloud-hosted only."
    credential_format_hint = "Paste a Google AI Studio / Gemini API key."
    verification_available = True
    generation_available = True
    verification_note = (
        "Verification performs one minimal Gemini generation request. It may "
        "consume a small amount of API quota. No CRM data is sent."
    )
    verification_success_message = (
        "Gemini responded successfully to a minimal verification request. "
        "The request may have consumed a small amount of API quota."
    )
    recommended_default_model = "gemini-4-hydrogen"
    models = (
        model(
            provider_key=provider_key,
            model_id="gemini-4-hydrogen",
            display_name="Gemini 4 Hydrogen",
            description=(
                "Stable general-purpose Gemini 4 model for everyday drafting. "
                "Recommended initial default."
            ),
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-4-carbon",
            display_name="Gemini 4 Carbon",
            description="Stable frontier reasoning model for demanding work.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-4-argon",
            display_name="Gemini 4 Argon",
            description="Stable efficient Gemini 4 reasoning model.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-4-neon",
            display_name="Gemini 4 Neon",
            description="Stable frontier model for complex knowledge work.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.8-flash",
            display_name="Gemini 3.8 Flash",
            description="Stable Flash model for long-horizon agentic and enterprise work.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.6-flash",
            display_name="Gemini 3.6 Flash",
            description="Stable previous-generation Flash model for everyday tasks.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.5-flash-lite",
            display_name="Gemini 3.5 Flash-Lite",
            description="Stable cost-efficient model for high-volume tasks.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.1-flash-lite",
            display_name="Gemini 3.1 Flash-Lite",
            description="Stable low-latency model for lightweight tasks.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.1-pro-preview",
            display_name="Gemini 3.1 Pro (preview)",
            description="Preview reasoning model for demanding workflows.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
            is_preview=True,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3-flash-preview",
            display_name="Gemini 3 Flash (preview)",
            description="Preview Flash model with frontier-class performance.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
            is_preview=True,
        ),
    )

    def __init__(self, client_factory=None):
        self.client_factory = client_factory or self._make_client

    @staticmethod
    def _make_client(credential: str):
        return genai.Client(
            api_key=credential,
            http_options=genai_types.HttpOptions(
                api_version="v1",
                timeout=60_000,
                retry_options=genai_types.HttpRetryOptions(attempts=1),
            ),
        )

    def _model_or_error(self, model_id: str) -> AIModelDescriptor:
        selected = self.get_model(model_id)
        if selected is None:
            raise AIModelUnavailableError(
                "The selected Gemini model is not in the Phase 3B catalog.",
                provider_key=self.provider_key,
            )
        return selected

    def _build_params(self, request: AIRequest) -> dict[str, Any]:
        selected = self._model_or_error(request.model)
        system_parts = [
            message.content
            for message in request.messages
            if message.role.value == "system" and message.content.strip()
        ]
        user_messages = [
            message
            for message in request.messages
            if message.role.value != "system"
        ]
        if len(user_messages) != 1 or user_messages[0].role.value != "user":
            raise AIInvalidRequestError(
                "Phase 3B Gemini requests support a single user turn.",
                provider_key=self.provider_key,
            )
        content = user_messages[0].content.strip()
        if not content:
            raise AIInvalidRequestError(
                "The Gemini generation request was empty.",
                provider_key=self.provider_key,
            )

        params: dict[str, Any] = {
            "model": selected.model_id,
            "input": content,
            "store": False,
            "automatic_continuation": False,
        }
        if system_parts:
            params["system_instruction"] = "\n\n".join(system_parts)
        if request.tools:
            mapped_tools = []
            for tool in request.tools:
                name = tool.get("name") if isinstance(tool, dict) else None
                if not isinstance(name, str) or not name.strip():
                    raise AIInvalidRequestError(
                        "A Gemini tool definition is missing a valid name.",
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

        generation_config: dict[str, Any] = {}
        if request.max_output_tokens is not None:
            generation_config["max_output_tokens"] = min(
                int(request.max_output_tokens),
                selected.capabilities.max_output_tokens,
            )
        if request.thinking_level is not None:
            generation_config["thinking_level"] = request.thinking_level
        if generation_config:
            params["generation_config"] = generation_config

        if request.response_format == "json_schema":
            if not request.json_schema:
                raise AIInvalidRequestError(
                    "JSON schema output requires a schema.",
                    provider_key=self.provider_key,
                )
            params["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": request.json_schema,
            }
        elif request.response_format == "json_object":
            params["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
            }
        return params

    @staticmethod
    def _sdk_value(usage, name: str):
        return getattr(usage, name, None) if usage is not None else None

    def _usage_from_sdk(self, usage) -> AIUsage:
        provider_usage = {}
        if usage is not None:
            if hasattr(usage, "model_dump"):
                try:
                    provider_usage = usage.model_dump(exclude_none=True)
                except Exception:
                    provider_usage = {}
            elif isinstance(usage, dict):
                provider_usage = usage
        return AIUsage(
            input_tokens=self._sdk_value(usage, "total_input_tokens"),
            output_tokens=self._sdk_value(usage, "total_output_tokens"),
            cached_input_tokens=self._sdk_value(usage, "total_cached_tokens"),
            total_tokens=self._sdk_value(usage, "total_tokens"),
            provider_usage=provider_usage,
        )

    @staticmethod
    def _provider_error_code(payload: Any) -> tuple[Optional[str], Optional[int]]:
        if not isinstance(payload, dict):
            return None, None
        error = payload.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            if isinstance(code, str):
                return code, None
        return None, None

    @staticmethod
    def _error_for(
        status: Optional[int],
        provider_code: Optional[str],
        *,
        provider_key: str,
    ) -> AIProviderError:
        code = (provider_code or "").lower()
        if code in {"authentication", "unauthenticated", "invalid_api_key"} or status == 401:
            return AIAuthenticationError(
                "Gemini rejected the workspace credential. Check the API key.",
                provider_key=provider_key,
            )
        if code in {"permission_denied", "forbidden"} or status == 403:
            return AIPermissionDeniedError(
                "The Gemini project does not permit this request. Check key permissions and project status.",
                provider_key=provider_key,
            )
        if code in {"quota_exceeded", "payment_required"} or status == 402:
            return AIQuotaExceededError(
                "The Gemini API quota or prepaid balance is exhausted.",
                provider_key=provider_key,
            )
        if code in {"rate_limit_exceeded", "too_many_requests"} or status == 429:
            return AIRateLimitError(
                "Gemini rate limit reached. Wait before retrying.",
                provider_key=provider_key,
            )
        if code in {"model_not_found", "not_found"} or status == 404:
            return AIModelUnavailableError(
                "The selected Gemini model is unavailable for this project.",
                provider_key=provider_key,
            )
        if code in {"deadline_exceeded"} or status == 408 or status == 504:
            return AITimeoutError(
                "Gemini did not respond before the configured timeout.",
                provider_key=provider_key,
            )
        if code in {
            "safety",
            "recitation",
            "language",
            "prohibited_content",
            "spii",
            "blocklist",
            "content_blocked",
            "image_safety",
            "image_prohibited_content",
            "image_recitation",
            "image_other",
        }:
            return AIContentPolicyError(
                "Gemini refused the request under its safety or content policy.",
                provider_key=provider_key,
            )
        if code in {"invalid_request", "failed_precondition", "parameter_unknown", "out_of_range"} or status == 400:
            if "context" in code or "token" in code:
                return AIContextLengthError(
                    "The Gemini request exceeded the model context limit.",
                    provider_key=provider_key,
                )
            return AIInvalidRequestError(
                "Gemini rejected the request parameters.",
                provider_key=provider_key,
            )
        if code in {"service_unavailable", "api_error"} or (status or 0) >= 500:
            return AIProviderUnavailableError(
                "Gemini is temporarily unavailable. Retry later.",
                provider_key=provider_key,
            )
        return AIProviderUnavailableError(
            "The Gemini request failed safely.",
            provider_key=provider_key,
        )

    def _raise_normalized(self, exc: Exception) -> None:
        if isinstance(exc, AIProviderError):
            raise exc
        if isinstance(exc, genai.errors.APIError):
            payload = getattr(exc, "response_json", None) or getattr(
                exc, "details", None
            )
            provider_code, _ = self._provider_error_code(payload)
            raise self._error_for(
                int(getattr(exc, "code", 0) or 0),
                provider_code,
                provider_key=self.provider_key,
            ) from exc
        if _httpx is not None and isinstance(exc, _httpx.TimeoutException):
            raise AITimeoutError(
                "Gemini did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if _httpx is not None and isinstance(exc, _httpx.ConnectError):
            raise AIProviderUnavailableError(
                "Gemini could not be reached. Check connectivity and retry.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            raise AITimeoutError(
                "Gemini did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        raise AIProviderUnavailableError(
            "The Gemini request failed safely.",
            provider_key=self.provider_key,
        ) from exc

    def _response_from_interaction(
        self,
        interaction,
        request: AIRequest,
    ) -> AIResponse:
        status = getattr(interaction, "status", None)
        errors = getattr(interaction, "errors", None) or []
        first = errors[0] if errors else None
        if first is not None:
            code = getattr(first, "code", None)
            raise self._error_for(
                None,
                str(code) if code else None,
                provider_key=self.provider_key,
            )
        if status and status != "completed":
            raise self._error_for(
                None,
                str(status) if status else None,
                provider_key=self.provider_key,
            )
        content = getattr(interaction, "output_text", None)
        tool_calls: list[AIToolCall] = []
        for index, step in enumerate(getattr(interaction, "steps", None) or []):
            if getattr(step, "type", None) != "function_call":
                continue
            arguments = getattr(step, "arguments", {}) or {}
            if not isinstance(arguments, dict):
                raise AIProviderMalformedResponseError(
                    "Gemini returned malformed tool arguments.",
                    provider_key=self.provider_key,
                )
            name = getattr(step, "name", None)
            if not isinstance(name, str) or not name:
                raise AIProviderMalformedResponseError(
                    "Gemini returned a tool call without a name.",
                    provider_key=self.provider_key,
                )
            call_id = getattr(step, "id", None) or f"gemini-call-{index}"
            tool_calls.append(
                AIToolCall(
                    call_id=str(call_id),
                    name=name,
                    arguments=arguments,
                )
            )
        if not isinstance(content, str):
            content = ""
        if not content.strip() and not tool_calls:
            raise AIProviderMalformedResponseError(
                "Gemini returned no usable text.",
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
                    "Gemini returned malformed JSON.",
                    provider_key=self.provider_key,
                ) from exc
        usage = self._usage_from_sdk(getattr(interaction, "usage", None))
        return AIResponse(
            provider_key=self.provider_key,
            model_id=getattr(interaction, "model", None) or request.model,
            content=content,
            finish_reason=str(status or "completed"),
            usage=usage,
            request_id=getattr(interaction, "id", None),
            created_at=datetime.datetime.now(datetime.timezone.utc),
            provider_metadata={
                "status": status,
                "service_tier": getattr(interaction, "service_tier", None),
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
            aclose = getattr(getattr(client, "aio", None), "aclose", None)
            if callable(aclose):
                result = aclose()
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
            interaction = client.interactions.create(**params)
            return self._response_from_interaction(interaction, request)
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if client is not None:
                self._close_sync(client)

    def stream(self, request: AIRequest, credential: str) -> Iterator[AIStreamEvent]:
        self._model_or_error(request.model)
        if request.tools:
            raise AIInvalidRequestError(
                "Gemini streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        try:
            params = self._build_params(request)
            client = self.client_factory(credential)
            stream = client.interactions.create(**params, stream=True)
            for event in stream:
                event_type = getattr(event, "event_type", None)
                if event_type == "interaction.created":
                    interaction = getattr(event, "interaction", None)
                    yield AIStreamEvent(
                        type="start",
                        request_id=getattr(interaction, "id", None)
                        if interaction is not None
                        else None,
                    )
                elif event_type == "step.delta":
                    delta = getattr(event, "delta", None)
                    if getattr(delta, "type", None) == "text":
                        text = getattr(delta, "text", "")
                        if text:
                            yield AIStreamEvent(type="delta", delta=text)
                elif event_type == "interaction.completed":
                    interaction = getattr(event, "interaction", None)
                    status = getattr(interaction, "status", None)
                    errors = getattr(interaction, "errors", None) or []
                    first = errors[0] if errors else None
                    if first is not None:
                        raise self._error_for(
                            None,
                            getattr(first, "code", None),
                            provider_key=self.provider_key,
                        )
                    if status and status != "completed":
                        raise self._error_for(
                            None,
                            str(status),
                            provider_key=self.provider_key,
                        )
                    usage = self._usage_from_sdk(
                        getattr(interaction, "usage", None)
                    ) if interaction is not None else AIUsage()
                    request_id = (
                        getattr(interaction, "id", None) if interaction is not None else None
                    )
                    completed = True
                    yield AIStreamEvent(
                        type="usage",
                        usage=usage,
                        request_id=request_id,
                    )
                    yield AIStreamEvent(type="done", request_id=request_id)
                elif event_type == "error":
                    error = getattr(event, "error", None)
                    code = getattr(error, "code", None) if error is not None else None
                    normalized = self._error_for(
                        None,
                        str(code) if code else None,
                        provider_key=self.provider_key,
                    )
                    yield AIStreamEvent(
                        type="error",
                        error=ProviderErrorInfo(**normalized.to_dict()),
                    )
                    return
            if not completed:
                raise AIProviderMalformedResponseError(
                    "Gemini streaming ended without a completion event.",
                    provider_key=self.provider_key,
                )
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if stream is not None:
                close = getattr(stream, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass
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
                "Gemini streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        try:
            params = self._build_params(request)
            client = self.client_factory(credential)
            stream = await client.aio.interactions.create(**params, stream=True)
            async for event in stream:
                event_type = getattr(event, "event_type", None)
                if event_type == "interaction.created":
                    interaction = getattr(event, "interaction", None)
                    yield AIStreamEvent(
                        type="start",
                        request_id=getattr(interaction, "id", None)
                        if interaction is not None
                        else None,
                    )
                elif event_type == "step.delta":
                    delta = getattr(event, "delta", None)
                    if getattr(delta, "type", None) == "text":
                        text = getattr(delta, "text", "")
                        if text:
                            yield AIStreamEvent(type="delta", delta=text)
                elif event_type == "interaction.completed":
                    interaction = getattr(event, "interaction", None)
                    status = getattr(interaction, "status", None)
                    errors = getattr(interaction, "errors", None) or []
                    first = errors[0] if errors else None
                    if first is not None:
                        raise self._error_for(
                            None,
                            getattr(first, "code", None),
                            provider_key=self.provider_key,
                        )
                    if status and status != "completed":
                        raise self._error_for(
                            None,
                            str(status),
                            provider_key=self.provider_key,
                        )
                    usage = self._usage_from_sdk(
                        getattr(interaction, "usage", None)
                    ) if interaction is not None else AIUsage()
                    request_id = (
                        getattr(interaction, "id", None) if interaction is not None else None
                    )
                    completed = True
                    yield AIStreamEvent(
                        type="usage",
                        usage=usage,
                        request_id=request_id,
                    )
                    yield AIStreamEvent(type="done", request_id=request_id)
                elif event_type == "error":
                    error = getattr(event, "error", None)
                    code = getattr(error, "code", None) if error is not None else None
                    normalized = self._error_for(
                        None,
                        str(code) if code else None,
                        provider_key=self.provider_key,
                    )
                    yield AIStreamEvent(
                        type="error",
                        error=ProviderErrorInfo(**normalized.to_dict()),
                    )
                    return
            if not completed:
                raise AIProviderMalformedResponseError(
                    "Gemini streaming ended without a completion event.",
                    provider_key=self.provider_key,
                )
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if stream is not None:
                close = getattr(stream, "close", None)
                if callable(close):
                    try:
                        result = close()
                        if hasattr(result, "__await__"):
                            await result
                    except Exception:
                        pass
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
                "No Gemini verification model is configured.",
                provider_key=self.provider_key,
            )
        self._model_or_error(selected)
        response = self.generate(
            AIRequest(
                model=selected,
                messages=[
                    AIMessage(role="user", content="Reply with the single word OK.")
                ],
                max_output_tokens=8,
                thinking_level="minimal",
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
