from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Task, utcnow
from backend.app.schemas.schemas import TaskCreate, TaskOut, TaskUpdate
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
from backend.app.services.workspace_scope import (
    exclude_archived_parents,
    get_scoped_or_404,
    scoped_query,
    validate_assignee,
    validate_task_relations,
)
from backend.app.time_utils import normalize_datetime_fields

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
)


def _populate_related_names(
    task_out: TaskOut,
    task: Task,
    workspace_id: int,
) -> TaskOut:
    task_out.lead_name = (
        task.lead.full_name
        if task.lead and task.lead.workspace_id == workspace_id
        else None
    )
    task_out.company_name = (
        task.company.company_name
        if task.company and task.company.workspace_id == workspace_id
        else None
    )
    return task_out


@router.get("", response_model=List[TaskOut])
def get_tasks(
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = exclude_archived_parents(scoped_query(db, Task, ctx), Task)
    if status:
        query = query.filter(Task.status.ilike(f"%{status}%"))
    if priority:
        query = query.filter(Task.priority.ilike(f"%{priority}%"))
    if lead_id:
        query = query.filter(Task.lead_id == lead_id)
    if company_id:
        query = query.filter(Task.company_id == company_id)

    tasks = query.order_by(Task.due_date.asc()).all()
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_ids=[task.id for task in tasks],
    )
    results = []
    for task in tasks:
        task_out = TaskOut.model_validate(task)
        _populate_related_names(task_out, task, ctx.workspace.id)
        task_out.provenance = provenance.get(task.id, {})
        results.append(task_out)
    return results


@router.post("", response_model=TaskOut)
def create_task(
    task_in: TaskCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_task_relations(
        db, ctx, task_in.company_id, task_in.lead_id
    )

    data = normalize_datetime_fields(
        task_in.model_dump(),
        ("due_date",),
    )
    data.pop("company_id", None)
    data.pop("lead_id", None)
    requested_owner_id = data.pop("owner_id", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)
    new_task = Task(
        **data,
        company_id=company.id if company else None,
        lead_id=lead.id if lead else None,
        workspace_id=ctx.workspace.id,
        owner_id=owner_id,
        created_by_user_id=ctx.user.id,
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
        },
    )
    db.commit()
    db.refresh(new_task)

    task_out = TaskOut.model_validate(new_task)
    task_out.lead_name = lead.full_name if lead else None
    task_out.company_name = company.company_name if company else None
    task_out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_id=new_task.id,
    )
    return task_out


@router.put("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    task_update: TaskUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = get_scoped_or_404(db, Task, ctx, task_id, detail="Task not found")
    ensure_can_update_record(ctx, task)

    data = normalize_datetime_fields(
        task_update.model_dump(exclude_unset=True),
        ("due_date",),
    )
    if "owner_id" in data:
        data["owner_id"] = validate_assignee(db, ctx, data["owner_id"])

    owner_before = task.owner_id
    status_before = task.status
    before = schema_value_snapshot(task, sorted(data))
    if data.get("status") == "Completed" and task.status != "Completed":
        task.completed_at = utcnow()
    elif "status" in data and data.get("status") != "Completed":
        task.completed_at = None

    for key, val in data.items():
        setattr(task, key, val)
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

    task_out = TaskOut.model_validate(task)
    _populate_related_names(task_out, task, ctx.workspace.id)
    task_out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="task",
        entity_id=task.id,
    )
    return task_out


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = get_scoped_or_404(db, Task, ctx, task_id, detail="Task not found")
    ensure_can_delete_record(ctx)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="task.deleted",
        entity_type="task",
        entity_id=task.id,
        changes={"title": {"from": task.title, "to": None}},
    )
    db.delete(task)
    db.commit()
    return {"status": "success", "message": f"Task {task_id} deleted"}
