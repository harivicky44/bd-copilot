from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Goal
from backend.app.schemas.schemas import GoalOut, GoalUpdate

router = APIRouter(prefix="/goals", tags=["Goals"])

@router.get("", response_model=List[GoalOut])
def get_goals(db: Session = Depends(get_db)):
    goals = db.query(Goal).filter(Goal.is_active == True).all()
    results = []
    for g in goals:
        pct = (g.current_value / g.target_value * 100.0) if g.target_value > 0 else 0.0
        go = GoalOut(
            id=g.id,
            goal_key=g.goal_key,
            title=g.title,
            target_value=g.target_value,
            current_value=g.current_value,
            period=g.period,
            unit=g.unit,
            is_active=g.is_active,
            progress_percentage=round(pct, 1),
            updated_at=g.updated_at
        )
        results.append(go)
    return results

@router.put("/{goal_id}", response_model=GoalOut)
def update_goal(goal_id: int, goal_update: GoalUpdate, db: Session = Depends(get_db)):
    goal = db.query(Goal).filter(Goal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")

    for key, val in goal_update.dict(exclude_unset=True).items():
        setattr(goal, key, val)

    db.commit()
    db.refresh(goal)

    pct = (goal.current_value / goal.target_value * 100.0) if goal.target_value > 0 else 0.0
    return GoalOut(
        id=goal.id,
        goal_key=goal.goal_key,
        title=goal.title,
        target_value=goal.target_value,
        current_value=goal.current_value,
        period=goal.period,
        unit=goal.unit,
        is_active=goal.is_active,
        progress_percentage=round(pct, 1),
        updated_at=goal.updated_at
    )
