from typing import List, Optional

from fastapi import APIRouter, Depends, Query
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
from backend.app.services.workspace_scope import (
    get_scoped_or_404,
    scoped_query,
    validate_task_relations,
)

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get("", response_model=List[TaskOut])
def get_tasks(
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Task, ctx)
    if status:
        query = query.filter(Task.status.ilike(f"%{status}%"))
    if priority:
        query = query.filter(Task.priority.ilike(f"%{priority}%"))
    if lead_id:
        query = query.filter(Task.lead_id == lead_id)
    if company_id:
        query = query.filter(Task.company_id == company_id)

    tasks = query.order_by(Task.due_date.asc()).all()
    results = []
    for task in tasks:
        task_out = TaskOut.model_validate(task)
        task_out.lead_name = (
            task.lead.full_name
            if task.lead and task.lead.workspace_id == ctx.workspace.id
            else None
        )
        task_out.company_name = (
            task.company.company_name
            if task.company and task.company.workspace_id == ctx.workspace.id
            else None
        )
        results.append(task_out)
    return results


@router.post("", response_model=TaskOut)
def create_task(
    task_in: TaskCreate,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_task_relations(
        db, ctx, task_in.company_id, task_in.lead_id
    )

    data = task_in.model_dump()
    data.pop("company_id", None)
    data.pop("lead_id", None)
    new_task = Task(
        **data,
        company_id=company.id if company else None,
        lead_id=lead.id if lead else None,
        workspace_id=ctx.workspace.id,
        owner_id=ctx.user.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_task)
    db.commit()
    db.refresh(new_task)

    task_out = TaskOut.model_validate(new_task)
    task_out.lead_name = lead.full_name if lead else None
    task_out.company_name = company.company_name if company else None
    return task_out


@router.put("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    task_update: TaskUpdate,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = get_scoped_or_404(db, Task, ctx, task_id, detail="Task not found")
    ensure_can_update_record(ctx, task)

    data = task_update.model_dump(exclude_unset=True)
    if data.get("status") == "Completed" and task.status != "Completed":
        task.completed_at = utcnow()

    for key, val in data.items():
        setattr(task, key, val)

    db.commit()
    db.refresh(task)

    task_out = TaskOut.model_validate(task)
    task_out.lead_name = (
        task.lead.full_name
        if task.lead and task.lead.workspace_id == ctx.workspace.id
        else None
    )
    task_out.company_name = (
        task.company.company_name
        if task.company and task.company.workspace_id == ctx.workspace.id
        else None
    )
    return task_out


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    task = get_scoped_or_404(db, Task, ctx, task_id, detail="Task not found")
    ensure_can_delete_record(ctx)
    db.delete(task)
    db.commit()
    return {"status": "success", "message": f"Task {task_id} deleted"}
