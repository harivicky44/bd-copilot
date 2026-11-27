"""Shared pagination helpers for workspace-scoped CRM collections."""

from __future__ import annotations

import math
from typing import Any, Sequence

from fastapi import HTTPException, Response


DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
LEGACY_PAGE_CAP = 500


def normalize_page(page: int | None, page_size: int | None) -> tuple[int, int]:
    resolved_page = 1 if page is None else page
    resolved_size = DEFAULT_PAGE_SIZE if page_size is None else page_size
    if resolved_page < 1:
        raise HTTPException(status_code=422, detail="page must be at least 1.")
    if resolved_size < 1 or resolved_size > MAX_PAGE_SIZE:
        raise HTTPException(
            status_code=422,
            detail=f"page_size must be between 1 and {MAX_PAGE_SIZE}.",
        )
    return resolved_page, resolved_size


def paginated_response(
    items: Sequence[Any],
    total: int,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    total_pages = math.ceil(total / page_size) if total else 0
    return {
        "items": list(items),
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def set_pagination_headers(
    response: Response,
    total: int,
    page: int,
    page_size: int,
) -> None:
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page"] = str(page)
    response.headers["X-Page-Size"] = str(page_size)
    response.headers["X-Total-Pages"] = str(math.ceil(total / page_size) if total else 0)


def set_legacy_cap_headers(response: Response, total: int, returned: int) -> None:
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Legacy-Capped"] = str(total > returned).lower()
    response.headers["X-Page"] = "1"
    response.headers["X-Page-Size"] = str(returned)
    response.headers["X-Total-Pages"] = str(1 if total else 0)


def tie_breaker_order(id_column: Any, direction: str) -> Any:
    """Match the id tiebreaker to the primary sort so indexes stay ordered."""
    return id_column.asc() if direction == "asc" else id_column.desc()


def is_paginated_request(page: int | None, page_size: int | None) -> bool:
    return page is not None or page_size is not None
