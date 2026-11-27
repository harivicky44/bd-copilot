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
    key_versions_in_use: List[dict] = Field(default_factory=list)
    message: str


class AIEncryptionReencryptOut(BaseModel):
    status: str
    active_key_version: int
    reencrypted_count: int
    already_current_count: int
    key_versions_in_use: List[dict] = Field(default_factory=list)
    message: str


class AIRedactionOut(BaseModel):
    record_type: str
    record_id: Optional[int] = None
    field: str
    category: str
    count: int = 1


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
    provider_limits_usd: dict = Field(default_factory=dict)
    per_user_monthly_limit_usd: Optional[float] = None
    daily_spending_limit_usd: Optional[float] = None
    monthly_token_limit: Optional[int] = None
    monthly_request_limit: Optional[int] = None
    daily_request_limit: Optional[int] = None
    per_request_input_token_cap: Optional[int] = None
    per_request_output_token_cap: Optional[int] = None
    warning_threshold_percent: int = 80
    critical_threshold_percent: int = 95
    currency: str = "USD"
    hard_limit_enabled: bool = False
    limit_configured: bool = False
    enforced: bool = False
    enforcement_status: str = "not_configured"
    notice: str


class AIProvidersResponse(BaseModel):
    encryption: AIEncryptionStatusOut
    providers: List[AIProviderOut]
    spending_policy: AIUsagePolicyOut
    budget: dict = Field(default_factory=dict)
    alerts: list = Field(default_factory=list)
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
    include_free_text: bool = False
    redact_sensitive: bool = True
    confirm_unredacted_sensitive: bool = False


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
    records: List[dict] = Field(default_factory=list)
    record_count: int = 0
    estimated_chars: int = 0
    fingerprint: str
    sensitive_fields_excluded: List[str] = Field(default_factory=list)
    free_text_included: bool = False
    free_text_excluded_fields: List[str] = Field(default_factory=list)
    redaction_enabled: bool = True
    redactions: List[AIRedactionOut] = Field(default_factory=list)
    redacted_count: int = 0
    unredacted_confirmation_required: bool = False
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
    successful_request_count: int = 0
    failed_request_count: int = 0
    cancelled_request_count: int = 0
    uncertain_request_count: int = 0
    verification_request_count: int = 0
    verification_estimated_cost_usd: Optional[float] = None
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    crm_record_count: int = 0
    tool_call_count: int = 0
    reported_estimated_cost_usd: Optional[float] = None
    reserved_cost_usd: Optional[float] = None
    uncertain_estimated_cost_usd: Optional[float] = None
    reserved_or_uncertain_tokens: int = 0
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


class AIUsageBudgetOut(BaseModel):
    monthly_limit_usd: Optional[float] = None
    used_estimated_usd: float = 0
    reported_estimated_usd: float = 0
    reserved_estimated_usd: float = 0
    remaining_estimated_usd: Optional[float] = None
    utilization_percent: Optional[float] = None
    warning_threshold_percent: int = 80
    critical_threshold_percent: int = 95


class AIUsageAlertOut(BaseModel):
    id: int
    scope: str
    scope_key: str = ""
    threshold_percent: int
    triggered_at: Optional[datetime.datetime] = None
    acknowledged_at: Optional[datetime.datetime] = None
    metadata: dict = Field(default_factory=dict)


class AIPricingAssumptionOut(BaseModel):
    provider_key: str
    catalog_version: str
    note: str


class AIUsageSummaryOut(BaseModel):
    period_start: datetime.datetime
    period_end: datetime.datetime
    currency: str = "USD"
    totals: AIUsageTotalsOut
    providers: List[AIUsageBreakdownOut] = Field(default_factory=list)
    models: List[AIUsageBreakdownOut] = Field(default_factory=list)
    users: List[AIUsageBreakdownOut] = Field(default_factory=list)
    request_sources: List[AIUsageBreakdownOut] = Field(default_factory=list)
    spending_policy: AIUsagePolicyOut
    budget: AIUsageBudgetOut = Field(default_factory=AIUsageBudgetOut)
    alerts: List[AIUsageAlertOut] = Field(default_factory=list)
    pricing_assumptions: List[AIPricingAssumptionOut] = Field(default_factory=list)
    enforcement_status: str = "not_configured"
    notice: str


class AIUsagePolicyUpdateRequest(BaseModel):
    monthly_spending_limit_usd: Optional[float] = Field(
        default=None,
        ge=0,
        le=1_000_000_000,
    )
    provider_limits_usd: Optional[dict] = None
    per_user_monthly_limit_usd: Optional[float] = Field(
        default=None, ge=0, le=1_000_000_000
    )
    daily_spending_limit_usd: Optional[float] = Field(
        default=None, ge=0, le=1_000_000_000
    )
    monthly_token_limit: Optional[int] = Field(default=None, ge=1)
    monthly_request_limit: Optional[int] = Field(default=None, ge=1)
    daily_request_limit: Optional[int] = Field(default=None, ge=1)
    per_request_input_token_cap: Optional[int] = Field(default=None, ge=1)
    per_request_output_token_cap: Optional[int] = Field(default=None, ge=1)
    warning_threshold_percent: Optional[int] = Field(default=None, ge=0, le=100)
    critical_threshold_percent: Optional[int] = Field(default=None, ge=0, le=100)


class AIEvaluationRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)


class AIEvaluationResultOut(BaseModel):
    scenario_key: str
    category: str
    status: str
    score: Optional[float] = None
    checks: dict = Field(default_factory=dict)
    response_text: Optional[str] = None
    latency_ms: Optional[int] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    estimated_cost_usd: Optional[float] = None
    tool_calls: list = Field(default_factory=list)


class AIEvaluationRunOut(BaseModel):
    id: int
    provider_key: str
    model_id: str
    dataset_version: str
    prompt_version: str
    mode: str
    status: str
    scenario_count: int = 0
    passed_count: int = 0
    failed_count: int = 0
    success_rate: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    estimated_cost_usd: Optional[float] = None
    latency_ms_avg: Optional[int] = None
    error_code: Optional[str] = None
    created_at: Optional[datetime.datetime] = None
    completed_at: Optional[datetime.datetime] = None
    results: List[AIEvaluationResultOut] = Field(default_factory=list)


class AIEvaluationReportOut(BaseModel):
    dataset_version: str
    prompt_version: str
    runs: List[AIEvaluationRunOut] = Field(default_factory=list)
    providers: List[dict] = Field(default_factory=list)
    notice: str
