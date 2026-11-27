"""Workspace-scoped query and relationship-validation helpers."""

from typing import Any, Optional, Type

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from backend.app.auth.dependencies import RequestContext
from backend.app.auth.roles import CRM_ASSIGN
from backend.app.models.models import (
    Activity,
    Company,
    Lead,
    Opportunity,
    Signal,
    Task,
    WorkspaceMembership,
    User,
)


def scoped_query(db: Session, model: Type[Any], ctx: RequestContext) -> Query:
    query = db.query(model).filter(model.workspace_id == ctx.workspace.id)
    deleted_column = getattr(model, "deleted_at", None)
    if deleted_column is not None:
        query = query.filter(deleted_column.is_(None))
    return query


def exclude_archived_parents(query: Query, model: Type[Any]) -> Query:
    """Hide CRM children whose company, lead or opportunity is archived."""
    if model is Activity:
        return (
            query.join(Company, Activity.company_id == Company.id)
            .outerjoin(Lead, Activity.lead_id == Lead.id)
            .outerjoin(Opportunity, Activity.opportunity_id == Opportunity.id)
            .filter(
                Company.deleted_at.is_(None),
                or_(
                    Activity.lead_id.is_(None),
                    Lead.deleted_at.is_(None),
                ),
                or_(
                    Activity.opportunity_id.is_(None),
                    Opportunity.deleted_at.is_(None),
                ),
            )
        )
    if model is Opportunity:
        return query.join(Company, Opportunity.company_id == Company.id).filter(
            Company.deleted_at.is_(None)
        )
    if model is Signal:
        return query.join(Company, Signal.company_id == Company.id).filter(
            Company.deleted_at.is_(None)
        )
    if model is Task:
        return (
            query.outerjoin(Company, Task.company_id == Company.id)
            .outerjoin(Lead, Task.lead_id == Lead.id)
            .outerjoin(Opportunity, Task.opportunity_id == Opportunity.id)
            .filter(
                or_(Task.company_id.is_(None), Company.deleted_at.is_(None)),
                or_(Task.lead_id.is_(None), Lead.deleted_at.is_(None)),
                or_(
                    Task.opportunity_id.is_(None),
                    Opportunity.deleted_at.is_(None),
                ),
            )
        )
    return query


def get_scoped_or_404(
    db: Session,
    model: Type[Any],
    ctx: RequestContext,
    object_id: int,
    *,
    detail: str = "Not found",
):
    obj = (
        scoped_query(db, model, ctx)
        .filter(model.id == object_id)
        .first()
    )
    if obj is None:
        # Deliberately 404 for both missing and foreign-workspace records.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return obj


def get_company_or_404(db: Session, ctx: RequestContext, company_id: int) -> Company:
    return get_scoped_or_404(db, Company, ctx, company_id, detail="Company not found")


def get_lead_or_404(db: Session, ctx: RequestContext, lead_id: int) -> Lead:
    return get_scoped_or_404(db, Lead, ctx, lead_id, detail="Lead not found")


def get_opportunity_or_404(
    db: Session,
    ctx: RequestContext,
    opportunity_id: int,
) -> Opportunity:
    opportunity = get_scoped_or_404(
        db,
        Opportunity,
        ctx,
        opportunity_id,
        detail="Opportunity not found",
    )
    if (
        opportunity.company is None
        or opportunity.company.deleted_at is not None
        or opportunity.company.workspace_id != ctx.workspace.id
        or (
            opportunity.lead is not None
            and (
                opportunity.lead.deleted_at is not None
                or opportunity.lead.workspace_id != ctx.workspace.id
            )
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Opportunity not found",
        )
    return opportunity


def validate_lead_company(
    db: Session,
    ctx: RequestContext,
    lead_id: int,
    company_id: int,
) -> Lead:
    lead = get_lead_or_404(db, ctx, lead_id)
    if lead.company_id != company_id:
        raise HTTPException(
            status_code=422,
            detail="The lead does not belong to the supplied company.",
        )
    return lead


def validate_activity_relations(
    db: Session,
    ctx: RequestContext,
    company_id: int,
    lead_id: Optional[int],
    opportunity_id: Optional[int] = None,
) -> tuple[Company, Optional[Lead]]:
    company = get_company_or_404(db, ctx, company_id)
    lead = None
    if lead_id is not None:
        lead = validate_lead_company(db, ctx, lead_id, company.id)
    if opportunity_id is not None:
        opportunity = get_opportunity_or_404(db, ctx, opportunity_id)
        if opportunity.company_id != company.id:
            raise HTTPException(
                status_code=422,
                detail="The opportunity does not belong to the supplied company.",
            )
    return company, lead


def validate_opportunity_relations(
    db: Session,
    ctx: RequestContext,
    company_id: int,
    lead_id: Optional[int],
) -> tuple[Company, Optional[Lead]]:
    company = get_company_or_404(db, ctx, company_id)
    lead = None
    if lead_id is not None:
        lead = validate_lead_company(db, ctx, lead_id, company.id)
    return company, lead


def validate_task_relations(
    db: Session,
    ctx: RequestContext,
    company_id: Optional[int],
    lead_id: Optional[int],
    opportunity_id: Optional[int] = None,
) -> tuple[Optional[Company], Optional[Lead]]:
    company = None
    lead = None
    opportunity = None
    if lead_id is not None:
        lead = get_lead_or_404(db, ctx, lead_id)
    if opportunity_id is not None:
        opportunity = get_opportunity_or_404(db, ctx, opportunity_id)
    if company_id is not None:
        company = get_company_or_404(db, ctx, company_id)
    elif opportunity is not None:
        company = get_company_or_404(db, ctx, opportunity.company_id)
    elif lead is not None:
        company = get_company_or_404(db, ctx, lead.company_id)

    if lead is not None and company is not None and lead.company_id != company.id:
        raise HTTPException(
            status_code=422,
            detail="The lead does not belong to the supplied company.",
        )
    if opportunity is not None and company is not None and opportunity.company_id != company.id:
        raise HTTPException(
            status_code=422,
            detail="The opportunity does not belong to the supplied company.",
        )
    return company, lead


def validate_assignee(
    db: Session,
    ctx: RequestContext,
    user_id: Optional[int],
) -> int:
    """Validate an assignee and return the effective owner user ID."""
    if user_id is None:
        return ctx.user.id

    target = (
        db.query(User)
        .filter(User.id == user_id, User.is_active.is_(True))
        .first()
    )
    membership = (
        db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == ctx.workspace.id,
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.status == "active",
        )
        .first()
    )
    if target is None or membership is None:
        raise HTTPException(
            status_code=422,
            detail="Assignee must be an active member of the current workspace.",
        )

    if user_id != ctx.user.id and CRM_ASSIGN not in ctx.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to assign records to another member.",
        )
    return user_id


def ensure_no_foreign_company_children(
    db: Session,
    ctx: RequestContext,
    company_id: int,
) -> None:
    """Refuse deletes that could cascade into another workspace's records."""
    child_models = (Lead, Activity, Opportunity, Signal, Task)
    for model in child_models:
        foreign = (
            db.query(model)
            .filter(
                model.company_id == company_id,
                model.workspace_id != ctx.workspace.id,
            )
            .first()
        )
        if foreign is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This company has linked records outside the active workspace. "
                    "Resolve those relationships before deleting."
                ),
            )


def ensure_no_foreign_lead_children(
    db: Session,
    ctx: RequestContext,
    lead_id: int,
) -> None:
    child_models = (Activity, Task)
    for model in child_models:
        foreign = (
            db.query(model)
            .filter(
                model.lead_id == lead_id,
                model.workspace_id != ctx.workspace.id,
            )
            .first()
        )
        if foreign is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This lead has linked records outside the active workspace. "
                    "Resolve those relationships before deleting."
                ),
            )
