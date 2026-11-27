"""Normalized AI provider errors.

Adapters translate vendor-specific errors into these types so route and UI code
never depends on a vendor SDK's exception hierarchy.
"""

from __future__ import annotations

from typing import Optional


class AIProviderError(Exception):
    code = "provider_error"
    retryable = False
    http_status = 502

    def __init__(
        self,
        message: str,
        *,
        provider_key: Optional[str] = None,
        retryable: Optional[bool] = None,
        http_status: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider_key = provider_key
        if retryable is not None:
            self.retryable = retryable
        if http_status is not None:
            self.http_status = http_status

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "provider_key": self.provider_key,
            "retryable": self.retryable,
            "http_status": self.http_status,
        }


class AIAuthenticationError(AIProviderError):
    code = "provider_authentication_failed"
    retryable = False
    http_status = 401


class AIPermissionDeniedError(AIProviderError):
    code = "provider_permission_denied"
    retryable = False
    http_status = 403


class AIRateLimitError(AIProviderError):
    code = "provider_rate_limited"
    retryable = True
    http_status = 429


class AIQuotaExceededError(AIProviderError):
    code = "provider_quota_exceeded"
    retryable = False
    http_status = 429


class AIBillingRestrictionError(AIProviderError):
    code = "provider_billing_restriction"
    retryable = False
    http_status = 402


class AITimeoutError(AIProviderError):
    code = "provider_timeout"
    retryable = True
    http_status = 504


class AIInvalidRequestError(AIProviderError):
    code = "provider_invalid_request"
    retryable = False
    http_status = 400


class AIModelUnavailableError(AIProviderError):
    code = "model_unavailable"
    retryable = False
    http_status = 404


class AIProviderMalformedResponseError(AIProviderError):
    code = "provider_malformed_response"
    retryable = False
    http_status = 502


class AIContextLengthError(AIProviderError):
    code = "provider_context_length_exceeded"
    retryable = False
    http_status = 400


class AIContentPolicyError(AIProviderError):
    code = "provider_content_policy"
    retryable = False
    http_status = 400


class AIProviderUnavailableError(AIProviderError):
    code = "provider_unavailable"
    retryable = True
    http_status = 503


class AIProviderAdapterNotImplementedError(AIProviderError):
    code = "provider_adapter_not_implemented"
    retryable = False
    http_status = 501


class AIVerificationUnavailableError(AIProviderError):
    code = "provider_verification_unavailable"
    retryable = False
    http_status = 501


class AIUnsupportedProviderError(AIProviderError):
    code = "unsupported_provider"
    retryable = False
    http_status = 422
