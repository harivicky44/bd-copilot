import csv
import io
from typing import Any, Dict

from sqlalchemy.orm import Session

from backend.app.models.models import Company, Lead


# Spreadsheet applications treat cells beginning with these characters as
# formulas. Prefixing with an apostrophe keeps exported CRM text inert while
# preserving the visible value for a user opening the file.
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def safe_csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return value


def import_companies_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []

    if not reader.fieldnames or "company_name" not in reader.fieldnames:
        return {
            "success": False,
            "imported_count": 0,
            "skipped_duplicates_count": 0,
            "errors": ["Missing required header: company_name."],
        }

    for row_idx, row in enumerate(reader, start=1):
        name = (row.get("company_name") or "").strip()
        code = (row.get("company_code") or "").strip() or None
        website = (row.get("website") or "").strip() or None
        linkedin = (row.get("linkedin_url") or "").strip() or None

        if not name:
            errors.append(f"Row {row_idx}: Missing required company_name.")
            continue

        query = db.query(Company).filter(Company.workspace_id == workspace_id)
        duplicate = None
        if code:
            duplicate = query.filter(Company.company_code == code).first()
        if duplicate is None and linkedin:
            duplicate = query.filter(Company.linkedin_url == linkedin).first()
        if duplicate is None and website:
            duplicate = query.filter(Company.website == website).first()

        if duplicate is not None:
            skipped_duplicates += 1
            continue

        try:
            health_score = int(row.get("account_health_score") or 85)
        except ValueError:
            errors.append(f"Row {row_idx}: account_health_score must be an integer.")
            continue

        new_company = Company(
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            owner_id=actor_user_id,
            company_name=name,
            company_code=code,
            website=website,
            linkedin_url=linkedin,
            country=(row.get("country") or "United Kingdom").strip(),
            city=(row.get("city") or "London").strip(),
            industry=(row.get("industry") or "Advertising / Commercial Production").strip(),
            company_size=(row.get("company_size") or "51 - 200").strip(),
            priority=(row.get("priority") or "High").strip(),
            relationship_status=(row.get("relationship_status") or "Active").strip(),
            account_health_score=health_score,
            company_description=(row.get("company_description") or "").strip(),
            ai_summary=(row.get("ai_summary") or "").strip(),
        )
        db.add(new_company)
        imported += 1

    db.commit()
    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors,
    }


def import_leads_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []

    if not reader.fieldnames or "first_name" not in reader.fieldnames or "last_name" not in reader.fieldnames:
        return {
            "success": False,
            "imported_count": 0,
            "skipped_duplicates_count": 0,
            "errors": ["Missing required headers: first_name and last_name."],
        }

    for row_idx, row in enumerate(reader, start=1):
        first_name = (row.get("first_name") or "").strip()
        last_name = (row.get("last_name") or "").strip()
        email = (row.get("email") or "").strip() or None
        linkedin = (row.get("linkedin_url") or "").strip() or None
        company_name_or_code = (row.get("company") or "").strip()

        if not first_name or not last_name:
            errors.append(f"Row {row_idx}: Missing required first_name or last_name.")
            continue

        duplicate = None
        if email:
            duplicate = (
                db.query(Lead)
                .filter(Lead.workspace_id == workspace_id, Lead.email == email)
                .first()
            )
        if duplicate is None and linkedin:
            duplicate = (
                db.query(Lead)
                .filter(Lead.workspace_id == workspace_id, Lead.linkedin_url == linkedin)
                .first()
            )

        if duplicate is not None:
            skipped_duplicates += 1
            continue

        company = None
        if company_name_or_code:
            company = (
                db.query(Company)
                .filter(
                    Company.workspace_id == workspace_id,
                    (Company.company_name.ilike(f"%{company_name_or_code}%"))
                    | (Company.company_code == company_name_or_code),
                )
                .first()
            )

        if company is None:
            # Never attach an imported lead to an unrelated workspace company.
            errors.append(
                f"Row {row_idx}: Company {company_name_or_code or '<blank>'!r} "
                "was not found in the current workspace."
            )
            continue

        full_name = f"{first_name} {last_name}"
        new_lead = Lead(
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            owner_id=actor_user_id,
            company_id=company.id,
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            designation=(row.get("designation") or "Executive Producer").strip(),
            department=(row.get("department") or "Production").strip(),
            email=email,
            phone=(row.get("phone") or "").strip() or None,
            linkedin_url=linkedin,
            location=(row.get("location") or "London, UK").strip(),
            relationship_stage=(row.get("relationship_stage") or "In Conversation").strip(),
            priority=(row.get("priority") or "High Priority").strip(),
            notes=(row.get("notes") or "").strip(),
        )
        db.add(new_lead)
        imported += 1

    db.commit()
    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors,
    }


def export_companies_csv(db: Session, workspace_id: int) -> str:
    companies = db.query(Company).filter(Company.workspace_id == workspace_id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "company_code",
            "company_name",
            "website",
            "linkedin_url",
            "country",
            "city",
            "industry",
            "company_size",
            "priority",
            "relationship_status",
            "account_health_score",
        ]
    )
    for company in companies:
        writer.writerow(
            [
                safe_csv_cell(company.company_code or ""),
                safe_csv_cell(company.company_name),
                safe_csv_cell(company.website or ""),
                safe_csv_cell(company.linkedin_url or ""),
                safe_csv_cell(company.country or ""),
                safe_csv_cell(company.city or ""),
                safe_csv_cell(company.industry or ""),
                safe_csv_cell(company.company_size or ""),
                safe_csv_cell(company.priority or ""),
                safe_csv_cell(company.relationship_status or ""),
                company.account_health_score,
            ]
        )
    return output.getvalue()


def export_leads_csv(db: Session, workspace_id: int) -> str:
    leads = db.query(Lead).filter(Lead.workspace_id == workspace_id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "first_name",
            "last_name",
            "full_name",
            "designation",
            "department",
            "company_name",
            "company_code",
            "email",
            "phone",
            "linkedin_url",
            "location",
            "relationship_stage",
            "priority",
        ]
    )
    for lead in leads:
        company = (
            lead.company
            if lead.company and lead.company.workspace_id == workspace_id
            else None
        )
        writer.writerow(
            [
                safe_csv_cell(lead.first_name),
                safe_csv_cell(lead.last_name),
                safe_csv_cell(lead.full_name),
                safe_csv_cell(lead.designation),
                safe_csv_cell(lead.department),
                safe_csv_cell(company.company_name if company else ""),
                safe_csv_cell(company.company_code if company else ""),
                safe_csv_cell(lead.email or ""),
                safe_csv_cell(lead.phone or ""),
                safe_csv_cell(lead.linkedin_url or ""),
                safe_csv_cell(lead.location or ""),
                safe_csv_cell(lead.relationship_stage),
                safe_csv_cell(lead.priority),
            ]
        )
    return output.getvalue()
