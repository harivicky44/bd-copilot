from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Lead, Company, Activity
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/extension", tags=["LinkedIn Chrome Extension API"])

class ExtensionCaptureLeadPayload(BaseModel):
    first_name: str
    last_name: str
    designation: str
    company_name: str
    company_linkedin_url: Optional[str] = None
    linkedin_url: str
    email: Optional[str] = None
    location: Optional[str] = "London, UK"
    notes: Optional[str] = "Captured via LinkedIn Chrome Extension"

class ExtensionCaptureCompanyPayload(BaseModel):
    company_name: str
    company_code: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: str
    location: Optional[str] = "London, UK"
    industry: Optional[str] = "Advertising & VFX"

@router.get("/status")
def get_extension_status():
    return {
        "status": "active",
        "version": "1.0.0",
        "target": "LinkedIn-First CRM Importer",
        "endpoints_ready": True
    }

@router.post("/leads")
def capture_lead_from_extension(payload: ExtensionCaptureLeadPayload, db: Session = Depends(get_db)):
    # 1. Check duplicate lead
    dup = db.query(Lead).filter(
        (Lead.linkedin_url == payload.linkedin_url) |
        (Lead.email == payload.email if payload.email else False)
    ).first()

    if dup:
        return {
            "status": "exists",
            "message": "Lead already exists in PostgreSQL database.",
            "lead_id": dup.id,
            "redirect_route": f"#relationships?id={dup.id}"
        }

    # 2. Find or create company
    company = None
    if payload.company_linkedin_url:
        company = db.query(Company).filter(Company.linkedin_url == payload.company_linkedin_url).first()
    if not company:
        company = db.query(Company).filter(Company.company_name.ilike(f"%{payload.company_name}%")).first()

    if not company:
        company = Company(
            company_name=payload.company_name,
            linkedin_url=payload.company_linkedin_url,
            country="United Kingdom" if "London" in (payload.location or "") else "United States",
            city="London" if "London" in (payload.location or "") else "New York",
            industry="Advertising / Commercial Production",
            priority="High",
            relationship_status="Prospect",
            account_health_score=80
        )
        db.add(company)
        db.commit()
        db.refresh(company)

    # 3. Create lead
    full_name = f"{payload.first_name} {payload.last_name}"
    new_lead = Lead(
        company_id=company.id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        full_name=full_name,
        designation=payload.designation,
        linkedin_url=payload.linkedin_url,
        email=payload.email,
        location=payload.location or "London, UK",
        relationship_stage="Prospects",
        priority="High Priority",
        notes=payload.notes,
        ai_relationship_summary=f"Captured from LinkedIn profile. Potential decision maker for {company.company_name}."
    )
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)

    return {
        "status": "created",
        "message": f"Contact '{full_name}' saved to PostgreSQL and linked to '{company.company_name}'.",
        "lead_id": new_lead.id,
        "company_id": company.id,
        "redirect_route": f"#relationships?id={new_lead.id}"
    }

@router.post("/companies")
def capture_company_from_extension(payload: ExtensionCaptureCompanyPayload, db: Session = Depends(get_db)):
    dup = db.query(Company).filter(
        (Company.linkedin_url == payload.linkedin_url) |
        (Company.company_name.ilike(f"%{payload.company_name}%"))
    ).first()

    if dup:
        return {
            "status": "exists",
            "message": "Company already exists in PostgreSQL database.",
            "company_id": dup.id,
            "redirect_route": f"#accounts?id={dup.id}"
        }

    new_comp = Company(
        company_name=payload.company_name,
        company_code=payload.company_code,
        website=payload.website,
        linkedin_url=payload.linkedin_url,
        city=payload.location or "London",
        country="United Kingdom",
        industry=payload.industry or "Advertising & VFX",
        priority="High",
        relationship_status="Prospect",
        account_health_score=80
    )
    db.add(new_comp)
    db.commit()
    db.refresh(new_comp)

    return {
        "status": "created",
        "message": f"Company '{new_comp.company_name}' saved to PostgreSQL.",
        "company_id": new_comp.id,
        "redirect_route": f"#accounts?id={new_comp.id}"
    }
