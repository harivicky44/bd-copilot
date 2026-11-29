"""Backup and recovery error taxonomy with stable CLI exit codes."""

from __future__ import annotations


class BackupError(RuntimeError):
    """Base error for safe operator-facing messages."""

    exit_code = 1
    code = "backup_error"

    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        self.code = code or self.code


class BackupConfigurationError(BackupError):
    exit_code = 2
    code = "backup_configuration_error"


class BackupValidationError(BackupError):
    exit_code = 2
    code = "backup_validation_error"


class BackupLockError(BackupError):
    exit_code = 5
    code = "backup_already_running"


class BackupStorageError(BackupError):
    exit_code = 4
    code = "backup_storage_error"


class BackupStorageNotFound(BackupStorageError):
    code = "backup_not_found"


class BackupStorageConflict(BackupStorageError):
    code = "backup_already_exists"


class BackupEncryptionError(BackupError):
    exit_code = 3
    code = "backup_encryption_error"


class BackupVerificationError(BackupError):
    exit_code = 3
    code = "backup_verification_failed"


class BackupRestoreError(BackupError):
    exit_code = 3
    code = "backup_restore_failed"
