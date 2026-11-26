"""Shared Pydantic base model with UTC-aware JSON serialization."""

from __future__ import annotations

import datetime

from pydantic import BaseModel as PydanticBaseModel
from pydantic import field_serializer

from backend.app.time_utils import utc_iso


class APIModel(PydanticBaseModel):
    @field_serializer("*", when_used="json")
    def _serialize_datetime_fields(self, value):
        if isinstance(value, datetime.datetime):
            return utc_iso(value)
        return value
