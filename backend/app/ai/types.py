"""Provider-neutral AI types shared by all Nova provider adapters.

The contract separates credentials, requests, responses, usage and errors so a
provider adapter can be replaced without changing route or policy code.
"""

from __future__ import annotations

import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class AIMessageRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class AIMessage(BaseModel):
    role: AIMessageRole
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None


class AIModelCapabilities(BaseModel):
    """Capability metadata used instead of assuming all models are equal."""

    streaming: bool = False
    tools: bool = False
    json_schema: bool = False
    vision: bool = False
    reasoning: bool = False
    max_context_tokens: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1)


class AIModelDescriptor(BaseModel):
    provider_key: str
    model_id: str
    display_name: str
    description: str = ""
    capabilities: AIModelCapabilities
    is_preview: bool = False


class AIRequest(BaseModel):
    """A provider-neutral generation request.

    Credentials are intentionally not part of this model. An adapter receives
    the workspace credential separately at invocation time.
    """

    model: str
    messages: List[AIMessage]
    temperature: Optional[float] = Field(default=None, ge=0, le=2)
    max_output_tokens: Optional[int] = Field(default=None, ge=1)
    thinking_level: Optional[Literal["minimal", "low", "medium", "high", "xhigh"]] = None
    response_format: Literal["text", "json_object", "json_schema"] = "text"
    json_schema: Optional[Dict[str, Any]] = None
    tools: List[Dict[str, Any]] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    stream: bool = False


class AIUsage(BaseModel):
    input_tokens: Optional[int] = Field(default=None, ge=0)
    output_tokens: Optional[int] = Field(default=None, ge=0)
    cached_input_tokens: Optional[int] = Field(default=None, ge=0)
    cache_creation_input_tokens: Optional[int] = Field(default=None, ge=0)
    reasoning_tokens: Optional[int] = Field(default=None, ge=0)
    total_tokens: Optional[int] = Field(default=None, ge=0)
    provider_usage: Dict[str, Any] = Field(default_factory=dict)


class AIToolCall(BaseModel):
    """A provider-requested tool invocation before server-side validation."""

    call_id: str
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class AIProviderVerification(BaseModel):
    provider_key: str
    model_id: str
    status: str
    request_id: Optional[str] = None
    usage: AIUsage = Field(default_factory=AIUsage)
    checked_at: datetime.datetime


class AIResponse(BaseModel):
    provider_key: str
    model_id: str
    content: str
    finish_reason: Optional[str] = None
    usage: AIUsage = Field(default_factory=AIUsage)
    request_id: Optional[str] = None
    created_at: datetime.datetime
    provider_metadata: Dict[str, Any] = Field(default_factory=dict)
    tool_calls: List[AIToolCall] = Field(default_factory=list)


class AIStreamEvent(BaseModel):
    type: Literal["start", "delta", "usage", "done", "error"]
    delta: str = ""
    usage: Optional[AIUsage] = None
    error: Optional["ProviderErrorInfo"] = None
    request_id: Optional[str] = None
    usage_recorded: Optional[bool] = None
    warning: Optional[str] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    context: Optional[Dict[str, Any]] = None


class ProviderErrorInfo(BaseModel):
    code: str
    message: str
    provider_key: Optional[str] = None
    retryable: bool = False
    http_status: Optional[int] = None


AIStreamEvent.model_rebuild()
