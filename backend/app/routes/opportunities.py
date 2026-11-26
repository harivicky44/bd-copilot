from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Opportunity, Company, Lead
from backend.app.schemas.schemas import OpportunityOut, OpportunityCreate, OpportunityUpdate

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])

@router.get("", response_model=List[OpportunityOut])
def get_opportunities(
    company_id: Optional[int] = Query(None),
    stage: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    query = db.query(Opportunity)
    if company_id:
        query = query.filter(Opportunity.company_id == company_id)
    if stage:
        query = query.filter(Opportunity.stage.ilike(f"%{stage}%"))
    if status:
        query = query.filter(Opportunity.status.ilike(f"%{status}%"))

    opps = query.order_by(Opportunity.estimated_value.desc()).all()
    results = []
    for o in opps:
        oo = OpportunityOut.model_validate(o)
        oo.company_name = o.company.company_name if o.company else None
        oo.lead_name = o.lead.full_name if o.lead else None
        results.append(oo)
    return results

@router.post("", response_model=OpportunityOut)
def create_opportunity(opp_in: OpportunityCreate, db: Session = Depends(get_db)):
    new_opp = Opportunity(**opp_in.dict())
    db.add(new_opp)
    db.commit()
    db.refresh(new_opp)

    oo = OpportunityOut.model_validate(new_opp)
    oo.company_name = new_opp.company.company_name if new_opp.company else None
    oo.lead_name = new_opp.lead.full_name if new_opp.lead else None
    return oo

@router.put("/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(opportunity_id: int, opp_update: OpportunityUpdate, db: Session = Depends(get_db)):
    opp = db.query(Opportunity).filter(Opportunity.id == opportunity_id).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    for key, val in opp_update.dict(exclude_unset=True).items():
        setattr(opp, key, val)

    db.commit()
    db.refresh(opp)

    oo = OpportunityOut.model_validate(opp)
    oo.company_name = opp.company.company_name if opp.company else None
    oo.lead_name = opp.lead.full_name if opp.lead else None
    return oo

@router.delete("/{opportunity_id}")
def delete_opportunity(opportunity_id: int, db: Session = Depends(get_db)):
    opp = db.query(Opportunity).filter(Opportunity.id == opportunity_id).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    db.delete(opp)
    db.commit()
    return {"status": "success", "message": f"Opportunity {opportunity_id} deleted"}
