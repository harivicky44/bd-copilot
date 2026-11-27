from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import GOALS_MANAGE
from backend.app.database import get_db
from backend.app.crm_constants import validate_goal_metric_unit
from backend.app.models.models import Goal, utcnow
from backend.app.schemas.schemas import GoalCreate, GoalOut, GoalUpdate
from backend.app.schemas.team import AuditEventOut
from backend.app.services.audit_service import (
    audit_changes,
    audit_event_dict,
    list_entity_audit_events,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.goal_service import (
    computed_goal_out,
    computed_goal_list,
)
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    get_scoped_or_404,
    validate_assignee,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/goals", tags=["Goals"])


def _goal_or_404(db: Session, ctx: RequestContext, goal_id: int) -> Goal:
    return get_scoped_or_404(db, Goal, ctx, goal_id, detail="Goal not found")


def _detail(db: Session, ctx: RequestContext, goal: Goal) -> dict:
    result = computed_goal_out(db, goal, ctx.user.timezone or "UTC")
    result["audit_events"] = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "goal",
            goal.id,
        )
    ]
    return result


def _optional_goal_owner(db: Session, ctx: RequestContext, owner_id: Optional[int]) -> Optional[int]:
    """None means a workspace goal; a user ID means an individual goal."""
    if owner_id is None:
        return None
    return validate_assignee(db, ctx, owner_id)


def _validate_custom_dates(goal: Goal) -> None:
    if goal.period == "Custom" and (goal.start_date is None or goal.end_date is None):
        raise HTTPException(
            status_code=422,
            detail="Custom goals require both start_date and end_date.",
        )
    if (
        goal.start_date is not None
        and goal.end_date is not None
        and goal.end_date < goal.start_date
    ):
        raise HTTPException(
            status_code=422,
            detail="Goal end_date must be on or after start_date.",
        )


def _validate_goal_definition(goal: Goal) -> None:
    """Validate a newly created goal or a changed metric definition."""
    try:
        validate_goal_metric_unit(goal.goal_key, goal.unit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _validate_custom_dates(goal)


def _validate_goal_update(goal: Goal, data: dict) -> None:
    """Allow legacy goals to keep historical mismatches unless the user changes them."""
    if "unit" in data:
        try:
            validate_goal_metric_unit(goal.goal_key, goal.unit)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "period" in data or "start_date" in data or "end_date" in data:
        _validate_custom_dates(goal)


@router.get("", response_model=List[GoalOut])
def get_goals(
    include_archived: bool = Query(False),
    owner_id: Optional[int] = Query(None),
    workspace_only: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if owner_id is not None and owner_id != ctx.user.id and GOALS_MANAGE not in ctx.permissions:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view another member's individual goals.",
        )
    return computed_goal_list(
        db,
        ctx.workspace.id,
        ctx.user.timezone or "UTC",
        include_archived=include_archived,
        owner_id=owner_id,
        viewer_user_id=ctx.user.id,
        can_view_all_individual=GOALS_MANAGE in ctx.permissions,
        workspace_only=workspace_only,
    )


@router.get("/{goal_id}", response_model=GoalOut)
def get_goal_detail(
    goal_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    goal = _goal_or_404(db, ctx, goal_id)
    return _detail(db, ctx, goal)


@router.post("", response_model=GoalOut)
def create_goal(
    goal_in: GoalCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(GOALS_MANAGE)),
    db: Session = Depends(get_db),
):
    data = normalize_datetime_fields(
        goal_in.model_dump(),
        ("start_date", "end_date"),
    )
    owner_id = _optional_goal_owner(db, ctx, data.pop("owner_user_id", None))
    goal = Goal(
        **data,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
        owner_user_id=owner_id,
    )
    _validate_goal_definition(goal)
    db.add(goal)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "A goal for this metric already exists for the same owner. "
                "Edit the existing goal instead."
            ),
        ) from exc
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="goal",
        entity_id=goal.id,
        fields=[
            "",
            "goal_key",
            "title",
            "description",
            "target_value",
            "period",
            "start_date",
            "end_date",
            "unit",
            "owner_user_id",
        ],
        source=SOURCE_USER_ENTERED,
        source_detail="Created through the goals API.",
    )
    if goal.current_value:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="goal",
            entity_id=goal.id,
            fields=["current_value"],
            source=SOURCE_USER_ENTERED,
            source_detail="Manually supplied legacy/current progress value.",
        )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="goal.created",
        entity_type="goal",
        entity_id=goal.id,
        changes={
            "goal_key": {"to": goal.goal_key},
            "title": {"to": goal.title},
            "target_value": {"to": goal.target_value},
            "period": {"to": goal.period},
            "unit": {"to": goal.unit},
            "owner_user_id": {"to": owner_id},
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "A goal for this metric already exists for the same owner. "
                "Edit the existing goal instead."
            ),
        ) from exc
    db.refresh(goal)
    return _detail(db, ctx, goal)


@router.put("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    goal_update: GoalUpdate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(GOALS_MANAGE)),
    db: Session = Depends(get_db),
):
    goal = _goal_or_404(db, ctx, goal_id)

    data = normalize_datetime_fields(
        goal_update.model_dump(exclude_unset=True),
        ("start_date", "end_date"),
    )
    if "owner_user_id" in data:
        data["owner_user_id"] = _optional_goal_owner(db, ctx, data["owner_user_id"])

    before = schema_value_snapshot(goal, sorted(data))
    was_active = goal.is_active
    for key, val in data.items():
        setattr(goal, key, val)
    _validate_goal_update(goal, data)

    if was_active and not goal.is_active:
        goal.archived_at = utcnow()
        goal.archived_by_user_id = ctx.user.id
    elif goal.is_active:
        goal.archived_at = None
        goal.archived_by_user_id = None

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
            source_detail="Updated through the goals API.",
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
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "A goal for this metric already exists for the same owner. "
                "Edit the existing goal instead."
            ),
        ) from exc
    db.refresh(goal)
    return _detail(db, ctx, goal)


@router.delete("/{goal_id}")
def archive_goal(
    goal_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(GOALS_MANAGE)),
    db: Session = Depends(get_db),
):
    goal = _goal_or_404(db, ctx, goal_id)
    already_archived = not goal.is_active
    if not already_archived:
        goal.is_active = False
        goal.archived_at = utcnow()
        goal.archived_by_user_id = ctx.user.id
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="goal.archived",
            entity_type="goal",
            entity_id=goal.id,
            changes={"is_active": {"from": True, "to": False}},
        )
        db.commit()
    return {
        "status": "success",
        "message": (
            f"Goal {goal_id} was already archived."
            if already_archived
            else f"Goal {goal_id} archived. Legacy target and values were preserved."
        ),
        "soft_delete": True,
        "already_archived": already_archived,
    }
