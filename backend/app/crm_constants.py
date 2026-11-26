"""Shared validation vocabularies and small helpers for CRM data."""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse


LEAD_STAGES = frozenset(
    {
        "Connected",
        "In Conversation",
        "Follow-up",
        "Prospects",
        "Future Prospects",
        "Connection Pending",
        "DND",
        "No Benefit",
    }
)
# Existing seed data contains both "High" and "High Priority".
LEAD_PRIORITIES = frozenset({"High", "High Priority", "Medium", "Low"})
COMPANY_PRIORITIES = frozenset({"High", "Medium", "Low"})
COMPANY_RELATIONSHIP_STATUSES = frozenset(
    {"Active", "Prospect", "Nurturing", "Inactive", "Follow-up", "In Conversation"}
)
COMPANY_TARGET_TIERS = frozenset({"Tier 1", "Tier 2", "Tier 3"})

OPPORTUNITY_STAGES = frozenset(
    {"Discovery", "Qualification", "In Discussion", "Proposal Sent", "Pilot/Test", "Won", "Lost"}
)
OPPORTUNITY_STATUSES = frozenset({"Active", "Won", "Lost", "Paused"})
OPPORTUNITY_CONFIDENCES = frozenset({"High", "Medium", "Low"})

TASK_STATUSES = frozenset({"Pending", "In Progress", "Completed", "Cancelled"})
TASK_PRIORITIES = frozenset({"Urgent", "High", "Medium", "Low"})
TASK_TYPES = frozenset(
    {
        "Follow-up",
        "Overdue Follow-up",
        "Reply Awaiting Response",
        "Connection Request",
        "Meeting to Prepare",
        "Proposal Due",
        "Account Research",
        "Meeting",
        "Proposal",
        "General",
    }
)

ACTIVITY_TYPES = frozenset(
    {
        "Connection Request",
        "Connection Accepted",
        "LinkedIn Message",
        "LinkedIn Reply",
        "Email Sent",
        "Email Reply",
        "Meeting",
        "Proposal",
        "File Shared",
        "Follow-up",
        "Note",
        "Status Change",
    }
)
ACTIVITY_CHANNELS = frozenset({"LinkedIn", "Email", "Meeting", "Phone", "System"})

GOAL_UNITS = frozenset({"count", "USD", "percent"})
GOAL_PERIODS = frozenset({"Weekly", "Monthly", "Quarterly", "Annual"})

SIGNAL_TYPES = frozenset(
    {
        "Hiring",
        "New Campaign",
        "New Project",
        "Company News",
        "Leadership Post",
        "Expansion",
        "Partnership",
        "LinkedIn Activity",
    }
)


def clean_optional_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def is_http_url(value: Optional[str]) -> bool:
    if not value:
        return True
    parsed = urlparse(str(value))
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_email(value: Optional[str]) -> bool:
    if not value:
        return True
    text = str(value).strip()
    return "@" in text and not text.startswith("@") and not text.endswith("@")
