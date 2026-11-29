"""Errors for exports and data-lifecycle operations."""

from __future__ import annotations


class DataLifecycleError(RuntimeError):
    default_status = 400
    default_code = "data_lifecycle_error"
    exit_code = 2

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code or self.default_status
        self.code = code or self.default_code


class ExportConfigurationError(DataLifecycleError):
    default_status = 503
    default_code = "export_unavailable"


class ExportConflictError(DataLifecycleError):
    default_status = 409
    default_code = "export_conflict"


class ExportRateLimitError(DataLifecycleError):
    default_status = 429
    default_code = "export_rate_limited"


class ExportNotFoundError(DataLifecycleError):
    default_status = 404
    default_code = "export_not_found"
    exit_code = 3


class ExportForbiddenError(DataLifecycleError):
    default_status = 403
    default_code = "export_forbidden"


class ExportExpiredError(DataLifecycleError):
    default_status = 410
    default_code = "export_expired"
    exit_code = 3


class ExportVerificationError(DataLifecycleError):
    default_status = 409
    default_code = "export_verification_failed"
    exit_code = 3


class DeletionBlockedError(DataLifecycleError):
    default_status = 409
    default_code = "deletion_blocked"


class DeletionNotFoundError(DataLifecycleError):
    default_status = 404
    default_code = "deletion_not_found"
    exit_code = 3


class HoldBlockedError(DataLifecycleError):
    default_status = 409
    default_code = "preservation_hold_active"
