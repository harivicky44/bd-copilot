import json
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.roles import GOALS_MANAGE, SETTINGS_MANAGE, SETTINGS_PIPELINE
from backend.app.crm_constants import is_http_url
from backend.app.database import get_db
from backend.app.models.models import Setting, User
from backend.app.services.analytics_service import calculate_goal_results
from backend.app.services.audit_service import record_crm_audit
from backend.app.services.workspace_scope import scoped_query
from backend.app.time_utils import parse_iana_timezone

router = APIRouter(prefix="/settings", tags=["Settings"])

SETTING_PERMISSIONS = {
    "target_markets": SETTINGS_MANAGE,
    "service_portfolio": SETTINGS_MANAGE,
    "pipeline_stages": SETTINGS_PIPELINE,
    "nova_ai_preferences": SETTINGS_MANAGE,
    "integrations": SETTINGS_MANAGE,
}

SETTING_CATEGORIES = {
    "target_markets": "Markets",
    "service_portfolio": "Services",
    "pipeline_stages": "Pipeline",
    "nova_ai_preferences": "NovaAI",
    "integrations": "Integrations",
}

PROFILE_FIELDS = {"name", "designation", "timezone", "avatar"}
_SECRET_KEY_PARTS = ("password", "token", "secret", "api_key", "apikey", "credential")


def _safe_profile(user: User) -> Dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "designation": user.designation,
        "timezone": user.timezone,
        "avatar": user.avatar,
        "email_verified": user.email_verified_at is not None,
        "email_verified_at": user.email_verified_at,
        "pending_email": user.pending_email,
    }


def _reject_embedded_secrets(value: Any, path: str = "value") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if any(part in str(key).lower() for part in _SECRET_KEY_PARTS):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Secret-like key {path}.{key} is not accepted in workspace "
                        "settings. Store provider credentials server-side in a secure "
                        "secret store when that integration is implemented."
                    ),
                )
            _reject_embedded_secrets(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_embedded_secrets(item, f"{path}[{index}]")


def _validate_setting_value(key: str, data: Any) -> Any:
    if key == "target_markets":
        if not isinstance(data, list) or any(
            not isinstance(item, str) or not item.strip() for item in data
        ):
            raise HTTPException(
                status_code=422,
                detail="target_markets must be a list of non-empty market names.",
            )
        return [item.strip() for item in data]
    if key == "service_portfolio":
        if not isinstance(data, list):
            raise HTTPException(
                status_code=422,
                detail="service_portfolio must be a list of services.",
            )
        cleaned = []
        for item in data:
            if isinstance(item, str) and item.strip():
                cleaned.append({"name": item.strip()})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("title")
                if not isinstance(name, str) or not name.strip():
                    raise HTTPException(
                        status_code=422,
                        detail="Each service must include a non-empty name.",
                    )
                cleaned.append({**item, "name": name.strip()})
            else:
                raise HTTPException(
                    status_code=422,
                    detail="Each service must be a name or an object with a name.",
                )
        return cleaned
    if key == "pipeline_stages":
        if not isinstance(data, list):
            raise HTTPException(
                status_code=422,
                detail="pipeline_stages must be a list of stage definitions.",
            )
        for item in data:
            if isinstance(item, str):
                if not item.strip():
                    raise HTTPException(
                        status_code=422,
                        detail="Pipeline stage labels cannot be empty.",
                    )
            elif isinstance(item, dict):
                label = item.get("label") or item.get("name") or item.get("key")
                if not isinstance(label, str) or not label.strip():
                    raise HTTPException(
                        status_code=422,
                        detail="Each pipeline stage must include a label or key.",
                    )
            else:
                raise HTTPException(
                    status_code=422,
                    detail="Pipeline stages must be strings or objects.",
                )
        return data
    if key in {"nova_ai_preferences", "integrations"}:
        if not isinstance(data, dict):
            raise HTTPException(
                status_code=422,
                detail=f"{key} must be an object.",
            )
        _reject_embedded_secrets(data, key)
        return data
    raise HTTPException(status_code=400, detail="Unsupported setting key.")


@router.get("")
def get_all_settings(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    settings = scoped_query(db, Setting, ctx).all()

    settings_dict = {}
    for setting in settings:
        try:
            settings_dict[setting.key] = json.loads(setting.value_json)
        except Exception:
            settings_dict[setting.key] = setting.value_json

    goals_list = calculate_goal_results(
        db,
        ctx.workspace.id,
        ctx.user.timezone or "UTC",
        viewer_user_id=ctx.user.id,
        can_view_all_individual=GOALS_MANAGE in ctx.permissions,
    )

    return {
        "profile": _safe_profile(ctx.user),
        "business_goals": goals_list,
        "target_markets": settings_dict.get("target_markets", []),
        "service_portfolio": settings_dict.get("service_portfolio", []),
        "pipeline_stages": settings_dict.get("pipeline_stages", []),
        "nova_ai": settings_dict.get("nova_ai_preferences", {}),
        "integrations": settings_dict.get("integrations", {}),
    }


@router.put("/profile")
def update_profile(
    request: Request,
    data: Dict[str, Any] = Body(...),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if "email" in data:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "email_change_requires_verification",
                "message": (
                    "Use the email-change verification workflow to update your "
                    "email address."
                ),
            },
        )
    updates = {key: value for key, value in data.items() if key in PROFILE_FIELDS}
    if not updates:
        raise HTTPException(status_code=400, detail="No supported profile fields supplied.")

    user = db.query(User).filter(User.id == ctx.user.id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if "email" in updates:
        email = str(updates["email"]).strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise HTTPException(status_code=422, detail="A valid email address is required.")
        duplicate = (
            db.query(User)
            .filter(func.lower(User.email) == email, User.id != user.id)
            .first()
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="That email address is already in use.")
        updates["email"] = email

    if "timezone" in updates:
        try:
            parse_iana_timezone(updates["timezone"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    for field in ("name", "designation"):
        if field in updates:
            cleaned = str(updates[field] or "").strip()
            if not cleaned:
                raise HTTPException(
                    status_code=422,
                    detail=f"{field} cannot be empty.",
                )
            updates[field] = cleaned

    if "avatar" in updates:
        avatar = str(updates["avatar"] or "").strip() or None
        if avatar and not is_http_url(avatar):
            raise HTTPException(
                status_code=422,
                detail="Avatar URL must use http or https.",
            )
        updates["avatar"] = avatar

    changed_fields = sorted(
        field
        for field, value in updates.items()
        if getattr(user, field, None) != value
    )

    for key, value in updates.items():
        setattr(user, key, value)

    if changed_fields:
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="user.profile_updated",
            entity_type="user",
            entity_id=user.id,
            changes={field: {"changed": True} for field in changed_fields},
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That profile update conflicts with an existing user.")
    db.refresh(user)
    return {"status": "success", "profile": _safe_profile(user)}


@router.put("/{key}")
def update_setting(
    key: str,
    request: Request,
    data: Any = Body(...),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    required_permission = SETTING_PERMISSIONS.get(key)
    if required_permission is None:
        raise HTTPException(status_code=400, detail="Unsupported setting key.")
    if required_permission not in ctx.permissions:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to update this workspace setting.",
        )

    validated = _validate_setting_value(key, data)
    setting = (
        scoped_query(db, Setting, ctx)
        .filter(Setting.key == key)
        .first()
    )
    json_val = json.dumps(validated)

    if setting is None:
        setting = Setting(
            workspace_id=ctx.workspace.id,
            key=key,
            category=SETTING_CATEGORIES.get(key, "General"),
            value_json=json_val,
            updated_by_user_id=ctx.user.id,
        )
        db.add(setting)
        action = "setting.created"
    else:
        setting.value_json = json_val
        setting.category = SETTING_CATEGORIES.get(key, setting.category)
        setting.updated_by_user_id = ctx.user.id
        action = "setting.updated"

    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=action,
        entity_type="setting",
        entity_id=None,
        extra={"key": key},
    )
    db.commit()
    return {"status": "success", "key": key, "value": validated}
