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
    CompanyDuplicateIndex,
    LeadDuplicateIndex,
)
from backend.app.services.linkedin_url_service import (
    LinkedInUrlValidationError,
    normalize_linkedin_url,
)
from backend.app.services.provenance_service import SOURCE_IMPORTED, set_provenance


# Spreadsheet applications treat cells beginning with these characters as
# formulas. Prefixing with an apostrophe keeps exported CRM text inert while
# preserving the visible value for a user opening the file.
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
MAX_IMPORT_ROWS = 2000


def safe_csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES) or text.lstrip().startswith(
        _CSV_FORMULA_PREFIXES
    ):
        return f"'{text}"
    return value


def _cell(row: dict, key: str) -> Optional[str]:
    value = row.get(key)
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _empty_result(*, preview: bool, errors: list[str] | None = None) -> Dict[str, Any]:
    return {
        "success": False,
        "status": "failed",
        "preview": preview,
        "processed_count": 0,
        "imported_count": 0,
        "would_import_count": 0,
        "skipped_duplicates_count": 0,
        "failed_count": 1 if errors else 0,
        "errors": errors or [],
        "warnings": [],
        "row_errors": [],
        "row_warnings": [],
    }


def _add_row_error(
    *,
    row_idx: int,
    message: str,
    errors: list[str],
    row_errors: list[dict],
) -> None:
    errors.append(f"Row {row_idx}: {message}")
    existing = next((item for item in row_errors if item["row"] == row_idx), None)
    if existing is None:
        row_errors.append({"row": row_idx, "errors": [message]})
    else:
        existing["errors"].append(message)


def _add_row_warning(
    *,
    row_idx: int,
    message: str,
    warnings: list[str],
    row_warnings: list[dict],
) -> None:
    warnings.append(f"Row {row_idx}: {message}")
    row_warnings.append({"row": row_idx, "message": message})


def _parse_health_score(row: dict) -> tuple[Optional[int], Optional[str]]:
    raw = _cell(row, "account_health_score")
    if raw is None:
        return None, None
    try:
        score = int(raw)
    except ValueError:
        return None, "account_health_score must be an integer."
    if not 0 <= score <= 100:
        return None, "account_health_score must be between 0 and 100."
    return score, None


def _parse_founded_year(row: dict) -> tuple[Optional[str], Optional[str]]:
    raw = _cell(row, "founded_year")
    if raw is None:
        return None, None
    if not raw.isdigit() or len(raw) != 4 or not 1800 <= int(raw) <= 2100:
        return None, "founded_year must be a four-digit year between 1800 and 2100."
    return raw, None


def import_companies_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
    source_detail: str = "CSV company import.",
    *,
    dry_run: bool = False,
    allow_duplicates: bool = False,
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    would_import = 0
    skipped_duplicates = 0
    errors: list[str] = []
    warnings: list[str] = []
    row_errors: list[dict] = []
    row_warnings: list[dict] = []

    if not reader.fieldnames or "company_name" not in reader.fieldnames:
        return _empty_result(
            preview=dry_run,
            errors=["Missing required header: company_name."],
        )
    try:
        rows = list(reader)
    except csv.Error as exc:
        return _empty_result(
            preview=dry_run,
            errors=[f"Malformed CSV: {exc}."],
        )
    if len(rows) > MAX_IMPORT_ROWS:
        return _empty_result(
            preview=dry_run,
            errors=[
                f"CSV contains {len(rows)} data rows; the maximum is {MAX_IMPORT_ROWS}."
            ],
        )

    active_companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    index = CompanyDuplicateIndex(active_companies)

    for row_idx, row in enumerate(rows, start=2):
        name = _cell(row, "company_name")
        code = _cell(row, "company_code")
        website = _cell(row, "website")
        raw_linkedin = _cell(row, "linkedin_url")

        if not name:
            _add_row_error(
                row_idx=row_idx,
                message="Missing required company_name.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if website and not is_http_url(website):
            _add_row_error(
                row_idx=row_idx,
                message="website must use http or https.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        try:
            linkedin = normalize_linkedin_url(
                raw_linkedin,
                expected_kind="company",
            )
        except LinkedInUrlValidationError as exc:
            _add_row_error(
                row_idx=row_idx,
                message=f"linkedin_url: {exc.message}",
                errors=errors,
                row_errors=row_errors,
            )
            continue

        priority = _cell(row, "priority")
        relationship_status = _cell(row, "relationship_status")
        target_tier = _cell(row, "target_tier")
        if priority and priority not in COMPANY_PRIORITIES:
            _add_row_error(
                row_idx=row_idx,
                message="Unsupported company priority.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if relationship_status and relationship_status not in COMPANY_RELATIONSHIP_STATUSES:
            _add_row_error(
                row_idx=row_idx,
                message="Unsupported company relationship status.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if target_tier and target_tier not in COMPANY_TARGET_TIERS:
            _add_row_error(
                row_idx=row_idx,
                message="Unsupported target tier.",
                errors=errors,
                row_errors=row_errors,
            )
            continue

        health_score, health_error = _parse_health_score(row)
        if health_error:
            _add_row_error(
                row_idx=row_idx,
                message=health_error,
                errors=errors,
                row_errors=row_errors,
            )
            continue
        founded_year, founded_error = _parse_founded_year(row)
        if founded_error:
            _add_row_error(
                row_idx=row_idx,
                message=founded_error,
                errors=errors,
                row_errors=row_errors,
            )
            continue

        duplicate_check = index.find(
            company_name=name,
            website=website,
            company_code=code,
            linkedin_url=linkedin,
        )
        if duplicate_check["exact_matches"] and not allow_duplicates:
            skipped_duplicates += 1
            _add_row_warning(
                row_idx=row_idx,
                message=(
                    "Exact duplicate skipped: "
                    f"{duplicate_check['exact_matches'][0]['reason']}."
                ),
                warnings=warnings,
                row_warnings=row_warnings,
            )
            continue
        if duplicate_check["possible_matches"]:
            match = duplicate_check["possible_matches"][0]
            _add_row_warning(
                row_idx=row_idx,
                message=(
                    f"Possible duplicate of {match['name']!r} "
                    f"({match['reason']}). "
                    + ("Would be imported for review." if dry_run else "Imported for review.")
                ),
                warnings=warnings,
                row_warnings=row_warnings,
            )
        elif duplicate_check["exact_matches"] and allow_duplicates:
            _add_row_warning(
                row_idx=row_idx,
                message="Explicit duplicate override accepted.",
                warnings=warnings,
                row_warnings=row_warnings,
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

        if dry_run:
            would_import += 1
            index.add(
                Company(
                    id=-would_import,
                    workspace_id=workspace_id,
                    **values,
                )
            )
            continue

        savepoint = db.begin_nested()
        try:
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
                updated_by_user_id=actor_user_id,
            )
            record_crm_audit(
                db,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                action="company.imported",
                entity_type="company",
                entity_id=new_company.id,
                extra={"source": "csv", "allow_duplicate": allow_duplicates},
            )
            savepoint.commit()
            index.add(new_company)
            imported += 1
        except Exception:  # Row-level failure must not poison the import.
            savepoint.rollback()
            _add_row_error(
                row_idx=row_idx,
                message="The database rejected this row. Review its field values and retry.",
                errors=errors,
                row_errors=row_errors,
            )

    failed_count = len(row_errors)
    return {
        "success": failed_count == 0,
        "status": (
            "preview"
            if dry_run
            else "completed_with_errors"
            if failed_count and imported
            else "failed"
            if failed_count
            else "completed"
        ),
        "preview": dry_run,
        "processed_count": len(rows),
        "imported_count": imported,
        "would_import_count": would_import if dry_run else imported,
        "skipped_duplicates_count": skipped_duplicates,
        "failed_count": failed_count,
        "errors": errors,
        "warnings": warnings,
        "row_errors": row_errors,
        "row_warnings": row_warnings,
    }


def import_leads_csv(
    file_content: str,
    db: Session,
    workspace_id: int,
    actor_user_id: int,
    source_detail: str = "CSV lead import.",
    *,
    dry_run: bool = False,
    allow_duplicates: bool = False,
) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    would_import = 0
    skipped_duplicates = 0
    errors: list[str] = []
    warnings: list[str] = []
    row_errors: list[dict] = []
    row_warnings: list[dict] = []

    if (
        not reader.fieldnames
        or "first_name" not in reader.fieldnames
        or "last_name" not in reader.fieldnames
    ):
        return _empty_result(
            preview=dry_run,
            errors=["Missing required headers: first_name and last_name."],
        )
    try:
        rows = list(reader)
    except csv.Error as exc:
        return _empty_result(
            preview=dry_run,
            errors=[f"Malformed CSV: {exc}."],
        )
    if len(rows) > MAX_IMPORT_ROWS:
        return _empty_result(
            preview=dry_run,
            errors=[
                f"CSV contains {len(rows)} data rows; the maximum is {MAX_IMPORT_ROWS}."
            ],
        )

    active_companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    active_leads = (
        db.query(Lead)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
        )
        .all()
    )
    company_index = CompanyDuplicateIndex(active_companies)
    lead_index = LeadDuplicateIndex(active_leads)

    for row_idx, row in enumerate(rows, start=2):
        first_name = _cell(row, "first_name")
        last_name = _cell(row, "last_name")
        designation = _cell(row, "designation")
        email = _cell(row, "email")
        if email:
            email = email.lower()
        raw_linkedin = _cell(row, "linkedin_url")
        company_name_or_code = _cell(row, "company")

        if not first_name or not last_name:
            _add_row_error(
                row_idx=row_idx,
                message="Missing required first_name or last_name.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if not designation:
            _add_row_error(
                row_idx=row_idx,
                message="Missing required designation.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if email and not is_email(email):
            _add_row_error(
                row_idx=row_idx,
                message="A valid email address is required.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        try:
            linkedin = normalize_linkedin_url(
                raw_linkedin,
                expected_kind="lead",
            )
        except LinkedInUrlValidationError as exc:
            _add_row_error(
                row_idx=row_idx,
                message=f"linkedin_url: {exc.message}",
                errors=errors,
                row_errors=row_errors,
            )
            continue

        relationship_stage = _cell(row, "relationship_stage")
        priority = _cell(row, "priority")
        if relationship_stage and relationship_stage not in LEAD_STAGES:
            _add_row_error(
                row_idx=row_idx,
                message="Unsupported lead relationship stage.",
                errors=errors,
                row_errors=row_errors,
            )
            continue
        if priority and priority not in LEAD_PRIORITIES:
            _add_row_error(
                row_idx=row_idx,
                message="Unsupported lead priority.",
                errors=errors,
                row_errors=row_errors,
            )
            continue

        company = None
        if company_name_or_code:
            company, company_error = company_index.resolve(company_name_or_code)
        else:
            company_error = "Company reference is blank."

        if company is None:
            _add_row_error(
                row_idx=row_idx,
                message=(
                    f"Company {company_name_or_code or '<blank>'!r} could not be "
                    f"resolved. {company_error or ''}".strip()
                ),
                errors=errors,
                row_errors=row_errors,
            )
            continue

        full_name = f"{first_name} {last_name}"
        duplicate_check = lead_index.find(
            email=email,
            linkedin_url=linkedin,
            full_name=full_name,
            company_id=company.id,
        )
        if duplicate_check["exact_matches"] and not allow_duplicates:
            skipped_duplicates += 1
            _add_row_warning(
                row_idx=row_idx,
                message=(
                    "Exact duplicate skipped: "
                    f"{duplicate_check['exact_matches'][0]['reason']}."
                ),
                warnings=warnings,
                row_warnings=row_warnings,
            )
            continue
        if duplicate_check["possible_matches"]:
            match = duplicate_check["possible_matches"][0]
            _add_row_warning(
                row_idx=row_idx,
                message=(
                    f"Possible duplicate of {match['name']!r} "
                    f"({match['reason']}). "
                    + ("Would be imported for review." if dry_run else "Imported for review.")
                ),
                warnings=warnings,
                row_warnings=row_warnings,
            )
        elif duplicate_check["exact_matches"] and allow_duplicates:
            _add_row_warning(
                row_idx=row_idx,
                message="Explicit duplicate override accepted.",
                warnings=warnings,
                row_warnings=row_warnings,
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

        if dry_run:
            would_import += 1
            lead_index.add(
                Lead(
                    id=-would_import,
                    workspace_id=workspace_id,
                    company_id=company.id,
                    **values,
                )
            )
            continue

        savepoint = db.begin_nested()
        try:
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
                updated_by_user_id=actor_user_id,
            )
            record_crm_audit(
                db,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                action="lead.imported",
                entity_type="lead",
                entity_id=new_lead.id,
                extra={"source": "csv", "allow_duplicate": allow_duplicates},
            )
            savepoint.commit()
            lead_index.add(new_lead)
            imported += 1
        except Exception as exc:
            savepoint.rollback()
            _add_row_error(
                row_idx=row_idx,
                message=f"Database write failed: {exc}",
                errors=errors,
                row_errors=row_errors,
            )

    failed_count = len(row_errors)
    return {
        "success": failed_count == 0,
        "status": (
            "preview"
            if dry_run
            else "completed_with_errors"
            if failed_count and imported
            else "failed"
            if failed_count
            else "completed"
        ),
        "preview": dry_run,
        "processed_count": len(rows),
        "imported_count": imported,
        "would_import_count": would_import if dry_run else imported,
        "skipped_duplicates_count": skipped_duplicates,
        "failed_count": failed_count,
        "errors": errors,
        "warnings": warnings,
        "row_errors": row_errors,
        "row_warnings": row_warnings,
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
                safe_csv_cell(company.account_health_score)
                if company.account_health_score is not None
                else "",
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
