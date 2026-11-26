from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import GOALS_MANAGE
from backend.app.database import get_db
from backend.app.models.models import Goal
from backend.app.schemas.schemas import GoalOut, GoalUpdate
from backend.app.services.workspace_scope import get_scoped_or_404, scoped_query

router = APIRouter(prefix="/goals", tags=["Goals"])


@router.get("", response_model=List[GoalOut])
def get_goals(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    goals = (
        scoped_query(db, Goal, ctx)
        .filter(Goal.is_active.is_(True))
        .all()
    )
    results = []
    for goal in goals:
        pct = (goal.current_value / goal.target_value * 100.0) if goal.target_value > 0 else 0.0
        results.append(
            GoalOut(
                id=goal.id,
                goal_key=goal.goal_key,
                title=goal.title,
                target_value=goal.target_value,
                current_value=goal.current_value,
                period=goal.period,
                unit=goal.unit,
                is_active=goal.is_active,
                progress_percentage=round(pct, 1),
                updated_at=goal.updated_at,
            )
        )
    return results


@router.put("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    goal_update: GoalUpdate,
    ctx: RequestContext = Depends(require_permission(GOALS_MANAGE)),
    db: Session = Depends(get_db),
):
    goal = get_scoped_or_404(db, Goal, ctx, goal_id, detail="Goal not found")

    for key, val in goal_update.model_dump(exclude_unset=True).items():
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
        updated_at=goal.updated_at,
    )
