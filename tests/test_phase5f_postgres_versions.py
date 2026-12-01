"""PostgreSQL backup tool/server major-version compatibility policy."""

from __future__ import annotations

import pytest

from backend.app.backup.errors import BackupConfigurationError, BackupRestoreError
from backend.app.backup.snapshots import (
    validate_pg_dump_compatibility,
    validate_pg_restore_compatibility,
)


PG16_DUMP = "pg_dump (PostgreSQL) 16.2"
PG17_DUMP = "pg_dump (PostgreSQL) 17.4"
PG16_RESTORE = "pg_restore (PostgreSQL) 16.2"
PG17_RESTORE = "pg_restore (PostgreSQL) 17.4"


def test_pg_dump_16_matches_postgresql_16():
    validate_pg_dump_compatibility(
        server_version="16.2",
        dump_tool_version=PG16_DUMP,
    )


def test_pg_dump_17_is_rejected_before_archive_generation_for_postgresql_16():
    with pytest.raises(BackupConfigurationError, match="does not match"):
        validate_pg_dump_compatibility(
            server_version="16.2",
            dump_tool_version=PG17_DUMP,
        )


def test_pg_restore_16_matches_postgresql_16_target():
    validate_pg_restore_compatibility(
        dump_tool_version=PG16_DUMP,
        restore_tool_version=PG16_RESTORE,
        target_server_version="16.2",
    )


def test_pg_restore_17_is_rejected_for_postgresql_16_target():
    with pytest.raises(BackupConfigurationError, match="does not match"):
        validate_pg_restore_compatibility(
            dump_tool_version=PG16_DUMP,
            restore_tool_version=PG17_RESTORE,
            target_server_version="16.2",
        )


def test_version_17_archive_is_rejected_for_postgresql_16_target():
    with pytest.raises(BackupRestoreError, match="older than"):
        validate_pg_restore_compatibility(
            dump_tool_version=PG17_DUMP,
            restore_tool_version=PG17_RESTORE,
            target_server_version="16.2",
        )


def test_version_16_archive_is_allowed_on_compatible_postgresql_17_target():
    validate_pg_restore_compatibility(
        dump_tool_version=PG16_DUMP,
        restore_tool_version=PG17_RESTORE,
        target_server_version="17.4",
    )


def test_missing_tool_version_information_is_rejected():
    with pytest.raises(BackupConfigurationError, match="Unable to determine"):
        validate_pg_dump_compatibility(
            server_version="16.2",
            dump_tool_version="",
        )
    with pytest.raises(BackupConfigurationError, match="Unable to determine"):
        validate_pg_restore_compatibility(
            dump_tool_version="",
            restore_tool_version=PG16_RESTORE,
            target_server_version="16.2",
        )


def test_invalid_tool_version_output_is_rejected():
    with pytest.raises(BackupConfigurationError, match="Unable to determine"):
        validate_pg_restore_compatibility(
            dump_tool_version=PG16_DUMP,
            restore_tool_version="not a PostgreSQL version",
            target_server_version="16.2",
        )


def test_invalid_server_version_is_rejected():
    with pytest.raises(BackupConfigurationError, match="server major version"):
        validate_pg_restore_compatibility(
            dump_tool_version=PG16_DUMP,
            restore_tool_version=PG16_RESTORE,
            target_server_version="unknown",
        )
