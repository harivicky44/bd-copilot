"""Phase 5B request security: hosts, proxies, origin and headers."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.responses import JSONResponse
from starlette.requests import Request

from backend.app.config import settings
from backend.app.security import (
    ProxyHeaderGuardMiddleware,
    _origin_allowed,
    _trusted_proxy,
)


def test_security_headers_are_applied(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in response.headers["Permissions-Policy"]
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "'unsafe-eval'" not in csp
    assert "frame-ancestors 'none'" in csp
    assert "https://fonts.googleapis.com" in csp
    assert "https://fonts.gstatic.com" in csp
    # Test requests use HTTP, so HSTS must not be sent for local development.
    assert "Strict-Transport-Security" not in response.headers


def test_unknown_host_is_rejected(client):
    response = client.get("/health", headers={"host": "evil.example"})
    assert response.status_code == 400
    assert "Invalid host header" in response.text


def test_forwarded_headers_are_rejected_from_untrusted_peers(client):
    response = client.get(
        "/health",
        headers={"X-Forwarded-For": "203.0.113.9"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "untrusted_forwarded_header"


def test_trusted_proxy_detection_matches_explicit_networks(monkeypatch):
    monkeypatch.setattr(
        settings, "TRUSTED_PROXY_IPS", "10.0.0.0/8,2001:db8::/32"
    )
    assert _trusted_proxy("10.1.2.3") is True
    assert _trusted_proxy("2001:db8::1") is True
    assert _trusted_proxy("192.0.2.10") is False
    assert _trusted_proxy("testclient") is False


def test_trusted_proxy_forwarded_headers_are_applied(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "10.0.0.0/8")
    middleware = ProxyHeaderGuardMiddleware(app=None)
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/health",
        "raw_path": b"/health",
        "query_string": b"",
        "headers": [
            (b"host", b"app.example.com"),
            (b"x-forwarded-proto", b"https"),
            (b"x-forwarded-for", b"203.0.113.9, 10.0.0.2"),
        ],
        "client": ("10.0.0.2", 43210),
        "server": ("app.example.com", 443),
    }
    captured = {}

    async def call_next(request):
        captured["scheme"] = request.scope["scheme"]
        captured["client"] = request.scope["client"][0]
        return JSONResponse({"ok": True})

    response = asyncio.run(middleware.dispatch(Request(scope), call_next))
    assert response.status_code == 200
    assert captured == {"scheme": "https", "client": "203.0.113.9"}


def test_origin_guard_rejects_cross_origin_unsafe_request(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "person@example.com", "password": "irrelevant"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "origin_not_allowed"


def test_origin_guard_allows_same_origin_unsafe_request(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "not-an-email", "password": "short"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code != 403


def test_origin_allowlist_is_exact():
    class _FakeRequest:
        url = type(
            "URL",
            (),
            {"scheme": "http", "netloc": "testserver"},
        )()

    assert _origin_allowed(_FakeRequest(), "http://localhost:8000") is True
    assert _origin_allowed(_FakeRequest(), "http://testserver") is True
    assert _origin_allowed(_FakeRequest(), "http://localhost:8000.evil.test") is False
    assert _origin_allowed(_FakeRequest(), "null") is False


def test_cors_preflight_allows_only_configured_origins(client):
    allowed = client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:8000"
    assert "x-csrf-token" in allowed.headers["access-control-allow-headers"].lower()

    denied = client.options(
        "/api/auth/login",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
