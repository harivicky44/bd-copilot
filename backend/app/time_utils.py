"""UTC storage/serialization and user-timezone date-boundary helpers.

The legacy database stores naive timestamps whose values are UTC. This module
attaches UTC on API serialization without shifting historical values.
"""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = datetime.timezone.utc


def ensure_utc(value: datetime.datetime | None) -> datetime.datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def utc_iso(value: datetime.datetime | None) -> str | None:
    aware = ensure_utc(value)
    if aware is None:
        return None
    return aware.isoformat().replace("+00:00", "Z")


def naive_utc(value: datetime.datetime | None) -> datetime.datetime | None:
    """Return the legacy-compatible naive UTC representation for DB storage."""
    aware = ensure_utc(value)
    return aware.replace(tzinfo=None) if aware is not None else None


def normalize_datetime_fields(
    data: dict,
    fields: tuple[str, ...] | list[str] | set[str],
) -> dict:
    """Normalize accepted aware datetimes to naive UTC before persistence."""
    for field in fields:
        if data.get(field) is not None:
            data[field] = naive_utc(data[field])
    return data


def parse_iana_timezone(name: str | None) -> ZoneInfo:
    if not name:
        raise ValueError("A timezone is required.")
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Timezone must be a valid IANA timezone name.") from exc


def local_date_range_to_utc(
    start_date: datetime.date,
    end_date: datetime.date,
    timezone_name: str,
) -> tuple[datetime.datetime, datetime.datetime]:
    """Convert inclusive local dates to an exclusive UTC datetime range.

    Returns aware UTC datetimes. Use ``naive_utc`` before querying the legacy
    SQLite columns.
    """
    if end_date < start_date:
        raise ValueError("End date must be on or after the start date.")
    tz = parse_iana_timezone(timezone_name)
    start_local = datetime.datetime.combine(start_date, datetime.time.min, tzinfo=tz)
    end_local = datetime.datetime.combine(
        end_date + datetime.timedelta(days=1), datetime.time.min, tzinfo=tz
    )
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def local_date_range_to_naive_utc(
    start_date: datetime.date,
    end_date: datetime.date,
    timezone_name: str,
) -> tuple[datetime.datetime, datetime.datetime]:
    start, end = local_date_range_to_utc(start_date, end_date, timezone_name)
    return naive_utc(start), naive_utc(end)
