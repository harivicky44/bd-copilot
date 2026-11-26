import csv
import io
import datetime
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from backend.app.models.models import Company, Lead, Activity

def import_companies_csv(file_content: str, db: Session) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []

    for row_idx, row in enumerate(reader, start=1):
        name = row.get("company_name", "").strip()
        code = row.get("company_code", "").strip() or None
        website = row.get("website", "").strip() or None
        linkedin = row.get("linkedin_url", "").strip() or None

        if not name:
            errors.append(f"Row {row_idx}: Missing required company_name.")
            continue

        # Check duplicate
        query = db.query(Company)
        dup = None
        if code:
            dup = query.filter(Company.company_code == code).first()
        if not dup and linkedin:
            dup = query.filter(Company.linkedin_url == linkedin).first()
        if not dup and website:
            dup = query.filter(Company.website == website).first()

        if dup:
            skipped_duplicates += 1
            continue

        new_company = Company(
            company_name=name,
            company_code=code,
            website=website,
            linkedin_url=linkedin,
            country=row.get("country", "United Kingdom").strip(),
            city=row.get("city", "London").strip(),
            industry=row.get("industry", "Advertising / Commercial Production").strip(),
            company_size=row.get("company_size", "51 - 200").strip(),
            priority=row.get("priority", "High").strip(),
            relationship_status=row.get("relationship_status", "Active").strip(),
            account_health_score=int(row.get("account_health_score", 85)),
            company_description=row.get("company_description", "").strip(),
            ai_summary=row.get("ai_summary", "").strip()
        )
        db.add(new_company)
        imported += 1

    db.commit()
    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors
    }

def import_leads_csv(file_content: str, db: Session) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(file_content))
    imported = 0
    skipped_duplicates = 0
    errors = []

    for row_idx, row in enumerate(reader, start=1):
        first_name = row.get("first_name", "").strip()
        last_name = row.get("last_name", "").strip()
        email = row.get("email", "").strip() or None
        linkedin = row.get("linkedin_url", "").strip() or None
        company_name_or_code = row.get("company", "").strip()

        if not first_name or not last_name:
            errors.append(f"Row {row_idx}: Missing required first_name or last_name.")
            continue

        # Check duplicate
        dup = None
        if email:
            dup = db.query(Lead).filter(Lead.email == email).first()
        if not dup and linkedin:
            dup = db.query(Lead).filter(Lead.linkedin_url == linkedin).first()

        if dup:
            skipped_duplicates += 1
            continue

        # Find or link company
        company = None
        if company_name_or_code:
            company = db.query(Company).filter(
                (Company.company_name.ilike(f"%{company_name_or_code}%")) |
                (Company.company_code == company_name_or_code)
            ).first()

        if not company:
            company = db.query(Company).first()

        full_name = f"{first_name} {last_name}"
        new_lead = Lead(
            company_id=company.id if company else 1,
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            designation=row.get("designation", "Executive Producer").strip(),
            department=row.get("department", "Production").strip(),
            email=email,
            phone=row.get("phone", "").strip() or None,
            linkedin_url=linkedin,
            location=row.get("location", "London, UK").strip(),
            relationship_stage=row.get("relationship_stage", "In Conversation").strip(),
            priority=row.get("priority", "High Priority").strip(),
            notes=row.get("notes", "").strip()
        )
        db.add(new_lead)
        imported += 1

    db.commit()
    return {
        "success": True,
        "imported_count": imported,
        "skipped_duplicates_count": skipped_duplicates,
        "errors": errors
    }

def export_companies_csv(db: Session) -> str:
    companies = db.query(Company).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "company_code", "company_name", "website", "linkedin_url", "country", "city",
        "industry", "company_size", "priority", "relationship_status", "account_health_score"
    ])
    for c in companies:
        writer.writerow([
            c.company_code or "", c.company_name, c.website or "", c.linkedin_url or "",
            c.country or "", c.city or "", c.industry or "", c.company_size or "",
            c.priority or "", c.relationship_status or "", c.account_health_score
        ])
    return output.getvalue()

def export_leads_csv(db: Session) -> str:
    leads = db.query(Lead).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "first_name", "last_name", "full_name", "designation", "department", "company_name",
        "company_code", "email", "phone", "linkedin_url", "location", "relationship_stage", "priority"
    ])
    for l in leads:
        comp_name = l.company.company_name if l.company else ""
        comp_code = l.company.company_code if l.company else ""
        writer.writerow([
            l.first_name, l.last_name, l.full_name, l.designation, l.department, comp_name,
            comp_code, l.email or "", l.phone or "", l.linkedin_url or "", l.location or "",
            l.relationship_stage, l.priority
        ])
    return output.getvalue()
