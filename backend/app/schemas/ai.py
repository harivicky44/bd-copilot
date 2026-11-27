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


class AIProviderCrmContextOut(BaseModel):
    provider_key: str = ""
    policy_version: str = ""
    policy_title: str = ""
    approved: bool = False
    enabled: bool = False
    effective: bool = False
    status: str = "not_approved"
    blocked_reason: Optional[str] = None
    approved_models: List[str] = Field(default_factory=list)
    terms_acknowledged: bool = False
    retention_acknowledged: bool = False
    paid_tier_acknowledged: bool = False
    model_retention_acknowledged: bool = False
    approved_at: Optional[datetime.datetime] = None
    approved_by_user_id: Optional[int] = None
    expires_at: Optional[datetime.datetime] = None
    revoked_at: Optional[datetime.datetime] = None
    requires_paid_tier: bool = False
    requires_retention: bool = True
    requires_model_retention: bool = False


class AIProviderOut(BaseModel):
    provider_key: str
    display_name: str
    description: str
    configured: bool
    enabled: bool
    status: str
    credential_updated_at: Optional[datetime.datetime] = None
    credential_format_hint: str = ""
    provider_workspace_id: Optional[str] = None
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
    crm_context: AIProviderCrmContextOut = Field(
        default_factory=AIProviderCrmContextOut
    )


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
    external_workspace_id: Optional[str] = Field(default=None, max_length=120)


class AICrmContextPolicyUpdateRequest(BaseModel):
    crm_context_enabled: bool
    approved_models: List[str] = Field(default_factory=list)
    acknowledge_terms: bool = False
    acknowledge_retention: bool = False
    acknowledge_paid_tier: bool = False
    acknowledge_model_retention: bool = False
    policy_version: Optional[str] = Field(default=None, max_length=80)
    expires_at: Optional[datetime.datetime] = None


class AIContextPreviewRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)
    context_page: str = Field(default="mission_control", max_length=40)
    entity_id: Optional[int] = Field(default=None, ge=1)
    context_scope: str = Field(default="workspace", pattern="^(selected|workspace)$")
    record_type: Optional[str] = Field(default=None, max_length=40)
    context_categories: List[str] = Field(default_factory=list)


class AIContextSourceOut(BaseModel):
    record_type: str
    record_id: int
    label: str
    route: Optional[str] = None
    occurred_at: Optional[datetime.datetime] = None
    fields: List[str] = Field(default_factory=list)


class AIContextPreviewOut(BaseModel):
    scope: str
    record_type: Optional[str] = None
    record_id: Optional[int] = None
    category: str
    categories: List[str] = Field(default_factory=list)
    policy_version: str
    policy_status: str
    sources: List[AIContextSourceOut] = Field(default_factory=list)
    record_count: int = 0
    estimated_chars: int = 0
    fingerprint: str
    sensitive_fields_excluded: List[str] = Field(default_factory=list)
    truncated: bool = False


class AIContextPreviewResponse(BaseModel):
    status: str = "success"
    context: AIContextPreviewOut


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
    crm_record_count: int = 0
    tool_call_count: int = 0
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
