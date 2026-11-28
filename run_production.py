"""Production-oriented ASGI launcher.

Use this only with an explicitly configured ``ENVIRONMENT=production`` value.
The local development launcher remains ``run.py``.
"""

from __future__ import annotations

import sys

import uvicorn

from backend.app.config import settings


def main() -> int:
    if not settings.is_production:
        print(
            "run_production.py requires ENVIRONMENT=production. "
            "Use run.py for local development.",
            file=sys.stderr,
        )
        return 2
    if settings.database_is_sqlite and settings.WEB_CONCURRENCY != 1:
        print(
            "SQLite production deployments must use WEB_CONCURRENCY=1.",
            file=sys.stderr,
        )
        return 2
    uvicorn.run(
        "backend.app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        workers=max(1, settings.WEB_CONCURRENCY),
        reload=False,
        # Forwarded headers are handled by the application middleware only
        # after the direct peer is checked against TRUSTED_PROXY_IPS.
        proxy_headers=False,
        access_log=False,
        server_header=False,
        log_config=None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
