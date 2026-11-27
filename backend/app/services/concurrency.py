"""Optimistic-concurrency helpers for mutable CRM records."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def version_conflict_detail(
    *,
    entity_type: str,
    entity_id: int,
    current_version: int | None,
    attempted_version: int | None,
) -> dict[str, Any]:
    return {
        "code": "version_conflict",
        "message": (
            "This record changed in another session. Reload the latest version "
            "before saving your changes."
        ),
        "entity_type": entity_type,
        "entity_id": entity_id,
        "current_version": current_version,
        "attempted_version": attempted_version,
    }


def ensure_expected_version(
    record: Any,
    expected_version: int | None,
    *,
    entity_type: str,
    changes: dict[str, Any] | None = None,
) -> bool:
    """Return True when the request is an identical retry already applied.

    Raises HTTP 409 when the client is stale and the request would overwrite a
    newer version. Omitted expected_version preserves legacy API compatibility;
    the SQLAlchemy version_id_col still protects concurrent ORM updates.
    """
    if expected_version is None:
        return False
    current_version = getattr(record, "version", 1)
    if current_version == expected_version:
        return False
    if changes:
        comparable = {
            key: value
            for key, value in changes.items()
            if key not in {"expected_version", "allow_duplicate"}
        }
        if comparable and all(
            getattr(record, key, None) == value for key, value in comparable.items()
        ):
            return True
    raise HTTPException(
        status_code=409,
        detail=version_conflict_detail(
            entity_type=entity_type,
            entity_id=getattr(record, "id", 0) or 0,
            current_version=current_version,
            attempted_version=expected_version,
        ),
    )


def serialized_version(record: Any) -> int:
    return int(getattr(record, "version", 1) or 1)
