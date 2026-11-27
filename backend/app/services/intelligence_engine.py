"""Backward-compatible wrapper around the Phase 2E intelligence service."""

from backend.app.services.intelligence_service import (
    get_intelligence_overview,
    get_priorities,
    process_natural_language_search,
)

__all__ = [
    "get_intelligence_overview",
    "get_priorities",
    "process_natural_language_search",
]
