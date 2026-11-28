"""Minimal field-level provenance helpers for CRM records."""

from __future__ import annotations

from typing import Iterable, Optional

from sqlalchemy.orm import Session

from backend.app.models.models import DataProvenance, utcnow

SOURCE_USER_ENTERED = "user_entered"
SOURCE_IMPORTED = "imported"
SOURCE_EXTERNALLY_VERIFIED = "externally_verified"
SOURCE_SYSTEM_CALCULATED = "system_calculated"
SOURCE_LEGACY_UNVERIFIED = "legacy_unverified"
SOURCE_DEMONSTRATION = "demonstration"

VALID_SOURCES = frozenset(
    {
        SOURCE_USER_ENTERED,
        SOURCE_IMPORTED,
        SOURCE_EXTERNALLY_VERIFIED,
        SOURCE_SYSTEM_CALCULATED,
        SOURCE_LEGACY_UNVERIFIED,
        SOURCE_DEMONSTRATION,
    }
)

SOURCE_LABELS = {
    SOURCE_USER_ENTERED: "User entered",
    SOURCE_IMPORTED: "Imported",
    SOURCE_EXTERNALLY_VERIFIED: "Externally verified",
    SOURCE_SYSTEM_CALCULATED: "System calculated",
    SOURCE_LEGACY_UNVERIFIED: "Legacy / unverified",
    SOURCE_DEMONSTRATION: "Demonstration data",
}


def provenance_label(source: Optional[str]) -> str:
    return SOURCE_LABELS.get(source or "", "Not recorded")


def set_provenance(
    db: Session,
    *,
    workspace_id: int,
    entity_type: str,
    entity_id: int,
    fields: Iterable[str],
    source: str,
    source_detail: Optional[str] = None,
    verified_by_user_id: Optional[int] = None,
    updated_by_user_id: Optional[int] = None,
) -> None:
    if source not in VALID_SOURCES:
        raise ValueError(f"Unknown provenance source: {source}")
    field_names = set(fields or [])
    if not field_names:
        field_names = {""}
    for field_name in field_names:
        row = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.workspace_id == workspace_id,
                DataProvenance.entity_type == entity_type,
                DataProvenance.entity_id == entity_id,
                DataProvenance.field_name == field_name,
            )
            .first()
        )
        if row is None:
            row = DataProvenance(
                workspace_id=workspace_id,
                entity_type=entity_type,
                entity_id=entity_id,
                field_name=field_name,
                source=source,
            )
            db.add(row)
        row.source = source
        row.source_detail = source_detail
        row.verified_at = utcnow() if source == SOURCE_EXTERNALLY_VERIFIED else None
        row.verified_by_user_id = verified_by_user_id
        if updated_by_user_id is not None:
            row.updated_by_user_id = updated_by_user_id


def get_provenance(
    db: Session,
    *,
    workspace_id: int,
    entity_type: str,
    entity_id: int,
) -> dict[str, str]:
    rows = (
        db.query(DataProvenance)
        .filter(
            DataProvenance.workspace_id == workspace_id,
            DataProvenance.entity_type == entity_type,
            DataProvenance.entity_id == entity_id,
        )
        .all()
    )
    return {row.field_name: row.source for row in rows}


def get_provenance_many(
    db: Session,
    *,
    workspace_id: int,
    entity_type: str,
    entity_ids: Iterable[int],
) -> dict[int, dict[str, str]]:
    ids = list(entity_ids)
    if not ids:
        return {}
    rows = (
        db.query(DataProvenance)
        .filter(
            DataProvenance.workspace_id == workspace_id,
            DataProvenance.entity_type == entity_type,
            DataProvenance.entity_id.in_(ids),
        )
        .all()
    )
    result: dict[int, dict[str, str]] = {entity_id: {} for entity_id in ids}
    for row in rows:
        result.setdefault(row.entity_id, {})[row.field_name] = row.source
    return result
