"""Workspace AI provider management, verification and usage APIs."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import AI_PROVIDERS_MANAGE, AI_USE
from backend.app.database import get_db
from backend.app.schemas.ai import (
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
from backend.app.services.ai_provider_service import (
    build_providers_response,
    remove_provider_credential,
    resolve_selection,
    serialize_policy,
    update_provider,
    update_usage_policy,
    usage_summary,
    verify_provider,
)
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
    fields = payload.model_fields_set
    policy = update_usage_policy(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        monthly_spending_limit_usd=payload.monthly_spending_limit_usd,
        has_limit="monthly_spending_limit_usd" in fields,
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
            "enforced": False,
        },
    )
    db.commit()
    db.refresh(policy)
    return serialize_policy(policy)
