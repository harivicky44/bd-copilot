import json
from typing import Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Setting, Goal, User

router = APIRouter(prefix="/settings", tags=["Settings"])

@router.get("")
def get_all_settings(db: Session = Depends(get_db)):
    user = db.query(User).first()
    goals = db.query(Goal).all()
    settings = db.query(Setting).all()

    settings_dict = {}
    for s in settings:
        try:
            settings_dict[s.key] = json.loads(s.value_json)
        except Exception:
            settings_dict[s.key] = s.value_json

    user_dict = {
        "id": user.id if user else 1,
        "name": user.name if user else "Demo Owner",
        "email": user.email if user else "demo.owner@example.test",
        "designation": user.designation if user else "BD Director",
        "timezone": user.timezone if user else "America/New_York",
        "avatar": user.avatar if user else None
    }

    goals_list = [
        {
            "id": g.id,
            "goal_key": g.goal_key,
            "title": g.title,
            "target_value": g.target_value,
            "current_value": g.current_value,
            "period": g.period,
            "unit": g.unit
        }
        for g in goals
    ]

    return {
        "profile": user_dict,
        "business_goals": goals_list,
        "target_markets": settings_dict.get("target_markets", ["United Kingdom", "United States", "Canada", "Australia", "United Arab Emirates"]),
        "service_portfolio": settings_dict.get("service_portfolio", []),
        "pipeline_stages": settings_dict.get("pipeline_stages", []),
        "nova_ai": settings_dict.get("nova_ai_preferences", {}),
        "integrations": settings_dict.get("integrations", {})
    }

@router.put("/profile")
def update_profile(data: Dict[str, Any] = Body(...), db: Session = Depends(get_db)):
    user = db.query(User).first()
    if not user:
        user = User(name="Demo Owner", email="demo.owner@example.test")
        db.add(user)

    for key, val in data.items():
        if hasattr(user, key):
            setattr(user, key, val)

    db.commit()
    db.refresh(user)
    return {
        "status": "success",
        "profile": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "designation": user.designation,
            "timezone": user.timezone,
            "avatar": user.avatar,
        },
    }

@router.put("/{key}")
def update_setting(key: str, data: Any = Body(...), db: Session = Depends(get_db)):
    setting = db.query(Setting).filter(Setting.key == key).first()
    json_val = json.dumps(data) if not isinstance(data, str) else data

    if not setting:
        setting = Setting(key=key, value_json=json_val)
        db.add(setting)
    else:
        setting.value_json = json_val

    db.commit()
    return {"status": "success", "key": key, "value": data}
