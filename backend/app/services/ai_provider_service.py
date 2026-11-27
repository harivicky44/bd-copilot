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
    CredentialEncryptionUnavailable,
    InvalidCredentialSecret,
    decrypt_secret,
    encrypt_secret,
    encryption_status,
)
from backend.app.ai.errors import AIProviderError, AIUnsupportedProviderError
from backend.app.ai.registry import get_adapter, list_adapters
from backend.app.models.models import (
    AICrmContextPolicy,
    AIProviderCredential,
    utcnow,
)
from backend.app.services.ai_context_policy_service import policy_status
from backend.app.services.ai_usage_service import (
    budget_overview,
    reserve_verification,
    settle_reservation,
)
from backend.app.services.audit_service import record_crm_audit


PROVIDER_NOT_CONFIGURED = "not_configured"
PROVIDER_DISABLED = "disabled"
PROVIDER_CONFIGURED_UNVERIFIED = "configured_unverified"
PROVIDER_VERIFICATION_FAILED = "verification_failed"
PROVIDER_CONNECTED = "connected"

VERIFICATION_NOTE = (
    "Connection verification is unavailable until the corresponding provider "
    "adapter is implemented."
)
VERIFICATION_MAX_OUTPUT_TOKENS = {
    "gemini": 8,
    "openai": 256,
    "anthropic": 2048,
}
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
    budget = budget_overview(db, workspace_id)
    return {
        "encryption": {
            **encryption_status(),
            "key_versions_in_use": credential_key_inventory(db, workspace_id),
        },
        "providers": providers,
        "spending_policy": budget["spending_policy"],
        "budget": budget["budget"],
        "alerts": budget["alerts"],
        "notice": (
            "Workspace credentials are encrypted at rest. Provider calls are "
            "budget-checked and attributable. Gemini, OpenAI and Anthropic Claude "
            "are implemented for explicit-text and approved CRM-context requests. "
            "There is no automatic provider fallback."
        ),
    }


def credential_key_inventory(db: Session, workspace_id: int) -> list[dict[str, Any]]:
    rows = (
        db.query(
            AIProviderCredential.encryption_key_version,
            func.count(AIProviderCredential.id),
        )
        .filter(
            AIProviderCredential.workspace_id == workspace_id,
            AIProviderCredential.encrypted_secret.is_not(None),
        )
        .group_by(AIProviderCredential.encryption_key_version)
        .all()
    )
    return [
        {
            "version": int(version) if version is not None else None,
            "credential_count": int(count),
        }
        for version, count in rows
    ]


def reencrypt_workspace_credentials(
    db: Session,
    request: Request,
    *,
    workspace_id: int,
    actor_user_id: int,
) -> dict[str, Any]:
    status = encryption_status()
    if not status.get("configured"):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "credential_encryption_unavailable",
                "message": status.get(
                    "message",
                    "Credential encryption is unavailable on this server.",
                ),
            },
        )
    active_version = int(status["active_key_version"])
    records = (
        db.query(AIProviderCredential)
        .filter(
            AIProviderCredential.workspace_id == workspace_id,
            AIProviderCredential.encrypted_secret.is_not(None),
        )
        .order_by(AIProviderCredential.id)
        .all()
    )
    reencrypted = 0
    current = 0
    try:
        for record in records:
            if record.encryption_key_version == active_version:
                current += 1
                continue
            plaintext = decrypt_secret(
                record.encrypted_secret,
                key_version=record.encryption_key_version,
                workspace_id=workspace_id,
                provider_key=record.provider_key,
            )
            ciphertext, new_version = encrypt_secret(
                plaintext,
                workspace_id=workspace_id,
                provider_key=record.provider_key,
            )
            record.encrypted_secret = ciphertext
            record.encryption_key_version = new_version
            record.updated_by_user_id = actor_user_id
            record.updated_at = utcnow()
            reencrypted += 1
    except (
        CredentialEncryptionUnavailable,
        CredentialDecryptionError,
        TypeError,
    ) as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail={
                "code": "credential_rotation_key_unavailable",
                "message": (
                    "Credential rotation stopped because a stored key version "
                    "could not be decrypted. Keep retired keys available and "
                    "replace the affected credential if necessary."
                ),
            },
        ) from exc
    record_crm_audit(
        db,
        request=request,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action="ai.credentials.reencrypted",
        entity_type="ai_provider_credential",
        entity_id=None,
        extra={
            "active_key_version": active_version,
            "reencrypted_count": reencrypted,
            "already_current_count": current,
        },
    )
    db.commit()
    return {
        "status": "success",
        "active_key_version": active_version,
        "reencrypted_count": reencrypted,
        "already_current_count": current,
        "key_versions_in_use": credential_key_inventory(db, workspace_id),
        "message": (
            "Workspace credentials were re-encrypted with the active key version. "
            "Verify them before removing retired keys from the server key ring."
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
    reservation_id = reserve_verification(
        workspace_id=workspace_id,
        user_id=actor_user_id,
        provider_key=adapter.provider_key,
        model_id=selected,
        max_output_tokens=VERIFICATION_MAX_OUTPUT_TOKENS[adapter.provider_key],
        estimated_input_tokens=64,
    )["reservation_id"]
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
            usage_recorded = settle_reservation(
                reservation_id,
                usage=None,
                status="failed",
                usage_recorder=record_usage,
                usage_metadata={"error_code": exc.code},
                request_source="verification",
                request_type="provider_verification",
                error_code=exc.code,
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
        usage_recorded = True
        try:
            usage_recorded = settle_reservation(
                reservation_id,
                usage=None,
                status="failed",
                usage_recorder=record_usage,
                usage_metadata={"error_code": "provider_error"},
                request_source="verification",
                request_type="provider_verification",
                error_code="provider_error",
            )
        except Exception:
            usage_recorded = False
        raise HTTPException(
            status_code=502,
            detail={
                "code": "provider_verification_failed",
                "message": f"{adapter.display_name} verification failed safely.",
                "usage_recorded": usage_recorded,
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
        usage_recorded = settle_reservation(
            reservation_id,
            usage=result.usage,
            status="success",
            usage_recorder=record_usage,
            provider_request_id=result.request_id,
            usage_metadata=result.usage.provider_usage,
            request_source="verification",
            request_type="provider_verification",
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


# Re-export the enforcing usage service under the established provider-service
# API so existing route/service imports remain stable.
from backend.app.services.ai_usage_service import (  # noqa: E402
    get_usage_policy,
    record_usage,
    serialize_policy,
    update_usage_policy,
    usage_summary,
)
