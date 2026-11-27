"""Anthropic Claude Messages API adapter.

Phase 3D uses the official Anthropic Python SDK and the Messages API. Nova
requests are stateless, single-turn requests with no tools, no CRM context and
no provider or model fallback. Thinking is requested with adaptive effort and
``display='omitted'``; thinking content is never surfaced to the user.
"""

from __future__ import annotations

import asyncio
import copy
import datetime
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any, Optional

import anthropic as anthropic_sdk

try:  # The SDK uses httpx2; retain compatibility for alternate installs.
    import httpx2 as _httpx2
except ImportError:  # pragma: no cover - exercised by alternate SDK installs
    _httpx2 = None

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


ANTHROPIC_REQUEST_TIMEOUT_SECONDS = 120.0
ANTHROPIC_MAX_RETRIES = 0
ANTHROPIC_DEFAULT_MAX_OUTPUT_TOKENS = 1024
ANTHROPIC_VERIFICATION_MAX_OUTPUT_TOKENS = 2048
ANTHROPIC_VERIFICATION_PROMPT = "Reply with the single word OK."

_QUOTA_CODES = {
    "contract_spend_limit_reached",
    "enforced_spend_limit_reached",
}
_BILLING_CODES = {"linked_organization_spend_limit_reached"}
_RATE_CODES = {"ramp_limit_exceeded"}
_CONTEXT_CODES = {"request_too_large", "too_many_tokens"}
_SUPPORTED_SCHEMA_TYPES = {
    "array",
    "boolean",
    "integer",
    "null",
    "number",
    "object",
    "string",
}
_SUPPORTED_STRING_FORMATS = {
    "date",
    "date-time",
    "duration",
    "email",
    "hostname",
    "ipv4",
    "ipv6",
    "time",
    "uri",
    "uuid",
}
_SUPPORTED_SCHEMA_KEYS = {
    "$defs",
    "$ref",
    "additionalProperties",
    "allOf",
    "anyOf",
    "const",
    "default",
    "definitions",
    "description",
    "enum",
    "format",
    "items",
    "minItems",
    "pattern",
    "properties",
    "required",
    "title",
    "type",
}


class AnthropicAdapter(AIProviderAdapter):
    provider_key = "anthropic"
    display_name = "Anthropic Claude"
    description = "Anthropic Claude through the Messages API. Cloud-hosted only."
    credential_format_hint = "Paste an Anthropic API key."
    verification_available = True
    generation_available = True
    recommended_default_model = "claude-sonnet-5-5"
    verification_note = (
        "Verification performs one minimal Claude Messages request. It may incur "
        "API charges. No CRM data is sent. Anthropic retention depends on the "
        "organisation's agreement; Claude Fable 5.2 requires 30-day retention, and "
        "zero data retention must not be assumed."
    )
    verification_success_message = (
        "Claude responded successfully to a minimal verification request. "
        "The request may have incurred API usage charges."
    )
    models = (
        model(
            provider_key=provider_key,
            model_id="claude-fable-5-2",
            display_name="Claude Fable 5.2",
            description=(
                "Premium frontier model for demanding analysis. Requires 30-day "
                "data retention under Anthropic's current policy."
            ),
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-opus-5-5",
            display_name="Claude Opus 5.5",
            description=(
                "Powerful model for complex business analysis and long-running "
                "knowledge work."
            ),
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-sonnet-5-5",
            display_name="Claude Sonnet 5.5",
            description=(
                "Recommended general-purpose Nova model with balanced speed, "
                "quality and cost."
            ),
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-haiku-5-5",
            display_name="Claude Haiku 5.5",
            description=(
                "Cost-efficient model for classification, extraction and concise "
                "summarization."
            ),
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
            reasoning=True,
        ),
    )

    def __init__(self, client_factory=None, async_client_factory=None):
        self.client_factory = client_factory or self._make_client
        self.async_client_factory = async_client_factory or self._make_async_client

    @staticmethod
    def _make_client(credential: str):
        return anthropic_sdk.Anthropic(
            api_key=credential,
            timeout=ANTHROPIC_REQUEST_TIMEOUT_SECONDS,
            max_retries=ANTHROPIC_MAX_RETRIES,
        )

    @staticmethod
    def _make_async_client(credential: str):
        return anthropic_sdk.AsyncAnthropic(
            api_key=credential,
            timeout=ANTHROPIC_REQUEST_TIMEOUT_SECONDS,
            max_retries=ANTHROPIC_MAX_RETRIES,
        )

    def _model_or_error(self, model_id: str):
        selected = self.get_model(model_id)
        if selected is None:
            raise AIModelUnavailableError(
                "The selected Claude model is not in the Phase 3D catalog.",
                provider_key=self.provider_key,
            )
        return selected

    @staticmethod
    def _effort(level: Optional[str]) -> Optional[str]:
        return {
            "minimal": "low",
            "low": "low",
            "medium": "medium",
            "high": "high",
            "xhigh": "xhigh",
        }.get(level or "")

    @staticmethod
    def _schema_error(message: str) -> AIInvalidRequestError:
        return AIInvalidRequestError(message, provider_key="anthropic")

    @staticmethod
    def _resolve_ref(root: dict, ref: str) -> dict:
        if not isinstance(ref, str) or not ref.startswith("#/"):
            raise AnthropicAdapter._schema_error(
                "Anthropic structured output requires local JSON schema references."
            )
        current: Any = root
        for part in ref[2:].split("/"):
            if not isinstance(current, dict) or part not in current:
                raise AnthropicAdapter._schema_error(
                    "The JSON schema contains an unresolved reference."
                )
            current = current[part]
        if not isinstance(current, dict):
            raise AnthropicAdapter._schema_error(
                "The JSON schema contains an invalid reference."
            )
        return current

    @classmethod
    def _validate_schema_node(
        cls,
        node: Any,
        *,
        root: dict,
        active_refs: tuple[str, ...] = (),
        path: str = "schema",
    ) -> None:
        if not isinstance(node, dict):
            raise cls._schema_error("Each JSON schema node must be an object.")
        unknown = set(node) - _SUPPORTED_SCHEMA_KEYS
        if unknown:
            raise cls._schema_error(
                "The JSON schema uses features not supported by Claude structured "
                "outputs."
            )
        if "$ref" in node:
            ref = node["$ref"]
            if ref in active_refs:
                raise cls._schema_error(
                    "Recursive JSON schema references are not supported."
                )
            target = cls._resolve_ref(root, ref)
            cls._validate_schema_node(
                target,
                root=root,
                active_refs=active_refs + (ref,),
                path=path,
            )
        schema_type = node.get("type")
        if isinstance(schema_type, list):
            if not schema_type or any(item not in _SUPPORTED_SCHEMA_TYPES for item in schema_type):
                raise cls._schema_error("The JSON schema contains an unsupported type.")
        elif schema_type is not None and schema_type not in _SUPPORTED_SCHEMA_TYPES:
            raise cls._schema_error("The JSON schema contains an unsupported type.")
        if "anyOf" in node:
            if any(
                key in node
                for key in (
                    "type",
                    "properties",
                    "required",
                    "additionalProperties",
                    "items",
                )
            ):
                raise cls._schema_error(
                    "Claude does not support anyOf alongside object or type keywords."
                )
            options = node["anyOf"]
            if not isinstance(options, list) or not options:
                raise cls._schema_error("anyOf must contain at least one schema.")
            for option in options:
                cls._validate_schema_node(
                    option,
                    root=root,
                    active_refs=active_refs,
                    path=path,
                )
        if "allOf" in node:
            options = node["allOf"]
            if not isinstance(options, list) or not options:
                raise cls._schema_error("allOf must contain at least one schema.")
            for option in options:
                cls._validate_schema_node(
                    option,
                    root=root,
                    active_refs=active_refs,
                    path=path,
                )
        properties = node.get("properties")
        if properties is not None:
            if not isinstance(properties, dict):
                raise cls._schema_error("properties must be an object.")
            for key, child in properties.items():
                if not isinstance(key, str):
                    raise cls._schema_error("Schema property names must be strings.")
                cls._validate_schema_node(
                    child,
                    root=root,
                    active_refs=active_refs,
                    path=f"{path}.{key}",
                )
        required = node.get("required")
        if required is not None:
            if not isinstance(required, list) or any(
                not isinstance(item, str) for item in required
            ):
                raise cls._schema_error("required must be a list of property names.")
            if isinstance(properties, dict):
                missing = [item for item in required if item not in properties]
                if missing:
                    raise cls._schema_error(
                        "required contains a property that is not defined."
                    )
        if "items" in node:
            cls._validate_schema_node(
                node["items"],
                root=root,
                active_refs=active_refs,
                path=f"{path}[]",
            )
        if "additionalProperties" in node and node["additionalProperties"] is not False:
            raise cls._schema_error(
                "additionalProperties must be false for Claude structured outputs."
            )
        if "minItems" in node and node["minItems"] not in (0, 1):
            raise cls._schema_error(
                "Claude structured outputs support minItems values 0 and 1 only."
            )
        for key in ("enum",):
            if key in node:
                values = node[key]
                if not isinstance(values, list) or any(
                    isinstance(value, (dict, list)) for value in values
                ):
                    raise cls._schema_error(
                        "Claude structured output enums must contain scalar values."
                    )
        if "const" in node and isinstance(node["const"], (dict, list)):
            raise cls._schema_error(
                "Claude structured output const values must be scalar."
            )
        if "format" in node and node["format"] not in _SUPPORTED_STRING_FORMATS:
            raise cls._schema_error(
                "The JSON schema uses an unsupported string format."
            )
        for key in ("$defs", "definitions"):
            if key not in node:
                continue
            definitions = node[key]
            if not isinstance(definitions, dict):
                raise cls._schema_error(f"{key} must be an object.")
            for child in definitions.values():
                cls._validate_schema_node(
                    child,
                    root=root,
                    active_refs=active_refs,
                    path=path,
                )

    @classmethod
    def _prepare_schema(cls, schema: Any) -> dict:
        if not isinstance(schema, dict):
            raise cls._schema_error("A JSON schema object is required.")
        normalized = copy.deepcopy(schema)
        cls._validate_schema_node(normalized, root=normalized)
        cls._fill_additional_properties(normalized)
        return normalized

    @classmethod
    def _fill_additional_properties(cls, node: Any) -> None:
        if not isinstance(node, dict):
            return
        if (
            node.get("type") == "object"
            or "properties" in node
            or "required" in node
        ):
            node.setdefault("additionalProperties", False)
        properties = node.get("properties")
        if isinstance(properties, dict):
            for child in properties.values():
                cls._fill_additional_properties(child)
        if isinstance(node.get("items"), dict):
            cls._fill_additional_properties(node["items"])
        for key in ("anyOf", "allOf"):
            if isinstance(node.get(key), list):
                for child in node[key]:
                    cls._fill_additional_properties(child)
        for key in ("$defs", "definitions"):
            if isinstance(node.get(key), dict):
                for child in node[key].values():
                    cls._fill_additional_properties(child)

    @classmethod
    def _validate_json_value(
        cls,
        value: Any,
        schema: Any,
        *,
        root: dict,
        active_refs: tuple[str, ...] = (),
    ) -> list[str]:
        if not isinstance(schema, dict):
            return ["schema is invalid"]
        if "$ref" in schema:
            ref = schema["$ref"]
            if ref in active_refs:
                return ["recursive reference"]
            return cls._validate_json_value(
                value,
                cls._resolve_ref(root, ref),
                root=root,
                active_refs=active_refs + (ref,),
            )
        if "anyOf" in schema:
            for option in schema.get("anyOf") or []:
                if not cls._validate_json_value(
                    value,
                    option,
                    root=root,
                    active_refs=active_refs,
                ):
                    break
            else:
                return ["value does not match anyOf"]
        if "allOf" in schema:
            errors: list[str] = []
            for option in schema.get("allOf") or []:
                errors.extend(
                    cls._validate_json_value(
                        value,
                        option,
                        root=root,
                        active_refs=active_refs,
                    )
                )
            if errors:
                return errors
        if "enum" in schema and value not in (schema.get("enum") or []):
            return ["value is not in enum"]
        if "const" in schema and value != schema["const"]:
            return ["value does not match const"]
        schema_type = schema.get("type")
        types = schema_type if isinstance(schema_type, list) else [schema_type]
        types = [item for item in types if item is not None]
        if types and not any(cls._matches_type(value, item) for item in types):
            return ["value has the wrong type"]
        if (
            "object" in types or "properties" in schema or "required" in schema
        ):
            if not isinstance(value, dict):
                return ["value must be an object"]
            properties = schema.get("properties") or {}
            for key in schema.get("required") or []:
                if key not in value:
                    return [f"missing required field: {key}"]
            if schema.get("additionalProperties") is False:
                extra = [key for key in value if key not in properties]
                if extra:
                    return ["unexpected field in object"]
            for key, child in properties.items():
                if key in value:
                    errors = cls._validate_json_value(
                        value[key],
                        child,
                        root=root,
                        active_refs=active_refs,
                    )
                    if errors:
                        return errors
        if "array" in types:
            if not isinstance(value, list):
                return ["value must be an array"]
            if "minItems" in schema and len(value) < schema["minItems"]:
                return ["array is shorter than minItems"]
            if isinstance(schema.get("items"), dict):
                for item in value:
                    errors = cls._validate_json_value(
                        item,
                        schema["items"],
                        root=root,
                        active_refs=active_refs,
                    )
                    if errors:
                        return errors
        return []

    @staticmethod
    def _matches_type(value: Any, schema_type: str) -> bool:
        if schema_type == "object":
            return isinstance(value, dict)
        if schema_type == "array":
            return isinstance(value, list)
        if schema_type == "string":
            return isinstance(value, str)
        if schema_type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if schema_type == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if schema_type == "boolean":
            return isinstance(value, bool)
        if schema_type == "null":
            return value is None
        return False

    def _validate_structured_content(
        self,
        content: str,
        request: AIRequest,
    ) -> None:
        if request.response_format != "json_schema":
            return
        schema = self._prepare_schema(request.json_schema)
        try:
            parsed = json.loads(content)
        except (TypeError, ValueError) as exc:
            raise AIProviderMalformedResponseError(
                "Claude returned malformed JSON.",
                provider_key=self.provider_key,
            ) from exc
        errors = self._validate_json_value(parsed, schema, root=schema)
        if errors:
            raise AIProviderMalformedResponseError(
                "Claude returned JSON that did not match the requested schema.",
                provider_key=self.provider_key,
            )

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
                "Phase 3D Claude requests support a single user turn.",
                provider_key=self.provider_key,
            )
        content = user_messages[0].content.strip()
        if not content:
            raise AIInvalidRequestError(
                "The Claude generation request was empty.",
                provider_key=self.provider_key,
            )
        if request.response_format == "json_object":
            raise AIInvalidRequestError(
                "Anthropic requires a JSON schema for structured output; "
                "json_object is not supported.",
                provider_key=self.provider_key,
            )
        max_tokens = (
            request.max_output_tokens
            or ANTHROPIC_DEFAULT_MAX_OUTPUT_TOKENS
        )
        max_tokens = min(int(max_tokens), selected.capabilities.max_output_tokens)
        params: dict[str, Any] = {
            "model": selected.model_id,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}],
            "thinking": {"type": "adaptive", "display": "omitted"},
        }
        if system_parts:
            params["system"] = "\n\n".join(system_parts)
        provider_workspace_id = request.metadata.get("provider_workspace_id")
        if isinstance(provider_workspace_id, str) and provider_workspace_id.strip():
            params["workspace_id"] = provider_workspace_id.strip()
        if request.tools:
            mapped_tools = []
            for tool in request.tools:
                name = tool.get("name") if isinstance(tool, dict) else None
                if not isinstance(name, str) or not name.strip():
                    raise AIInvalidRequestError(
                        "A Claude tool definition is missing a valid name.",
                        provider_key=self.provider_key,
                    )
                mapped_tools.append(
                    {
                        "name": name,
                        "description": tool.get("description", ""),
                        "input_schema": tool.get("parameters")
                        or {"type": "object", "properties": {}},
                    }
                )
            params["tools"] = mapped_tools
        effort = self._effort(request.thinking_level)
        output_config: dict[str, Any] = {}
        if effort:
            output_config["effort"] = effort
        if request.response_format == "json_schema":
            if not request.json_schema:
                raise AIInvalidRequestError(
                    "JSON schema output requires a schema.",
                    provider_key=self.provider_key,
                )
            output_config["format"] = {
                "type": "json_schema",
                "schema": self._prepare_schema(request.json_schema),
            }
        if output_config:
            params["output_config"] = output_config
        return params

    @staticmethod
    def _thinking_tokens(usage) -> Optional[int]:
        details = getattr(usage, "output_tokens_details", None)
        if details is None:
            return None
        return getattr(details, "thinking_tokens", None)

    @classmethod
    def _usage_from_sdk(cls, usage) -> AIUsage:
        provider_usage: dict[str, Any] = {}
        if usage is not None:
            if hasattr(usage, "model_dump"):
                try:
                    provider_usage = usage.model_dump(exclude_none=True)
                except Exception:
                    provider_usage = {}
            elif isinstance(usage, dict):
                provider_usage = usage
        input_tokens = getattr(usage, "input_tokens", None) if usage else None
        output_tokens = getattr(usage, "output_tokens", None) if usage else None
        cache_creation = (
            getattr(usage, "cache_creation_input_tokens", None) if usage else None
        )
        cache_read = getattr(usage, "cache_read_input_tokens", None) if usage else None
        reasoning_tokens = cls._thinking_tokens(usage) if usage else None
        total_tokens = None
        if input_tokens is not None and output_tokens is not None:
            total_tokens = (
                int(input_tokens)
                + int(output_tokens)
                + int(cache_creation or 0)
                + int(cache_read or 0)
            )
        return AIUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cache_read,
            cache_creation_input_tokens=cache_creation,
            reasoning_tokens=reasoning_tokens,
            total_tokens=total_tokens,
            provider_usage=provider_usage,
        )

    @staticmethod
    def _request_id(message) -> Optional[str]:
        header_id = getattr(message, "_request_id", None)
        if isinstance(header_id, str) and header_id:
            return header_id
        message_id = getattr(message, "id", None)
        if isinstance(message_id, str) and message_id:
            return message_id
        return None

    @staticmethod
    def _request_id_header(message) -> Optional[str]:
        value = getattr(message, "_request_id", None)
        return value if isinstance(value, str) and value else None

    @staticmethod
    def _merge_usage(state: dict[str, Any], usage) -> None:
        if usage is None:
            return
        for field in (
            "input_tokens",
            "output_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        ):
            value = getattr(usage, field, None)
            if value is not None:
                state[field] = value
        thinking = AnthropicAdapter._thinking_tokens(usage)
        if thinking is not None:
            state["reasoning_tokens"] = thinking
        if hasattr(usage, "model_dump"):
            try:
                raw = usage.model_dump(exclude_none=True)
            except Exception:
                raw = {}
            if raw:
                provider_usage = state.setdefault("provider_usage", {})
                provider_usage.update(raw)

    @staticmethod
    def _usage_from_state(state: dict[str, Any]) -> AIUsage:
        input_tokens = state.get("input_tokens")
        output_tokens = state.get("output_tokens")
        cache_creation = state.get("cache_creation_input_tokens")
        cache_read = state.get("cache_read_input_tokens")
        total_tokens = None
        if input_tokens is not None and output_tokens is not None:
            total_tokens = (
                int(input_tokens)
                + int(output_tokens)
                + int(cache_creation or 0)
                + int(cache_read or 0)
            )
        return AIUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cache_read,
            cache_creation_input_tokens=cache_creation,
            reasoning_tokens=state.get("reasoning_tokens"),
            total_tokens=total_tokens,
            provider_usage=state.get("provider_usage") or {},
        )

    @staticmethod
    def _text_from_message(message) -> str:
        parts: list[str] = []
        for block in getattr(message, "content", None) or []:
            if getattr(block, "type", None) == "text":
                text = getattr(block, "text", "")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)

    def _raise_stop_reason(
        self,
        stop_reason: Optional[str],
        *,
        has_tool_calls: bool = False,
    ) -> None:
        if stop_reason == "refusal":
            raise AIContentPolicyError(
                "Claude refused the request under its safety policy.",
                provider_key=self.provider_key,
            )
        if stop_reason in {"max_tokens", "model_context_window_exceeded"}:
            raise AIContextLengthError(
                "The Claude response reached the configured output or context limit.",
                provider_key=self.provider_key,
            )
        if stop_reason == "tool_use" and has_tool_calls:
            return
        if stop_reason in {"tool_use", "pause_turn"}:
            raise AIProviderMalformedResponseError(
                "Claude returned a response that requires unsupported tools or continuation.",
                provider_key=self.provider_key,
            )

    def _response_from_sdk(self, message, request: AIRequest) -> AIResponse:
        stop_reason = getattr(message, "stop_reason", None)
        tool_calls: list[AIToolCall] = []
        for index, block in enumerate(getattr(message, "content", None) or []):
            if getattr(block, "type", None) != "tool_use":
                continue
            name = getattr(block, "name", None)
            arguments = getattr(block, "input", {}) or {}
            if not isinstance(name, str) or not name:
                raise AIProviderMalformedResponseError(
                    "Claude returned a tool call without a name.",
                    provider_key=self.provider_key,
                )
            if not isinstance(arguments, dict):
                raise AIProviderMalformedResponseError(
                    "Claude returned malformed tool arguments.",
                    provider_key=self.provider_key,
                )
            call_id = getattr(block, "id", None) or f"claude-call-{index}"
            tool_calls.append(
                AIToolCall(
                    call_id=str(call_id),
                    name=name,
                    arguments=arguments,
                )
            )
        self._raise_stop_reason(stop_reason, has_tool_calls=bool(tool_calls))
        if stop_reason is None:
            raise AIProviderMalformedResponseError(
                "Claude returned a message without a stop reason.",
                provider_key=self.provider_key,
            )
        content = self._text_from_message(message)
        if not content.strip() and not tool_calls:
            raise AIProviderMalformedResponseError(
                "Claude returned no usable text.",
                provider_key=self.provider_key,
            )
        if tool_calls:
            # Tool calls are executed by the server; a second provider request
            # supplies the bounded results as data.
            pass
        else:
            self._validate_structured_content(content, request)
        usage = getattr(message, "usage", None)
        service_tier = getattr(usage, "service_tier", None) if usage else None
        speed = getattr(usage, "speed", None) if usage else None
        inference_geo = getattr(usage, "inference_geo", None) if usage else None
        return AIResponse(
            provider_key=self.provider_key,
            model_id=getattr(message, "model", None) or request.model,
            content=content,
            finish_reason=stop_reason,
            usage=self._usage_from_sdk(usage),
            request_id=self._request_id(message),
            created_at=datetime.datetime.now(datetime.timezone.utc),
            provider_metadata={
                "message_id": getattr(message, "id", None),
                "stop_reason": stop_reason,
                "service_tier": service_tier,
                "speed": speed,
                "inference_geo": inference_geo,
                "api_request_id": self._request_id_header(message),
            },
            tool_calls=tool_calls,
        )

    @staticmethod
    def _error_payload(
        exc: Exception,
    ) -> tuple[Optional[str], Optional[str], Optional[str], Optional[int]]:
        body = getattr(exc, "body", None)
        error_type = None
        code = None
        message = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                if isinstance(error.get("type"), str):
                    error_type = error["type"]
                if isinstance(error.get("message"), str):
                    message = error["message"]
                details = error.get("details")
                if isinstance(details, dict) and isinstance(
                    details.get("error_code"), str
                ):
                    code = details["error_code"]
        status = getattr(exc, "status_code", None)
        try:
            status = int(status) if status is not None else None
        except (TypeError, ValueError):
            status = None
        return error_type, code, message, status

    def _error_for(
        self,
        status: Optional[int],
        *,
        error_type: Optional[str] = None,
        code: Optional[str] = None,
        message: Optional[str] = None,
    ) -> AIProviderError:
        normalized_type = (error_type or "").lower()
        normalized_code = (code or "").lower()
        normalized_message = (message or "").lower()
        if status == 402 or normalized_code in _BILLING_CODES:
            return AIBillingRestrictionError(
                "The Anthropic account has a billing or spend-limit restriction.",
                provider_key=self.provider_key,
            )
        if normalized_code in _QUOTA_CODES:
            return AIQuotaExceededError(
                "The Anthropic account has reached its configured spend or usage limit.",
                provider_key=self.provider_key,
            )
        if normalized_type == "organization_on_hold" or normalized_code == "organization_on_hold":
            return AIPermissionDeniedError(
                "Anthropic has restricted this organisation. Contact Anthropic support.",
                provider_key=self.provider_key,
            )
        if normalized_type == "authentication_error":
            return AIAuthenticationError(
                "Anthropic rejected the workspace credential. Check the API key.",
                provider_key=self.provider_key,
            )
        if normalized_type == "permission_error":
            return AIPermissionDeniedError(
                "The Anthropic workspace does not permit this request.",
                provider_key=self.provider_key,
            )
        if normalized_type == "not_found_error":
            return AIModelUnavailableError(
                "The selected Claude model or resource is unavailable.",
                provider_key=self.provider_key,
            )
        if normalized_type == "rate_limit_error":
            return AIRateLimitError(
                "Claude rate limit or usage cap reached. Wait before retrying.",
                provider_key=self.provider_key,
            )
        if normalized_type == "timeout_error":
            return AITimeoutError(
                "Anthropic did not respond before the configured timeout.",
                provider_key=self.provider_key,
            )
        if normalized_type in {"api_error", "overloaded_error"}:
            return AIProviderUnavailableError(
                "Anthropic is temporarily unavailable. Retry later.",
                provider_key=self.provider_key,
            )
        if status == 401 or normalized_type == "authentication_error":
            return AIAuthenticationError(
                "Anthropic rejected the workspace credential. Check the API key.",
                provider_key=self.provider_key,
            )
        if status == 403 or normalized_type == "permission_error":
            return AIPermissionDeniedError(
                "The Anthropic workspace does not permit this request.",
                provider_key=self.provider_key,
            )
        if status == 404 or normalized_type == "not_found_error":
            return AIModelUnavailableError(
                "The selected Claude model or resource is unavailable.",
                provider_key=self.provider_key,
            )
        if status == 504 or normalized_type == "timeout_error":
            return AITimeoutError(
                "Anthropic did not respond before the configured timeout.",
                provider_key=self.provider_key,
            )
        if status == 429:
            if normalized_code in _RATE_CODES:
                return AIRateLimitError(
                    "Claude rate limit reached. Wait before retrying.",
                    provider_key=self.provider_key,
                )
            return AIRateLimitError(
                "Claude rate limit or usage cap reached. Wait before retrying.",
                provider_key=self.provider_key,
            )
        if status == 413 or normalized_code in _CONTEXT_CODES:
            return AIContextLengthError(
                "The Claude request exceeded the request or context limit.",
                provider_key=self.provider_key,
            )
        if status == 400:
            if normalized_type == "invalid_request_error" and (
                "context" in normalized_message
                or "too long" in normalized_message
                or "max_tokens" in normalized_message
                or "token" in normalized_message
            ):
                return AIContextLengthError(
                    "The Claude request exceeded the model context or output limit.",
                    provider_key=self.provider_key,
                )
            if "schema" in normalized_message or "json" in normalized_message:
                return AIInvalidRequestError(
                    "Anthropic rejected the JSON schema or request parameters.",
                    provider_key=self.provider_key,
                )
            return AIInvalidRequestError(
                "Anthropic rejected the request parameters.",
                provider_key=self.provider_key,
            )
        if status == 409:
            return AIInvalidRequestError(
                "Anthropic rejected the request because of a conflicting state.",
                provider_key=self.provider_key,
            )
        if status == 422:
            return AIInvalidRequestError(
                "Anthropic rejected the request parameters.",
                provider_key=self.provider_key,
            )
        if status is not None and status >= 500:
            return AIProviderUnavailableError(
                "Anthropic is temporarily unavailable. Retry later.",
                provider_key=self.provider_key,
            )
        return AIProviderUnavailableError(
            "The Claude request failed safely.",
            provider_key=self.provider_key,
        )

    @staticmethod
    def _stream_error_event(event) -> tuple[Optional[str], Optional[str], Optional[str]]:
        error = getattr(event, "error", event)
        error_type = getattr(error, "type", None)
        message = getattr(error, "message", None)
        code = None
        details = getattr(error, "details", None)
        if details is not None:
            code = getattr(details, "error_code", None)
        return (
            error_type if isinstance(error_type, str) else None,
            code if isinstance(code, str) else None,
            message if isinstance(message, str) else None,
        )

    def _raise_normalized(self, exc: Exception) -> None:
        if isinstance(exc, AIProviderError):
            raise exc
        if isinstance(exc, anthropic_sdk.APITimeoutError):
            raise AITimeoutError(
                "Anthropic did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.APIConnectionError):
            raise AIProviderUnavailableError(
                "Anthropic could not be reached. Check connectivity and retry.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.APIResponseValidationError):
            raise AIProviderMalformedResponseError(
                "Anthropic returned a malformed response.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.GatewayTimeoutError):
            raise AITimeoutError(
                "Anthropic did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.OverloadedError):
            raise AIProviderUnavailableError(
                "Anthropic is temporarily overloaded. Retry later.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(
            exc,
            (
                anthropic_sdk.EnforcedSpendLimitReachedError,
                anthropic_sdk.ContractSpendLimitReachedError,
            ),
        ):
            raise AIQuotaExceededError(
                "The Anthropic account has reached its configured spend or usage limit.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.ContentTooLargeError):
            raise AIContextLengthError(
                "The Claude request exceeded the request size limit.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.AuthenticationError):
            raise self._error_for(401, error_type="authentication_error") from exc
        if isinstance(exc, anthropic_sdk.PermissionDeniedError):
            raise self._error_for(403, error_type="permission_error") from exc
        if isinstance(exc, anthropic_sdk.NotFoundError):
            raise self._error_for(404, error_type="not_found_error") from exc
        if isinstance(exc, anthropic_sdk.RateLimitError):
            error_type, code, message, _ = self._error_payload(exc)
            raise self._error_for(
                429,
                error_type=error_type,
                code=code,
                message=message,
            ) from exc
        if isinstance(exc, anthropic_sdk.BadRequestError):
            error_type, code, message, _ = self._error_payload(exc)
            raise self._error_for(
                400,
                error_type=error_type,
                code=code,
                message=message,
            ) from exc
        if isinstance(exc, anthropic_sdk.ConflictError):
            raise self._error_for(409) from exc
        if isinstance(exc, anthropic_sdk.InternalServerError):
            raise self._error_for(503) from exc
        if isinstance(exc, anthropic_sdk.APIStatusError):
            error_type, code, message, status = self._error_payload(exc)
            raise self._error_for(
                status,
                error_type=error_type,
                code=code,
                message=message,
            ) from exc
        if _httpx2 is not None and isinstance(exc, _httpx2.TransportError):
            raise AIProviderUnavailableError(
                "The Claude stream was interrupted or could not be reached.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            raise AITimeoutError(
                "Anthropic did not respond before the configured timeout.",
                provider_key=self.provider_key,
            ) from exc
        if isinstance(exc, anthropic_sdk.APIError):
            error_type, code, message, status = self._error_payload(exc)
            raise self._error_for(
                status,
                error_type=error_type,
                code=code,
                message=message,
            ) from exc
        raise AIProviderUnavailableError(
            "The Claude request failed safely.",
            provider_key=self.provider_key,
        ) from exc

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
            message = client.messages.create(**params)
            return self._response_from_sdk(message, request)
        except AIProviderError:
            raise
        except Exception as exc:
            self._raise_normalized(exc)
        finally:
            if client is not None:
                self._close_sync(client)

    @staticmethod
    def _stream_delta(event) -> Optional[AIStreamEvent]:
        delta = getattr(event, "delta", None)
        if delta is None:
            return None
        if getattr(delta, "type", None) != "text_delta":
            return None
        text = getattr(delta, "text", "")
        if not text:
            return None
        return AIStreamEvent(type="delta", delta=text)

    def stream(self, request: AIRequest, credential: str) -> Iterator[AIStreamEvent]:
        self._model_or_error(request.model)
        if request.tools:
            raise AIInvalidRequestError(
                "Claude streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        request_id = None
        text_parts: list[str] = []
        usage_state: dict[str, Any] = {}
        stop_reason = None
        try:
            params = self._build_params(request)
            client = self.client_factory(credential)
            stream = client.messages.create(**params, stream=True)
            for event in stream:
                event_type = getattr(event, "type", None)
                if event_type == "message_start":
                    message = getattr(event, "message", None)
                    request_id = self._request_id(message)
                    self._merge_usage(
                        usage_state,
                        getattr(message, "usage", None),
                    )
                    yield AIStreamEvent(type="start", request_id=request_id)
                elif event_type == "content_block_start":
                    block = getattr(event, "content_block", None)
                    if getattr(block, "type", None) == "text":
                        initial = getattr(block, "text", "")
                        if initial:
                            text_parts.append(initial)
                            yield AIStreamEvent(
                                type="delta",
                                delta=initial,
                                request_id=request_id,
                            )
                elif event_type == "content_block_delta":
                    delta_event = self._stream_delta(event)
                    if delta_event is not None:
                        text_parts.append(delta_event.delta)
                        yield AIStreamEvent(
                            type="delta",
                            delta=delta_event.delta,
                            request_id=request_id,
                        )
                elif event_type == "message_delta":
                    self._merge_usage(
                        usage_state,
                        getattr(event, "usage", None),
                    )
                    delta = getattr(event, "delta", None)
                    if delta is not None and getattr(delta, "stop_reason", None):
                        stop_reason = delta.stop_reason
                elif event_type == "error":
                    error_type, code, message = self._stream_error_event(event)
                    raise self._error_for(
                        None,
                        error_type=error_type,
                        code=code,
                        message=message,
                    )
                elif event_type == "message_stop":
                    if stop_reason is None:
                        raise AIProviderMalformedResponseError(
                            "Claude streaming ended without a final stop reason.",
                            provider_key=self.provider_key,
                        )
                    self._raise_stop_reason(stop_reason)
                    content = "".join(text_parts)
                    if not content.strip():
                        raise AIProviderMalformedResponseError(
                            "Claude streaming ended without usable text.",
                            provider_key=self.provider_key,
                        )
                    self._validate_structured_content(content, request)
                    usage = self._usage_from_state(usage_state)
                    completed = True
                    yield AIStreamEvent(
                        type="usage",
                        usage=usage,
                        request_id=request_id,
                    )
                    yield AIStreamEvent(type="done", request_id=request_id)
                    return
            if not completed:
                raise AIProviderMalformedResponseError(
                    "Claude streaming ended without a message_stop event.",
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
                "Claude streaming tool calls require the non-streaming retrieval step.",
                provider_key=self.provider_key,
            )
        client = None
        stream = None
        completed = False
        request_id = None
        text_parts: list[str] = []
        usage_state: dict[str, Any] = {}
        stop_reason = None
        try:
            params = self._build_params(request)
            client = self.async_client_factory(credential)
            stream = await client.messages.create(**params, stream=True)
            async for event in stream:
                event_type = getattr(event, "type", None)
                if event_type == "message_start":
                    message = getattr(event, "message", None)
                    request_id = self._request_id(message)
                    self._merge_usage(
                        usage_state,
                        getattr(message, "usage", None),
                    )
                    yield AIStreamEvent(type="start", request_id=request_id)
                elif event_type == "content_block_start":
                    block = getattr(event, "content_block", None)
                    if getattr(block, "type", None) == "text":
                        initial = getattr(block, "text", "")
                        if initial:
                            text_parts.append(initial)
                            yield AIStreamEvent(
                                type="delta",
                                delta=initial,
                                request_id=request_id,
                            )
                elif event_type == "content_block_delta":
                    delta_event = self._stream_delta(event)
                    if delta_event is not None:
                        text_parts.append(delta_event.delta)
                        yield AIStreamEvent(
                            type="delta",
                            delta=delta_event.delta,
                            request_id=request_id,
                        )
                elif event_type == "message_delta":
                    self._merge_usage(
                        usage_state,
                        getattr(event, "usage", None),
                    )
                    delta = getattr(event, "delta", None)
                    if delta is not None and getattr(delta, "stop_reason", None):
                        stop_reason = delta.stop_reason
                elif event_type == "error":
                    error_type, code, message = self._stream_error_event(event)
                    raise self._error_for(
                        None,
                        error_type=error_type,
                        code=code,
                        message=message,
                    )
                elif event_type == "message_stop":
                    if stop_reason is None:
                        raise AIProviderMalformedResponseError(
                            "Claude streaming ended without a final stop reason.",
                            provider_key=self.provider_key,
                        )
                    self._raise_stop_reason(stop_reason)
                    content = "".join(text_parts)
                    if not content.strip():
                        raise AIProviderMalformedResponseError(
                            "Claude streaming ended without usable text.",
                            provider_key=self.provider_key,
                        )
                    self._validate_structured_content(content, request)
                    usage = self._usage_from_state(usage_state)
                    completed = True
                    yield AIStreamEvent(
                        type="usage",
                        usage=usage,
                        request_id=request_id,
                    )
                    yield AIStreamEvent(type="done", request_id=request_id)
                    return
            if not completed:
                raise AIProviderMalformedResponseError(
                    "Claude streaming ended without a message_stop event.",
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
                "No Claude verification model is configured.",
                provider_key=self.provider_key,
            )
        self._model_or_error(selected)
        response = self.generate(
            AIRequest(
                model=selected,
                messages=[
                    AIMessage(
                        role="user",
                        content=ANTHROPIC_VERIFICATION_PROMPT,
                    )
                ],
                max_output_tokens=ANTHROPIC_VERIFICATION_MAX_OUTPUT_TOKENS,
                thinking_level="low",
                response_format="text",
                metadata=(
                    {"provider_workspace_id": provider_workspace_id}
                    if provider_workspace_id
                    else {}
                ),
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
