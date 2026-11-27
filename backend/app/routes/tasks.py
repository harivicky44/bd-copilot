from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.crm_constants import (
    TASK_STATUSES,
    clean_optional_text,
    is_valid_task_status_transition,
)
from backend.app.database import get_db
from backend.app.models.models import Company, Lead, Opportunity, Task, utcnow
from backend.app.schemas.schemas import (
    PaginatedResponse,
    TaskCreate,
    TaskDetailOut,
    TaskOut,
    TaskUpdate,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.archive_service import (
    get_archived_or_404,
    require_active_company,
    require_active_lead,
    require_active_opportunity,
    restore_fields,
)
from backend.app.services.concurrency import ensure_expected_version
from backend.app.services.pagination import (
    LEGACY_PAGE_CAP,
    is_paginated_request,
    normalize_page,
    paginated_response,
    set_pagination_headers,
    tie_breaker_order,
    set_legacy_cap_headers,
)
from backend.app.services.audit_service import (
    audit_changes,
    audit_event_dict,
    list_entity_audit_events,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    exclude_archived_parents,
    get_scoped_or_404,
    scoped_query,
    validate_assignee,
    validate_task_relations,
)
from backend.app.time_utils import (
    local_today_range_naive_utc,
    normalize_datetime_fields,
    task_due_state,
)

router = APIRouter(prefix="/tasks", tags=["Tasks"])

AUDIT_TASK_FIELDS = (
    "title",
    "task_type",
    "due_date",
    "priority",
    "status",
    "owner_id",
    "lead_id",
    "company_id",
    "opportunity_id",
)

TASK_SORT_FIELDS = {
    "due_date": Task.due_date,
    "created_at": Task.created_at,
    "title": Task.title,
    "priority": Task.priority,
    "status": Task.status,
    "completed_at": Task.completed_at,
}


def _active_task_or_404(db: Session, ctx: RequestContext, task_id: int) -> Task:
    task = get_scoped_or_404(db, Task, ctx, task_id, detail="Task not found")
    if (
        (task.company and task.company.deleted_at is not None)
        or (task.lead and task.lead.deleted_at is not None)
        or (task.opportunity and task.opportunity.deleted_at is not None)
    ):
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def _task_out(
    task: Task,
    workspace_id: int,
    timezone_name: str,
    provenance: Optional[dict[str, str]] = None,
) -> TaskOut:
    out = TaskOut.model_validate(task)
    out.company_name = (
        task.company.company_name
        if task.company and task.company.workspace_id == workspace_id
        else None
    )
    out.lead_name = (
        task.lead.full_name
        if task.lead
        and task.lead.workspace_id == workspace_id
        and task.lead.deleted_at is None
        else None
    )
    out.opportunity_name = (
        task.opportunity.title
        if task.opportunity
        and task.opportunity.workspace_id == workspace_id
        and task.opportunity.deleted_at is None
        else None
    )
    out.owner_name = task.owner.name if task.owner else None
    out.created_by_name = (
        task.created_by_user.name if task.created_by_user else None
    )
    out.due_state = task_due_state(task.due_date, task.status, timezone_name)
    out.is_overdue = out.due_state == "overdue"
    out.provenance = provenance or {}
    return out


def _validate_task_status(status: Optional[str]) -> Optional[str]:
    if status is None:
        return None
    cleaned = clean_optional_text(status)
    if cleaned not in TASK_STATUSES:
        raise HTTPException(status_code=422, detail="Unsupported task status.")
    return cleaned


@router.get(
    "",
    response_model=Union[List[TaskOut], PaginatedResponse[TaskOut]],
)
def get_tasks(
    response: Response,
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    opportunity_id: Optional[int] = Query(None),
    owner_id: Optional[int] = Query(None),
    due: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("due_date"),
    sort_dir: str = Query("asc"),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=100),
    archived_only: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    eager = (
        joinedload(Task.company),
        joinedload(Task.lead),
        joinedload(Task.opportunity),
        joinedload(Task.owner),
        joinedload(Task.created_by_user),
    )
    if archived_only:
        ensure_permission(ctx, CRM_DELETE)
        query = (
            db.query(Task)
            .outerjoin(Company, Task.company_id == Company.id)
            .outerjoin(Lead, Task.lead_id == Lead.id)
            .outerjoin(Opportunity, Task.opportunity_id == Opportunity.id)
            .filter(
                Task.workspace_id == ctx.workspace.id,
                Task.deleted_at.is_not(None),
            )
            .options(*eager)
        )
    else:
        query = exclude_archived_parents(scoped_query(db, Task, ctx), Task).options(
            *eager
        )
    if status and status.lower() != "all":
        cleaned_status = _validate_task_status(status)
        query = query.filter(Task.status == cleaned_status)
    if priority:
        query = query.filter(Task.priority == priority)
    if lead_id:
        query = query.filter(Task.lead_id == lead_id)
    if company_id:
        query = query.filter(Task.company_id == company_id)
    if opportunity_id:
        query = query.filter(Task.opportunity_id == opportunity_id)
    if owner_id is not None:
        query = query.filter(Task.owner_id == owner_id)

    now = utcnow()
    today_start, today_end, _ = local_today_range_naive_utc(
        ctx.user.timezone or "UTC",
        now,
    )
    if due and due.lower() != "all":
        due_clean = due.lower()
        if due_clean == "overdue":
            query = query.filter(
                Task.status.in_(["Pending", "In Progress"]),
                Task.due_date.is_not(None),
                Task.due_date < now,
            )
        elif due_clean == "due_today":
            query = query.filter(
                Task.status.in_(["Pending", "In Progress"]),
                Task.due_date >= today_start,
                Task.due_date < today_end,
            )
        elif due_clean == "upcoming":
            query = query.filter(
                Task.status.in_(["Pending", "In Progress"]),
                Task.due_date >= today_end,
            )
        elif due_clean == "no_due_date":
            query = query.filter(Task.due_date.is_(None))
        elif due_clean in {"completed", "cancelled"}:
            query = query.filter(Task.status == due_clean.title())
        else:
            raise HTTPException(status_code=422, detail="Unsupported task due filter.")

    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                Task.title.ilike(term),
                Task.description.ilike(term),
                Task.task_type.ilike(term),
                Company.company_name.ilike(term),
                Lead.full_name.ilike(term),
                Opportunity.title.ilike(term),
            )
        )

    sort_column = TASK_SORT_FIELDS.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported task sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(ordering, tie_breaker_order(Task.id, direction))
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        tasks = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        tasks = ordered_query.limit(LEGACY_PAGE_CAP).all()
        set_legacy_cap_headers(response, total, len(tasks))

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_ids=[task.id for task in tasks],
    )
    results = [
        _task_out(
            task,
            ctx.workspace.id,
            ctx.user.timezone or "UTC",
            provenance.get(task.id, {}),
        )
        for task in tasks
    ]
    if paginated:
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.get("/{task_id}", response_model=TaskDetailOut)
def get_task_detail(
    task_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = _active_task_or_404(db, ctx, task_id)
    detail = TaskDetailOut.model_validate(task)
    detail.company_name = (
        task.company.company_name
        if task.company and task.company.workspace_id == ctx.workspace.id
        else None
    )
    detail.lead_name = (
        task.lead.full_name
        if task.lead and task.lead.workspace_id == ctx.workspace.id
        else None
    )
    detail.opportunity_name = (
        task.opportunity.title
        if task.opportunity and task.opportunity.workspace_id == ctx.workspace.id
        else None
    )
    detail.owner_name = task.owner.name if task.owner else None
    detail.created_by_name = (
        task.created_by_user.name if task.created_by_user else None
    )
    detail.due_state = task_due_state(task.due_date, task.status, ctx.user.timezone or "UTC")
    detail.is_overdue = detail.due_state == "overdue"
    detail.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_id=task.id,
    )
    detail.audit_events = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "task",
            task.id,
        )
    ]
    return detail


@router.post("", response_model=TaskOut)
def create_task(
    task_in: TaskCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_task_relations(
        db,
        ctx,
        task_in.company_id,
        task_in.lead_id,
        task_in.opportunity_id,
    )
    data = normalize_datetime_fields(task_in.model_dump(), ("due_date",))
    data.pop("company_id", None)
    data.pop("lead_id", None)
    data.pop("opportunity_id", None)
    requested_owner_id = data.pop("owner_id", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)
    status = _validate_task_status(data.get("status") or "Pending") or "Pending"
    data["status"] = status

    new_task = Task(
        **data,
        company_id=company.id if company else None,
        lead_id=lead.id if lead else None,
        opportunity_id=task_in.opportunity_id,
        workspace_id=ctx.workspace.id,
        owner_id=owner_id,
        created_by_user_id=ctx.user.id,
        completed_at=utcnow() if status == "Completed" else None,
    )
    db.add(new_task)
    db.flush()

    supplied_fields = [
        field
        for field, value in data.items()
        if value is not None and field != "status"
    ]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_id=new_task.id,
        fields=["", *supplied_fields, "owner_id"],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM task form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="task.created",
        entity_type="task",
        entity_id=new_task.id,
        changes={
            "title": {"to": new_task.title},
            "task_type": {"to": new_task.task_type},
            "status": {"to": new_task.status},
            "owner_id": {"to": new_task.owner_id},
            "lead_id": {"to": new_task.lead_id},
            "company_id": {"to": new_task.company_id},
            "opportunity_id": {"to": new_task.opportunity_id},
        },
    )
    db.commit()
    db.refresh(new_task)
    return _task_out(
        new_task,
        ctx.workspace.id,
        ctx.user.timezone or "UTC",
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="task",
            entity_id=new_task.id,
        ),
    )


@router.put("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    task_update: TaskUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = _active_task_or_404(db, ctx, task_id)
    ensure_can_update_record(ctx, task)

    data = normalize_datetime_fields(
        task_update.model_dump(exclude_unset=True),
        ("due_date",),
    )
    expected_version = data.pop("expected_version", None)
    if ensure_expected_version(task, expected_version, entity_type="task", changes=data):
        return _task_out(
            task,
            ctx.workspace.id,
            ctx.user.timezone or "UTC",
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="task",
                entity_id=task.id,
            ),
        )
    if "owner_id" in data:
        data["owner_id"] = validate_assignee(db, ctx, data["owner_id"])

    relationship_fields = {"lead_id", "company_id", "opportunity_id"}
    if relationship_fields & set(data):
        merged_company_id = data.get("company_id", task.company_id)
        merged_lead_id = data.get("lead_id", task.lead_id)
        merged_opportunity_id = data.get("opportunity_id", task.opportunity_id)
        company, lead = validate_task_relations(
            db,
            ctx,
            merged_company_id,
            merged_lead_id,
            merged_opportunity_id,
        )
        data["company_id"] = company.id if company else None
        data["lead_id"] = lead.id if lead else None
        data["opportunity_id"] = merged_opportunity_id

    status_before = task.status
    owner_before = task.owner_id
    if "status" in data:
        new_status = _validate_task_status(data["status"])
        if not is_valid_task_status_transition(task.status, new_status):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Invalid task status transition from {task.status or 'Not recorded'} "
                    f"to {new_status}."
                ),
            )
        data["status"] = new_status

    before = schema_value_snapshot(task, sorted(data))
    if data.get("status") == "Completed" and task.status != "Completed":
        task.completed_at = utcnow()
    elif "status" in data and data.get("status") != "Completed":
        task.completed_at = None

    for key, value in data.items():
        setattr(task, key, value)
    after = schema_value_snapshot(task, sorted(data))
    changes = audit_changes(
        before,
        after,
        redacted_fields={"description"},
    )

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="task",
            entity_id=task.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM task form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="task.updated",
            entity_type="task",
            entity_id=task.id,
            changes={
                field: change
                for field, change in changes.items()
                if field in AUDIT_TASK_FIELDS
            },
        )
        if task.status != status_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="task.status_changed",
                entity_type="task",
                entity_id=task.id,
                changes={
                    "status": {"from": status_before, "to": task.status},
                    "completed_at": {
                        "to": task.completed_at.isoformat() if task.completed_at else None
                    },
                },
            )
        if task.owner_id != owner_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="task.reassigned",
                entity_type="task",
                entity_id=task.id,
                changes={"owner_id": {"from": owner_before, "to": task.owner_id}},
            )
    db.commit()
    db.refresh(task)
    return _task_out(
        task,
        ctx.workspace.id,
        ctx.user.timezone or "UTC",
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="task",
            entity_id=task.id,
        ),
    )


@router.post("/{task_id}/restore")
def restore_task(
    task_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    task = get_archived_or_404(db, Task, ctx.workspace.id, task_id)
    require_active_company(db, ctx.workspace.id, task.company_id)
    require_active_lead(db, ctx.workspace.id, task.lead_id)
    require_active_opportunity(db, ctx.workspace.id, task.opportunity_id)
    previous_deleted_at = task.deleted_at
    restore_fields(task, ctx.user.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="task.restored",
        entity_type="task",
        entity_id=task.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={"soft_delete_restore": True},
    )
    db.commit()
    db.refresh(task)
    return {
        "status": "success",
        "message": f"Task {task_id} restored.",
        "restored": True,
        "record": _task_out(
            task,
            ctx.workspace.id,
            ctx.user.timezone or "UTC",
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="task",
                entity_id=task.id,
            ),
        ).model_dump(mode="json"),
    }


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = _active_task_or_404(db, ctx, task_id)
    ensure_can_delete_record(ctx)
    task.deleted_at = utcnow()
    task.deleted_by_user_id = ctx.user.id
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="task.deleted",
        entity_type="task",
        entity_id=task.id,
        changes={"title": {"from": task.title, "to": None}},
        extra={"soft_delete": True},
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Task {task_id} archived. History was preserved.",
        "soft_delete": True,
    }
