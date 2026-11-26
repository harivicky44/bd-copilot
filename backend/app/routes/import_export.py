import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import CRM_EXPORT, CRM_IMPORT
from backend.app.database import get_db
from backend.app.services.import_service import (
    export_companies_csv,
    export_leads_csv,
    import_companies_csv,
    import_leads_csv,
)
from backend.app.services.report_calculator import calculate_monthly_report

router = APIRouter(prefix="/import-export", tags=["Import & Export"])

MAX_UPLOAD_BYTES = 2_000_000


async def _read_csv_upload(file: UploadFile) -> str:
    if file.filename and not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Only CSV uploads are supported.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV upload exceeds the size limit.")
    return content.decode("utf-8", errors="replace")


@router.post("/import/companies")
async def import_companies(
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission(CRM_IMPORT)),
    db: Session = Depends(get_db),
):
    text = await _read_csv_upload(file)
    return import_companies_csv(text, db, ctx.workspace.id, ctx.user.id)


@router.post("/import/leads")
async def import_leads(
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission(CRM_IMPORT)),
    db: Session = Depends(get_db),
):
    text = await _read_csv_upload(file)
    return import_leads_csv(text, db, ctx.workspace.id, ctx.user.id)


@router.get("/export/companies")
def export_companies(
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    csv_data = export_companies_csv(db, ctx.workspace.id)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=companies_export.csv"},
    )


@router.get("/export/leads")
def export_leads(
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    csv_data = export_leads_csv(db, ctx.workspace.id)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads_export.csv"},
    )


@router.get("/export/reports")
def export_reports(
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    data = calculate_monthly_report(db, ctx.workspace.id)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Metric", "Current", "Target", "Status"])
    overview = data["month_overview"]
    writer.writerow(["Revenue", f"${overview['revenue_current']}", f"${overview['revenue_target']}", f"{overview['revenue_percentage']}%"])
    writer.writerow(["Intro Calls", overview["intro_calls_current"], overview["intro_calls_target"], f"{overview['intro_calls_percentage']}%"])
    writer.writerow(["Pilot Projects", overview["pilot_projects_current"], overview["pilot_projects_target"], f"{overview['pilot_projects_percentage']}%"])
    writer.writerow(["New Clients", overview["new_clients_current"], overview["new_clients_target"], f"{overview['new_clients_percentage']}%"])
    writer.writerow(["Reply Rate", f"{overview['reply_rate_current']}%", "N/A", overview["reply_rate_change"]])
    writer.writerow(["BD Health Score", f"{overview['bd_health_score']}/100", "100", overview["bd_health_label"]])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bd_performance_report.csv"},
    )


@router.post("/google-sheets/sync")
def sync_google_sheets(
    sheet_url: str = Query("https://docs.google.com/spreadsheets/d/demo_sheet_vfx_bd"),
    ctx: RequestContext = Depends(get_current_workspace),
):
    # No Google Sheets integration exists in this slice. Do not report a fake
    # "ready" sync state.
    raise HTTPException(
        status_code=501,
        detail="Google Sheets integration is not implemented.",
    )
