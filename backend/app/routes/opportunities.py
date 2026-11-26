from typing import List, Optional

from fastapi import APIRouter, Depends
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
from backend.app.services.workspace_scope import (
    get_scoped_or_404,
    scoped_query,
    validate_opportunity_relations,
)

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])


@router.get("", response_model=List[OpportunityOut])
def get_opportunities(
    company_id: Optional[int] = None,
    stage: Optional[str] = None,
    status: Optional[str] = None,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Opportunity, ctx)
    if company_id:
        query = query.filter(Opportunity.company_id == company_id)
    if stage:
        query = query.filter(Opportunity.stage.ilike(f"%{stage}%"))
    if status:
        query = query.filter(Opportunity.status.ilike(f"%{status}%"))

    opps = query.order_by(Opportunity.estimated_value.desc()).all()
    results = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = (
            opp.company.company_name
            if opp.company and opp.company.workspace_id == ctx.workspace.id
            else None
        )
        opp_out.lead_name = (
            opp.lead.full_name
            if opp.lead and opp.lead.workspace_id == ctx.workspace.id
            else None
        )
        results.append(opp_out)
    return results


@router.post("", response_model=OpportunityOut)
def create_opportunity(
    opp_in: OpportunityCreate,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_opportunity_relations(
        db, ctx, opp_in.company_id, opp_in.lead_id
    )

    data = opp_in.model_dump()
    data.pop("company_id", None)
    data.pop("lead_id", None)
    new_opp = Opportunity(
        **data,
        company_id=company.id,
        lead_id=lead.id if lead else None,
        workspace_id=ctx.workspace.id,
        owner_id=ctx.user.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_opp)
    db.commit()
    db.refresh(new_opp)

    opp_out = OpportunityOut.model_validate(new_opp)
    opp_out.company_name = company.company_name
    opp_out.lead_name = lead.full_name if lead else None
    return opp_out


@router.put("/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(
    opportunity_id: int,
    opp_update: OpportunityUpdate,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_scoped_or_404(
        db, Opportunity, ctx, opportunity_id, detail="Opportunity not found"
    )
    ensure_can_update_record(ctx, opp)

    for key, val in opp_update.model_dump(exclude_unset=True).items():
        setattr(opp, key, val)

    db.commit()
    db.refresh(opp)

    opp_out = OpportunityOut.model_validate(opp)
    opp_out.company_name = (
        opp.company.company_name
        if opp.company and opp.company.workspace_id == ctx.workspace.id
        else None
    )
    opp_out.lead_name = (
        opp.lead.full_name
        if opp.lead and opp.lead.workspace_id == ctx.workspace.id
        else None
    )
    return opp_out


@router.delete("/{opportunity_id}")
def delete_opportunity(
    opportunity_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_scoped_or_404(
        db, Opportunity, ctx, opportunity_id, detail="Opportunity not found"
    )
    ensure_can_delete_record(ctx)
    db.delete(opp)
    db.commit()
    return {"status": "success", "message": f"Opportunity {opportunity_id} deleted"}
