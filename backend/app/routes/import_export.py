import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import CRM_EXPORT, CRM_IMPORT
from backend.app.database import get_db
from backend.app.services.audit_service import record_crm_audit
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


def _csv_data_rows(csv_data: str) -> int:
    return max(len(csv_data.splitlines()) - 1, 0)


@router.post("/import/companies")
async def import_companies(
    request: Request,
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission(CRM_IMPORT)),
    db: Session = Depends(get_db),
):
    text = await _read_csv_upload(file)
    result = import_companies_csv(
        text,
        db,
        ctx.workspace.id,
        ctx.user.id,
        source_detail=f"CSV company import from {file.filename or 'uploaded file'}.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.import.completed",
        entity_type="company",
        entity_id=None,
        extra={
            "filename": file.filename,
            "imported_count": result["imported_count"],
            "skipped_duplicates_count": result["skipped_duplicates_count"],
            "error_count": len(result["errors"]),
            "warning_count": len(result.get("warnings", [])),
        },
    )
    db.commit()
    return result


@router.post("/import/leads")
async def import_leads(
    request: Request,
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission(CRM_IMPORT)),
    db: Session = Depends(get_db),
):
    text = await _read_csv_upload(file)
    result = import_leads_csv(
        text,
        db,
        ctx.workspace.id,
        ctx.user.id,
        source_detail=f"CSV lead import from {file.filename or 'uploaded file'}.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.import.completed",
        entity_type="lead",
        entity_id=None,
        extra={
            "filename": file.filename,
            "imported_count": result["imported_count"],
            "skipped_duplicates_count": result["skipped_duplicates_count"],
            "error_count": len(result["errors"]),
            "warning_count": len(result.get("warnings", [])),
        },
    )
    db.commit()
    return result


@router.get("/export/companies")
def export_companies(
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    csv_data = export_companies_csv(db, ctx.workspace.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.export.completed",
        entity_type="company",
        entity_id=None,
        extra={"format": "csv", "row_count": _csv_data_rows(csv_data)},
    )
    db.commit()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=companies_export.csv"},
    )


@router.get("/export/leads")
def export_leads(
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    csv_data = export_leads_csv(db, ctx.workspace.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.export.completed",
        entity_type="lead",
        entity_id=None,
        extra={"format": "csv", "row_count": _csv_data_rows(csv_data)},
    )
    db.commit()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads_export.csv"},
    )


@router.get("/export/reports")
def export_reports(
    request: Request,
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
    health_value = (
        f"{overview['bd_health_score']}/100"
        if overview["bd_health_score"] is not None
        else "No data"
    )
    writer.writerow(["BD Health Score", health_value, "N/A", overview["bd_health_label"]])
    csv_data = output.getvalue()

    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.export.completed",
        entity_type="report",
        entity_id=None,
        extra={"format": "csv", "row_count": _csv_data_rows(csv_data)},
    )
    db.commit()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bd_performance_report.csv"},
    )


@router.post("/google-sheets/sync")
def sync_google_sheets(
    sheet_url: Optional[str] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
):
    # No Google Sheets integration exists in this slice. Do not report a fake
    # "ready" sync state.
    raise HTTPException(
        status_code=501,
        detail="Google Sheets integration is not implemented.",
    )
