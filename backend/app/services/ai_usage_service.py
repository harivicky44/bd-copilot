"""Atomic AI usage budgets, reservations and cost accounting.

The reservation path is deliberately separate from the request session. It opens
a short write transaction before every external provider call, computes the
maximum estimated exposure, checks every configured limit, and inserts a pending
reservation. SQLite uses ``BEGIN IMMEDIATE`` so concurrent workers serialize the
check-and-reserve step; other databases lock the workspace row.

Provider-reported usage is settled once. Requests that may have reached a
provider but lack a reliable usage figure become ``uncertain`` and retain their
reserved exposure rather than being silently released.
"""

from __future__ import annotations

import datetime
import json
import math
from typing import Any, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import case, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.ai.anthropic_pricing import (
    CATALOG_VERSION as ANTHROPIC_PRICING_VERSION,
    PRICING_NOTE as ANTHROPIC_PRICING_NOTE,
    estimate_cost_usd as estimate_anthropic_cost,
)
from backend.app.ai.errors import AIUnsupportedProviderError
from backend.app.ai.openai_pricing import (
    CATALOG_VERSION as OPENAI_PRICING_VERSION,
    PRICING_NOTE as OPENAI_PRICING_NOTE,
    estimate_cost_usd as estimate_openai_cost,
)
from backend.app.ai.pricing import (
    CATALOG_VERSION as GEMINI_PRICING_VERSION,
    PRICING_NOTE as GEMINI_PRICING_NOTE,
    estimate_cost_usd as estimate_gemini_cost,
)
from backend.app.ai.registry import get_adapter, list_adapters
from backend.app.ai.types import AIRequest, AIUsage
from backend.app.database import SessionLocal
from backend.app.models.models import (
    AIUsageAlert,
    AIUsagePolicy,
    AIUsageRecord,
    AIUsageReservation,
    User,
    Workspace,
    utcnow,
)
from backend.app.services.audit_service import record_crm_audit


ENFORCEMENT_ENFORCED = "enforced"
ENFORCEMENT_NOT_CONFIGURED = "not_configured"
USAGE_NOTICE = (
    "Limits are enforced with atomic pre-request reservations. Costs are "
    "application estimates from versioned published price catalogs, never "
    "provider invoices. Reserved or uncertain exposure remains held until it is "
    "settled or the request is reconciled."
)
RESERVATION_TTL = datetime.timedelta(minutes=15)
TOKEN_ESTIMATOR_VERSION = "phase3f-conservative-v1"
MEASUREMENT_PROVIDER_REPORTED = "provider_reported"
MEASUREMENT_ESTIMATED = "estimated"
MEASUREMENT_UNCERTAIN = "uncertain"

_COST_LIMIT_FIELDS = (
    "monthly_spending_limit_usd",
    "daily_spending_limit_usd",
    "per_user_monthly_limit_usd",
)


def _adapter_or_422(provider_key: str):
    try:
        return get_adapter(provider_key)
    except AIUnsupportedProviderError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


def _naive_utc(value: Optional[datetime.datetime] = None) -> datetime.datetime:
    if value is None:
        return utcnow()
    if value.tzinfo is not None:
        return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return value


def _aware(value: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


def _month_window(now: Optional[datetime.datetime] = None) -> tuple[datetime.datetime, datetime.datetime]:
    current = _naive_utc(now)
    start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


def _day_window(now: Optional[datetime.datetime] = None) -> tuple[datetime.datetime, datetime.datetime]:
    current = _naive_utc(now)
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + datetime.timedelta(days=1)


def _load_json(value: Optional[str], default):
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError):
        return default
    return parsed


def provider_limits(policy: Optional[AIUsagePolicy]) -> dict[str, float]:
    if policy is None:
        return {}
    raw = _load_json(policy.provider_limits_json, {})
    if not isinstance(raw, dict):
        return {}
    limits: dict[str, float] = {}
    for key, value in raw.items():
        if key not in {adapter.provider_key for adapter in list_adapters()}:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number >= 0:
            limits[key] = number
    return limits


def _has_any_limit(policy: Optional[AIUsagePolicy]) -> bool:
    if policy is None:
        return False
    return any(
        getattr(policy, field) is not None
        for field in (
            "monthly_spending_limit_usd",
            "per_user_monthly_limit_usd",
            "daily_spending_limit_usd",
            "monthly_token_limit",
            "monthly_request_limit",
            "daily_request_limit",
            "per_request_input_token_cap",
            "per_request_output_token_cap",
        )
    ) or bool(provider_limits(policy))


def serialize_policy(policy: Optional[AIUsagePolicy]) -> dict[str, Any]:
    limits = provider_limits(policy)
    enabled = bool(policy and policy.hard_limit_enabled and _has_any_limit(policy))
    return {
        "monthly_spending_limit_usd": (
            policy.monthly_spending_limit_usd if policy else None
        ),
        "provider_limits_usd": limits,
        "per_user_monthly_limit_usd": (
            policy.per_user_monthly_limit_usd if policy else None
        ),
        "daily_spending_limit_usd": (
            policy.daily_spending_limit_usd if policy else None
        ),
        "monthly_token_limit": policy.monthly_token_limit if policy else None,
        "monthly_request_limit": policy.monthly_request_limit if policy else None,
        "daily_request_limit": policy.daily_request_limit if policy else None,
        "per_request_input_token_cap": (
            policy.per_request_input_token_cap if policy else None
        ),
        "per_request_output_token_cap": (
            policy.per_request_output_token_cap if policy else None
        ),
        "warning_threshold_percent": (
            policy.warning_threshold_percent if policy else 80
        ),
        "critical_threshold_percent": (
            policy.critical_threshold_percent if policy else 95
        ),
        "currency": "USD",
        "hard_limit_enabled": bool(policy and policy.hard_limit_enabled),
        "limit_configured": _has_any_limit(policy),
        "enforced": enabled,
        "enforcement_status": (
            ENFORCEMENT_ENFORCED if enabled else ENFORCEMENT_NOT_CONFIGURED
        ),
        "notice": USAGE_NOTICE,
    }


def get_usage_policy(db: Session, workspace_id: int) -> Optional[AIUsagePolicy]:
    return (
        db.query(AIUsagePolicy)
        .filter(AIUsagePolicy.workspace_id == workspace_id)
        .first()
    )


def budget_overview(db: Session, workspace_id: int) -> dict[str, Any]:
    policy = get_usage_policy(db, workspace_id)
    snapshot = _snapshot(
        db,
        workspace_id=workspace_id,
        provider_key="gemini",
        user_id=None,
    )
    spending = serialize_policy(policy)
    monthly_limit = policy.monthly_spending_limit_usd if policy else None
    remaining = None
    utilization = None
    if monthly_limit is not None:
        remaining = max(0.0, float(monthly_limit) - snapshot["workspace_month_cost_usd"])
        utilization = (
            (snapshot["workspace_month_cost_usd"] / float(monthly_limit)) * 100.0
            if monthly_limit > 0
            else None
        )
    return {
        "spending_policy": spending,
        "budget": {
            "monthly_limit_usd": monthly_limit,
            "used_estimated_usd": round(snapshot["workspace_month_cost_usd"], 8),
            "reported_estimated_usd": round(snapshot["reported_cost_usd"], 8),
            "reserved_estimated_usd": round(snapshot["reserved_cost_usd"], 8),
            "remaining_estimated_usd": remaining,
            "utilization_percent": (
                round(utilization, 2) if utilization is not None else None
            ),
            "warning_threshold_percent": spending["warning_threshold_percent"],
            "critical_threshold_percent": spending["critical_threshold_percent"],
        },
        "alerts": _alerts_payload(db, workspace_id, snapshot["period_start"]),
    }


def update_usage_policy(
    db: Session,
    *,
    workspace_id: int,
    actor_user_id: int,
    changes: dict[str, Any],
) -> AIUsagePolicy:
    allowed = {
        "monthly_spending_limit_usd",
        "provider_limits_usd",
        "per_user_monthly_limit_usd",
        "daily_spending_limit_usd",
        "monthly_token_limit",
        "monthly_request_limit",
        "daily_request_limit",
        "per_request_input_token_cap",
        "per_request_output_token_cap",
        "warning_threshold_percent",
        "critical_threshold_percent",
    }
    unknown = set(changes) - allowed
    if unknown:
        raise HTTPException(status_code=422, detail="Unknown usage policy field.")
    if not changes:
        raise HTTPException(status_code=422, detail="No usage policy field was supplied.")

    money_fields = (
        "monthly_spending_limit_usd",
        "per_user_monthly_limit_usd",
        "daily_spending_limit_usd",
    )
    for field in money_fields:
        if field in changes:
            value = changes[field]
            if value is not None and float(value) < 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"{field} cannot be negative.",
                )
    for field in (
        "monthly_token_limit",
        "monthly_request_limit",
        "daily_request_limit",
        "per_request_input_token_cap",
        "per_request_output_token_cap",
    ):
        if field in changes:
            value = changes[field]
            if value is not None and int(value) < 1:
                raise HTTPException(
                    status_code=422,
                    detail=f"{field} must be at least 1 when configured.",
                )

    warning = changes.get("warning_threshold_percent")
    critical = changes.get("critical_threshold_percent")
    policy = get_usage_policy(db, workspace_id)
    effective_warning = (
        warning
        if warning is not None
        else (policy.warning_threshold_percent if policy else 80)
    )
    effective_critical = (
        critical
        if critical is not None
        else (policy.critical_threshold_percent if policy else 95)
    )
    if not (0 <= int(effective_warning) <= 100):
        raise HTTPException(status_code=422, detail="Warning threshold must be 0-100.")
    if not (0 <= int(effective_critical) <= 100):
        raise HTTPException(status_code=422, detail="Critical threshold must be 0-100.")
    if int(effective_warning) > int(effective_critical):
        raise HTTPException(
            status_code=422,
            detail="Warning threshold cannot exceed the critical threshold.",
        )

    provider_map: dict[str, float] = {}
    if "provider_limits_usd" in changes:
        raw = changes["provider_limits_usd"] or {}
        if not isinstance(raw, dict):
            raise HTTPException(
                status_code=422,
                detail="provider_limits_usd must be an object.",
            )
        known = {adapter.provider_key for adapter in list_adapters()}
        for key, value in raw.items():
            if key not in known:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown provider limit: {key}",
                )
            if value is None:
                continue
            amount = float(value)
            if amount < 0:
                raise HTTPException(
                    status_code=422,
                    detail="Provider limits cannot be negative.",
                )
            provider_map[key] = amount

    if policy is None:
        policy = AIUsagePolicy(
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            updated_by_user_id=actor_user_id,
        )
        db.add(policy)

    for field in (
        "monthly_spending_limit_usd",
        "per_user_monthly_limit_usd",
        "daily_spending_limit_usd",
        "monthly_token_limit",
        "monthly_request_limit",
        "daily_request_limit",
        "per_request_input_token_cap",
        "per_request_output_token_cap",
        "warning_threshold_percent",
        "critical_threshold_percent",
    ):
        if field in changes:
            value = changes[field]
            if field in (
                "monthly_token_limit",
                "monthly_request_limit",
                "daily_request_limit",
                "per_request_input_token_cap",
                "per_request_output_token_cap",
            ) and value is not None:
                value = int(value)
            if field in money_fields and value is not None:
                value = float(value)
            setattr(policy, field, value)
    if "provider_limits_usd" in changes:
        policy.provider_limits_json = json.dumps(provider_map) if provider_map else None
    policy.currency = "USD"
    policy.hard_limit_enabled = _has_any_limit(policy)
    policy.updated_by_user_id = actor_user_id
    policy.updated_at = utcnow()
    db.flush()
    return policy


def estimate_request_input_tokens(request: AIRequest) -> int:
    chars = sum(len(message.content or "") for message in request.messages)
    if request.tools:
        chars += len(json.dumps(request.tools, default=str, separators=(",", ":")))
    if request.json_schema:
        chars += len(json.dumps(request.json_schema, default=str, separators=(",", ":")))
    return max(1, math.ceil(chars / 3)) + 64


def _pricing(
    provider_key: str,
    model_id: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: Optional[int] = None,
    cache_creation_input_tokens: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    if provider_key == "openai":
        return estimate_openai_cost(
            model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )
    if provider_key == "anthropic":
        return estimate_anthropic_cost(
            model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
        )
    return estimate_gemini_cost(
        model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached_input_tokens,
    )


def _record_usage_sum(
    db: Session,
    *,
    workspace_id: int,
    start: datetime.datetime,
    end: datetime.datetime,
    provider_key: Optional[str] = None,
    user_id: Optional[int] = None,
) -> dict[str, Any]:
    query = db.query(
        func.count(AIUsageRecord.id),
        func.coalesce(func.sum(AIUsageRecord.estimated_cost_usd), 0.0),
        func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
        func.coalesce(
            func.sum(case((AIUsageRecord.status == "failed", 1), else_=0)), 0
        ),
        func.coalesce(
            func.sum(case((AIUsageRecord.status == "cancelled", 1), else_=0)), 0
        ),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageRecord.usage_measurement == MEASUREMENT_UNCERTAIN, 1),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (
                        AIUsageRecord.request_source == "verification",
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (
                        AIUsageRecord.request_source == "verification",
                        AIUsageRecord.estimated_cost_usd,
                    ),
                    else_=0.0,
                )
            ),
            0.0,
        ),
    ).filter(
        AIUsageRecord.workspace_id == workspace_id,
        AIUsageRecord.created_at >= start,
        AIUsageRecord.created_at < end,
    )
    if provider_key is not None:
        query = query.filter(AIUsageRecord.provider_key == provider_key)
    if user_id is not None:
        query = query.filter(AIUsageRecord.user_id == user_id)
    row = query.one()
    return {
        "request_count": int(row[0] or 0),
        "cost_usd": float(row[1] or 0.0),
        "tokens": int(row[2] or 0),
        "failed_count": int(row[3] or 0),
        "cancelled_count": int(row[4] or 0),
        "uncertain_count": int(row[5] or 0),
        "verification_count": int(row[6] or 0),
        "verification_cost_usd": float(row[7] or 0.0),
    }


def _active_reservations_sum(
    db: Session,
    *,
    workspace_id: int,
    start: datetime.datetime,
    end: datetime.datetime,
    provider_key: Optional[str] = None,
    user_id: Optional[int] = None,
    now: datetime.datetime,
) -> dict[str, Any]:
    query = db.query(
        func.count(AIUsageReservation.id),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageReservation.status == "reserved", AIUsageReservation.reserved_cost_usd),
                    else_=0.0,
                )
            ),
            0.0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageReservation.status == "reserved", AIUsageReservation.reserved_total_tokens),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageReservation.status == "reserved", 1),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageReservation.status == "uncertain", 1),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (AIUsageReservation.status == "uncertain", AIUsageReservation.reserved_total_tokens),
                    else_=0,
                )
            ),
            0,
        ),
    ).filter(
        AIUsageReservation.workspace_id == workspace_id,
        AIUsageReservation.created_at >= start,
        AIUsageReservation.created_at < end,
        AIUsageReservation.status.in_(["reserved", "uncertain"]),
    )
    if provider_key is not None:
        query = query.filter(AIUsageReservation.provider_key == provider_key)
    if user_id is not None:
        query = query.filter(AIUsageReservation.user_id == user_id)
    row = query.one()
    return {
        "active_reserved_count": int(row[3] or 0),
        "reserved_cost_usd": float(row[1] or 0.0),
        "reserved_tokens": int(row[2] or 0),
        "uncertain_reservation_count": int(row[4] or 0),
        "uncertain_reserved_tokens": int(row[5] or 0),
        "all_reserved_tokens": int(row[2] or 0) + int(row[5] or 0),
    }


def _snapshot(
    db: Session,
    *,
    workspace_id: int,
    provider_key: str,
    user_id: Optional[int],
    now: Optional[datetime.datetime] = None,
) -> dict[str, Any]:
    current = _naive_utc(now)
    month_start, month_end = _month_window(current)
    day_start, day_end = _day_window(current)
    month = _record_usage_sum(
        db, workspace_id=workspace_id, start=month_start, end=month_end
    )
    day = _record_usage_sum(
        db, workspace_id=workspace_id, start=day_start, end=day_end
    )
    provider_month = _record_usage_sum(
        db,
        workspace_id=workspace_id,
        start=month_start,
        end=month_end,
        provider_key=provider_key,
    )
    user_month = (
        _record_usage_sum(
            db,
            workspace_id=workspace_id,
            start=month_start,
            end=month_end,
            user_id=user_id,
        )
        if user_id is not None
        else {"request_count": 0, "cost_usd": 0.0, "tokens": 0}
    )
    active_month = _active_reservations_sum(
        db,
        workspace_id=workspace_id,
        start=month_start,
        end=month_end,
        now=current,
    )
    active_day = _active_reservations_sum(
        db,
        workspace_id=workspace_id,
        start=day_start,
        end=day_end,
        now=current,
    )
    active_provider = _active_reservations_sum(
        db,
        workspace_id=workspace_id,
        start=month_start,
        end=month_end,
        provider_key=provider_key,
        now=current,
    )
    active_user = (
        _active_reservations_sum(
            db,
            workspace_id=workspace_id,
            start=month_start,
            end=month_end,
            user_id=user_id,
            now=current,
        )
        if user_id is not None
        else {"active_reserved_count": 0, "reserved_cost_usd": 0.0, "reserved_tokens": 0}
    )
    return {
        "period_start": month_start,
        "period_end": month_end,
        "day_start": day_start,
        "day_end": day_end,
        "workspace_month_cost_usd": month["cost_usd"] + active_month["reserved_cost_usd"],
        "workspace_month_tokens": month["tokens"] + active_month["all_reserved_tokens"],
        "workspace_month_requests": (
            month["request_count"] + active_month["active_reserved_count"]
        ),
        "workspace_day_cost_usd": day["cost_usd"] + active_day["reserved_cost_usd"],
        "workspace_day_requests": day["request_count"] + active_day["active_reserved_count"],
        "provider_month_cost_usd": (
            provider_month["cost_usd"] + active_provider["reserved_cost_usd"]
        ),
        "user_month_cost_usd": (
            user_month["cost_usd"] + active_user["reserved_cost_usd"]
        ),
        "reported_cost_usd": month["cost_usd"],
        "reported_tokens": month["tokens"],
        "reserved_cost_usd": active_month["reserved_cost_usd"],
        "reserved_tokens": active_month["reserved_tokens"],
        "active_reserved_count": active_month["active_reserved_count"],
        "month": month,
        "day": day,
        "provider_month": provider_month,
        "user_month": user_month,
    }


def expire_stale_reservations(workspace_id: int, *, now: Optional[datetime.datetime] = None) -> int:
    current = _naive_utc(now)
    with SessionLocal() as db:
        stale_ids = [
            row[0]
            for row in db.query(AIUsageReservation.id)
            .filter(
                AIUsageReservation.workspace_id == workspace_id,
                AIUsageReservation.status == "reserved",
                AIUsageReservation.expires_at.is_not(None),
                AIUsageReservation.expires_at <= current,
            )
            .order_by(AIUsageReservation.id)
            .limit(50)
            .all()
        ]
    for reservation_id in stale_ids:
        try:
            settle_reservation(
                reservation_id,
                usage=None,
                status="failed",
                usage_recorder=record_usage,
                usage_metadata={"reason": "reservation_expired"},
                error_code="reservation_expired",
            )
        except Exception:
            continue
    return len(stale_ids)


def _begin_write(db: Session) -> None:
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def _write_error(reason: str, snapshot: dict[str, Any], limit: str) -> HTTPException:
    return HTTPException(
        status_code=402,
        detail={
            "code": "ai_budget_exceeded",
            "message": (
                "This provider request would exceed an enforced workspace AI budget."
            ),
            "reason": reason,
            "limit_type": limit,
            "budget": {
                "period_start": _aware(snapshot["period_start"]).isoformat(),
                "period_end": _aware(snapshot["period_end"]).isoformat(),
                "workspace_month_estimate_usd": round(
                    snapshot["workspace_month_cost_usd"], 8
                ),
                "workspace_month_tokens": snapshot["workspace_month_tokens"],
                "workspace_month_requests": snapshot["workspace_month_requests"],
            },
        },
    )


def _reserve_exposure(
    *,
    workspace_id: int,
    user_id: Optional[int],
    provider_key: str,
    model_id: str,
    estimated_input_tokens: int,
    max_output_tokens: int,
    request_source: str,
    request_type: Optional[str],
    context_category: Optional[str],
    pricing: Optional[dict[str, Any]],
    reserved_cost_usd: Optional[float],
) -> dict[str, Any]:
    expire_stale_reservations(workspace_id)
    reserved_tokens = int(estimated_input_tokens) + int(max_output_tokens)
    with SessionLocal() as db:
        _begin_write(db)
        try:
            if db.bind is not None and db.bind.dialect.name != "sqlite":
                db.query(Workspace).filter(Workspace.id == workspace_id).with_for_update().first()
            policy = get_usage_policy(db, workspace_id)
            snapshot = _snapshot(
                db,
                workspace_id=workspace_id,
                provider_key=provider_key,
                user_id=user_id,
            )
            reasons: list[tuple[str, str]] = []
            cost_limits = bool(
                policy
                and (
                    policy.monthly_spending_limit_usd is not None
                    or policy.daily_spending_limit_usd is not None
                    or policy.per_user_monthly_limit_usd is not None
                    or provider_limits(policy).get(provider_key) is not None
                )
            )
            if cost_limits and reserved_cost_usd is None:
                raise HTTPException(
                    status_code=402,
                    detail={
                        "code": "ai_pricing_unavailable",
                        "message": (
                            "This model has no versioned price entry, so the enforced "
                            "spending limit cannot be reserved safely."
                        ),
                    },
                )
            if policy is not None:
                monthly = policy.monthly_spending_limit_usd
                if monthly is not None and snapshot["workspace_month_cost_usd"] + (reserved_cost_usd or 0) > monthly:
                    reasons.append(("workspace_monthly_spending", "workspace_monthly_spending_limit_usd"))
                daily = policy.daily_spending_limit_usd
                if daily is not None and snapshot["workspace_day_cost_usd"] + (reserved_cost_usd or 0) > daily:
                    reasons.append(("workspace_daily_spending", "daily_spending_limit_usd"))
                provider_limit = provider_limits(policy).get(provider_key)
                if provider_limit is not None and snapshot["provider_month_cost_usd"] + (reserved_cost_usd or 0) > provider_limit:
                    reasons.append(("provider_monthly_spending", "provider_limit"))
                user_limit = policy.per_user_monthly_limit_usd
                if user_limit is not None and snapshot["user_month_cost_usd"] + (reserved_cost_usd or 0) > user_limit:
                    reasons.append(("user_monthly_spending", "per_user_monthly_limit_usd"))
                if policy.monthly_token_limit is not None and snapshot["workspace_month_tokens"] + reserved_tokens > policy.monthly_token_limit:
                    reasons.append(("workspace_monthly_tokens", "monthly_token_limit"))
                if policy.monthly_request_limit is not None and snapshot["workspace_month_requests"] + 1 > policy.monthly_request_limit:
                    reasons.append(("workspace_monthly_requests", "monthly_request_limit"))
                if policy.daily_request_limit is not None and snapshot["workspace_day_requests"] + 1 > policy.daily_request_limit:
                    reasons.append(("workspace_daily_requests", "daily_request_limit"))
            if reasons:
                reason, limit = reasons[0]
                raise _write_error(reason, snapshot, limit)

            now = utcnow()
            reservation = AIUsageReservation(
                workspace_id=workspace_id,
                user_id=user_id,
                provider_key=provider_key,
                model_id=model_id,
                request_source=str(request_source or "nova")[:80],
                request_type=str(request_type)[:40] if request_type else None,
                context_category=(
                    str(context_category)[:40] if context_category else None
                ),
                status="reserved",
                reserved_input_tokens=int(estimated_input_tokens),
                reserved_output_tokens=int(max_output_tokens),
                reserved_total_tokens=reserved_tokens,
                reserved_cost_usd=reserved_cost_usd,
                pricing_catalog_version=(
                    pricing["pricing_catalog_version"] if pricing else None
                ),
                pricing_effective_date=(
                    pricing["pricing_effective_date"] if pricing else None
                ),
                created_at=now,
                expires_at=now + RESERVATION_TTL,
                updated_at=now,
            )
            db.add(reservation)
            db.commit()
            db.refresh(reservation)
            result = {
                "reservation_id": reservation.id,
                "estimated_input_tokens": reservation.reserved_input_tokens,
                "max_output_tokens": reservation.reserved_output_tokens,
                "reserved_total_tokens": reservation.reserved_total_tokens,
                "reserved_cost_usd": reservation.reserved_cost_usd,
                "pricing_catalog_version": reservation.pricing_catalog_version,
                "pricing_effective_date": reservation.pricing_effective_date,
                "status": reservation.status,
            }
        except Exception:
            db.rollback()
            raise
    try:
        refresh_usage_alerts(workspace_id, provider_key=provider_key, user_id=user_id)
    except Exception:
        pass
    return result


def reserve_request(
    *,
    workspace_id: int,
    user_id: int,
    provider_key: str,
    model_id: str,
    request: AIRequest,
    request_source: str,
    request_type: Optional[str],
    context_category: Optional[str] = None,
) -> dict[str, Any]:
    adapter = _adapter_or_422(provider_key)
    model = adapter.get_model(model_id)
    if model is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "unsupported_model", "message": "Unknown model."},
        )
    policy = None
    with SessionLocal() as db:
        policy = get_usage_policy(db, workspace_id)
        estimated_input_tokens = estimate_request_input_tokens(request)
        output_cap = request.max_output_tokens or model.capabilities.max_output_tokens
        if policy and policy.per_request_output_token_cap is not None:
            output_cap = min(output_cap, policy.per_request_output_token_cap)
        output_cap = min(int(output_cap), model.capabilities.max_output_tokens)
        if policy and policy.per_request_input_token_cap is not None:
            if estimated_input_tokens > policy.per_request_input_token_cap:
                raise HTTPException(
                    status_code=413,
                    detail={
                        "code": "ai_input_token_cap_exceeded",
                        "message": (
                            "The estimated prompt exceeds the workspace per-request "
                            "input-token cap."
                        ),
                        "estimated_input_tokens": estimated_input_tokens,
                        "per_request_input_token_cap": policy.per_request_input_token_cap,
                    },
                )
        if estimated_input_tokens > model.capabilities.max_context_tokens:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "ai_input_token_cap_exceeded",
                    "message": "The estimated prompt exceeds this model's context window.",
                    "estimated_input_tokens": estimated_input_tokens,
                    "max_context_tokens": model.capabilities.max_context_tokens,
                },
            )
    pricing = _pricing(
        adapter.provider_key,
        model_id,
        input_tokens=estimated_input_tokens,
        output_tokens=output_cap,
    )
    result = _reserve_exposure(
        workspace_id=workspace_id,
        user_id=user_id,
        provider_key=adapter.provider_key,
        model_id=model_id,
        estimated_input_tokens=estimated_input_tokens,
        max_output_tokens=output_cap,
        request_source=request_source,
        request_type=request_type,
        context_category=context_category,
        pricing=pricing,
        reserved_cost_usd=pricing["estimated_cost_usd"] if pricing else None,
    )
    result["estimated_input_tokens"] = estimated_input_tokens
    result["max_output_tokens"] = output_cap
    return result


def reserve_verification(
    *,
    workspace_id: int,
    user_id: int,
    provider_key: str,
    model_id: str,
    max_output_tokens: int,
    estimated_input_tokens: int = 64,
) -> dict[str, Any]:
    pricing = _pricing(
        provider_key,
        model_id,
        input_tokens=estimated_input_tokens,
        output_tokens=max_output_tokens,
    )
    return _reserve_exposure(
        workspace_id=workspace_id,
        user_id=user_id,
        provider_key=provider_key,
        model_id=model_id,
        estimated_input_tokens=estimated_input_tokens,
        max_output_tokens=max_output_tokens,
        request_source="verification",
        request_type="provider_verification",
        context_category=None,
        pricing=pricing,
        reserved_cost_usd=pricing["estimated_cost_usd"] if pricing else None,
    )


def _settle_in_session(
    db: Session,
    reservation: AIUsageReservation,
    *,
    usage: Optional[AIUsage],
    status: str,
    usage_recorder: Callable,
    provider_request_id: Optional[str],
    usage_metadata: Optional[dict[str, Any]],
    duration_ms: Optional[int],
    context_category: Optional[str],
    crm_record_count: Optional[int],
    tool_call_count: Optional[int],
    request_type: Optional[str],
    request_source: Optional[str],
    error_code: Optional[str],
) -> bool:
    has_measured_tokens = bool(
        usage
        and (
            usage.input_tokens is not None
            or usage.output_tokens is not None
            or usage.total_tokens is not None
        )
    )
    measurement = (
        MEASUREMENT_PROVIDER_REPORTED if has_measured_tokens else MEASUREMENT_UNCERTAIN
    )
    metadata = dict(usage_metadata or {})
    if error_code:
        metadata["error_code"] = error_code
    if not has_measured_tokens:
        metadata["usage_basis"] = "reserved_exposure_conservative"
    usage_record = usage_recorder(
        db,
        workspace_id=reservation.workspace_id,
        user_id=reservation.user_id,
        provider_key=reservation.provider_key,
        model_id=reservation.model_id,
        input_tokens=usage.input_tokens if usage and has_measured_tokens else None,
        output_tokens=usage.output_tokens if usage and has_measured_tokens else None,
        cached_input_tokens=(
            usage.cached_input_tokens if usage and has_measured_tokens else None
        ),
        cache_creation_input_tokens=(
            usage.cache_creation_input_tokens if usage and has_measured_tokens else None
        ),
        reasoning_tokens=(
            usage.reasoning_tokens if usage and has_measured_tokens else None
        ),
        total_tokens=usage.total_tokens if usage and has_measured_tokens else None,
        estimated_cost_usd=(
            None if has_measured_tokens else reservation.reserved_cost_usd
        ),
        request_source=request_source or reservation.request_source,
        request_type=request_type or reservation.request_type,
        context_category=context_category or reservation.context_category,
        crm_record_count=crm_record_count,
        tool_call_count=tool_call_count,
        duration_ms=duration_ms,
        status=status,
        provider_request_id=provider_request_id,
        usage_metadata=metadata or None,
        usage_measurement=measurement,
        reservation_id=reservation.id,
        reserved_cost_usd=reservation.reserved_cost_usd,
        pricing_catalog_version=reservation.pricing_catalog_version,
        pricing_effective_date=reservation.pricing_effective_date,
        commit=False,
    )
    reservation.status = "settled" if has_measured_tokens else "uncertain"
    reservation.usage_record_id = usage_record.id
    reservation.settled_at = utcnow()
    reservation.updated_at = utcnow()
    return True


def settle_reservation(
    reservation_id: int,
    *,
    usage: Optional[AIUsage],
    status: str,
    usage_recorder: Callable,
    provider_request_id: Optional[str] = None,
    usage_metadata: Optional[dict[str, Any]] = None,
    duration_ms: Optional[int] = None,
    context_category: Optional[str] = None,
    crm_record_count: Optional[int] = None,
    tool_call_count: Optional[int] = None,
    request_type: Optional[str] = None,
    request_source: Optional[str] = None,
    error_code: Optional[str] = None,
) -> bool:
    workspace_id: Optional[int] = None
    provider_key: Optional[str] = None
    user_id: Optional[int] = None
    with SessionLocal() as db:
        _begin_write(db)
        try:
            reservation = (
                db.query(AIUsageReservation)
                .filter(AIUsageReservation.id == reservation_id)
                .with_for_update()
                .first()
            )
            if reservation is None:
                raise HTTPException(status_code=404, detail="Reservation not found.")
            if reservation.status in {"settled", "released", "uncertain"}:
                return True
            if reservation.status != "reserved":
                return False
            _settle_in_session(
                db,
                reservation,
                usage=usage,
                status=status,
                usage_recorder=usage_recorder,
                provider_request_id=provider_request_id,
                usage_metadata=usage_metadata,
                duration_ms=duration_ms,
                context_category=context_category,
                crm_record_count=crm_record_count,
                tool_call_count=tool_call_count,
                request_type=request_type,
                request_source=request_source,
                error_code=error_code,
            )
            workspace_id = reservation.workspace_id
            provider_key = reservation.provider_key
            user_id = reservation.user_id
            db.commit()
        except Exception:
            db.rollback()
            raise
    if workspace_id is not None:
        try:
            refresh_usage_alerts(
                workspace_id, provider_key=provider_key, user_id=user_id
            )
        except Exception:
            pass
    return True


def release_reservation(reservation_id: int, *, reason: str = "not_submitted") -> bool:
    with SessionLocal() as db:
        _begin_write(db)
        try:
            reservation = (
                db.query(AIUsageReservation)
                .filter(AIUsageReservation.id == reservation_id)
                .with_for_update()
                .first()
            )
            if reservation is None:
                return False
            if reservation.status != "reserved":
                return True
            reservation.status = "released"
            reservation.settled_at = utcnow()
            reservation.updated_at = utcnow()
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise


def _alert_limits(
    policy: Optional[AIUsagePolicy],
    snapshot: dict[str, Any],
    *,
    provider_key: str,
    user_id: Optional[int],
) -> list[dict[str, Any]]:
    if policy is None:
        return []
    items: list[dict[str, Any]] = []

    def add(scope: str, key: str, limit_type: str, used: float, limit: float):
        if limit <= 0:
            return
        percent = (float(used) / float(limit)) * 100.0
        items.append(
            {
                "scope": scope,
                "scope_key": key,
                "limit_type": limit_type,
                "used": round(float(used), 8),
                "limit": float(limit),
                "percent": round(percent, 2),
            }
        )

    if policy.monthly_spending_limit_usd is not None:
        add(
            "workspace",
            "cost",
            "monthly_spending_limit_usd",
            snapshot["month"]["cost_usd"],
            policy.monthly_spending_limit_usd,
        )
    if policy.daily_spending_limit_usd is not None:
        add(
            "workspace",
            "daily_cost",
            "daily_spending_limit_usd",
            snapshot["day"]["cost_usd"],
            policy.daily_spending_limit_usd,
        )
    if policy.monthly_token_limit is not None:
        add(
            "workspace",
            "tokens",
            "monthly_token_limit",
            snapshot["month"]["tokens"],
            policy.monthly_token_limit,
        )
    if policy.monthly_request_limit is not None:
        add(
            "workspace",
            "requests",
            "monthly_request_limit",
            snapshot["month"]["request_count"],
            policy.monthly_request_limit,
        )
    provider_limit = provider_limits(policy).get(provider_key)
    if provider_limit is not None:
        add(
            "provider",
            provider_key,
            "provider_monthly_spending_limit_usd",
            snapshot["provider_month"]["cost_usd"],
            provider_limit,
        )
    if policy.per_user_monthly_limit_usd is not None and user_id is not None:
        add(
            "user",
            str(user_id),
            "per_user_monthly_limit_usd",
            snapshot["user_month"]["cost_usd"],
            policy.per_user_monthly_limit_usd,
        )
    return items


def refresh_usage_alerts(
    workspace_id: int,
    *,
    provider_key: Optional[str] = None,
    user_id: Optional[int] = None,
) -> int:
    with SessionLocal() as db:
        policy = get_usage_policy(db, workspace_id)
        if policy is None:
            return 0
        provider = provider_key or "gemini"
        snapshot = _snapshot(
            db,
            workspace_id=workspace_id,
            provider_key=provider,
            user_id=user_id,
        )
        limits = _alert_limits(
            policy,
            snapshot,
            provider_key=provider,
            user_id=user_id,
        )
        thresholds = sorted(
            {
                int(policy.warning_threshold_percent or 80),
                int(policy.critical_threshold_percent or 95),
            }
        )
        created = 0
        for item in limits:
            for threshold in thresholds:
                if item["percent"] < threshold:
                    continue
                exists = (
                    db.query(AIUsageAlert.id)
                    .filter(
                        AIUsageAlert.workspace_id == workspace_id,
                        AIUsageAlert.period_start == snapshot["period_start"],
                        AIUsageAlert.scope == item["scope"],
                        AIUsageAlert.scope_key == item["scope_key"],
                        AIUsageAlert.threshold_percent == threshold,
                    )
                    .first()
                )
                if exists:
                    continue
                alert = AIUsageAlert(
                    workspace_id=workspace_id,
                    period_start=snapshot["period_start"],
                    scope=item["scope"],
                    scope_key=item["scope_key"],
                    threshold_percent=threshold,
                    triggered_at=utcnow(),
                    metadata_json=json.dumps(
                        {
                            "limit_type": item["limit_type"],
                            "used": item["used"],
                            "limit": item["limit"],
                            "percent": item["percent"],
                        }
                    ),
                )
                db.add(alert)
                try:
                    db.flush()
                except IntegrityError:
                    db.rollback()
                    continue
                record_crm_audit(
                    db,
                    workspace_id=workspace_id,
                    actor_user_id=user_id,
                    action="ai.usage.threshold_crossed",
                    entity_type="ai_usage_alert",
                    entity_id=alert.id,
                    extra={
                        "scope": item["scope"],
                        "scope_key": item["scope_key"],
                        "threshold_percent": threshold,
                        "limit_type": item["limit_type"],
                        "used_estimate_usd_or_units": item["used"],
                        "limit_value": item["limit"],
                        "percent": item["percent"],
                    },
                )
                created += 1
        if created:
            db.commit()
        return created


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
    usage_measurement: Optional[str] = None,
    reservation_id: Optional[int] = None,
    reserved_cost_usd: Optional[float] = None,
    pricing_catalog_version: Optional[str] = None,
    pricing_effective_date: Optional[str] = None,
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
    metadata = dict(usage_metadata or {})
    pricing = _pricing(
        adapter.provider_key,
        model_id,
        input_tokens=input_tokens or 0,
        output_tokens=output_tokens or 0,
        cached_input_tokens=cached_input_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
    ) if input_tokens is not None and output_tokens is not None else None
    if pricing is not None:
        if estimated_cost_usd is None:
            estimated_cost_usd = pricing["estimated_cost_usd"]
        metadata.setdefault(
            "pricing_catalog_version", pricing["pricing_catalog_version"]
        )
        metadata.setdefault(
            "pricing_effective_date", pricing["pricing_effective_date"]
        )
        metadata.setdefault("pricing_note", pricing["pricing_note"])
        pricing_catalog_version = pricing["pricing_catalog_version"]
        pricing_effective_date = pricing["pricing_effective_date"]
    elif estimated_cost_usd is None and reserved_cost_usd is not None:
        estimated_cost_usd = reserved_cost_usd
        metadata.setdefault("cost_basis", "reserved_estimate")
    if usage_measurement is None:
        usage_measurement = (
            MEASUREMENT_PROVIDER_REPORTED
            if input_tokens is not None or output_tokens is not None or total_tokens is not None
            else MEASUREMENT_UNCERTAIN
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
        usage_measurement=str(usage_measurement)[:30],
        reservation_id=reservation_id,
        reserved_cost_usd=reserved_cost_usd,
        pricing_catalog_version=(
            str(pricing_catalog_version)[:80] if pricing_catalog_version else None
        ),
        pricing_effective_date=(
            str(pricing_effective_date)[:20] if pricing_effective_date else None
        ),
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
        provider_request_id=(
            str(provider_request_id)[:255] if provider_request_id else None
        ),
        usage_metadata_json=(
            json.dumps(metadata, default=str) if metadata else None
        ),
    )
    db.add(usage)
    if commit:
        db.commit()
        db.refresh(usage)
        try:
            refresh_usage_alerts(workspace_id, provider_key=adapter.provider_key, user_id=user_id)
        except Exception:
            pass
    else:
        db.flush()
    return usage


def _usage_totals_with_reservations(
    db: Session,
    *,
    workspace_id: int,
    start: datetime.datetime,
    end: datetime.datetime,
) -> dict[str, Any]:
    usage = _record_usage_sum(
        db, workspace_id=workspace_id, start=start, end=end
    )
    active = _active_reservations_sum(
        db, workspace_id=workspace_id, start=start, end=end, now=utcnow()
    )
    uncertain = (
        db.query(
            func.coalesce(func.sum(AIUsageRecord.estimated_cost_usd), 0.0),
            func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
        )
        .filter(
            AIUsageRecord.workspace_id == workspace_id,
            AIUsageRecord.created_at >= start,
            AIUsageRecord.created_at < end,
            AIUsageRecord.usage_measurement == MEASUREMENT_UNCERTAIN,
        )
        .one()
    )
    tokens = (
        db.query(
            func.coalesce(func.sum(AIUsageRecord.input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.output_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.cached_input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.cache_creation_input_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.reasoning_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.crm_record_count), 0),
            func.coalesce(func.sum(AIUsageRecord.tool_call_count), 0),
        )
        .filter(
            AIUsageRecord.workspace_id == workspace_id,
            AIUsageRecord.created_at >= start,
            AIUsageRecord.created_at < end,
        )
        .one()
    )
    return {
        "request_count": usage["request_count"],
        "successful_request_count": (
            usage["request_count"] - usage["failed_count"] - usage["cancelled_count"]
        ),
        "failed_request_count": usage["failed_count"],
        "cancelled_request_count": usage["cancelled_count"],
        "uncertain_request_count": usage["uncertain_count"],
        "verification_request_count": usage["verification_count"],
        "verification_estimated_cost_usd": usage["verification_cost_usd"],
        "input_tokens": int(tokens[0] or 0),
        "output_tokens": int(tokens[1] or 0),
        "cached_input_tokens": int(tokens[2] or 0),
        "cache_creation_input_tokens": int(tokens[3] or 0),
        "reasoning_tokens": int(tokens[4] or 0),
        "total_tokens": int(tokens[5] or 0),
        "crm_record_count": int(tokens[6] or 0),
        "tool_call_count": int(tokens[7] or 0),
        "reported_estimated_cost_usd": usage["cost_usd"],
        "reserved_cost_usd": active["reserved_cost_usd"],
        "uncertain_estimated_cost_usd": float(uncertain[0] or 0.0),
        "reserved_or_uncertain_tokens": active["all_reserved_tokens"],
        "estimated_cost_usd": (
            usage["cost_usd"]
            + active["reserved_cost_usd"]
        ),
    }


def _usage_breakdown(
    db: Session,
    *,
    workspace_id: int,
    start: datetime.datetime,
    end: datetime.datetime,
    group_column,
    label_resolver,
) -> list[dict[str, Any]]:
    query = db.query(AIUsageRecord).filter(
        AIUsageRecord.workspace_id == workspace_id,
        AIUsageRecord.created_at >= start,
        AIUsageRecord.created_at < end,
    )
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


def _request_source_breakdown(
    db: Session,
    *,
    workspace_id: int,
    start: datetime.datetime,
    end: datetime.datetime,
) -> list[dict[str, Any]]:
    return _usage_breakdown(
        db,
        workspace_id=workspace_id,
        start=start,
        end=end,
        group_column=AIUsageRecord.request_source,
        label_resolver=lambda key: key.replace("_", " ").title(),
    )


def _alerts_payload(db: Session, workspace_id: int, period_start: datetime.datetime) -> list[dict[str, Any]]:
    rows = (
        db.query(AIUsageAlert)
        .filter(
            AIUsageAlert.workspace_id == workspace_id,
            AIUsageAlert.period_start == period_start,
        )
        .order_by(AIUsageAlert.triggered_at.desc(), AIUsageAlert.id.desc())
        .all()
    )
    return [
        {
            "id": alert.id,
            "scope": alert.scope,
            "scope_key": alert.scope_key,
            "threshold_percent": alert.threshold_percent,
            "triggered_at": _aware(alert.triggered_at),
            "acknowledged_at": _aware(alert.acknowledged_at),
            "metadata": _load_json(alert.metadata_json, {}),
        }
        for alert in rows
    ]


def _pricing_assumptions() -> list[dict[str, str]]:
    return [
        {
            "provider_key": "gemini",
            "catalog_version": GEMINI_PRICING_VERSION,
            "note": GEMINI_PRICING_NOTE,
        },
        {
            "provider_key": "openai",
            "catalog_version": OPENAI_PRICING_VERSION,
            "note": OPENAI_PRICING_NOTE,
        },
        {
            "provider_key": "anthropic",
            "catalog_version": ANTHROPIC_PRICING_VERSION,
            "note": ANTHROPIC_PRICING_NOTE,
        },
    ]


def usage_summary(db: Session, *, workspace_id: int) -> dict[str, Any]:
    expire_stale_reservations(workspace_id)
    start, end = _month_window()
    policy = get_usage_policy(db, workspace_id)
    totals = _usage_totals_with_reservations(
        db, workspace_id=workspace_id, start=start, end=end
    )
    snapshot = _snapshot(
        db,
        workspace_id=workspace_id,
        provider_key="gemini",
        user_id=None,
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
    monthly_limit = policy.monthly_spending_limit_usd if policy else None
    remaining = None
    utilization = None
    if monthly_limit is not None:
        remaining = max(0.0, float(monthly_limit) - snapshot["workspace_month_cost_usd"])
        utilization = (
            (snapshot["workspace_month_cost_usd"] / float(monthly_limit)) * 100.0
            if monthly_limit > 0
            else None
        )
    spending = serialize_policy(policy)
    alerts = _alerts_payload(db, workspace_id, start)
    return {
        "period_start": _aware(start),
        "period_end": _aware(end),
        "currency": "USD",
        "totals": totals,
        "providers": _usage_breakdown(
            db,
            workspace_id=workspace_id,
            start=start,
            end=end,
            group_column=AIUsageRecord.provider_key,
            label_resolver=lambda key: provider_labels.get(key, key),
        ),
        "models": _usage_breakdown(
            db,
            workspace_id=workspace_id,
            start=start,
            end=end,
            group_column=AIUsageRecord.model_id,
            label_resolver=lambda key: model_labels.get(key, key),
        ),
        "users": _usage_breakdown(
            db,
            workspace_id=workspace_id,
            start=start,
            end=end,
            group_column=AIUsageRecord.user_id,
            label_resolver=lambda key: users.get(int(key), "Unattributed")
            if key.isdigit()
            else "Unattributed",
        ),
        "request_sources": _request_source_breakdown(
            db, workspace_id=workspace_id, start=start, end=end
        ),
        "spending_policy": spending,
        "budget": {
            "monthly_limit_usd": monthly_limit,
            "used_estimated_usd": round(snapshot["workspace_month_cost_usd"], 8),
            "reported_estimated_usd": round(snapshot["reported_cost_usd"], 8),
            "reserved_estimated_usd": round(snapshot["reserved_cost_usd"], 8),
            "remaining_estimated_usd": remaining,
            "utilization_percent": round(utilization, 2) if utilization is not None else None,
            "warning_threshold_percent": spending["warning_threshold_percent"],
            "critical_threshold_percent": spending["critical_threshold_percent"],
        },
        "alerts": alerts,
        "pricing_assumptions": _pricing_assumptions(),
        "enforcement_status": spending["enforcement_status"],
        "notice": USAGE_NOTICE,
    }
