"""Workspace AI provider policy, credential and usage services."""

from __future__ import annotations

import datetime
import json
from typing import Any, Optional

from fastapi import HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.ai.credentials import (
    CredentialDecryptionError,
    InvalidCredentialSecret,
    decrypt_secret,
    encrypt_secret,
    encryption_status,
)
from backend.app.ai.errors import AIProviderError, AIUnsupportedProviderError
from backend.app.ai.anthropic_pricing import estimate_cost_usd as estimate_anthropic_cost
from backend.app.ai.openai_pricing import estimate_cost_usd as estimate_openai_cost
from backend.app.ai.pricing import estimate_cost_usd
from backend.app.ai.registry import get_adapter, list_adapters
from backend.app.models.models import (
    AICrmContextPolicy,
    AIProviderCredential,
    AIUsagePolicy,
    AIUsageRecord,
    User,
    utcnow,
)
from backend.app.services.ai_context_policy_service import policy_status
from backend.app.services.audit_service import record_crm_audit


PROVIDER_NOT_CONFIGURED = "not_configured"
PROVIDER_DISABLED = "disabled"
PROVIDER_CONFIGURED_UNVERIFIED = "configured_unverified"
PROVIDER_VERIFICATION_FAILED = "verification_failed"
PROVIDER_CONNECTED = "connected"

USAGE_NOT_ENFORCED = "not_enforced"
USAGE_NOTICE = (
    "Spending limits are stored for Phase 3F. They are not enforced, and no "
    "provider request is blocked."
)
VERIFICATION_NOTE = (
    "Connection verification is unavailable until the corresponding provider "
    "adapter is implemented."
)
_SENSITIVE_USAGE_KEYS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "credential",
    "authorization",
    "cookie",
    "access_token",
    "refresh_token",
    "bearer_token",
    "id_token",
)


def _safe_usage_metadata(
    metadata: Optional[dict[str, Any]],
    *,
    depth: int = 0,
) -> Optional[dict[str, Any]]:
    if not isinstance(metadata, dict) or depth >= 3:
        return None
    safe: dict[str, Any] = {}
    for key, value in metadata.items():
        lowered = str(key).lower()
        if any(part in lowered for part in _SENSITIVE_USAGE_KEYS):
            continue
        safe_key = str(key)[:80]
        if isinstance(value, dict):
            nested = _safe_usage_metadata(value, depth=depth + 1)
            if nested:
                safe[safe_key] = nested
        elif isinstance(value, (list, tuple)):
            items = []
            for item in list(value)[:20]:
                if isinstance(item, dict):
                    nested = _safe_usage_metadata(item, depth=depth + 1)
                    if nested:
                        items.append(nested)
                elif isinstance(item, (str, int, float, bool)) or item is None:
                    items.append(item[:300] if isinstance(item, str) else item)
            if items:
                safe[safe_key] = items
        elif isinstance(value, str):
            safe[safe_key] = value[:300]
        elif isinstance(value, (int, float, bool)) or value is None:
            safe[safe_key] = value
    return safe or None


def _adapter_or_422(provider_key: str):
    try:
        return get_adapter(provider_key)
    except AIUnsupportedProviderError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


def _model_payload(adapter) -> list[dict[str, Any]]:
    return [
        {
            "model_id": model.model_id,
            "display_name": model.display_name,
            "description": model.description,
            "is_preview": model.is_preview,
            "supports_text_generation": True,
            "supports_streaming": model.capabilities.streaming,
            "supports_tools": model.capabilities.tools,
            "supports_json_schema": model.capabilities.json_schema,
            "supports_structured_output": model.capabilities.json_schema,
            "supports_function_calling": model.capabilities.tools,
            "supports_reasoning": model.capabilities.reasoning,
            "supports_vision": model.capabilities.vision,
            "max_context_tokens": model.capabilities.max_context_tokens,
            "max_output_tokens": model.capabilities.max_output_tokens,
        }
        for model in adapter.models
    ]


def _allowed_models(record: Optional[AIProviderCredential], adapter) -> list[str]:
    if record is None:
        return []
    try:
        stored = json.loads(record.allowed_models_json or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(stored, list):
        return []
    known = {model.model_id for model in adapter.models}
    return [model_id for model_id in stored if model_id in known]


def provider_status(
    record: Optional[AIProviderCredential],
    adapter,
) -> str:
    configured = bool(record and record.encrypted_secret)
    if not configured:
        return PROVIDER_NOT_CONFIGURED
    if not bool(record.is_enabled):
        return PROVIDER_DISABLED
    if record.verification_status == PROVIDER_CONNECTED:
        return PROVIDER_CONNECTED
    if record.verification_status == "failed":
        return PROVIDER_VERIFICATION_FAILED
    return PROVIDER_CONFIGURED_UNVERIFIED


def provider_payload(
    adapter,
    record: Optional[AIProviderCredential],
    *,
    can_manage: bool,
    can_use: bool,
    crm_context: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    configured = bool(record and record.encrypted_secret)
    enabled = bool(record and record.is_enabled and configured)
    return {
        "provider_key": adapter.provider_key,
        "display_name": adapter.display_name,
        "description": adapter.description,
        "configured": configured,
        "enabled": enabled,
        "status": provider_status(record, adapter),
        "credential_updated_at": (
            record.updated_at.replace(tzinfo=datetime.timezone.utc)
            if configured and record.updated_at is not None
            else None
        ),
        "credential_format_hint": adapter.credential_format_hint,
        "provider_workspace_id": (
            record.external_workspace_id if configured and record is not None else None
        ),
        "allowed_models": _allowed_models(record, adapter),
        "available_models": _model_payload(adapter),
        "can_manage": can_manage,
        "can_use": can_use,
        "recommended_default_model": adapter.recommended_default_model,
        "verification_available": bool(adapter.verification_available),
        "generation_available": bool(adapter.generation_available),
        "verification_status": (
            record.verification_status
            if configured and record is not None
            else (
                "not_configured"
                if adapter.verification_available
                else "unavailable"
            )
        ),
        "verification_checked_at": (
            record.verification_checked_at.replace(tzinfo=datetime.timezone.utc)
            if configured and record.verification_checked_at is not None
            else None
        ),
        "verification_model": record.verification_model if configured else None,
        "verification_request_id": (
            record.verification_request_id if configured else None
        ),
        "verification_error_code": (
            record.verification_error_code if configured else None
        ),
        "verification_error_message": (
            record.verification_error_message if configured else None
        ),
        "verification_note": (
            adapter.verification_note
            if adapter.verification_available
            else VERIFICATION_NOTE
        ),
        "crm_context": crm_context or {},
    }


def serialize_policy(policy: Optional[AIUsagePolicy]) -> dict[str, Any]:
    limit = policy.monthly_spending_limit_usd if policy else None
    return {
        "monthly_spending_limit_usd": limit,
        "currency": "USD",
        "limit_configured": limit is not None,
        "enforced": False,
        "notice": USAGE_NOTICE,
    }


def get_usage_policy(db: Session, workspace_id: int) -> Optional[AIUsagePolicy]:
    return (
        db.query(AIUsagePolicy)
        .filter(AIUsagePolicy.workspace_id == workspace_id)
        .first()
    )


def build_providers_response(
    db: Session,
    workspace_id: int,
    *,
    can_manage: bool,
    can_use: bool,
) -> dict[str, Any]:
    records = {
        record.provider_key: record
        for record in db.query(AIProviderCredential)
        .filter(AIProviderCredential.workspace_id == workspace_id)
        .all()
    }
    policies = {
        policy.provider_key: policy
        for policy in db.query(AICrmContextPolicy)
        .filter(AICrmContextPolicy.workspace_id == workspace_id)
        .all()
    }
    providers = [
        provider_payload(
            adapter,
            records.get(adapter.provider_key),
            can_manage=can_manage,
            can_use=can_use,
            crm_context=policy_status(
                adapter=adapter,
                provider_record=records.get(adapter.provider_key),
                policy=policies.get(adapter.provider_key),
            ),
        )
        for adapter in list_adapters()
    ]
    return {
        "encryption": encryption_status(),
        "providers": providers,
        "spending_policy": serialize_policy(get_usage_policy(db, workspace_id)),
        "notice": (
            "Workspace credentials are encrypted at rest. A provider is contacted "
            "only for an explicit verification or Nova provider request. Gemini, "
            "OpenAI and Anthropic Claude are implemented for explicit-text "
            "generation. There is no automatic provider fallback, and provider "
            "requests attach no CRM records in Phase 3D."
        ),
    }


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


def _validate_models(adapter, model_ids: list[str]) -> list[str]:
    if not isinstance(model_ids, list):
        raise HTTPException(status_code=422, detail="allowed_models must be a list.")
    cleaned: list[str] = []
    seen: set[str] = set()
    known = {model.model_id for model in adapter.models}
    invalid: list[str] = []
    for raw in model_ids:
        model_id = str(raw or "").strip()
        if not model_id:
            raise HTTPException(
                status_code=422,
                detail="allowed_models cannot contain blank values.",
            )
        if model_id not in known:
            invalid.append(model_id[:120])
            continue
        if model_id not in seen:
            cleaned.append(model_id)
            seen.add(model_id)
    if invalid:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_model",
                "message": "One or more models are not in this provider catalog.",
                "invalid_models": invalid,
            },
        )
    return cleaned


def update_provider(
    db: Session,
    request: Request,
    *,
    workspace_id: int,
    actor_user_id: int,
    provider_key: str,
    api_key: Optional[str] = None,
    is_enabled: Optional[bool] = None,
    allowed_models: Optional[list[str]] = None,
    external_workspace_id: Optional[str] = None,
    has_api_key: bool = False,
    has_enabled: bool = False,
    has_allowed_models: bool = False,
    has_external_workspace_id: bool = False,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    provider_key = adapter.provider_key
    if not (
        has_api_key
        or has_enabled
        or has_allowed_models
        or has_external_workspace_id
    ):
        raise HTTPException(status_code=422, detail="No provider fields were supplied.")
    if has_external_workspace_id and provider_key != "anthropic":
        raise HTTPException(
            status_code=422,
            detail="A provider workspace identifier is supported for Anthropic only.",
        )

    record = _provider_record(db, workspace_id, provider_key)
    was_configured = bool(record and record.encrypted_secret)
    credential_changed = False
    config_changed = False
    key_version = record.encryption_key_version if record else None

    if record is None:
        record = AIProviderCredential(
            workspace_id=workspace_id,
            provider_key=provider_key,
            encrypted_secret=None,
            encryption_key_version=None,
            is_enabled=False,
            allowed_models_json="[]",
            created_by_user_id=actor_user_id,
            updated_by_user_id=actor_user_id,
        )
        db.add(record)
        db.flush()

    if has_api_key:
        try:
            cleaned = adapter.validate_credential(api_key or "")
        except InvalidCredentialSecret as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        ciphertext, key_version = encrypt_secret(
            cleaned,
            workspace_id=workspace_id,
            provider_key=provider_key,
        )
        record.encrypted_secret = ciphertext
        record.encryption_key_version = key_version
        record.verification_status = "unverified"
        record.verification_checked_at = None
        record.verification_model = None
        record.verification_request_id = None
        record.verification_error_code = None
        record.verification_error_message = None
        credential_changed = True

    if has_allowed_models:
        record.allowed_models_json = json.dumps(
            _validate_models(adapter, allowed_models or [])
        )
        allowed_after = _allowed_models(record, adapter)
        if (
            record.verification_model
            and record.verification_model not in allowed_after
        ):
            record.verification_status = "unverified"
            record.verification_checked_at = None
            record.verification_model = None
            record.verification_request_id = None
            record.verification_error_code = None
            record.verification_error_message = None

    if has_enabled:
        record.is_enabled = bool(is_enabled)

    if has_external_workspace_id:
        cleaned_workspace = (external_workspace_id or "").strip() or None
        if cleaned_workspace is not None and len(cleaned_workspace) > 120:
            raise HTTPException(
                status_code=422,
                detail="Provider workspace identifier is too long.",
            )
        if record.external_workspace_id != cleaned_workspace:
            record.external_workspace_id = cleaned_workspace
            config_changed = True

    if config_changed:
        record.verification_status = "unverified"
        record.verification_checked_at = None
        record.verification_model = None
        record.verification_request_id = None
        record.verification_error_code = None
        record.verification_error_message = None

    if record.is_enabled and not record.encrypted_secret:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_not_configured",
                "message": "Add an API credential before enabling this provider.",
            },
        )
    if record.is_enabled and not _allowed_models(record, adapter):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "no_models_enabled",
                "message": "Enable at least one model before enabling this provider.",
            },
        )

    record.updated_by_user_id = actor_user_id
    record.updated_at = utcnow()
    if credential_changed:
        action = (
            "ai.provider.credential_replaced"
            if was_configured
            else "ai.provider.credential_configured"
        )
    else:
        action = "ai.provider.updated"
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type="ai_provider",
        entity_id=record.id,
        extra={
            "provider_key": provider_key,
            "enabled": bool(record.is_enabled),
            "allowed_model_count": len(_allowed_models(record, adapter)),
            "credential_changed": credential_changed,
            "encryption_key_version": key_version,
            "verification_status": record.verification_status,
        },
    )
    db.commit()
    db.refresh(record)
    return provider_payload(
        adapter,
        record,
        can_manage=True,
        can_use=True,
    )


def remove_provider_credential(
    db: Session,
    request: Request,
    *,
    workspace_id: int,
    actor_user_id: int,
    provider_key: str,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    record = _provider_record(db, workspace_id, adapter.provider_key)
    if record is None or not record.encrypted_secret:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "credential_not_configured",
                "message": "No credential is configured for this provider.",
            },
        )
    record.encrypted_secret = None
    record.encryption_key_version = None
    record.is_enabled = False
    record.verification_status = "unverified"
    record.verification_checked_at = None
    record.verification_model = None
    record.verification_request_id = None
    record.verification_error_code = None
    record.verification_error_message = None
    record.updated_by_user_id = actor_user_id
    record.updated_at = utcnow()
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action="ai.provider.credential_removed",
        entity_type="ai_provider",
        entity_id=record.id,
        extra={
            "provider_key": adapter.provider_key,
            "enabled": False,
            "credential_changed": True,
        },
    )
    db.commit()
    db.refresh(record)
    return provider_payload(
        adapter,
        record,
        can_manage=True,
        can_use=True,
    )


def _decrypt_workspace_credential(record: AIProviderCredential) -> str:
    if not record.encrypted_secret or record.encryption_key_version is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_not_configured",
                "message": "Add a workspace credential before using this provider.",
            },
        )
    try:
        return decrypt_secret(
            record.encrypted_secret,
            key_version=record.encryption_key_version,
            workspace_id=record.workspace_id,
            provider_key=record.provider_key,
        )
    except CredentialDecryptionError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "credential_decryption_failed",
                "message": (
                    "The stored workspace credential could not be decrypted. "
                    "Replace it in AI Provider settings."
                ),
            },
        ) from exc


def get_workspace_credential(
    db: Session,
    *,
    workspace_id: int,
    provider_key: str,
) -> str:
    adapter = _adapter_or_422(provider_key)
    record = _provider_record(db, workspace_id, adapter.provider_key)
    if record is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_not_configured",
                "message": "This workspace has not configured the selected provider.",
            },
        )
    return _decrypt_workspace_credential(record)


def get_provider_workspace_id(
    db: Session,
    *,
    workspace_id: int,
    provider_key: str,
) -> Optional[str]:
    adapter = _adapter_or_422(provider_key)
    record = _provider_record(db, workspace_id, adapter.provider_key)
    return record.external_workspace_id if record is not None else None


def verify_provider(
    db: Session,
    request: Request,
    *,
    workspace_id: int,
    actor_user_id: int,
    provider_key: str,
    model_id: Optional[str] = None,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    if not adapter.verification_available:
        raise HTTPException(
            status_code=501,
            detail={
                "code": "provider_verification_unavailable",
                "message": VERIFICATION_NOTE,
                "provider_key": adapter.provider_key,
            },
        )
    record = _provider_record(db, workspace_id, adapter.provider_key)
    if record is None or not record.encrypted_secret:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_not_configured",
                "message": "Add a workspace credential before verifying this provider.",
            },
        )
    allowed = _allowed_models(record, adapter)
    selected = (model_id or "").strip() or None
    if selected is None:
        if adapter.recommended_default_model in allowed:
            selected = adapter.recommended_default_model
        elif allowed:
            selected = allowed[0]
    if selected is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "no_models_enabled",
                "message": (
                    f"Enable at least one {adapter.display_name} model before "
                    "verifying the connection."
                ),
            },
        )
    if adapter.get_model(selected) is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_model",
                "message": "The selected model is not in this provider catalog.",
            },
        )
    if selected not in allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "model_not_allowed",
                "message": "The selected model is not enabled for this workspace.",
            },
        )

    credential = _decrypt_workspace_credential(record)
    checked_at = datetime.datetime.now(datetime.timezone.utc)
    try:
        result = adapter.verify_connection(
            credential,
            selected,
            provider_workspace_id=record.external_workspace_id,
        )
    except AIProviderError as exc:
        record.verification_status = "failed"
        record.verification_checked_at = checked_at.replace(tzinfo=None)
        record.verification_model = selected
        record.verification_request_id = None
        record.verification_error_code = exc.code
        record.verification_error_message = exc.message[:500]
        record.updated_by_user_id = actor_user_id
        record.updated_at = utcnow()
        record_crm_audit(
            db,
            request=request,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action="ai.provider.verification_failed",
            entity_type="ai_provider",
            entity_id=record.id,
            extra={
                "provider_key": adapter.provider_key,
                "model_id": selected,
                "verification_status": "failed",
                "error_code": exc.code,
            },
        )
        db.commit()
        usage_recorded = True
        try:
            record_usage(
                db,
                workspace_id=workspace_id,
                user_id=actor_user_id,
                provider_key=adapter.provider_key,
                model_id=selected,
                input_tokens=None,
                output_tokens=None,
                status="failed",
                request_source="verification",
                usage_metadata={"error_code": exc.code},
            )
        except Exception:
            usage_recorded = False
        raise HTTPException(
            status_code=exc.http_status or 502,
            detail={**exc.to_dict(), "usage_recorded": usage_recorded},
        ) from exc
    except Exception as exc:
        record.verification_status = "failed"
        record.verification_checked_at = checked_at.replace(tzinfo=None)
        record.verification_model = selected
        record.verification_error_code = "provider_error"
        record.verification_error_message = (
            f"{adapter.display_name} verification failed safely."
        )
        record.updated_by_user_id = actor_user_id
        record.updated_at = utcnow()
        record_crm_audit(
            db,
            request=request,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action="ai.provider.verification_failed",
            entity_type="ai_provider",
            entity_id=record.id,
            extra={
                "provider_key": adapter.provider_key,
                "model_id": selected,
                "verification_status": "failed",
                "error_code": "provider_error",
            },
        )
        db.commit()
        raise HTTPException(
            status_code=502,
            detail={
                "code": "provider_verification_failed",
                "message": f"{adapter.display_name} verification failed safely.",
            },
        ) from exc

    record.verification_status = "connected"
    record.verification_checked_at = checked_at.replace(tzinfo=None)
    record.verification_model = result.model_id
    record.verification_request_id = result.request_id
    record.verification_error_code = None
    record.verification_error_message = None
    record.updated_by_user_id = actor_user_id
    record.updated_at = utcnow()
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action="ai.provider.verified",
        entity_type="ai_provider",
        entity_id=record.id,
        extra={
            "provider_key": adapter.provider_key,
            "model_id": result.model_id,
            "verification_status": "connected",
            "provider_request_id": result.request_id,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
        },
    )
    db.commit()

    usage_recorded = True
    try:
        record_usage(
            db,
            workspace_id=workspace_id,
            user_id=actor_user_id,
            provider_key=adapter.provider_key,
            model_id=result.model_id,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            cached_input_tokens=result.usage.cached_input_tokens,
            cache_creation_input_tokens=result.usage.cache_creation_input_tokens,
            reasoning_tokens=result.usage.reasoning_tokens,
            total_tokens=result.usage.total_tokens,
            request_source="verification",
            status="success",
            provider_request_id=result.request_id,
            usage_metadata=result.usage.provider_usage,
        )
    except Exception:
        usage_recorded = False

    return {
        "provider_key": adapter.provider_key,
        "model_id": result.model_id,
        "status": "connected",
        "verified": True,
        "request_id": result.request_id,
        "usage": result.usage.model_dump(),
        "checked_at": checked_at,
        "usage_recorded": usage_recorded,
        "message": (
            adapter.verification_success_message
            or (
                f"{adapter.display_name} responded successfully to a minimal "
                "verification request. The request may have incurred API usage charges."
            )
        ),
    }


def resolve_selection(
    db: Session,
    *,
    workspace_id: int,
    provider_key: str,
    model_id: str,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    if not adapter.generation_available:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "provider_generation_unavailable",
                "message": (
                    f"{adapter.display_name} generation is not implemented. "
                    "Gemini, OpenAI and Anthropic Claude are available in Phase 3D."
                ),
            },
        )
    selected_model = adapter.get_model(str(model_id or "").strip())
    if selected_model is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_model",
                "message": "The selected model is not in this provider catalog.",
            },
        )
    record = _provider_record(db, workspace_id, adapter.provider_key)
    if record is None or not record.encrypted_secret:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_not_configured",
                "message": (
                    "This workspace has not configured the selected provider. "
                    "No automatic provider or model fallback is performed."
                ),
            },
        )
    if not record.is_enabled:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "provider_disabled",
                "message": "This provider is disabled for the workspace.",
            },
        )
    if selected_model.model_id not in _allowed_models(record, adapter):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "model_not_allowed",
                "message": "The selected model is not enabled for this workspace.",
            },
        )
    return {
        "provider_key": adapter.provider_key,
        "model_id": selected_model.model_id,
        "configuration_status": PROVIDER_CONFIGURED_UNVERIFIED,
        "configured": True,
        "enabled": True,
    }


def update_usage_policy(
    db: Session,
    *,
    workspace_id: int,
    actor_user_id: int,
    monthly_spending_limit_usd: Optional[float],
    has_limit: bool,
) -> AIUsagePolicy:
    if not has_limit:
        raise HTTPException(status_code=422, detail="No usage policy field was supplied.")
    if monthly_spending_limit_usd is not None and monthly_spending_limit_usd < 0:
        raise HTTPException(
            status_code=422,
            detail="Monthly spending limit cannot be negative.",
        )
    policy = get_usage_policy(db, workspace_id)
    if policy is None:
        policy = AIUsagePolicy(
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            updated_by_user_id=actor_user_id,
        )
        db.add(policy)
    policy.monthly_spending_limit_usd = monthly_spending_limit_usd
    policy.currency = "USD"
    policy.hard_limit_enabled = False
    policy.updated_by_user_id = actor_user_id
    policy.updated_at = utcnow()
    db.flush()
    return policy


def record_usage(
    db: Session,
    *,
    workspace_id: int,
    user_id: Optional[int],
    provider_key: str,
    model_id: str,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_input_tokens: Optional[int] = None,
    cache_creation_input_tokens: Optional[int] = None,
    reasoning_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    estimated_cost_usd: Optional[float] = None,
    request_source: str = "nova",
    request_type: Optional[str] = None,
    context_category: Optional[str] = None,
    crm_record_count: Optional[int] = None,
    tool_call_count: Optional[int] = None,
    duration_ms: Optional[int] = None,
    status: str = "success",
    provider_request_id: Optional[str] = None,
    usage_metadata: Optional[dict[str, Any]] = None,
    commit: bool = True,
) -> AIUsageRecord:
    adapter = _adapter_or_422(provider_key)
    if adapter.get_model(model_id) is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_model", "message": "Unknown model."},
        )
    for value, label in (
        (input_tokens, "input_tokens"),
        (output_tokens, "output_tokens"),
        (cached_input_tokens, "cached_input_tokens"),
        (cache_creation_input_tokens, "cache_creation_input_tokens"),
        (reasoning_tokens, "reasoning_tokens"),
        (total_tokens, "total_tokens"),
        (crm_record_count, "crm_record_count"),
        (tool_call_count, "tool_call_count"),
        (duration_ms, "duration_ms"),
    ):
        if value is not None and int(value) < 0:
            raise HTTPException(status_code=422, detail=f"{label} cannot be negative.")
    if (
        adapter.provider_key != "anthropic"
        and cached_input_tokens is not None
        and input_tokens is not None
        and int(cached_input_tokens) > int(input_tokens)
    ):
        raise HTTPException(
            status_code=422,
            detail="cached_input_tokens cannot exceed input_tokens.",
        )
    if estimated_cost_usd is not None and estimated_cost_usd < 0:
        raise HTTPException(
            status_code=422,
            detail="estimated_cost_usd cannot be negative.",
        )
    safe_metadata = _safe_usage_metadata(usage_metadata) or {}
    if adapter.provider_key == "openai":
        pricing = estimate_openai_cost(
            model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )
    elif adapter.provider_key == "anthropic":
        pricing = estimate_anthropic_cost(
            model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
        )
    else:
        pricing = estimate_cost_usd(
            model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )
    if estimated_cost_usd is None and pricing is not None:
        estimated_cost_usd = pricing["estimated_cost_usd"]
        safe_metadata.update(
            {
                "pricing_catalog_version": pricing["pricing_catalog_version"],
                "pricing_effective_date": pricing["pricing_effective_date"],
                "pricing_note": pricing["pricing_note"],
            }
        )
    usage = AIUsageRecord(
        workspace_id=workspace_id,
        user_id=user_id,
        provider_key=adapter.provider_key,
        model_id=model_id,
        request_source=str(request_source or "nova")[:80],
        request_type=str(request_type)[:40] if request_type else None,
        context_category=(
            str(context_category)[:40] if context_category else None
        ),
        crm_record_count=(
            int(crm_record_count) if crm_record_count is not None else None
        ),
        tool_call_count=(
            int(tool_call_count) if tool_call_count is not None else None
        ),
        duration_ms=int(duration_ms) if duration_ms is not None else None,
        input_tokens=int(input_tokens) if input_tokens is not None else None,
        output_tokens=int(output_tokens) if output_tokens is not None else None,
        cached_input_tokens=(
            int(cached_input_tokens) if cached_input_tokens is not None else None
        ),
        cache_creation_input_tokens=(
            int(cache_creation_input_tokens)
            if cache_creation_input_tokens is not None
            else None
        ),
        reasoning_tokens=(
            int(reasoning_tokens) if reasoning_tokens is not None else None
        ),
        total_tokens=int(total_tokens) if total_tokens is not None else None,
        estimated_cost_usd=estimated_cost_usd,
        status=str(status or "success")[:30],
        provider_request_id=(str(provider_request_id)[:255] if provider_request_id else None),
        usage_metadata_json=(
            json.dumps(safe_metadata, default=str) if safe_metadata else None
        ),
    )
    db.add(usage)
    if commit:
        db.commit()
        db.refresh(usage)
    else:
        db.flush()
    return usage


def _usage_window() -> tuple[datetime.datetime, datetime.datetime]:
    now = datetime.datetime.now(datetime.timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


def _usage_totals(query) -> dict[str, Any]:
    row = query.with_entities(
        func.count(AIUsageRecord.id),
        func.coalesce(func.sum(AIUsageRecord.input_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.output_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.cached_input_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.cache_creation_input_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.reasoning_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.crm_record_count), 0),
        func.coalesce(func.sum(AIUsageRecord.tool_call_count), 0),
        func.sum(AIUsageRecord.estimated_cost_usd),
    ).one()
    return {
        "request_count": int(row[0] or 0),
        "input_tokens": int(row[1] or 0),
        "output_tokens": int(row[2] or 0),
        "cached_input_tokens": int(row[3] or 0),
        "cache_creation_input_tokens": int(row[4] or 0),
        "reasoning_tokens": int(row[5] or 0),
        "total_tokens": int(row[6] or 0),
        "crm_record_count": int(row[7] or 0),
        "tool_call_count": int(row[8] or 0),
        "estimated_cost_usd": float(row[9]) if row[9] is not None else None,
    }


def _usage_breakdown(
    query,
    *,
    group_column,
    label_resolver,
) -> list[dict[str, Any]]:
    rows = (
        query.with_entities(
            group_column,
            func.count(AIUsageRecord.id),
            func.coalesce(func.sum(AIUsageRecord.input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.output_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.cached_input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.cache_creation_input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.reasoning_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
            func.sum(AIUsageRecord.estimated_cost_usd),
        )
        .group_by(group_column)
        .order_by(func.sum(AIUsageRecord.total_tokens).desc())
        .all()
    )
    result = []
    for row in rows:
        key = str(row[0] if row[0] is not None else "unattributed")
        result.append(
            {
                "key": key,
                "label": label_resolver(key),
                "request_count": int(row[1] or 0),
                "input_tokens": int(row[2] or 0),
                "output_tokens": int(row[3] or 0),
                "cached_input_tokens": int(row[4] or 0),
                "cache_creation_input_tokens": int(row[5] or 0),
                "reasoning_tokens": int(row[6] or 0),
                "total_tokens": int(row[7] or 0),
                "estimated_cost_usd": (
                    float(row[8]) if row[8] is not None else None
                ),
            }
        )
    return result


def usage_summary(db: Session, *, workspace_id: int) -> dict[str, Any]:
    start, end = _usage_window()
    query = db.query(AIUsageRecord).filter(
        AIUsageRecord.workspace_id == workspace_id,
        AIUsageRecord.created_at >= start.replace(tzinfo=None),
        AIUsageRecord.created_at < end.replace(tzinfo=None),
    )
    adapters = {adapter.provider_key: adapter for adapter in list_adapters()}
    provider_labels = {
        key: adapter.display_name for key, adapter in adapters.items()
    }
    model_labels = {
        model.model_id: model.display_name
        for adapter in adapters.values()
        for model in adapter.models
    }
    users = {
        user.id: user.name
        for user in db.query(User)
        .join(AIUsageRecord, AIUsageRecord.user_id == User.id)
        .filter(AIUsageRecord.workspace_id == workspace_id)
        .distinct()
        .all()
    }
    return {
        "period_start": start,
        "period_end": end,
        "currency": "USD",
        "totals": _usage_totals(query),
        "providers": _usage_breakdown(
            query,
            group_column=AIUsageRecord.provider_key,
            label_resolver=lambda key: provider_labels.get(key, key),
        ),
        "models": _usage_breakdown(
            query,
            group_column=AIUsageRecord.model_id,
            label_resolver=lambda key: model_labels.get(key, key),
        ),
        "users": _usage_breakdown(
            query,
            group_column=AIUsageRecord.user_id,
            label_resolver=lambda key: users.get(int(key), "Unattributed")
            if key.isdigit()
            else "Unattributed",
        ),
        "spending_policy": serialize_policy(get_usage_policy(db, workspace_id)),
        "enforcement_status": USAGE_NOT_ENFORCED,
        "notice": USAGE_NOTICE,
    }
