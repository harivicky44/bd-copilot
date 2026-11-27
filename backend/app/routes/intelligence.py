from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc
from sqlalchemy.orm import Session, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.database import get_db
from backend.app.models.models import Signal, utcnow
from backend.app.schemas.schemas import (
    IntelligenceCenterResponse,
    PaginatedResponse,
    SignalCreate,
    SignalOut,
    SignalUpdate,
)
from backend.app.services.archive_service import get_archived_or_404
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
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.intelligence_engine import (
    get_intelligence_overview,
    process_natural_language_search,
)
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    exclude_archived_parents,
    get_company_or_404,
    get_scoped_or_404,
    scoped_query,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/intelligence", tags=["Nova Intelligence"])

AUDIT_SIGNAL_FIELDS = (
    "signal_type",
    "title",
    "source_url",
    "position_role",
    "openings_count",
    "relevance_score",
    "signal_date",
)


def _signal_out(
    signal: Signal,
    workspace_id: int,
    provenance: Optional[dict[str, str]] = None,
) -> SignalOut:
    signal_out = SignalOut.model_validate(signal)
    signal_out.company_name = (
        signal.company.company_name
        if signal.company and signal.company.workspace_id == workspace_id
        else None
    )
    signal_out.provenance = provenance or {}
    return signal_out


@router.get("", response_model=IntelligenceCenterResponse)
def get_intelligence(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = get_intelligence_overview(db, ctx.workspace.id, ctx.user.timezone or "UTC")

    signal_ids = [
        signal.id
        for signal in data["hiring_signals"] + data["linkedin_signals"]
    ]
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="signal",
        entity_ids=signal_ids,
    )
    hiring_outs = [
        _signal_out(signal, ctx.workspace.id, provenance.get(signal.id, {}))
        for signal in data["hiring_signals"]
    ]
    linkedin_outs = [
        _signal_out(signal, ctx.workspace.id, provenance.get(signal.id, {}))
        for signal in data["linkedin_signals"]
    ]

    return IntelligenceCenterResponse(
        today_summary=data["today_summary"],
        opportunity_radar=data["opportunity_radar"],
        hiring_signals=hiring_outs,
        linkedin_signals=linkedin_outs,
        smart_recommendations=data["smart_recommendations"],
        market_stats=data["market_stats"],
        intelligence_items=data["intelligence_items"],
        active_signals=data["active_signals"],
        resolved_signals=data["resolved_signals"],
        rule_based=data["rule_based"],
    )


@router.get(
    "/signals",
    response_model=Union[List[SignalOut], PaginatedResponse[SignalOut]],
)
def get_signals(
    response: Response,
    signal_type: Optional[str] = Query(None),
    company_id: Optional[int] = Query(None),
    sort_by: str = Query("signal_date"),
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
            db.query(Signal)
            .filter(
                Signal.workspace_id == ctx.workspace.id,
                Signal.deleted_at.is_not(None),
            )
            .options(joinedload(Signal.company))
        )
    else:
        query = exclude_archived_parents(
            scoped_query(db, Signal, ctx), Signal
        ).options(joinedload(Signal.company))
    if signal_type:
        query = query.filter(Signal.signal_type.ilike(f"%{signal_type}%"))
    if company_id:
        query = query.filter(Signal.company_id == company_id)

    sort_fields = {
        "signal_date": Signal.signal_date,
        "signal_type": Signal.signal_type,
        "title": Signal.title,
        "relevance_score": Signal.relevance_score,
    }
    sort_column = sort_fields.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported signal sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(ordering, tie_breaker_order(Signal.id, direction))
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        signals = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        signals = ordered_query.limit(LEGACY_PAGE_CAP).all()
        set_legacy_cap_headers(response, total, len(signals))

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="signal",
        entity_ids=[signal.id for signal in signals],
    )
    results = [
        _signal_out(signal, ctx.workspace.id, provenance.get(signal.id, {}))
        for signal in signals
    ]
    if paginated:
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.post("/signals", response_model=SignalOut)
def create_signal(
    signal_in: SignalCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, signal_in.company_id)
    data = normalize_datetime_fields(
        signal_in.model_dump(exclude={"company_id"}),
        ("signal_date",),
    )
    new_signal = Signal(
        **data,
        company_id=company.id,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_signal)
    db.flush()

    supplied_fields = [
        field for field, value in data.items() if value is not None
    ]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="signal",
        entity_id=new_signal.id,
        fields=["", *supplied_fields],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM signal form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="signal.created",
        entity_type="signal",
        entity_id=new_signal.id,
        changes={
            "signal_type": {"to": new_signal.signal_type},
            "title": {"to": new_signal.title},
            "company_id": {"to": company.id},
            "signal_date": {"to": new_signal.signal_date},
        },
    )
    db.commit()
    db.refresh(new_signal)

    return _signal_out(
        new_signal,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="signal",
            entity_id=new_signal.id,
        ),
    )


@router.put("/signals/{signal_id}", response_model=SignalOut)
def update_signal(
    signal_id: int,
    signal_update: SignalUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    signal = get_scoped_or_404(db, Signal, ctx, signal_id, detail="Signal not found")
    get_company_or_404(db, ctx, signal.company_id)
    ensure_can_update_record(ctx, signal)

    data = normalize_datetime_fields(
        signal_update.model_dump(exclude_unset=True),
        ("signal_date",),
    )
    before = schema_value_snapshot(signal, sorted(data))
    for key, value in data.items():
        setattr(signal, key, value)
    after = schema_value_snapshot(signal, sorted(data))
    changes = audit_changes(before, after)

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="signal",
            entity_id=signal.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM signal form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="signal.updated",
            entity_type="signal",
            entity_id=signal.id,
            changes={
                field: change
                for field, change in changes.items()
                if field in AUDIT_SIGNAL_FIELDS
            },
        )

    db.commit()
    db.refresh(signal)
    return _signal_out(
        signal,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="signal",
            entity_id=signal.id,
        ),
    )


@router.delete("/signals/{signal_id}")
def delete_signal(
    signal_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    signal = get_scoped_or_404(db, Signal, ctx, signal_id, detail="Signal not found")
    get_company_or_404(db, ctx, signal.company_id)
    ensure_can_delete_record(ctx)
    signal.deleted_at = utcnow()
    signal.deleted_by_user_id = ctx.user.id
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="signal.deleted",
        entity_type="signal",
        entity_id=signal.id,
        changes={"title": {"from": signal.title, "to": None}},
        extra={"soft_delete": True},
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Signal {signal_id} archived. History was preserved.",
        "soft_delete": True,
    }


@router.post("/signals/{signal_id}/restore")
def restore_signal(
    signal_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    signal = get_archived_or_404(db, Signal, ctx.workspace.id, signal_id)
    get_company_or_404(db, ctx, signal.company_id)
    previous_deleted_at = signal.deleted_at
    signal.deleted_at = None
    signal.deleted_by_user_id = None
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="signal.restored",
        entity_type="signal",
        entity_id=signal.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={"soft_delete_restore": True},
    )
    db.commit()
    db.refresh(signal)
    return {
        "status": "success",
        "message": f"Signal {signal_id} restored.",
        "restored": True,
        "record": _signal_out(
            signal,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="signal",
                entity_id=signal.id,
            ),
        ).model_dump(mode="json"),
    }


@router.get("/search")
def ai_intelligence_search(
    q: str = Query(..., description="Natural language search query"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return process_natural_language_search(q, db, ctx.workspace.id)
