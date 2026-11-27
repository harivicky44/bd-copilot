"""Workspace-scoped duplicate detection and normalization.

The application deliberately does not add normalized unique constraints: legacy
workspaces may contain legitimate duplicates, and explicit ``allow_duplicate``
creation must remain possible. These helpers identify exact and possible
matches within one workspace and are shared by API writes and CSV imports.

``LeadDuplicateIndex`` / ``CompanyDuplicateIndex`` pre-load one workspace once
for bulk CSV validation, avoiding one full-table scan per row.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.app.models.models import Company, Lead

_LEGAL_SUFFIXES = {
    "ag",
    "as",
    "bv",
    "co",
    "company",
    "corp",
    "corporation",
    "gmbh",
    "inc",
    "incorporated",
    "limited",
    "llc",
    "llp",
    "ltd",
    "plc",
    "private",
    "pvt",
    "sa",
    "sas",
}

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_email(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = str(value).strip().casefold()
    return cleaned or None


def normalize_linkedin_url(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    parsed = urlparse(text)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "").casefold().rstrip("/")
    if not host:
        return text.casefold().rstrip("/")
    return f"{host}{path}" if path else host


def normalize_domain(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    parsed = urlparse(text)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_company_code(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = str(value).strip().casefold()
    return cleaned or None


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    text = str(value).casefold().replace("&", " and ")
    return " ".join(_NON_ALNUM.sub(" ", text).split())


def normalize_company_name(value: Optional[str]) -> Optional[str]:
    normalized = normalize_text(value)
    return normalized or None


def company_name_base(value: Optional[str]) -> Optional[str]:
    tokens = normalize_text(value).split()
    while tokens and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens) or None


def normalize_full_name(value: Optional[str]) -> Optional[str]:
    normalized = normalize_text(value)
    return normalized or None


def _active_lead_query(db: Session, workspace_id: int, exclude_id: Optional[int]):
    query = db.query(Lead).filter(
        Lead.workspace_id == workspace_id,
        Lead.deleted_at.is_(None),
    )
    if exclude_id is not None:
        query = query.filter(Lead.id != exclude_id)
    return query


def _active_company_query(db: Session, workspace_id: int, exclude_id: Optional[int]):
    query = db.query(Company).filter(
        Company.workspace_id == workspace_id,
        Company.deleted_at.is_(None),
    )
    if exclude_id is not None:
        query = query.filter(Company.id != exclude_id)
    return query


def _match_payload(
    record,
    *,
    record_type: str,
    confidence: str,
    reason: str,
    matched_fields: Iterable[str],
    matched_values: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": record.id,
        "record_type": record_type,
        "name": (
            record.full_name if record_type == "lead" else record.company_name
        ),
        "confidence": confidence,
        "reason": reason,
        "matched_fields": sorted(set(matched_fields)),
        "matched_values": {
            key: value for key, value in matched_values.items() if value is not None
        },
    }


class LeadDuplicateIndex:
    """Precomputed active-lead lookup maps for one workspace."""

    def __init__(self, leads: Iterable[Lead]):
        self.by_email: dict[str, list[Lead]] = {}
        self.by_linkedin: dict[str, list[Lead]] = {}
        self.by_name_company: dict[tuple[str, int], list[Lead]] = {}
        for lead in leads:
            self.add(lead)

    def add(self, lead: Lead) -> None:
        email = normalize_email(lead.email)
        if email:
            self.by_email.setdefault(email, []).append(lead)
        linkedin = normalize_linkedin_url(lead.linkedin_url)
        if linkedin:
            self.by_linkedin.setdefault(linkedin, []).append(lead)
        name = normalize_full_name(lead.full_name)
        if name and lead.company_id is not None:
            self.by_name_company.setdefault((name, lead.company_id), []).append(lead)

    def find(
        self,
        *,
        email: Optional[str] = None,
        linkedin_url: Optional[str] = None,
        full_name: Optional[str] = None,
        company_id: Optional[int] = None,
        exclude_id: Optional[int] = None,
    ) -> dict[str, Any]:
        email_key = normalize_email(email)
        linkedin_key = normalize_linkedin_url(linkedin_url)
        name_key = normalize_full_name(full_name)
        checked_fields = [
            field
            for field, value in (
                ("email", email_key),
                ("linkedin_url", linkedin_key),
                ("full_name", name_key),
            )
            if value
        ]

        exact_candidates: dict[int, Lead] = {}
        if email_key:
            for candidate in self.by_email.get(email_key, []):
                exact_candidates[candidate.id] = candidate
        if linkedin_key:
            for candidate in self.by_linkedin.get(linkedin_key, []):
                exact_candidates[candidate.id] = candidate

        exact_matches = []
        possible_matches = []
        for candidate in exact_candidates.values():
            if candidate.id == exclude_id:
                continue
            exact_fields = []
            reason_parts = []
            matched_values: dict[str, Any] = {}
            if email_key and normalize_email(candidate.email) == email_key:
                exact_fields.append("email")
                reason_parts.append("Normalized email matches an existing lead")
                matched_values["email"] = candidate.email
            if linkedin_key and normalize_linkedin_url(candidate.linkedin_url) == linkedin_key:
                exact_fields.append("linkedin_url")
                reason_parts.append("Normalized LinkedIn profile URL matches an existing lead")
                matched_values["linkedin_url"] = candidate.linkedin_url
            if exact_fields:
                exact_matches.append(
                    _match_payload(
                        candidate,
                        record_type="lead",
                        confidence="exact",
                        reason="; ".join(reason_parts),
                        matched_fields=exact_fields,
                        matched_values=matched_values,
                    )
                )

        if name_key and company_id is not None:
            for candidate in self.by_name_company.get((name_key, company_id), []):
                if candidate.id == exclude_id:
                    continue
                if candidate.id in exact_candidates:
                    continue
                possible_matches.append(
                    _match_payload(
                        candidate,
                        record_type="lead",
                        confidence="possible",
                        reason="Same normalized contact name at the same company",
                        matched_fields=["full_name", "company_id"],
                        matched_values={
                            "full_name": candidate.full_name,
                            "company_id": candidate.company_id,
                        },
                    )
                )

        return {
            "exact_matches": exact_matches,
            "possible_matches": possible_matches,
            "checked_fields": checked_fields,
        }


class CompanyDuplicateIndex:
    """Precomputed active-company lookup maps for one workspace."""

    def __init__(self, companies: Iterable[Company]):
        self.by_name: dict[str, list[Company]] = {}
        self.by_base: dict[str, list[Company]] = {}
        self.by_domain: dict[str, list[Company]] = {}
        self.by_code: dict[str, list[Company]] = {}
        self.by_linkedin: dict[str, list[Company]] = {}
        self.companies: list[Company] = []
        for company in companies:
            self.add(company)

    def add(self, company: Company) -> None:
        self.companies.append(company)
        name = normalize_company_name(company.company_name)
        if name:
            self.by_name.setdefault(name, []).append(company)
        base = company_name_base(company.company_name)
        if base:
            self.by_base.setdefault(base, []).append(company)
        domain = normalize_domain(company.website)
        if domain:
            self.by_domain.setdefault(domain, []).append(company)
        code = normalize_company_code(company.company_code)
        if code:
            self.by_code.setdefault(code, []).append(company)
        linkedin = normalize_linkedin_url(company.linkedin_url)
        if linkedin:
            self.by_linkedin.setdefault(linkedin, []).append(company)

    def find(
        self,
        *,
        company_name: Optional[str] = None,
        website: Optional[str] = None,
        company_code: Optional[str] = None,
        linkedin_url: Optional[str] = None,
        exclude_id: Optional[int] = None,
    ) -> dict[str, Any]:
        name_key = normalize_company_name(company_name)
        base_key = company_name_base(company_name)
        domain_key = normalize_domain(website)
        code_key = normalize_company_code(company_code)
        linkedin_key = normalize_linkedin_url(linkedin_url)
        checked_fields = [
            field
            for field, value in (
                ("company_name", name_key),
                ("website", domain_key),
                ("company_code", code_key),
                ("linkedin_url", linkedin_key),
            )
            if value
        ]

        candidates: dict[int, Company] = {}
        for key, values in (
            (name_key, self.by_name.get(name_key, []) if name_key else []),
            (domain_key, self.by_domain.get(domain_key, []) if domain_key else []),
            (code_key, self.by_code.get(code_key, []) if code_key else []),
            (linkedin_key, self.by_linkedin.get(linkedin_key, []) if linkedin_key else []),
        ):
            for candidate in values:
                candidates[candidate.id] = candidate

        exact_matches = []
        possible_matches = []
        for candidate in candidates.values():
            if candidate.id == exclude_id:
                continue
            exact_fields = []
            reason_parts = []
            matched_values: dict[str, Any] = {}
            if name_key and normalize_company_name(candidate.company_name) == name_key:
                exact_fields.append("company_name")
                reason_parts.append("Normalized company name matches exactly")
                matched_values["company_name"] = candidate.company_name
            if domain_key and normalize_domain(candidate.website) == domain_key:
                exact_fields.append("website")
                reason_parts.append("Website domain matches an existing company")
                matched_values["website"] = candidate.website
            if code_key and normalize_company_code(candidate.company_code) == code_key:
                exact_fields.append("company_code")
                reason_parts.append("Company code matches an existing company")
                matched_values["company_code"] = candidate.company_code
            if linkedin_key and normalize_linkedin_url(candidate.linkedin_url) == linkedin_key:
                exact_fields.append("linkedin_url")
                reason_parts.append("Normalized LinkedIn company URL matches")
                matched_values["linkedin_url"] = candidate.linkedin_url
            if exact_fields:
                exact_matches.append(
                    _match_payload(
                        candidate,
                        record_type="company",
                        confidence="exact",
                        reason="; ".join(reason_parts),
                        matched_fields=exact_fields,
                        matched_values=matched_values,
                    )
                )

        if base_key:
            for candidate in self.by_base.get(base_key, []):
                if candidate.id == exclude_id or candidate.id in candidates:
                    continue
                if normalize_company_name(candidate.company_name) != name_key:
                    possible_matches.append(
                        _match_payload(
                            candidate,
                            record_type="company",
                            confidence="possible",
                            reason=(
                                "Same company name after ignoring a legal suffix; "
                                "review before treating as a duplicate"
                            ),
                            matched_fields=["company_name"],
                            matched_values={"company_name": candidate.company_name},
                        )
                    )

        return {
            "exact_matches": exact_matches,
            "possible_matches": possible_matches,
            "checked_fields": checked_fields,
        }

    def resolve(self, reference: str) -> tuple[Optional[Company], Optional[str]]:
        reference = (reference or "").strip()
        if not reference:
            return None, "Company reference is blank."
        code_key = normalize_company_code(reference)
        code_matches = self.by_code.get(code_key, []) if code_key else []
        if len(code_matches) == 1:
            return code_matches[0], None
        if len(code_matches) > 1:
            return None, "Company code matches more than one workspace company."
        name_key = normalize_company_name(reference)
        name_matches = self.by_name.get(name_key, []) if name_key else []
        if len(name_matches) == 1:
            return name_matches[0], None
        if len(name_matches) > 1:
            return None, "Company name matches more than one workspace company."
        base_key = company_name_base(reference)
        base_matches = self.by_base.get(base_key, []) if base_key else []
        if len(base_matches) == 1:
            return base_matches[0], None
        if len(base_matches) > 1:
            return None, "Possible company name match is ambiguous."
        return None, "Company was not found in the current workspace."


def find_lead_duplicates(
    db: Session,
    workspace_id: int,
    *,
    email: Optional[str] = None,
    linkedin_url: Optional[str] = None,
    full_name: Optional[str] = None,
    company_id: Optional[int] = None,
    exclude_id: Optional[int] = None,
    index: Optional[LeadDuplicateIndex] = None,
) -> dict[str, Any]:
    duplicate_index = index or LeadDuplicateIndex(
        _active_lead_query(db, workspace_id, exclude_id).all()
    )
    return duplicate_index.find(
        email=email,
        linkedin_url=linkedin_url,
        full_name=full_name,
        company_id=company_id,
        exclude_id=exclude_id,
    )


def find_company_duplicates(
    db: Session,
    workspace_id: int,
    *,
    company_name: Optional[str] = None,
    website: Optional[str] = None,
    company_code: Optional[str] = None,
    linkedin_url: Optional[str] = None,
    exclude_id: Optional[int] = None,
    index: Optional[CompanyDuplicateIndex] = None,
) -> dict[str, Any]:
    duplicate_index = index or CompanyDuplicateIndex(
        _active_company_query(db, workspace_id, exclude_id).all()
    )
    return duplicate_index.find(
        company_name=company_name,
        website=website,
        company_code=company_code,
        linkedin_url=linkedin_url,
        exclude_id=exclude_id,
    )


def resolve_import_company(
    db: Session,
    workspace_id: int,
    reference: str,
    *,
    index: Optional[CompanyDuplicateIndex] = None,
) -> tuple[Optional[Company], Optional[str]]:
    """Resolve a CSV company reference without fuzzy first-row matching."""
    duplicate_index = index or CompanyDuplicateIndex(
        _active_company_query(db, workspace_id, None).all()
    )
    return duplicate_index.resolve(reference)
