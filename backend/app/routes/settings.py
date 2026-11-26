import json
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.roles import SETTINGS_MANAGE, SETTINGS_PIPELINE
from backend.app.database import get_db
from backend.app.models.models import Goal, Setting, User
from backend.app.services.workspace_scope import scoped_query

router = APIRouter(prefix="/settings", tags=["Settings"])

SETTING_PERMISSIONS = {
    "target_markets": SETTINGS_MANAGE,
    "service_portfolio": SETTINGS_MANAGE,
    "pipeline_stages": SETTINGS_PIPELINE,
    "nova_ai_preferences": SETTINGS_MANAGE,
    "integrations": SETTINGS_MANAGE,
}

PROFILE_FIELDS = {"name", "email", "designation", "timezone", "avatar"}


def _safe_profile(user: User) -> Dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "designation": user.designation,
        "timezone": user.timezone,
        "avatar": user.avatar,
    }


@router.get("")
def get_all_settings(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    goals = scoped_query(db, Goal, ctx).all()
    settings = scoped_query(db, Setting, ctx).all()

    settings_dict = {}
    for setting in settings:
        try:
            settings_dict[setting.key] = json.loads(setting.value_json)
        except Exception:
            settings_dict[setting.key] = setting.value_json

    goals_list = [
        {
            "id": g.id,
            "goal_key": g.goal_key,
            "title": g.title,
            "target_value": g.target_value,
            "current_value": g.current_value,
            "period": g.period,
            "unit": g.unit,
        }
        for g in goals
    ]

    return {
        "profile": _safe_profile(ctx.user),
        "business_goals": goals_list,
        "target_markets": settings_dict.get(
            "target_markets",
            ["United Kingdom", "United States", "Canada", "Australia", "United Arab Emirates"],
        ),
        "service_portfolio": settings_dict.get("service_portfolio", []),
        "pipeline_stages": settings_dict.get("pipeline_stages", []),
        "nova_ai": settings_dict.get("nova_ai_preferences", {}),
        "integrations": settings_dict.get("integrations", {}),
    }


@router.put("/profile")
def update_profile(
    data: Dict[str, Any] = Body(...),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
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

    for key, value in updates.items():
        setattr(user, key, value)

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

    setting = (
        scoped_query(db, Setting, ctx)
        .filter(Setting.key == key)
        .first()
    )
    json_val = json.dumps(data) if not isinstance(data, str) else data

    if setting is None:
        setting = Setting(
            workspace_id=ctx.workspace.id,
            key=key,
            value_json=json_val,
            updated_by_user_id=ctx.user.id,
        )
        db.add(setting)
    else:
        setting.value_json = json_val
        setting.updated_by_user_id = ctx.user.id

    db.commit()
    return {"status": "success", "key": key, "value": data}
