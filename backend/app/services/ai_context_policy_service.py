"""Workspace/provider CRM-context approvals and fail-closed policy checks.

Credential configuration alone never authorizes CRM context transmission. The
effective policy also requires provider verification, workspace model allowlist,
an unexpired approval and the provider-specific acknowledgements.
"""

from __future__ import annotations

import datetime
import json
from typing import Any, Optional

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.ai.registry import get_adapter
from backend.app.ai.errors import AIUnsupportedProviderError
from backend.app.models.models import (
    AICrmContextPolicy,
    AIProviderCredential,
    utcnow,
)
from backend.app.services.audit_service import record_crm_audit


POLICY_SPECS: dict[str, dict[str, Any]] = {
    "gemini": {
        "version": "gemini-crm-context-2026-11-27",
        "title": "Google Gemini paid-tier CRM context policy",
        "requires_paid_tier": True,
        "requires_retention": True,
        "requires_model_retention": False,
    },
    "openai": {
        "version": "openai-crm-context-2026-11-27",
        "title": "OpenAI API CRM context policy",
        "requires_paid_tier": False,
        "requires_retention": True,
        "requires_model_retention": False,
    },
    "anthropic": {
        "version": "anthropic-crm-context-2026-11-27",
        "title": "Anthropic Claude CRM context policy",
        "requires_paid_tier": False,
        "requires_retention": True,
        "requires_model_retention": True,
    },
}


def policy_spec(provider_key: str) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    spec = POLICY_SPECS.get(adapter.provider_key)
    if spec is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_policy_unsupported",
                "message": "This provider has no CRM-context policy.",
            },
        )
    return {"provider_key": adapter.provider_key, **spec}


def _adapter_or_422(provider_key: str):
    try:
        return get_adapter(provider_key)
    except AIUnsupportedProviderError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


def _iso_utc(value: Optional[datetime.datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).isoformat()


def _load_json_list(value: Optional[str]) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if isinstance(item, str)]


def _provider_record(
    db: Session,
    workspace_id: int,
    provider_key: str,
) -> Optional[AIProviderCredential]:
    return (
        db.query(AIProviderCredential)
        .filter(
            AIProviderCredential.workspace_id == workspace_id,
            AIProviderCredential.provider_key == provider_key,
        )
        .first()
    )


def get_policy(
    db: Session,
    workspace_id: int,
    provider_key: str,
) -> Optional[AICrmContextPolicy]:
    return (
        db.query(AICrmContextPolicy)
        .filter(
            AICrmContextPolicy.workspace_id == workspace_id,
            AICrmContextPolicy.provider_key == provider_key,
        )
        .first()
    )


def approved_models(policy: Optional[AICrmContextPolicy]) -> list[str]:
    if policy is None:
        return []
    return _load_json_list(policy.approved_models_json)


def policy_status(
    *,
    adapter,
    provider_record: Optional[AIProviderCredential],
    policy: Optional[AICrmContextPolicy],
    model_id: Optional[str] = None,
) -> dict[str, Any]:
    spec = POLICY_SPECS[adapter.provider_key]
    models = approved_models(policy)
    now = utcnow()
    reasons: list[str] = []
    status = "not_approved"
    if policy is None:
        reasons.append("No Owner/Admin CRM-context approval is recorded.")
    elif policy.revoked_at is not None and not policy.crm_context_enabled:
        status = "revoked"
        reasons.append("CRM-context approval was revoked.")
    elif not policy.crm_context_enabled:
        status = "disabled"
        reasons.append("CRM-context approval is disabled.")
    elif policy.expires_at is not None and policy.expires_at <= now:
        status = "expired"
        reasons.append("CRM-context approval has expired.")
    elif policy.policy_version != spec["version"]:
        status = "policy_version_mismatch"
        reasons.append("The approved policy version is out of date.")
    elif not models:
        status = "blocked"
        reasons.append("No provider/model scope is approved for CRM context.")
    elif model_id is not None and model_id not in models:
        status = "blocked"
        reasons.append("The selected model is not approved for CRM context.")
    elif provider_record is None or not provider_record.encrypted_secret:
        status = "blocked"
        reasons.append("The provider credential is not configured.")
    elif not provider_record.is_enabled:
        status = "blocked"
        reasons.append("The provider is disabled for this workspace.")
    elif provider_record.verification_status != "connected":
        status = "blocked"
        reasons.append("Verify the provider connection before sending CRM context.")
    elif model_id is not None and model_id not in _load_json_list(
        provider_record.allowed_models_json
    ):
        status = "blocked"
        reasons.append("The selected model is not in the workspace allowlist.")
    elif policy.terms_acknowledged_at is None:
        status = "blocked"
        reasons.append("The data-handling terms acknowledgement is missing.")
    elif spec["requires_retention"] and policy.retention_acknowledged_at is None:
        status = "blocked"
        reasons.append("The retention-limitations acknowledgement is missing.")
    elif spec["requires_paid_tier"] and policy.paid_tier_acknowledged_at is None:
        status = "blocked"
        reasons.append("The paid-tier/data-policy attestation is missing.")
    elif (
        spec["requires_model_retention"]
        and any("fable-5-2" in item for item in models)
        and policy.model_retention_acknowledged_at is None
    ):
        status = "blocked"
        reasons.append("The Claude Fable 5.2 30-day retention acknowledgement is missing.")
    else:
        status = "active"
    if status == "active" and model_id is None:
        allowed = set(
            _load_json_list(
                provider_record.allowed_models_json if provider_record else None
            )
        )
        if not set(models) & allowed:
            status = "blocked"
            reasons.append("No approved CRM-context model remains workspace-enabled.")
    effective = status == "active"
    return {
        "provider_key": adapter.provider_key,
        "policy_version": spec["version"],
        "policy_title": spec["title"],
        "approved": policy is not None and policy.crm_context_enabled,
        "enabled": bool(policy and policy.crm_context_enabled),
        "effective": effective,
        "status": status,
        "blocked_reason": None if effective else " ".join(reasons),
        "approved_models": models,
        "terms_acknowledged": bool(policy and policy.terms_acknowledged_at),
        "retention_acknowledged": bool(policy and policy.retention_acknowledged_at),
        "paid_tier_acknowledged": bool(policy and policy.paid_tier_acknowledged_at),
        "model_retention_acknowledged": bool(
            policy and policy.model_retention_acknowledged_at
        ),
        "approved_at": _iso_utc(policy.approved_at if policy else None),
        "approved_by_user_id": policy.approved_by_user_id if policy else None,
        "expires_at": _iso_utc(policy.expires_at if policy else None),
        "revoked_at": _iso_utc(policy.revoked_at if policy else None),
        "requires_paid_tier": spec["requires_paid_tier"],
        "requires_retention": spec["requires_retention"],
        "requires_model_retention": spec["requires_model_retention"],
    }


def provider_policy_status(
    db: Session,
    workspace_id: int,
    adapter,
    *,
    model_id: Optional[str] = None,
) -> dict[str, Any]:
    return policy_status(
        adapter=adapter,
        provider_record=_provider_record(db, workspace_id, adapter.provider_key),
        policy=get_policy(db, workspace_id, adapter.provider_key),
        model_id=model_id,
    )


def require_effective_crm_context(
    db: Session,
    workspace_id: int,
    provider_key: str,
    model_id: str,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    status = provider_policy_status(
        db,
        workspace_id,
        adapter,
        model_id=model_id,
    )
    if not status["effective"]:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "crm_context_not_approved",
                "message": status["blocked_reason"]
                or "CRM context is not approved for this provider/model.",
                "crm_context": status,
            },
        )
    return status


def update_policy(
    db: Session,
    request: Optional[Request],
    *,
    workspace_id: int,
    actor_user_id: int,
    provider_key: str,
    crm_context_enabled: bool,
    approved_models: list[str],
    acknowledge_terms: bool,
    acknowledge_retention: bool,
    acknowledge_paid_tier: bool = False,
    acknowledge_model_retention: bool = False,
    policy_version: Optional[str] = None,
    expires_at: Optional[datetime.datetime] = None,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    spec = POLICY_SPECS[adapter.provider_key]
    if policy_version is not None and policy_version != spec["version"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "crm_context_policy_version_mismatch",
                "message": "Reload the current CRM-context policy before approving.",
            },
        )
    provider_record = _provider_record(db, workspace_id, adapter.provider_key)
    allowed_models = _load_json_list(
        provider_record.allowed_models_json if provider_record else None
    )
    cleaned_models: list[str] = []
    for raw in approved_models:
        model_id = str(raw or "").strip()
        if not model_id or model_id in cleaned_models:
            continue
        if model_id not in allowed_models:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "crm_context_model_not_allowed",
                    "message": (
                        "CRM-context approved models must be workspace-enabled "
                        "provider models."
                    ),
                },
            )
        cleaned_models.append(model_id)
    if crm_context_enabled and not cleaned_models:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_models_required",
                "message": "Select at least one approved model for CRM context.",
            },
        )
    if crm_context_enabled and not acknowledge_terms:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_terms_required",
                "message": "Acknowledge the provider data-handling terms.",
            },
        )
    if crm_context_enabled and spec["requires_retention"] and not acknowledge_retention:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_retention_required",
                "message": "Acknowledge the provider retention limitations.",
            },
        )
    if crm_context_enabled and spec["requires_paid_tier"] and not acknowledge_paid_tier:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_paid_tier_required",
                "message": (
                    "Gemini CRM context requires an explicit paid-tier/data-policy "
                    "attestation. The application cannot verify the billing tier."
                ),
            },
        )
    if (
        crm_context_enabled
        and spec["requires_model_retention"]
        and any("fable-5-2" in item for item in cleaned_models)
        and not acknowledge_model_retention
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "crm_context_model_retention_required",
                "message": (
                    "Claude Fable 5.2 requires a 30-day retention acknowledgement."
                ),
            },
        )
    now = utcnow()
    if expires_at is not None:
        if expires_at.tzinfo is not None:
            expires_at = expires_at.astimezone(datetime.timezone.utc).replace(
                tzinfo=None
            )
        if expires_at <= now:
            raise HTTPException(
                status_code=422,
                detail="CRM-context approval expiry must be in the future.",
            )
    elif crm_context_enabled:
        expires_at = now + datetime.timedelta(days=365)

    policy = get_policy(db, workspace_id, adapter.provider_key)
    if policy is None:
        policy = AICrmContextPolicy(
            workspace_id=workspace_id,
            provider_key=adapter.provider_key,
            policy_version=spec["version"],
            approved_models_json="[]",
            crm_context_enabled=False,
            updated_by_user_id=actor_user_id,
        )
        db.add(policy)
        db.flush()
    policy.policy_version = spec["version"]
    policy.approved_models_json = json.dumps(cleaned_models)
    policy.crm_context_enabled = bool(crm_context_enabled)
    policy.terms_acknowledged_at = now if acknowledge_terms else None
    policy.retention_acknowledged_at = now if acknowledge_retention else None
    policy.paid_tier_acknowledged_at = now if acknowledge_paid_tier else None
    policy.model_retention_acknowledged_at = (
        now if acknowledge_model_retention else None
    )
    policy.approved_by_user_id = actor_user_id if crm_context_enabled else None
    policy.approved_at = now if crm_context_enabled else None
    policy.expires_at = expires_at if crm_context_enabled else None
    policy.revoked_by_user_id = None if crm_context_enabled else actor_user_id
    policy.revoked_at = None if crm_context_enabled else now
    policy.updated_by_user_id = actor_user_id
    policy.updated_at = now
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action=(
            "ai.crm_context.approved"
            if crm_context_enabled
            else "ai.crm_context.revoked"
        ),
        entity_type="ai_crm_context_policy",
        entity_id=policy.id,
        extra={
            "provider_key": adapter.provider_key,
            "policy_version": spec["version"],
            "approved_models": cleaned_models,
            "enabled": crm_context_enabled,
        },
    )
    db.commit()
    db.refresh(policy)
    return provider_policy_status(
        db,
        workspace_id,
        adapter,
        model_id=cleaned_models[0] if cleaned_models else None,
    )


def revoke_policy(
    db: Session,
    request: Optional[Request],
    *,
    workspace_id: int,
    actor_user_id: int,
    provider_key: str,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    policy = get_policy(db, workspace_id, adapter.provider_key)
    if policy is None:
        raise HTTPException(
            status_code=404,
            detail="No CRM-context policy is recorded for this provider.",
        )
    now = utcnow()
    policy.crm_context_enabled = False
    policy.revoked_at = now
    policy.revoked_by_user_id = actor_user_id
    policy.updated_by_user_id = actor_user_id
    policy.updated_at = now
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action="ai.crm_context.revoked",
        entity_type="ai_crm_context_policy",
        entity_id=policy.id,
        extra={"provider_key": adapter.provider_key},
    )
    db.commit()
    db.refresh(policy)
    return provider_policy_status(db, workspace_id, adapter)
