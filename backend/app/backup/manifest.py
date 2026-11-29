"""Authenticated, non-sensitive backup manifest."""

from __future__ import annotations

import datetime
import re
from dataclasses import asdict, dataclass, field, fields
from typing import Any

from backend.app.backup.errors import BackupValidationError


BACKUP_FORMAT_VERSION = 1
BACKUP_CIPHER = "AES-256-GCM-CHUNKED-V1"
BACKUP_STATUS_COMPLETE = "complete"
BACKUP_TYPES = {"manual", "scheduled", "incident"}
_BACKUP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")


def validate_backup_id(backup_id: str) -> str:
    value = str(backup_id or "").strip()
    if not _BACKUP_ID.match(value):
        raise BackupValidationError("The backup ID is invalid.")
    return value


@dataclass
class BackupManifest:
    backup_id: str
    created_at: str
    status: str
    database_dialect: str
    database_version: str
    application_version: str
    application_commit: str
    alembic_head: str
    backup_format_version: int
    encryption_key_version: int
    cipher: str
    chunk_size: int
    chunk_count: int
    plaintext_size: int
    encrypted_size: int
    checksum: str
    checksum_algorithm: str
    plaintext_sha256: str
    storage_backend: str
    storage_key: str
    backup_type: str = "manual"
    preserved: bool = False
    label: str = ""
    pg_tool_version: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self) -> None:
        if not _BACKUP_ID.match(self.backup_id or ""):
            raise BackupValidationError("The backup ID is invalid.")
        if self.status != BACKUP_STATUS_COMPLETE:
            raise BackupValidationError("The backup is not marked complete.")
        if self.database_dialect not in {"sqlite", "postgresql"}:
            raise BackupValidationError("The backup database dialect is invalid.")
        if self.backup_format_version != BACKUP_FORMAT_VERSION:
            raise BackupValidationError("The backup format version is unsupported.")
        if self.cipher != BACKUP_CIPHER:
            raise BackupValidationError("The backup cipher identifier is invalid.")
        if self.encryption_key_version < 1:
            raise BackupValidationError("The backup encryption key version is invalid.")
        if not (64 * 1024 <= self.chunk_size <= 16 * 1024 * 1024):
            raise BackupValidationError("The backup chunk size is invalid.")
        if self.chunk_count < 1:
            raise BackupValidationError("The backup chunk count is invalid.")
        if self.plaintext_size < 0 or self.encrypted_size <= 0:
            raise BackupValidationError("The backup size metadata is invalid.")
        if self.checksum_algorithm != "sha256":
            raise BackupValidationError("The backup checksum algorithm is invalid.")
        if not _HEX_64.match(self.checksum or ""):
            raise BackupValidationError("The backup checksum is invalid.")
        if not _HEX_64.match(self.plaintext_sha256 or ""):
            raise BackupValidationError("The backup plaintext checksum is invalid.")
        if self.backup_type not in BACKUP_TYPES:
            raise BackupValidationError("The backup type is invalid.")
        if len(self.label or "") > 120:
            raise BackupValidationError("The backup label is too long.")
        if any(ord(char) < 32 for char in (self.label or "")):
            raise BackupValidationError("The backup label contains control characters.")
        if not self.alembic_head or len(self.alembic_head) > 32:
            raise BackupValidationError("The backup Alembic head is invalid.")
        if any(ord(char) < 32 for char in self.alembic_head):
            raise BackupValidationError("The backup Alembic head is invalid.")
        if not self.storage_key or len(self.storage_key) > 512:
            raise BackupValidationError("The backup storage key is invalid.")
        try:
            created = datetime.datetime.fromisoformat(
                self.created_at.replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise BackupValidationError("The backup timestamp is invalid.") from exc
        if created.tzinfo is None:
            raise BackupValidationError("The backup timestamp must include a timezone.")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BackupManifest":
        if not isinstance(payload, dict):
            raise BackupValidationError("The backup manifest is not an object.")
        allowed = {item.name for item in fields(cls)}
        unexpected = set(payload) - allowed
        if unexpected:
            raise BackupValidationError("The backup manifest contains unknown fields.")
        try:
            manifest = cls(**payload)
        except TypeError as exc:
            raise BackupValidationError("The backup manifest is incomplete.") from exc
        if not isinstance(manifest.metadata, dict):
            raise BackupValidationError("The backup manifest metadata is invalid.")
        manifest.validate()
        return manifest


def utc_timestamp() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
