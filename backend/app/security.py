"""Configurable request-security middleware.

This module keeps security policy close to the application without requiring a
specific reverse proxy vendor. Trusted hosts and trusted proxy addresses are
explicit configuration, not implicit trust in ``X-Forwarded-*`` headers.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.app.config import settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_FORWARDED_HEADERS = (
    "x-forwarded-for",
    "x-forwarded-proto",
    "x-forwarded-host",
    "x-forwarded-port",
    "forwarded",
)


def _trusted_proxy(peer_host: str) -> bool:
    if not settings.trusted_proxy_ip_list:
        return False
    try:
        peer = ipaddress.ip_address(peer_host)
    except ValueError:
        return False
    for entry in settings.trusted_proxy_ip_list:
        try:
            if peer in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def _origin_allowed(request: Request, origin: str) -> bool:
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    normalized = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    if normalized in {item.lower().rstrip("/") for item in settings.cors_origin_list}:
        return True
    request_origin = f"{request.url.scheme.lower()}://{request.url.netloc.lower()}"
    return normalized == request_origin


class ProxyHeaderGuardMiddleware(BaseHTTPMiddleware):
    """Accept forwarded headers only from an explicitly trusted proxy peer.

    The application launcher disables Uvicorn's own proxy-header rewriting so
    this middleware can make a single, auditable trust decision. The first
    ``X-Forwarded-For`` address is used as the client address only after the
    direct peer has been verified.
    """

    async def dispatch(self, request: Request, call_next):
        forwarded = any(name in request.headers for name in _FORWARDED_HEADERS)
        if forwarded:
            peer_host = request.client.host if request.client else ""
            if not _trusted_proxy(peer_host):
                return JSONResponse(
                    status_code=400,
                    content={
                        "detail": {
                            "code": "untrusted_forwarded_header",
                            "message": "Forwarded headers are not accepted from this peer.",
                        }
                    },
                )
            xff = request.headers.get("x-forwarded-for", "")
            first = xff.split(",")[0].strip() if xff else ""
            if first:
                try:
                    ipaddress.ip_address(first)
                except ValueError:
                    return JSONResponse(
                        status_code=400,
                        content={
                            "detail": {
                                "code": "invalid_forwarded_header",
                                "message": "The forwarded client address is invalid.",
                            }
                        },
                    )
                request.scope["client"] = (first, 0)
            proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
            if proto in {"http", "https"}:
                request.scope["scheme"] = proto
        return await call_next(request)


class OriginGuardMiddleware(BaseHTTPMiddleware):
    """Reject cross-origin unsafe requests that carry a disallowed Origin."""

    async def dispatch(self, request: Request, call_next):
        if request.method.upper() in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin and not _origin_allowed(request, origin):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": {
                            "code": "origin_not_allowed",
                            "message": "The request origin is not allowed.",
                        }
                    },
                )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if not settings.SECURITY_HEADERS_ENABLED:
            return response
        csp = settings.CSP_POLICY.strip()
        if settings.is_production and csp and "upgrade-insecure-requests" not in csp:
            csp = f"{csp}; upgrade-insecure-requests"
        if csp:
            response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", settings.REFERRER_POLICY)
        response.headers.setdefault("Permissions-Policy", settings.PERMISSIONS_POLICY)
        api_prefix = settings.API_V1_STR.rstrip("/") + "/"
        if request.url.path.startswith(api_prefix) or request.url.path == settings.API_V1_STR:
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.HSTS_ENABLED and (
            settings.is_production or request.url.scheme == "https"
        ):
            response.headers.setdefault(
                "Strict-Transport-Security",
                f"max-age={max(0, settings.HSTS_MAX_AGE_SECONDS)}",
            )
        return response
