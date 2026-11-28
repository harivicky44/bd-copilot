from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc, func, or_
from sqlalchemy.orm import Session, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.crm_constants import (
    COMPANY_PRIORITIES,
    COMPANY_RELATIONSHIP_STATUSES,
    clean_optional_text,
)
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Lead, Opportunity, Signal
from backend.app.schemas.schemas import (
    PaginatedResponse,
    ActivityOut,
    CompanyCreate,
    CompanyDetailOut,
    CompanyOut,
    CompanyUpdate,
    DeletionImpact,
    DuplicateCheckResponse,
    LeadOut,
    NoteCreate,
    OpportunityOut,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.archive_service import (
    get_archived_or_404,
    restore_fields,
)
from backend.app.services.concurrency import ensure_expected_version
from backend.app.services.pagination import (
    LEGACY_PAGE_CAP,
    is_paginated_request,
    normalize_page,
    paginated_response,
    set_pagination_headers,
    tie_breaker_order,
    set_legacy_cap_headers,
)
from backend.app.services.audit_service import (
    audit_changes,
    audit_event_dict,
    list_entity_audit_events,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.company_assessment import build_company_assessment
from backend.app.services.duplicate_service import find_company_duplicates
from backend.app.services.lifecycle_service import (
    company_deletion_impact,
    soft_delete_company,
)
from backend.app.services.linkedin_url_service import (
    LinkedInUrlValidationError,
    normalize_linkedin_url,
)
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

COMPANY_SORT_FIELDS = {
    "updated_at": Company.updated_at,
    "created_at": Company.created_at,
    "company_name": Company.company_name,
    "priority": Company.priority,
    "relationship_status": Company.relationship_status,
    "account_health_score": Company.account_health_score,
}


def _company_out(
    company: Company,
    workspace_id: int,
    provenance: Optional[dict[str, str]] = None,
) -> CompanyOut:
    out = CompanyOut.model_validate(company)
    out.provenance = provenance if provenance is not None else {}
    out.owner_name = company.owner.name if company.owner else None
    out.created_by_name = (
        company.created_by_user.name if company.created_by_user else None
    )
    out.account_health_score_source = out.provenance.get("account_health_score")
    return out


def _normalize_company_linkedin_url(value: Optional[str]) -> Optional[str]:
    try:
        return normalize_linkedin_url(value, expected_kind="company")
    except LinkedInUrlValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"linkedin_url: {exc.message}",
        ) from exc


def _company_duplicate_conflict(check: dict) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "message": (
                "An exact company duplicate already exists in this workspace. "
                "Review the match or resubmit with allow_duplicate=true after confirming."
            ),
            "duplicate_check": check,
        },
    )


def _validate_company_filter(value: str, allowed: frozenset[str], label: str) -> str:
    cleaned = clean_optional_text(value)
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{label} cannot be blank.")
    return cleaned


@router.get(
    "",
    response_model=Union[List[CompanyOut], PaginatedResponse[CompanyOut]],
)
def get_companies(
    response: Response,
    priority: Optional[str] = Query(None, description="Filter by priority"),
    relationship_status: Optional[str] = Query(None, description="Filter by status"),
    country: Optional[str] = Query(None, description="Filter by country"),
    owner_id: Optional[int] = Query(None, description="Filter by owner"),
    search: Optional[str] = Query(None, description="Search by name or code"),
    sort_by: str = Query("updated_at"),
    sort_dir: str = Query("desc"),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=100),
    archived_only: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if archived_only:
        ensure_permission(ctx, CRM_DELETE)
        query = (
            db.query(Company)
            .filter(
                Company.workspace_id == ctx.workspace.id,
                Company.deleted_at.is_not(None),
            )
            .options(
                joinedload(Company.owner),
                joinedload(Company.created_by_user),
            )
        )
    else:
        query = scoped_query(db, Company, ctx).options(
            joinedload(Company.owner),
            joinedload(Company.created_by_user),
        )

    if priority:
        priority_clean = _validate_company_filter(priority, COMPANY_PRIORITIES, "Priority")
        if priority_clean not in COMPANY_PRIORITIES:
            raise HTTPException(status_code=422, detail="Unsupported company priority.")
        query = query.filter(Company.priority == priority_clean)

    if relationship_status and relationship_status.lower() != "all":
        status_clean = _validate_company_filter(
            relationship_status,
            COMPANY_RELATIONSHIP_STATUSES,
            "Relationship status",
        )
        if status_clean not in COMPANY_RELATIONSHIP_STATUSES:
            raise HTTPException(
                status_code=422,
                detail="Unsupported company relationship status.",
            )
        query = query.filter(Company.relationship_status == status_clean)

    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))

    if owner_id is not None:
        query = query.filter(Company.owner_id == owner_id)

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

    sort_column = COMPANY_SORT_FIELDS.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported company sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(
        ordering, tie_breaker_order(Company.id, direction)
    )
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        companies = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        companies = ordered_query.limit(LEGACY_PAGE_CAP).all()
        set_legacy_cap_headers(response, total, len(companies))

    company_ids = [company.id for company in companies]
    lead_counts = {}
    opportunity_counts = {}
    signal_counts = {}
    if company_ids:
        lead_counts = dict(
            db.query(Lead.company_id, func.count(Lead.id))
            .filter(
                Lead.workspace_id == ctx.workspace.id,
                Lead.company_id.in_(company_ids),
                Lead.deleted_at.is_(None),
            )
            .group_by(Lead.company_id)
            .all()
        )
        opportunity_counts = dict(
            db.query(Opportunity.company_id, func.count(Opportunity.id))
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.company_id.in_(company_ids),
                Opportunity.status == "Active",
                Opportunity.deleted_at.is_(None),
            )
            .group_by(Opportunity.company_id)
            .all()
        )
        signal_counts = dict(
            db.query(Signal.company_id, func.count(Signal.id))
            .filter(
                Signal.workspace_id == ctx.workspace.id,
                Signal.company_id.in_(company_ids),
            )
            .group_by(Signal.company_id)
            .all()
        )

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="company",
        entity_ids=company_ids,
    )
    results = []
    for company in companies:
        c_out = _company_out(
            company,
            ctx.workspace.id,
            provenance.get(company.id, {}),
        )
        c_out.decision_makers_count = lead_counts.get(company.id, 0)
        c_out.active_opportunities_count = opportunity_counts.get(company.id, 0)
        c_out.signals_count = signal_counts.get(company.id, 0)
        results.append(c_out)
    if paginated:
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.get("/duplicates", response_model=DuplicateCheckResponse)
def check_company_duplicates(
    company_name: Optional[str] = Query(None),
    website: Optional[str] = Query(None),
    company_code: Optional[str] = Query(None),
    linkedin_url: Optional[str] = Query(None),
    exclude_id: Optional[int] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return DuplicateCheckResponse(
        **find_company_duplicates(
            db,
            ctx.workspace.id,
            company_name=company_name,
            website=website,
            company_code=company_code,
            linkedin_url=linkedin_url,
            exclude_id=exclude_id,
        )
    )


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
        .order_by(Lead.updated_at.desc())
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

    lead_provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="lead",
        entity_ids=[lead.id for lead in leads],
    )
    lead_outs = []
    for lead in leads:
        lead_out = LeadOut.model_validate(lead)
        lead_out.company_name = company.company_name
        lead_out.company_code = company.company_code
        lead_out.owner_name = lead.owner.name if lead.owner else None
        lead_out.created_by_name = (
            lead.created_by_user.name if lead.created_by_user else None
        )
        lead_out.provenance = lead_provenance.get(lead.id, {})
        lead_outs.append(lead_out)

    opp_outs = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = company.company_name
        opp_out.lead_name = (
            opp.lead.full_name
            if opp.lead and opp.lead.deleted_at is None
            else None
        )
        opp_outs.append(opp_out)

    act_outs = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.company_name = company.company_name
        act_out.lead_name = (
            activity.lead.full_name
            if activity.lead and activity.lead.deleted_at is None
            else None
        )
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
    c_detail.company_name = company.company_name
    c_detail.owner_name = company.owner.name if company.owner else None
    c_detail.created_by_name = (
        company.created_by_user.name if company.created_by_user else None
    )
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
    c_detail.audit_events = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "company",
            company.id,
        )
    ]
    return c_detail


@router.get("/{company_id}/deletion-impact", response_model=DeletionImpact)
def get_company_deletion_impact(
    company_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, company_id)
    return DeletionImpact(**company_deletion_impact(db, ctx.workspace.id, company))


@router.post("/{company_id}/notes", response_model=ActivityOut)
def add_company_note(
    company_id: int,
    note_in: NoteCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, company_id)
    activity = Activity(
        workspace_id=ctx.workspace.id,
        company_id=company.id,
        activity_type="Note",
        subject="Note",
        description=note_in.text,
        created_by=ctx.user.name,
        created_by_user_id=ctx.user.id,
    )
    db.add(activity)
    db.flush()
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_id=activity.id,
        fields=["", "description"],
        source=SOURCE_USER_ENTERED,
        source_detail="Note added through the company profile.",
        updated_by_user_id=ctx.user.id,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="activity.created",
        entity_type="activity",
        entity_id=activity.id,
        changes={"activity_type": {"to": "Note"}, "company_id": {"to": company.id}},
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="company.note_added",
        entity_type="company",
        entity_id=company.id,
        extra={"activity_id": activity.id},
    )
    db.commit()
    db.refresh(activity)

    out = ActivityOut.model_validate(activity)
    out.company_name = company.company_name
    out.lead_name = None
    out.provenance = {
        "": SOURCE_USER_ENTERED,
        "description": SOURCE_USER_ENTERED,
    }
    return out


@router.post("", response_model=CompanyOut)
def create_company(
    company_in: CompanyCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    data = company_in.model_dump(exclude_unset=False)
    data["linkedin_url"] = _normalize_company_linkedin_url(data.get("linkedin_url"))
    allow_duplicate = bool(data.pop("allow_duplicate", False))
    requested_owner_id = data.pop("owner_id", None)

    duplicate_check = find_company_duplicates(
        db,
        ctx.workspace.id,
        company_name=data.get("company_name"),
        website=data.get("website"),
        company_code=data.get("company_code"),
        linkedin_url=data.get("linkedin_url"),
    )
    if duplicate_check["exact_matches"] and not allow_duplicate:
        raise _company_duplicate_conflict(duplicate_check)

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
        updated_by_user_id=ctx.user.id,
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

    out = _company_out(
        new_comp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="company",
            entity_id=new_comp.id,
        ),
    )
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
    if "linkedin_url" in changes_data:
        changes_data["linkedin_url"] = _normalize_company_linkedin_url(
            changes_data["linkedin_url"]
        )
    expected_version = changes_data.pop("expected_version", None)
    if ensure_expected_version(
        comp,
        expected_version,
        entity_type="company",
        changes=changes_data,
    ):
        return _company_out(
            comp,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="company",
                entity_id=comp.id,
            ),
        )
    allow_duplicate = bool(changes_data.pop("allow_duplicate", False))
    if "owner_id" in changes_data:
        changes_data["owner_id"] = validate_assignee(
            db, ctx, changes_data["owner_id"]
        )

    identifying_fields = {
        "company_name",
        "website",
        "company_code",
        "linkedin_url",
    }
    if identifying_fields & set(changes_data):
        merged_name = changes_data.get("company_name", comp.company_name)
        merged_website = changes_data.get("website", comp.website)
        merged_code = changes_data.get("company_code", comp.company_code)
        merged_linkedin = changes_data.get("linkedin_url", comp.linkedin_url)
        duplicate_check = find_company_duplicates(
            db,
            ctx.workspace.id,
            company_name=merged_name,
            website=merged_website,
            company_code=merged_code,
            linkedin_url=merged_linkedin,
            exclude_id=comp.id,
        )
        if duplicate_check["exact_matches"] and not allow_duplicate:
            raise _company_duplicate_conflict(duplicate_check)

    owner_before = comp.owner_id
    status_before = comp.relationship_status
    before = schema_value_snapshot(comp, sorted(changes_data))
    for key, value in changes_data.items():
        setattr(comp, key, value)
    after = schema_value_snapshot(comp, sorted(changes_data))
    changes = audit_changes(
        before,
        after,
        redacted_fields={"notes", "company_description", "ai_summary"},
    )
    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="company",
            entity_id=comp.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM company form/API.",
            updated_by_user_id=ctx.user.id,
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
        if comp.relationship_status != status_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="company.relationship_status_changed",
                entity_type="company",
                entity_id=comp.id,
                changes={
                    "relationship_status": {
                        "from": status_before,
                        "to": comp.relationship_status,
                    }
                },
            )
    db.commit()
    db.refresh(comp)

    return _company_out(
        comp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="company",
            entity_id=comp.id,
        ),
    )


@router.post("/{company_id}/restore")
def restore_company(
    company_id: int,
    request: Request,
    allow_duplicate: bool = Query(False),
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    comp = get_archived_or_404(db, Company, ctx.workspace.id, company_id)
    duplicate_check = find_company_duplicates(
        db,
        ctx.workspace.id,
        company_name=comp.company_name,
        website=comp.website,
        company_code=comp.company_code,
        linkedin_url=comp.linkedin_url,
    )
    if duplicate_check["exact_matches"] and not allow_duplicate:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "An active company now matches this archived record. "
                    "Rename or merge the active record, or resubmit with "
                    "allow_duplicate=true after review."
                ),
                "duplicate_check": duplicate_check,
            },
        )
    previous_deleted_at = comp.deleted_at
    restore_fields(comp, ctx.user.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="company.restored",
        entity_type="company",
        entity_id=comp.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={
            "soft_delete_restore": True,
            "linked_leads_restored": 0,
            "note": (
                "Archived leads remain archived and require individual restore."
            ),
        },
    )
    db.commit()
    db.refresh(comp)
    return {
        "status": "success",
        "message": (
            f"Company {company_id} restored. Linked leads remain archived and "
            "must be restored individually."
        ),
        "restored": True,
        "linked_leads_restored": 0,
        "record": _company_out(
            comp,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="company",
                entity_id=comp.id,
            ),
        ).model_dump(mode="json"),
    }


@router.delete("/{company_id}")
def delete_company(
    company_id: int,
    request: Request,
    confirm: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    comp = get_company_or_404(db, ctx, company_id)
    ensure_can_delete_record(ctx)
    ensure_no_foreign_company_children(db, ctx, company_id)

    impact = company_deletion_impact(db, ctx.workspace.id, comp)
    if impact["requires_confirmation"] and not confirm:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "This company has related records. Review the impact and "
                    "resubmit with confirm=true. The company and its active leads "
                    "will be archived; activities, tasks, opportunities, signals "
                    "and audit history will be preserved."
                ),
                "impact": impact,
            },
        )

    lead_ids = soft_delete_company(db, comp, ctx.user.id)
    if lead_ids:
        archived_leads = (
            db.query(Lead)
            .filter(
                Lead.workspace_id == ctx.workspace.id,
                Lead.id.in_(lead_ids),
            )
            .all()
        )
        for lead in archived_leads:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="lead.deleted",
                entity_type="lead",
                entity_id=lead.id,
                changes={"full_name": {"from": lead.full_name, "to": None}},
                extra={
                    "soft_delete": True,
                    "cascade_from_company_id": comp.id,
                },
            )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="company.deleted",
        entity_type="company",
        entity_id=comp.id,
        changes={"company_name": {"from": comp.company_name, "to": None}},
        extra={
            "soft_delete": True,
            "impact": impact["counts"],
            "archived_lead_count": len(lead_ids),
            "archived_lead_ids": lead_ids[:100],
        },
    )
    db.commit()
    return {
        "status": "success",
        "message": (
            f"Company {company_id} archived. "
            f"{len(lead_ids)} linked lead(s) archived with it."
        ),
        "soft_delete": True,
        "impact": impact["counts"],
    }
