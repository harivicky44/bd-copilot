import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.schemas.schemas import ReportsResponse
from backend.app.services.report_calculator import calculate_monthly_report

router = APIRouter(prefix="/reports", tags=["Reports & Performance"])


def _report(
    db: Session,
    ctx: RequestContext,
    *,
    period: str,
    start_date: datetime.date | None,
    end_date: datetime.date | None,
):
    try:
        return calculate_monthly_report(
            db,
            ctx.workspace.id,
            period=period,
            timezone_name=ctx.user.timezone or "UTC",
            start_date=start_date,
            end_date=end_date,
            is_demo=bool(ctx.workspace.is_demo),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=ReportsResponse)
def get_reports(
    period: str = Query("This Month", description="Report date period"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return _report(
        db,
        ctx,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/engagement")
def get_engagement_report(
    period: str = Query("This Month"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return _report(
        db,
        ctx,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )["engagement"]


@router.get("/pipeline")
def get_pipeline_report(
    period: str = Query("This Month"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return _report(
        db,
        ctx,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )["pipeline_funnel"]


@router.get("/services")
def get_services_report(
    period: str = Query("This Month"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return _report(
        db,
        ctx,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )["top_services"]


@router.get("/regions")
def get_regions_report(
    period: str = Query("This Month"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return _report(
        db,
        ctx,
        period=period,
        start_date=start_date,
        end_date=end_date,
    )["top_regions"]
