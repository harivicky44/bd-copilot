from typing import List

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import GOALS_MANAGE
from backend.app.database import get_db
from backend.app.models.models import Goal
from backend.app.schemas.schemas import GoalOut, GoalUpdate
from backend.app.services.audit_service import (
    audit_changes,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import get_scoped_or_404, scoped_query

router = APIRouter(prefix="/goals", tags=["Goals"])


def _goal_out(goal: Goal, provenance: dict[str, str]) -> GoalOut:
    pct = (
        (goal.current_value / goal.target_value * 100.0)
        if goal.target_value > 0
        else 0.0
    )
    source = provenance.get("current_value")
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
        current_value_source=source,
        provenance=provenance,
        updated_at=goal.updated_at,
    )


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
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="goal",
        entity_ids=[goal.id for goal in goals],
    )
    return [_goal_out(goal, provenance.get(goal.id, {})) for goal in goals]


@router.put("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    goal_update: GoalUpdate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(GOALS_MANAGE)),
    db: Session = Depends(get_db),
):
    goal = get_scoped_or_404(db, Goal, ctx, goal_id, detail="Goal not found")

    data = goal_update.model_dump(exclude_unset=True)
    before = schema_value_snapshot(goal, sorted(data))
    for key, val in data.items():
        setattr(goal, key, val)
    after = schema_value_snapshot(goal, sorted(data))
    changes = audit_changes(before, after)

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="goal",
            entity_id=goal.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM goals settings API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="goal.updated",
            entity_type="goal",
            entity_id=goal.id,
            changes=changes,
        )

    db.commit()
    db.refresh(goal)

    provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="goal",
        entity_id=goal.id,
    )
    return _goal_out(goal, provenance)
