"""Small, provider-neutral operational metrics.

Only aggregate request counts/latency and safe database queue counts are
exposed. There are deliberately no user/workspace labels, request bodies,
tokens or CRM values.
"""

from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.models import (
    AIUsageReservation,
    DataExport,
    EmailOutbox,
)


class _Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: dict[tuple[str, str], int] = defaultdict(int)
        self._duration_total = 0.0
        self._duration_count = 0

    def record_request(self, method: str, status_code: int, duration_ms: float) -> None:
        status_class = f"{max(1, int(status_code) // 100)}xx"
        with self._lock:
            self._requests[(str(method or "").upper()[:12], status_class)] += 1
            self._duration_total += max(0.0, float(duration_ms or 0.0))
            self._duration_count += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "requests": dict(self._requests),
                "duration_total_ms": self._duration_total,
                "duration_count": self._duration_count,
            }


metrics = _Metrics()


def _db_gauges(db: Session) -> dict[str, int]:
    gauges: dict[str, int] = {}
    email_statuses = {
        "pending",
        "processing",
        "sent",
        "retry_scheduled",
        "failed",
        "cancelled",
    }
    export_statuses = {"processing", "completed", "failed", "cancelled", "expired"}
    try:
        for status in sorted(email_statuses):
            gauges[f'bd_copilot_email_outbox{{status="{status}"}}'] = 0
        rows = (
            db.query(EmailOutbox.status, func.count(EmailOutbox.id))
            .group_by(EmailOutbox.status)
            .all()
        )
        for status, count in rows:
            gauges[f'bd_copilot_email_outbox{{status="{str(status)[:30]}"}}'] = int(count)
    except Exception:
        gauges["bd_copilot_email_outbox_unavailable"] = 1
    try:
        for status in sorted(export_statuses):
            gauges[f'bd_copilot_export_jobs{{status="{status}"}}'] = 0
        rows = (
            db.query(DataExport.status, func.count(DataExport.id))
            .group_by(DataExport.status)
            .all()
        )
        for status, count in rows:
            gauges[f'bd_copilot_export_jobs{{status="{str(status)[:30]}"}}'] = int(count)
    except Exception:
        gauges["bd_copilot_export_jobs_unavailable"] = 1
    try:
        rows = (
            db.query(AIUsageReservation.status, func.count(AIUsageReservation.id))
            .group_by(AIUsageReservation.status)
            .all()
        )
        for status, count in rows:
            gauges[f'bd_copilot_ai_reservations{{status="{str(status)[:30]}"}}'] = int(count)
    except Exception:
        gauges["bd_copilot_ai_reservations_unavailable"] = 1
    return gauges


def render_metrics(db: Session) -> str:
    snapshot = metrics.snapshot()
    lines = [
        "# HELP bd_copilot_http_requests_total Aggregate HTTP requests by method/status class.",
        "# TYPE bd_copilot_http_requests_total counter",
    ]
    for (method, status_class), count in sorted(snapshot["requests"].items()):
        lines.append(
            f'bd_copilot_http_requests_total{{method="{method}",status="{status_class}"}} {count}'
        )
    lines.extend(
        [
            "# HELP bd_copilot_http_request_duration_ms_sum Cumulative request duration.",
            "# TYPE bd_copilot_http_request_duration_ms_sum counter",
            f"bd_copilot_http_request_duration_ms_sum {snapshot['duration_total_ms']:.3f}",
            "bd_copilot_http_request_duration_ms_count "
            f"{snapshot['duration_count']}",
            "# Aggregate queue gauges (no tenant/user labels).",
        ]
    )
    for name, value in sorted(_db_gauges(db).items()):
        lines.append(f"{name} {value}")
    return "\n".join(lines) + "\n"
