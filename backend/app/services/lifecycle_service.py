"""Soft-deletion and deletion-impact helpers for contacts and accounts."""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.app.models.models import Activity, Company, Lead, Opportunity, Signal, Task, utcnow


def lead_deletion_impact(db: Session, workspace_id: int, lead: Lead) -> dict:
    counts = {
        "activities": (
            db.query(Activity)
            .filter(
                Activity.workspace_id == workspace_id,
                Activity.lead_id == lead.id,
                Activity.deleted_at.is_(None),
            )
            .count()
        ),
        "tasks": (
            db.query(Task)
            .filter(
                Task.workspace_id == workspace_id,
                Task.lead_id == lead.id,
                Task.deleted_at.is_(None),
            )
            .count()
        ),
        "opportunities": (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == workspace_id,
                Opportunity.lead_id == lead.id,
                Opportunity.deleted_at.is_(None),
            )
            .count()
        ),
    }
    total = sum(counts.values())
    return {
        "record_type": "lead",
        "record_id": lead.id,
        "record_name": lead.full_name,
        "counts": counts,
        "total_references": total,
        "requires_confirmation": total > 0,
        "soft_delete": True,
    }


def company_deletion_impact(db: Session, workspace_id: int, company: Company) -> dict:
    counts = {
        "leads": (
            db.query(Lead)
            .filter(
                Lead.workspace_id == workspace_id,
                Lead.company_id == company.id,
                Lead.deleted_at.is_(None),
            )
            .count()
        ),
        "activities": (
            db.query(Activity)
            .filter(
                Activity.workspace_id == workspace_id,
                Activity.company_id == company.id,
                Activity.deleted_at.is_(None),
            )
            .count()
        ),
        "tasks": (
            db.query(Task)
            .filter(
                Task.workspace_id == workspace_id,
                Task.company_id == company.id,
                Task.deleted_at.is_(None),
            )
            .count()
        ),
        "opportunities": (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == workspace_id,
                Opportunity.company_id == company.id,
                Opportunity.deleted_at.is_(None),
            )
            .count()
        ),
        "signals": (
            db.query(Signal)
            .filter(
                Signal.workspace_id == workspace_id,
                Signal.company_id == company.id,
            )
            .count()
        ),
    }
    total = sum(counts.values())
    return {
        "record_type": "company",
        "record_id": company.id,
        "record_name": company.company_name,
        "counts": counts,
        "total_references": total,
        "requires_confirmation": total > 0,
        "soft_delete": True,
    }


def soft_delete_lead(db: Session, lead: Lead, actor_user_id: int) -> None:
    now = utcnow()
    lead.deleted_at = now
    lead.deleted_by_user_id = actor_user_id


def soft_delete_company(
    db: Session,
    company: Company,
    actor_user_id: int,
) -> list[int]:
    """Soft-delete a company and its active leads.

    Activities, tasks, opportunities and signals remain stored so history and
    audit records are not destroyed. Their list endpoints exclude records whose
    parent account has been archived.
    """
    now = utcnow()
    company.deleted_at = now
    company.deleted_by_user_id = actor_user_id

    leads = (
        db.query(Lead)
        .filter(
            Lead.workspace_id == company.workspace_id,
            Lead.company_id == company.id,
            Lead.deleted_at.is_(None),
        )
        .all()
    )
    for lead in leads:
        lead.deleted_at = now
        lead.deleted_by_user_id = actor_user_id
    return [lead.id for lead in leads]
