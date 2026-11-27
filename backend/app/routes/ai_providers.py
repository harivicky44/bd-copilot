"""Workspace AI provider management, verification and usage APIs."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import AI_PROVIDERS_MANAGE, AI_USE
from backend.app.database import get_db
from backend.app.schemas.ai import (
    AIEncryptionReencryptOut,
    AIEvaluationReportOut,
    AIEvaluationRequest,
    AIEvaluationRunOut,
    AIProviderDeleteCredentialResponse,
    AIProviderOut,
    AIProvidersResponse,
    AIProviderUpdateRequest,
    AIProviderVerificationOut,
    AICrmContextPolicyUpdateRequest,
    AISelectionOut,
    AISelectionRequest,
    AIUsagePolicyOut,
    AIUsagePolicyUpdateRequest,
    AIUsageSummaryOut,
)
from backend.app.services.ai_context_policy_service import (
    update_policy,
    revoke_policy,
)
from backend.app.services.ai_evaluation_service import (
    evaluation_report,
    run_evaluation,
)
from backend.app.services.ai_provider_service import (
    build_providers_response,
    get_workspace_credential,
    reencrypt_workspace_credentials,
    remove_provider_credential,
    resolve_selection,
    serialize_policy,
    update_provider,
    update_usage_policy,
    usage_summary,
    verify_provider,
)
from backend.app.ai.registry import get_adapter
from backend.app.services.audit_service import record_crm_audit


router = APIRouter(prefix="/ai", tags=["Nova AI Providers"])


@router.get("/providers", response_model=AIProvidersResponse)
def get_ai_providers(
    ctx: RequestContext = Depends(require_permission(AI_USE)),
    db: Session = Depends(get_db),
):
    return build_providers_response(
        db,
        ctx.workspace.id,
        can_manage=AI_PROVIDERS_MANAGE in ctx.permissions,
        can_use=AI_USE in ctx.permissions,
    )


@router.put("/providers/{provider_key}", response_model=AIProviderOut)
def update_ai_provider(
    provider_key: str,
    payload: AIProviderUpdateRequest,
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    fields = payload.model_fields_set
    api_key = payload.api_key.get_secret_value() if payload.api_key is not None else None
    return update_provider(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=provider_key,
        api_key=api_key,
        is_enabled=payload.is_enabled,
        allowed_models=payload.allowed_models,
        has_api_key="api_key" in fields,
        has_enabled="is_enabled" in fields,
        has_allowed_models="allowed_models" in fields,
        external_workspace_id=payload.external_workspace_id,
        has_external_workspace_id="external_workspace_id" in fields,
    )


@router.delete(
    "/providers/{provider_key}/credential",
    response_model=AIProviderDeleteCredentialResponse,
)
def delete_ai_provider_credential(
    provider_key: str,
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    provider = remove_provider_credential(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=provider_key,
    )
    return {
        "status": "success",
        "message": "Provider credential removed. The provider is disabled.",
        "provider": provider,
    }


@router.post(
    "/providers/{provider_key}/verify",
    response_model=AIProviderVerificationOut,
)
def verify_ai_provider(
    provider_key: str,
    request: Request,
    model: Optional[str] = Query(None, min_length=1, max_length=120),
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    return verify_provider(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=provider_key,
        model_id=model,
    )


@router.put("/context-policies/{provider_key}")
def update_crm_context_policy(
    provider_key: str,
    payload: AICrmContextPolicyUpdateRequest,
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    return update_policy(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=provider_key,
        crm_context_enabled=payload.crm_context_enabled,
        approved_models=payload.approved_models,
        acknowledge_terms=payload.acknowledge_terms,
        acknowledge_retention=payload.acknowledge_retention,
        acknowledge_paid_tier=payload.acknowledge_paid_tier,
        acknowledge_model_retention=payload.acknowledge_model_retention,
        policy_version=payload.policy_version,
        expires_at=payload.expires_at,
    )


@router.delete("/context-policies/{provider_key}")
def revoke_crm_context_policy(
    provider_key: str,
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    return revoke_policy(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=provider_key,
    )


@router.post("/selection/validate", response_model=AISelectionOut)
def validate_ai_selection(
    payload: AISelectionRequest,
    ctx: RequestContext = Depends(require_permission(AI_USE)),
    db: Session = Depends(get_db),
):
    return resolve_selection(
        db,
        workspace_id=ctx.workspace.id,
        provider_key=payload.provider,
        model_id=payload.model,
    )


@router.get("/usage", response_model=AIUsageSummaryOut)
def get_ai_usage(
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    return usage_summary(db, workspace_id=ctx.workspace.id)


@router.put("/usage-policy", response_model=AIUsagePolicyOut)
def update_ai_usage_policy(
    payload: AIUsagePolicyUpdateRequest,
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if "provider_limits_usd" in changes and changes["provider_limits_usd"] is None:
        changes["provider_limits_usd"] = {}
    policy = update_usage_policy(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        changes=changes,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="ai.usage_policy.updated",
        entity_type="ai_usage_policy",
        entity_id=policy.id,
        extra={
            "monthly_spending_limit_usd": policy.monthly_spending_limit_usd,
            "provider_limits_usd": json.loads(policy.provider_limits_json or "{}"),
            "per_user_monthly_limit_usd": policy.per_user_monthly_limit_usd,
            "daily_spending_limit_usd": policy.daily_spending_limit_usd,
            "monthly_token_limit": policy.monthly_token_limit,
            "monthly_request_limit": policy.monthly_request_limit,
            "daily_request_limit": policy.daily_request_limit,
            "per_request_input_token_cap": policy.per_request_input_token_cap,
            "per_request_output_token_cap": policy.per_request_output_token_cap,
            "warning_threshold_percent": policy.warning_threshold_percent,
            "critical_threshold_percent": policy.critical_threshold_percent,
            "enforced": policy.hard_limit_enabled,
        },
    )
    db.commit()
    db.refresh(policy)
    return serialize_policy(policy)


@router.post("/evaluations/run", response_model=AIEvaluationRunOut)
def run_provider_evaluation(
    payload: AIEvaluationRequest,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    selection = resolve_selection(
        db,
        workspace_id=ctx.workspace.id,
        provider_key=payload.provider,
        model_id=payload.model,
    )
    adapter = get_adapter(selection["provider_key"])
    credential = get_workspace_credential(
        db,
        workspace_id=ctx.workspace.id,
        provider_key=selection["provider_key"],
    )
    return run_evaluation(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        provider_key=selection["provider_key"],
        model_id=selection["model_id"],
        adapter=adapter,
        credential=credential,
        mode="live",
    )


@router.get("/evaluations", response_model=AIEvaluationReportOut)
def get_provider_evaluations(
    ctx: RequestContext = Depends(require_permission(AI_USE)),
    db: Session = Depends(get_db),
):
    return evaluation_report(db, workspace_id=ctx.workspace.id)


@router.post("/encryption/reencrypt", response_model=AIEncryptionReencryptOut)
def reencrypt_ai_credentials(
    request: Request,
    ctx: RequestContext = Depends(require_permission(AI_PROVIDERS_MANAGE)),
    db: Session = Depends(get_db),
):
    return reencrypt_workspace_credentials(
        db,
        request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
    )
