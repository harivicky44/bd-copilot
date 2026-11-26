import csv
import io
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.app.crm_constants import (
    COMPANY_PRIORITIES,
    COMPANY_RELATIONSHIP_STATUSES,
    COMPANY_TARGET_TIERS,
    LEAD_PRIORITIES,
    LEAD_STAGES,
    is_email,
    is_http_url,
)
from backend.app.models.models import Company, Lead
from backend.app.services.audit_service import record_crm_audit
from backend.app.services.duplicate_service import (
    find_company_duplicates,
    find_lead_duplicates,
    resolve_import_company,
)
from backend.app.services.provenance_service import SOURCE_IMPORTED, set_provenance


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


def _cell(row: dict, key: str) -> Optional[str]:
    value = row.get(key)
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _parse_health_score(row: dict, row_idx: int, errors: list[str]) -> Optional[int]:
    raw = _cell(row, "account_health_score")
    if raw is None:
        return None
    try:
        score = int(raw)
    except ValueError:
        errors.append(f"Row {row_idx}: account_health_score must be an integer.")
        return None
    if not 0 <= score <= 100:
        errors.append(
            f"Row {row_idx}: account_health_score must be between 0 and 100."
        )
        return None
    return score


def _parse_founded_year(row: dict, row_idx: int, errors: list[str]) -> Optional[str]:
    raw = _cell(row, "founded_year")
    if raw is None:
        return None
    if not raw.isdigit() or len(raw) != 4 or not 1800 <= int(raw) <= 2100:
        errors.append(
            f"Row {row_idx}: founded_year must be a four-digit year between 1800 and 2100."
        )
        return None
    return raw


def import_companies_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
    source_detail: str = "CSV company import.",
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []
    warnings = []

    if not reader.fieldnames or "company_name" not in reader.fieldnames:
        return {
            "success": False,
            "imported_count": 0,
            "skipped_duplicates_count": 0,
            "errors": ["Missing required header: company_name."],
            "warnings": [],
        }

    for row_idx, row in enumerate(reader, start=2):
        name = _cell(row, "company_name")
        code = _cell(row, "company_code")
        website = _cell(row, "website")
        linkedin = _cell(row, "linkedin_url")

        if not name:
            errors.append(f"Row {row_idx}: Missing required company_name.")
            continue
        invalid_url = False
        for label, value in (("website", website), ("linkedin_url", linkedin)):
            if value and not is_http_url(value):
                errors.append(f"Row {row_idx}: {label} must use http or https.")
                invalid_url = True
        if invalid_url:
            continue

        priority = _cell(row, "priority")
        relationship_status = _cell(row, "relationship_status")
        target_tier = _cell(row, "target_tier")
        if priority and priority not in COMPANY_PRIORITIES:
            errors.append(f"Row {row_idx}: Unsupported company priority.")
            continue
        if relationship_status and relationship_status not in COMPANY_RELATIONSHIP_STATUSES:
            errors.append(f"Row {row_idx}: Unsupported company relationship status.")
            continue
        if target_tier and target_tier not in COMPANY_TARGET_TIERS:
            errors.append(f"Row {row_idx}: Unsupported target tier.")
            continue

        health_score = _parse_health_score(row, row_idx, errors)
        if "account_health_score" in row and _cell(row, "account_health_score") and health_score is None:
            continue
        founded_year = _parse_founded_year(row, row_idx, errors)
        if "founded_year" in row and _cell(row, "founded_year") and founded_year is None:
            continue

        query = db.query(Company).filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        duplicate = None
        if code:
            duplicate = query.filter(Company.company_code == code).first()
        if duplicate is None and linkedin:
            duplicate = query.filter(Company.linkedin_url == linkedin).first()
        if duplicate is None and website:
            duplicate = query.filter(Company.website == website).first()

        duplicate_check = find_company_duplicates(
            db,
            workspace_id,
            company_name=name,
            website=website,
            company_code=code,
            linkedin_url=linkedin,
        )
        if duplicate is not None or duplicate_check["exact_matches"]:
            skipped_duplicates += 1
            continue
        if duplicate_check["possible_matches"]:
            match = duplicate_check["possible_matches"][0]
            warnings.append(
                f"Row {row_idx}: possible duplicate of {match['name']!r} "
                f"({match['reason']}). Imported for review."
            )

        values = {
            "company_name": name,
            "company_code": code,
            "website": website,
            "linkedin_url": linkedin,
            "country": _cell(row, "country"),
            "city": _cell(row, "city"),
            "industry": _cell(row, "industry"),
            "company_size": _cell(row, "company_size"),
            "estimated_revenue": _cell(row, "estimated_revenue"),
            "ownership": _cell(row, "ownership"),
            "target_tier": target_tier,
            "priority": priority,
            "relationship_status": relationship_status,
            "account_health_score": health_score,
            "founded_year": founded_year,
            "outsourcing_model": _cell(row, "outsourcing_model"),
            "preferred_regions": _cell(row, "preferred_regions"),
            "company_description": _cell(row, "company_description"),
            "ai_summary": _cell(row, "ai_summary"),
        }
        new_company = Company(
            **values,
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            owner_id=actor_user_id,
        )
        db.add(new_company)
        db.flush()
        set_provenance(
            db,
            workspace_id=workspace_id,
            entity_type="company",
            entity_id=new_company.id,
            fields=["", *[key for key, value in values.items() if value is not None]],
            source=SOURCE_IMPORTED,
            source_detail=source_detail,
        )
        record_crm_audit(
            db,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action="company.imported",
            entity_type="company",
            entity_id=new_company.id,
            extra={"source": "csv"},
        )
        imported += 1

    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors,
        "warnings": warnings,
    }


def import_leads_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
    source_detail: str = "CSV lead import.",
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []
    warnings = []

    if (
        not reader.fieldnames
        or "first_name" not in reader.fieldnames
        or "last_name" not in reader.fieldnames
    ):
        return {
            "success": False,
            "imported_count": 0,
            "skipped_duplicates_count": 0,
            "errors": ["Missing required headers: first_name and last_name."],
            "warnings": [],
        }

    for row_idx, row in enumerate(reader, start=2):
        first_name = _cell(row, "first_name")
        last_name = _cell(row, "last_name")
        designation = _cell(row, "designation")
        email = _cell(row, "email")
        if email:
            email = email.lower()
        linkedin = _cell(row, "linkedin_url")
        company_name_or_code = _cell(row, "company")

        if not first_name or not last_name:
            errors.append(f"Row {row_idx}: Missing required first_name or last_name.")
            continue
        if not designation:
            errors.append(f"Row {row_idx}: Missing required designation.")
            continue
        if email and not is_email(email):
            errors.append(f"Row {row_idx}: A valid email address is required.")
            continue
        if linkedin and not is_http_url(linkedin):
            errors.append(f"Row {row_idx}: linkedin_url must use http or https.")
            continue

        relationship_stage = _cell(row, "relationship_stage")
        priority = _cell(row, "priority")
        if relationship_stage and relationship_stage not in LEAD_STAGES:
            errors.append(f"Row {row_idx}: Unsupported lead relationship stage.")
            continue
        if priority and priority not in LEAD_PRIORITIES:
            errors.append(f"Row {row_idx}: Unsupported lead priority.")
            continue

        company = None
        if company_name_or_code:
            company, company_error = resolve_import_company(
                db,
                workspace_id,
                company_name_or_code,
            )
        else:
            company_error = "Company reference is blank."

        if company is None:
            # Never attach an imported lead to an unrelated workspace company.
            errors.append(
                f"Row {row_idx}: Company {company_name_or_code or '<blank>'!r} "
                f"could not be resolved. {company_error or ''}".strip()
            )
            continue

        full_name = f"{first_name} {last_name}"
        duplicate_check = find_lead_duplicates(
            db,
            workspace_id,
            email=email,
            linkedin_url=linkedin,
            full_name=full_name,
            company_id=company.id,
        )
        if duplicate_check["exact_matches"]:
            skipped_duplicates += 1
            continue
        if duplicate_check["possible_matches"]:
            match = duplicate_check["possible_matches"][0]
            warnings.append(
                f"Row {row_idx}: possible duplicate of {match['name']!r} "
                f"({match['reason']}). Imported for review."
            )

        values = {
            "first_name": first_name,
            "last_name": last_name,
            "full_name": full_name,
            "designation": designation,
            "department": _cell(row, "department"),
            "email": email,
            "phone": _cell(row, "phone"),
            "linkedin_url": linkedin,
            "location": _cell(row, "location"),
            "relationship_stage": relationship_stage,
            "priority": priority,
            "notes": _cell(row, "notes"),
        }
        new_lead = Lead(
            **values,
            company_id=company.id,
            workspace_id=workspace_id,
            created_by_user_id=actor_user_id,
            owner_id=actor_user_id,
        )
        db.add(new_lead)
        db.flush()
        set_provenance(
            db,
            workspace_id=workspace_id,
            entity_type="lead",
            entity_id=new_lead.id,
            fields=["", *[key for key, value in values.items() if value is not None]],
            source=SOURCE_IMPORTED,
            source_detail=source_detail,
        )
        record_crm_audit(
            db,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action="lead.imported",
            entity_type="lead",
            entity_id=new_lead.id,
            extra={"source": "csv"},
        )
        imported += 1

    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors,
        "warnings": warnings,
    }


def export_companies_csv(db: Session, workspace_id: int) -> str:
    companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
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
    leads = (
        db.query(Lead)
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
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
                safe_csv_cell(lead.department or ""),
                safe_csv_cell(company.company_name if company else ""),
                safe_csv_cell(company.company_code if company else ""),
                safe_csv_cell(lead.email or ""),
                safe_csv_cell(lead.phone or ""),
                safe_csv_cell(lead.linkedin_url or ""),
                safe_csv_cell(lead.location or ""),
                safe_csv_cell(lead.relationship_stage or ""),
                safe_csv_cell(lead.priority or ""),
            ]
        )
    return output.getvalue()
