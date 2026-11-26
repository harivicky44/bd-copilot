from typing import List, Optional
import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Task, Lead, Company
from backend.app.schemas.schemas import TaskOut, TaskCreate, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["Tasks"])

@router.get("", response_model=List[TaskOut])
def get_tasks(
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    query = db.query(Task)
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
    for t in tasks:
        to = TaskOut.model_validate(t)
        to.lead_name = t.lead.full_name if t.lead else None
        to.company_name = t.company.company_name if t.company else None
        results.append(to)
    return results

@router.post("", response_model=TaskOut)
def create_task(task_in: TaskCreate, db: Session = Depends(get_db)):
    new_task = Task(**task_in.dict())
    db.add(new_task)
    db.commit()
    db.refresh(new_task)

    to = TaskOut.model_validate(new_task)
    to.lead_name = new_task.lead.full_name if new_task.lead else None
    to.company_name = new_task.company.company_name if new_task.company else None
    return to

@router.put("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, task_update: TaskUpdate, db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    data = task_update.dict(exclude_unset=True)
    if data.get("status") == "Completed" and task.status != "Completed":
        task.completed_at = datetime.datetime.utcnow()

    for key, val in data.items():
        setattr(task, key, val)

    db.commit()
    db.refresh(task)

    to = TaskOut.model_validate(task)
    to.lead_name = task.lead.full_name if task.lead else None
    to.company_name = task.company.company_name if task.company else None
    return to

@router.delete("/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    db.delete(task)
    db.commit()
    return {"status": "success", "message": f"Task {task_id} deleted"}
