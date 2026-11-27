"""AI provider, verification and usage schemas.

Request schemas never serialize credentials. Response schemas intentionally
have no field capable of carrying plaintext, ciphertext or key material.
"""

from __future__ import annotations

import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, SecretStr


class AIUsageOut(BaseModel):
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cached_input_tokens: Optional[int] = None
    cache_creation_input_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    provider_usage: dict = Field(default_factory=dict)


class AIProviderModelOut(BaseModel):
    model_id: str
    display_name: str
    description: str = ""
    is_preview: bool = False
    supports_text_generation: bool = True
    supports_streaming: bool = False
    supports_tools: bool = False
    supports_json_schema: bool = False
    supports_structured_output: bool = False
    supports_function_calling: bool = False
    supports_reasoning: bool = False
    supports_vision: bool = False
    max_context_tokens: int
    max_output_tokens: int


class AIEncryptionStatusOut(BaseModel):
    configured: bool
    active_key_version: Optional[int] = None
    available_key_versions: List[int] = Field(default_factory=list)
    message: str


class AIProviderOut(BaseModel):
    provider_key: str
    display_name: str
    description: str
    configured: bool
    enabled: bool
    status: str
    credential_updated_at: Optional[datetime.datetime] = None
    credential_format_hint: str = ""
    allowed_models: List[str] = Field(default_factory=list)
    available_models: List[AIProviderModelOut] = Field(default_factory=list)
    can_manage: bool = False
    can_use: bool = False
    recommended_default_model: Optional[str] = None
    verification_available: bool = False
    generation_available: bool = False
    verification_status: str = "unavailable"
    verification_checked_at: Optional[datetime.datetime] = None
    verification_model: Optional[str] = None
    verification_request_id: Optional[str] = None
    verification_error_code: Optional[str] = None
    verification_error_message: Optional[str] = None
    verification_note: str


class AIUsagePolicyOut(BaseModel):
    monthly_spending_limit_usd: Optional[float] = None
    currency: str = "USD"
    limit_configured: bool = False
    enforced: bool = False
    notice: str


class AIProvidersResponse(BaseModel):
    encryption: AIEncryptionStatusOut
    providers: List[AIProviderOut]
    spending_policy: AIUsagePolicyOut
    notice: str


class AIProviderUpdateRequest(BaseModel):
    api_key: Optional[SecretStr] = None
    is_enabled: Optional[bool] = None
    allowed_models: Optional[List[str]] = None


class AIProviderDeleteCredentialResponse(BaseModel):
    status: str = "success"
    message: str
    provider: AIProviderOut


class AIProviderVerificationOut(BaseModel):
    provider_key: str
    model_id: str
    status: str
    verified: bool
    request_id: Optional[str] = None
    usage: AIUsageOut = Field(default_factory=AIUsageOut)
    checked_at: datetime.datetime
    usage_recorded: bool = True
    message: str


class AISelectionRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)


class AISelectionOut(BaseModel):
    provider_key: str
    model_id: str
    configuration_status: str
    configured: bool
    enabled: bool


class AIUsageTotalsOut(BaseModel):
    request_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: Optional[float] = None


class AIUsageBreakdownOut(BaseModel):
    key: str
    label: str
    request_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: Optional[float] = None


class AIUsageSummaryOut(BaseModel):
    period_start: datetime.datetime
    period_end: datetime.datetime
    currency: str = "USD"
    totals: AIUsageTotalsOut
    providers: List[AIUsageBreakdownOut] = Field(default_factory=list)
    models: List[AIUsageBreakdownOut] = Field(default_factory=list)
    users: List[AIUsageBreakdownOut] = Field(default_factory=list)
    spending_policy: AIUsagePolicyOut
    enforcement_status: str = "not_enforced"
    notice: str


class AIUsagePolicyUpdateRequest(BaseModel):
    monthly_spending_limit_usd: Optional[float] = Field(
        default=None,
        ge=0,
        le=1_000_000_000,
    )
