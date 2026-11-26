"""Workspace-scoped duplicate detection and normalization.

The application deliberately does not add normalized unique constraints yet:
legacy workspaces may contain legitimate duplicates. These helpers identify
exact and possible matches within one workspace and are shared by API writes
and CSV imports.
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


def find_lead_duplicates(
    db: Session,
    workspace_id: int,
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

    exact_matches: list[dict[str, Any]] = []
    possible_matches: list[dict[str, Any]] = []
    checked_fields = [
        field
        for field, value in (
            ("email", email_key),
            ("linkedin_url", linkedin_key),
            ("full_name", name_key),
        )
        if value
    ]

    for candidate in _active_lead_query(db, workspace_id, exclude_id).all():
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
            continue

        if (
            name_key
            and company_id is not None
            and candidate.company_id == company_id
            and normalize_full_name(candidate.full_name) == name_key
        ):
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


def find_company_duplicates(
    db: Session,
    workspace_id: int,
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

    exact_matches: list[dict[str, Any]] = []
    possible_matches: list[dict[str, Any]] = []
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

    for candidate in _active_company_query(db, workspace_id, exclude_id).all():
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
            continue

        if (
            base_key
            and company_name_base(candidate.company_name) == base_key
            and normalize_company_name(candidate.company_name) != name_key
        ):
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


def resolve_import_company(
    db: Session,
    workspace_id: int,
    reference: str,
) -> tuple[Optional[Company], Optional[str]]:
    """Resolve a CSV company reference without fuzzy first-row matching."""
    reference = (reference or "").strip()
    if not reference:
        return None, "Company reference is blank."

    candidates = (
        db.query(Company)
        .filter(Company.workspace_id == workspace_id, Company.deleted_at.is_(None))
        .all()
    )
    code_key = normalize_company_code(reference)
    code_matches = [
        company
        for company in candidates
        if code_key and normalize_company_code(company.company_code) == code_key
    ]
    if len(code_matches) == 1:
        return code_matches[0], None
    if len(code_matches) > 1:
        return None, "Company code matches more than one workspace company."

    name_key = normalize_company_name(reference)
    name_matches = [
        company
        for company in candidates
        if name_key and normalize_company_name(company.company_name) == name_key
    ]
    if len(name_matches) == 1:
        return name_matches[0], None
    if len(name_matches) > 1:
        return None, "Company name matches more than one workspace company."

    base_key = company_name_base(reference)
    base_matches = [
        company
        for company in candidates
        if base_key and company_name_base(company.company_name) == base_key
    ]
    if len(base_matches) == 1:
        return base_matches[0], None
    if len(base_matches) > 1:
        return None, "Possible company name match is ambiguous."

    return None, "Company was not found in the current workspace."
