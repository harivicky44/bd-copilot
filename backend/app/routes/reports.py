from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.schemas.schemas import ReportsResponse
from backend.app.services.report_calculator import calculate_monthly_report

router = APIRouter(prefix="/reports", tags=["Reports & Performance"])


@router.get("", response_model=ReportsResponse)
def get_reports(
    period: str = Query("This Month", description="Report date period"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return calculate_monthly_report(db, ctx.workspace.id, period=period)


@router.get("/engagement")
def get_engagement_report(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = calculate_monthly_report(db, ctx.workspace.id)
    return data["engagement"]


@router.get("/pipeline")
def get_pipeline_report(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = calculate_monthly_report(db, ctx.workspace.id)
    return data["pipeline_funnel"]


@router.get("/services")
def get_services_report(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = calculate_monthly_report(db, ctx.workspace.id)
    return data["top_services"]


@router.get("/regions")
def get_regions_report(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = calculate_monthly_report(db, ctx.workspace.id)
    return data["top_regions"]
