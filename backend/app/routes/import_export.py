from fastapi import APIRouter, Depends, UploadFile, File, Response, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.services.import_service import (
    import_companies_csv,
    import_leads_csv,
    export_companies_csv,
    export_leads_csv
)
from backend.app.services.report_calculator import calculate_monthly_report
import csv
import io

router = APIRouter(prefix="/import-export", tags=["Import & Export"])

@router.post("/import/companies")
async def import_companies(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read()
    text = content.decode("utf-8", errors="replace")
    res = import_companies_csv(text, db)
    return res

@router.post("/import/leads")
async def import_leads(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read()
    text = content.decode("utf-8", errors="replace")
    res = import_leads_csv(text, db)
    return res

@router.get("/export/companies")
def export_companies(db: Session = Depends(get_db)):
    csv_data = export_companies_csv(db)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=companies_export.csv"}
    )

@router.get("/export/leads")
def export_leads(db: Session = Depends(get_db)):
    csv_data = export_leads_csv(db)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads_export.csv"}
    )

@router.get("/export/reports")
def export_reports(db: Session = Depends(get_db)):
    data = calculate_monthly_report(db)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Metric", "Current", "Target", "Status"])
    ov = data["month_overview"]
    writer.writerow(["Revenue", f"${ov['revenue_current']}", f"${ov['revenue_target']}", f"{ov['revenue_percentage']}%"])
    writer.writerow(["Intro Calls", ov['intro_calls_current'], ov['intro_calls_target'], f"{ov['intro_calls_percentage']}%"])
    writer.writerow(["Pilot Projects", ov['pilot_projects_current'], ov['pilot_projects_target'], f"{ov['pilot_projects_percentage']}%"])
    writer.writerow(["New Clients", ov['new_clients_current'], ov['new_clients_target'], f"{ov['new_clients_percentage']}%"])
    writer.writerow(["Reply Rate", f"{ov['reply_rate_current']}%", "40%", ov['reply_rate_change']])
    writer.writerow(["BD Health Score", f"{ov['bd_health_score']}/100", "100", ov['bd_health_label']])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bd_performance_report.csv"}
    )

@router.post("/google-sheets/sync")
def sync_google_sheets(sheet_url: str = Query("https://docs.google.com/spreadsheets/d/demo_sheet_vfx_bd")):
    return {
        "status": "ready",
        "message": "Google Sheets sync endpoint configured and ready for live OAuth credentials.",
        "connected_sheet": sheet_url,
        "last_sync": "Just now",
        "synced_records": {"companies": 8, "leads": 10, "opportunities": 5}
    }
