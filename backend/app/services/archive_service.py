"""Authorized restore helpers for soft-deleted CRM records."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models.models import Company, Lead, Opportunity


def get_archived_or_404(db: Session, model, workspace_id: int, record_id: int):
    record = (
        db.query(model)
        .filter(
            model.id == record_id,
            model.workspace_id == workspace_id,
            model.deleted_at.is_not(None),
        )
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Archived record not found.")
    return record


def require_active_company(db: Session, workspace_id: int, company_id: int | None) -> None:
    if company_id is None:
        return
    company = (
        db.query(Company)
        .filter(
            Company.id == company_id,
            Company.workspace_id == workspace_id,
        )
        .first()
    )
    if company is None:
        raise HTTPException(status_code=409, detail="The linked company no longer exists.")
    if company.deleted_at is not None:
        raise HTTPException(
            status_code=409,
            detail="The linked company is archived. Restore the company first.",
        )


def require_active_lead(db: Session, workspace_id: int, lead_id: int | None) -> None:
    if lead_id is None:
        return
    lead = (
        db.query(Lead)
        .filter(Lead.id == lead_id, Lead.workspace_id == workspace_id)
        .first()
    )
    if lead is None:
        raise HTTPException(status_code=409, detail="The linked lead no longer exists.")
    if lead.deleted_at is not None:
        raise HTTPException(
            status_code=409,
            detail="The linked lead is archived. Restore the lead first.",
        )


def require_active_opportunity(
    db: Session,
    workspace_id: int,
    opportunity_id: int | None,
) -> None:
    if opportunity_id is None:
        return
    opportunity = (
        db.query(Opportunity)
        .filter(
            Opportunity.id == opportunity_id,
            Opportunity.workspace_id == workspace_id,
        )
        .first()
    )
    if opportunity is None:
        raise HTTPException(
            status_code=409,
            detail="The linked opportunity no longer exists.",
        )
    if opportunity.deleted_at is not None:
        raise HTTPException(
            status_code=409,
            detail="The linked opportunity is archived. Restore the opportunity first.",
        )


def restore_fields(record, actor_user_id: int) -> None:
    record.deleted_at = None
    record.deleted_by_user_id = None
