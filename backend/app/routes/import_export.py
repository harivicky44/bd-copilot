import csv
import datetime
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
    safe_csv_cell,
)
from backend.app.services.report_calculator import calculate_monthly_report
from backend.app.schemas.schemas import ImportSummaryResponse

router = APIRouter(prefix="/import-export", tags=["Import & Export"])

MAX_UPLOAD_BYTES = 2_000_000


async def _read_csv_upload(file: UploadFile) -> str:
    if file.filename and not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Only CSV uploads are supported.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV upload exceeds the size limit.")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=422,
            detail="CSV must be UTF-8 encoded. Re-export the file as UTF-8 and retry.",
        ) from exc


def _csv_data_rows(csv_data: str) -> int:
    return max(len(csv_data.splitlines()) - 1, 0)


@router.post("/import/companies", response_model=ImportSummaryResponse)
async def import_companies(
    request: Request,
    file: UploadFile = File(...),
    preview: bool = Query(False),
    allow_duplicates: bool = Query(False),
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
        dry_run=preview,
        allow_duplicates=allow_duplicates,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=(
            "crm.import.previewed"
            if preview
            else "crm.import.failed"
            if result.get("status") == "failed"
            else "crm.import.completed"
        ),
        entity_type="company",
        entity_id=None,
        extra={
            "filename": file.filename,
            "preview": preview,
            "allow_duplicates": allow_duplicates,
            "status": result.get("status"),
            "processed_count": result["processed_count"],
            "imported_count": result["imported_count"],
            "skipped_duplicates_count": result["skipped_duplicates_count"],
            "failed_count": result.get("failed_count", 0),
            "warning_count": len(result.get("warnings", [])),
        },
    )
    db.commit()
    return result


@router.post("/import/leads", response_model=ImportSummaryResponse)
async def import_leads(
    request: Request,
    file: UploadFile = File(...),
    preview: bool = Query(False),
    allow_duplicates: bool = Query(False),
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
        dry_run=preview,
        allow_duplicates=allow_duplicates,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=(
            "crm.import.previewed"
            if preview
            else "crm.import.failed"
            if result.get("status") == "failed"
            else "crm.import.completed"
        ),
        entity_type="lead",
        entity_id=None,
        extra={
            "filename": file.filename,
            "preview": preview,
            "allow_duplicates": allow_duplicates,
            "status": result.get("status"),
            "processed_count": result["processed_count"],
            "imported_count": result["imported_count"],
            "skipped_duplicates_count": result["skipped_duplicates_count"],
            "failed_count": result.get("failed_count", 0),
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
    period: str = Query("This Month"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(require_permission(CRM_EXPORT)),
    db: Session = Depends(get_db),
):
    try:
        data = calculate_monthly_report(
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

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Workspace",
            safe_csv_cell(ctx.workspace.name),
            "Data classification",
            "Sample/demonstration data" if ctx.workspace.is_demo else "Live workspace data",
            "Period",
            data["period"],
        ]
    )
    writer.writerow([])
    writer.writerow(["Metric", "Current", "Target", "Status / source"])
    overview = data["month_overview"]

    def value_or_na(value, suffix=""):
        return "No data" if value is None else f"{value}{suffix}"

    writer.writerow(
        [
            "Won opportunity value",
            value_or_na(overview["revenue_current"]),
            value_or_na(overview["revenue_target"]),
            safe_csv_cell(overview["revenue_source"]),
        ]
    )
    writer.writerow(
        [
            "Intro calls",
            overview["intro_calls_current"],
            value_or_na(overview["intro_calls_target"]),
            overview["intro_calls_source"],
        ]
    )
    writer.writerow(
        [
            "Pilot projects",
            overview["pilot_projects_current"],
            value_or_na(overview["pilot_projects_target"]),
            overview["pilot_projects_source"],
        ]
    )
    writer.writerow(
        [
            "New clients",
            overview["new_clients_current"],
            value_or_na(overview["new_clients_target"]),
            overview["new_clients_source"],
        ]
    )
    writer.writerow(
        [
            "Reply rate",
            value_or_na(overview["reply_rate_current"], "%"),
            value_or_na(overview["reply_rate_target"], "%"),
            overview["reply_rate_source"],
        ]
    )
    writer.writerow(
        [
            "BD health score",
            "Not calculated",
            "N/A",
            overview["health_source"],
        ]
    )
    writer.writerow([])
    writer.writerow(["Value by currency", "Currency", "Amount"])
    for currency, amount in sorted(data["currency_values"].get("won_value", {}).items()):
        writer.writerow(["Won opportunity value", currency, amount])
    for currency, amount in sorted(data["currency_values"].get("pipeline_value", {}).items()):
        writer.writerow(["Active pipeline value (snapshot)", currency, amount])
    writer.writerow([])
    writer.writerow(["Goal", "Metric", "Actual", "Target", "Progress %", "Period", "Status"])
    for goal in data["goals"]:
        writer.writerow(
            [
                safe_csv_cell(goal["title"]),
                safe_csv_cell(goal.get("metric_key") or goal["goal_key"]),
                value_or_na(goal.get("actual_value")),
                goal["target_value"],
                value_or_na(goal.get("progress_percentage")),
                safe_csv_cell(goal.get("period")),
                safe_csv_cell(goal.get("status")),
            ]
        )
    csv_data = output.getvalue()

    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="crm.export.completed",
        entity_type="report",
        entity_id=None,
        extra={
            "format": "csv",
            "row_count": _csv_data_rows(csv_data),
            "period": data["period"],
            "demo_workspace": bool(ctx.workspace.is_demo),
        },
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
