from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Opportunity
from backend.app.schemas.schemas import (
    OpportunityCreate,
    OpportunityOut,
    OpportunityUpdate,
)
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
    validate_opportunity_relations,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])

AUDIT_OPPORTUNITY_FIELDS = (
    "opportunity_type",
    "subtype",
    "title",
    "estimated_value",
    "probability",
    "stage",
    "status",
    "fit_score",
    "confidence",
    "expected_close_date",
    "company_id",
    "lead_id",
    "owner_id",
)


def _populate_related_names(
    opp_out: OpportunityOut,
    opp: Opportunity,
    workspace_id: int,
) -> OpportunityOut:
    opp_out.company_name = (
        opp.company.company_name
        if opp.company and opp.company.workspace_id == workspace_id
        else None
    )
    opp_out.lead_name = (
        opp.lead.full_name
        if opp.lead and opp.lead.workspace_id == workspace_id
        else None
    )
    return opp_out


@router.get("", response_model=List[OpportunityOut])
def get_opportunities(
    company_id: Optional[int] = None,
    stage: Optional[str] = None,
    status: Optional[str] = None,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = exclude_archived_parents(scoped_query(db, Opportunity, ctx), Opportunity)
    if company_id:
        query = query.filter(Opportunity.company_id == company_id)
    if stage:
        query = query.filter(Opportunity.stage.ilike(f"%{stage}%"))
    if status:
        query = query.filter(Opportunity.status.ilike(f"%{status}%"))

    opps = query.order_by(Opportunity.estimated_value.desc()).all()
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_ids=[opp.id for opp in opps],
    )
    results = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        _populate_related_names(opp_out, opp, ctx.workspace.id)
        opp_out.provenance = provenance.get(opp.id, {})
        results.append(opp_out)
    return results


@router.post("", response_model=OpportunityOut)
def create_opportunity(
    opp_in: OpportunityCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_opportunity_relations(
        db, ctx, opp_in.company_id, opp_in.lead_id
    )

    data = normalize_datetime_fields(
        opp_in.model_dump(),
        ("expected_close_date",),
    )
    data.pop("company_id", None)
    data.pop("lead_id", None)
    requested_owner_id = data.pop("owner_id", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)
    new_opp = Opportunity(
        **data,
        company_id=company.id,
        lead_id=lead.id if lead else None,
        workspace_id=ctx.workspace.id,
        owner_id=owner_id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_opp)
    db.flush()

    supplied_fields = [field for field, value in data.items() if value is not None]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_id=new_opp.id,
        fields=["", *supplied_fields, "owner_id"],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM opportunity form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.created",
        entity_type="opportunity",
        entity_id=new_opp.id,
        changes={
            "title": {"to": new_opp.title},
            "opportunity_type": {"to": new_opp.opportunity_type},
            "company_id": {"to": company.id},
            "lead_id": {"to": new_opp.lead_id},
            "owner_id": {"to": new_opp.owner_id},
            "stage": {"to": new_opp.stage},
            "status": {"to": new_opp.status},
            "estimated_value": {"to": new_opp.estimated_value},
            "probability": {"to": new_opp.probability},
            "expected_close_date": {"to": new_opp.expected_close_date},
        },
    )
    db.commit()
    db.refresh(new_opp)

    opp_out = OpportunityOut.model_validate(new_opp)
    _populate_related_names(opp_out, new_opp, ctx.workspace.id)
    opp_out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_id=new_opp.id,
    )
    return opp_out


@router.put("/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(
    opportunity_id: int,
    opp_update: OpportunityUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_scoped_or_404(
        db, Opportunity, ctx, opportunity_id, detail="Opportunity not found"
    )
    ensure_can_update_record(ctx, opp)

    data = normalize_datetime_fields(
        opp_update.model_dump(exclude_unset=True),
        ("expected_close_date",),
    )
    if "owner_id" in data:
        data["owner_id"] = validate_assignee(db, ctx, data["owner_id"])

    owner_before = opp.owner_id
    stage_before = opp.stage
    status_before = opp.status
    before = schema_value_snapshot(opp, sorted(data))
    for key, val in data.items():
        setattr(opp, key, val)
    after = schema_value_snapshot(opp, sorted(data))
    changes = audit_changes(
        before,
        after,
        redacted_fields={"description", "why_it_fits", "suggested_approach"},
    )

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM opportunity form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="opportunity.updated",
            entity_type="opportunity",
            entity_id=opp.id,
            changes={
                field: change
                for field, change in changes.items()
                if field in AUDIT_OPPORTUNITY_FIELDS
            },
        )
        if opp.stage != stage_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="opportunity.stage_changed",
                entity_type="opportunity",
                entity_id=opp.id,
                changes={"stage": {"from": stage_before, "to": opp.stage}},
            )
        if opp.status != status_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="opportunity.outcome_changed",
                entity_type="opportunity",
                entity_id=opp.id,
                changes={"status": {"from": status_before, "to": opp.status}},
            )
        if opp.owner_id != owner_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="opportunity.reassigned",
                entity_type="opportunity",
                entity_id=opp.id,
                changes={"owner_id": {"from": owner_before, "to": opp.owner_id}},
            )

    db.commit()
    db.refresh(opp)

    opp_out = OpportunityOut.model_validate(opp)
    _populate_related_names(opp_out, opp, ctx.workspace.id)
    opp_out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_id=opp.id,
    )
    return opp_out


@router.delete("/{opportunity_id}")
def delete_opportunity(
    opportunity_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_scoped_or_404(
        db, Opportunity, ctx, opportunity_id, detail="Opportunity not found"
    )
    ensure_can_delete_record(ctx)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.deleted",
        entity_type="opportunity",
        entity_id=opp.id,
        changes={"title": {"from": opp.title, "to": None}},
    )
    db.delete(opp)
    db.commit()
    return {"status": "success", "message": f"Opportunity {opportunity_id} deleted"}
