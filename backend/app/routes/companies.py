from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Lead, Opportunity, Signal
from backend.app.schemas.schemas import (
    ActivityOut,
    CompanyCreate,
    CompanyDetailOut,
    CompanyOut,
    CompanyUpdate,
    LeadOut,
    OpportunityOut,
)
from backend.app.services.audit_service import (
    audit_changes,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.company_assessment import build_company_assessment
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    ensure_no_foreign_company_children,
    get_company_or_404,
    scoped_query,
    validate_assignee,
)
from backend.app.time_utils import utc_iso

router = APIRouter(prefix="/companies", tags=["Companies & Accounts"])

AUDIT_COMPANY_FIELDS = (
    "company_name",
    "company_code",
    "website",
    "linkedin_url",
    "country",
    "city",
    "industry",
    "company_size",
    "estimated_revenue",
    "ownership",
    "target_tier",
    "priority",
    "relationship_status",
    "account_health_score",
    "founded_year",
    "outsourcing_model",
    "preferred_regions",
    "owner_id",
)


@router.get("", response_model=List[CompanyOut])
def get_companies(
    priority: Optional[str] = Query(None, description="Filter by priority"),
    relationship_status: Optional[str] = Query(None, description="Filter by status"),
    country: Optional[str] = Query(None, description="Filter by country"),
    search: Optional[str] = Query(None, description="Search by name or code"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Company, ctx)

    if priority:
        query = query.filter(Company.priority.ilike(f"%{priority}%"))

    if relationship_status and relationship_status.lower() != "all":
        query = query.filter(Company.relationship_status.ilike(f"%{relationship_status}%"))

    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))

    if search:
        s = f"%{search}%"
        query = query.filter(
            or_(
                Company.company_name.ilike(s),
                Company.company_code.ilike(s),
                Company.city.ilike(s),
                Company.country.ilike(s),
                Company.industry.ilike(s),
            )
        )

    companies = query.order_by(Company.account_health_score.desc()).all()
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_ids=[company.id for company in companies],
    )
    results = []
    for c in companies:
        c_out = CompanyOut.model_validate(c)
        c_out.decision_makers_count = (
            db.query(Lead)
            .filter(Lead.workspace_id == ctx.workspace.id, Lead.company_id == c.id)
            .count()
        )
        c_out.active_opportunities_count = (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.company_id == c.id,
                Opportunity.status == "Active",
            )
            .count()
        )
        c_out.signals_count = (
            db.query(Signal)
            .filter(Signal.workspace_id == ctx.workspace.id, Signal.company_id == c.id)
            .count()
        )
        c_out.provenance = provenance.get(c.id, {})
        c_out.account_health_score_source = c_out.provenance.get("account_health_score")
        results.append(c_out)
    return results


@router.get("/{company_id}", response_model=CompanyDetailOut)
def get_company_detail(
    company_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, company_id)

    leads = (
        scoped_query(db, Lead, ctx)
        .filter(Lead.company_id == company.id)
        .order_by(Lead.priority.asc())
        .all()
    )
    opps = (
        scoped_query(db, Opportunity, ctx)
        .filter(Opportunity.company_id == company.id)
        .all()
    )
    activities = (
        scoped_query(db, Activity, ctx)
        .filter(Activity.company_id == company.id)
        .order_by(Activity.activity_date.desc())
        .all()
    )
    signals = (
        scoped_query(db, Signal, ctx)
        .filter(Signal.company_id == company.id)
        .order_by(Signal.signal_date.desc())
        .all()
    )

    lead_outs = []
    for lead in leads:
        lead_out = LeadOut.model_validate(lead)
        lead_out.company_name = company.company_name
        lead_out.company_code = company.company_code
        lead_outs.append(lead_out)

    opp_outs = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = company.company_name
        opp_outs.append(opp_out)

    act_outs = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.company_name = company.company_name
        act_outs.append(act_out)

    signal_dicts = []
    signal_provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="signal",
        entity_ids=[signal.id for signal in signals],
    )
    for signal in signals:
        signal_dicts.append(
            {
                "id": signal.id,
                "signal_type": signal.signal_type,
                "title": signal.title,
                "description": signal.description,
                "source_url": signal.source_url,
                "relevance_score": signal.relevance_score,
                "signal_date": utc_iso(signal.signal_date),
                "provenance": signal_provenance.get(signal.id, {}),
            }
        )

    assessment = build_company_assessment(db, ctx.workspace.id, company)
    company_provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_id=company.id,
    )

    c_detail = CompanyDetailOut.model_validate(company)
    c_detail.decision_makers = lead_outs
    c_detail.opportunities = opp_outs
    c_detail.activities = act_outs
    c_detail.recent_signals = signal_dicts
    c_detail.assessment_status = assessment["assessment_status"]
    c_detail.assessment_note = assessment["assessment_note"]
    c_detail.fit_matrix = assessment["fit_matrix"]
    c_detail.top_opportunity_areas = assessment["top_opportunity_areas"]
    c_detail.decision_makers_count = len(lead_outs)
    c_detail.active_opportunities_count = len([o for o in opps if o.status == "Active"])
    c_detail.signals_count = len(signal_dicts)
    c_detail.provenance = company_provenance
    c_detail.account_health_score_source = company_provenance.get("account_health_score")
    return c_detail


@router.post("", response_model=CompanyOut)
def create_company(
    company_in: CompanyCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    data = company_in.model_dump(exclude_unset=False)
    requested_owner_id = data.pop("owner_id", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)
    new_comp = Company(
        **data,
        workspace_id=ctx.workspace.id,
        owner_id=owner_id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_comp)
    db.flush()
    supplied_fields = [field for field, value in data.items() if value is not None]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_id=new_comp.id,
        fields=["", *supplied_fields, "owner_id"],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM company form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="company.created",
        entity_type="company",
        entity_id=new_comp.id,
        changes={
            **{
                field: {"to": data.get(field)}
                for field in AUDIT_COMPANY_FIELDS
                if field != "owner_id" and data.get(field) is not None
            },
            "owner_id": {"to": owner_id},
        },
    )
    db.commit()
    db.refresh(new_comp)
    out = CompanyOut.model_validate(new_comp)
    out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_id=new_comp.id,
    )
    out.account_health_score_source = out.provenance.get("account_health_score")
    return out


@router.put("/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: int,
    update_data: CompanyUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    comp = get_company_or_404(db, ctx, company_id)
    ensure_can_update_record(ctx, comp)

    changes_data = update_data.model_dump(exclude_unset=True)
    if "owner_id" in changes_data:
        changes_data["owner_id"] = validate_assignee(
            db, ctx, changes_data["owner_id"]
        )
    owner_before = comp.owner_id
    before = schema_value_snapshot(comp, sorted(changes_data))
    for key, value in changes_data.items():
        setattr(comp, key, value)
    after = schema_value_snapshot(comp, sorted(changes_data))
    changes = audit_changes(before, after, redacted_fields={"notes", "company_description", "ai_summary"})
    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="company",
            entity_id=comp.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM company form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="company.updated",
            entity_type="company",
            entity_id=comp.id,
            changes=changes,
        )
        if comp.owner_id != owner_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="company.reassigned",
                entity_type="company",
                entity_id=comp.id,
                changes={"owner_id": {"from": owner_before, "to": comp.owner_id}},
            )
    db.commit()
    db.refresh(comp)
    out = CompanyOut.model_validate(comp)
    out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_id=comp.id,
    )
    out.account_health_score_source = out.provenance.get("account_health_score")
    return out


@router.delete("/{company_id}")
def delete_company(
    company_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    comp = get_company_or_404(db, ctx, company_id)
    ensure_can_delete_record(ctx)
    ensure_no_foreign_company_children(db, ctx, company_id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="company.deleted",
        entity_type="company",
        entity_id=comp.id,
        changes={"company_name": {"from": comp.company_name, "to": None}},
    )
    db.delete(comp)
    db.commit()
    return {"status": "success", "message": f"Company {company_id} deleted successfully"}
