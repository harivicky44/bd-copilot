"""Structured application logging and request correlation.

Logs intentionally contain only request metadata and safe error types. Request
bodies, query strings, authorization headers, cookies, prompts, provider
responses and CRM content are never emitted by this foundation.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from contextvars import ContextVar
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware

from backend.app.config import settings

request_id_context: ContextVar[str | None] = ContextVar(
    "request_id", default=None
)

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "code",
    "prompt",
    "body",
    "content",
    "crm",
    "linkedin",
    "oauth",
    "email",
    "phone",
    "profile",
    "note",
    "address",
)


def _redact_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def redact_for_log(value: Any, *, depth: int = 0) -> Any:
    """Return a log-safe copy of a mapping/list.

    This is intentionally conservative and is provided for future diagnostic
    code; current request logging never includes headers, bodies or metadata.
    """
    if depth >= 3:
        return "[truncated]"
    if isinstance(value, dict):
        return {
            str(key)[:80]: "[redacted]" if _redact_key(str(key)) else redact_for_log(item, depth=depth + 1)
            for key, item in list(value.items())[:50]
        }
    if isinstance(value, (list, tuple)):
        return [redact_for_log(item, depth=depth + 1) for item in list(value)[:20]]
    if isinstance(value, str):
        return value[:300]
    return value


class JsonLogFormatter(logging.Formatter):
    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or request_id_context.get()
        if request_id:
            payload["request_id"] = request_id
        for key in (
            "http_method",
            "path",
            "status_code",
            "duration_ms",
            "exception_type",
            "database",
            "environment",
        ):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging() -> None:
    """Configure the application logger once, without external services."""
    level_name = str(settings.LOG_LEVEL or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger = logging.getLogger("bd_copilot")
    logger.setLevel(level)
    logger.propagate = False
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    if settings.LOG_FORMAT == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s"
            )
        )
    logger.addHandler(handler)


def get_logger(name: str = "bd_copilot") -> logging.Logger:
    return logging.getLogger(name)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = uuid.uuid4().hex
        token = request_id_context.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception as exc:
            # Never log exception messages: they may contain request content.
            get_logger().error(
                "unhandled_request_exception",
                extra={
                    "request_id": request_id,
                    "http_method": request.method,
                    "path": request.url.path,
                    "exception_type": type(exc).__name__,
                },
            )
            raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            try:
                from backend.app.metrics import metrics

                metrics.record_request(request.method, status_code, duration_ms)
            except Exception:
                pass
            log_method = (
                get_logger().debug
                if request.url.path in {"/health", "/ready"}
                else get_logger().info
            )
            log_method(
                "request_completed",
                extra={
                    "request_id": request_id,
                    "http_method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_context.reset(token)
