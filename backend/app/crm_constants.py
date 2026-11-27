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
OPPORTUNITY_STAGE_ORDER = {
    "Qualification": 0,
    "Discovery": 1,
    "In Discussion": 2,
    "Proposal Sent": 3,
    "Pilot/Test": 4,
    "Won": 5,
    "Lost": 5,
}
OPPORTUNITY_OUTCOME_STAGES = frozenset({"Won", "Lost"})
OPPORTUNITY_STATUSES = frozenset({"Active", "Won", "Lost", "Paused"})
OPPORTUNITY_OUTCOME_STATUSES = frozenset({"Won", "Lost"})
OPPORTUNITY_CONFIDENCES = frozenset({"High", "Medium", "Low"})
SUPPORTED_CURRENCIES = frozenset(
    {"USD", "GBP", "EUR", "CAD", "AUD", "AED", "INR", "JPY", "NZD", "SGD"}
)

TASK_STATUSES = frozenset({"Pending", "In Progress", "Completed", "Cancelled"})
TASK_STATUS_TRANSITIONS = {
    "Pending": frozenset({"In Progress", "Completed", "Cancelled"}),
    "In Progress": frozenset({"Pending", "Completed", "Cancelled"}),
    "Completed": frozenset({"Pending", "In Progress"}),
    "Cancelled": frozenset({"Pending", "In Progress"}),
}
TASK_PRIORITIES = frozenset({"Urgent", "High", "Medium", "Low"})
TASK_TYPES = frozenset(
    {
        "Follow-up",
        "Overdue Follow-up",
        "Reply Awaiting Response",
        "Replies Awaiting Response",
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
        "Call",
        "Proposal",
        "File Shared",
        "Follow-up",
        "Note",
        "Status Change",
        "Other",
    }
)
ACTIVITY_CHANNELS = frozenset({"LinkedIn", "Email", "Meeting", "Phone", "System"})

GOAL_UNITS = frozenset(
    {
        "count",
        "percent",
        "USD",
        "GBP",
        "EUR",
        "CAD",
        "AUD",
        "AED",
        "INR",
        "JPY",
        "NZD",
        "SGD",
    }
)
GOAL_PERIODS = frozenset({"Weekly", "Monthly", "Quarterly", "Annual", "Custom"})

# Every goal must map to a metric with a documented source in
# docs/PHASE_2E_METRIC_MATRIX.md. Legacy goal keys remain accepted and are
# resolved to their canonical metric without rewriting stored records.
GOAL_COUNT_METRICS = frozenset(
    {
        "new_leads",
        "qualified_leads",
        "contacted_leads",
        "outreach_activities",
        "replies",
        "intro_meetings",
        "proposals",
        "test_projects",
        "won_opportunities",
        "lost_opportunities",
        "new_clients",
        "follow_up_completed",
        "overdue_opportunities",
        "upcoming_close_opportunities",
        "inactive_opportunities",
    }
)
GOAL_PERCENT_METRICS = frozenset(
    {
        "follow_up_completion_rate",
        "reply_rate",
        "lead_to_qualified",
        "qualified_to_meeting",
        "meeting_to_proposal",
        "proposal_to_won",
    }
)
GOAL_CURRENCY_METRICS = frozenset(
    {"won_value", "pipeline_value", "weighted_pipeline"}
)
GOAL_METRIC_KEYS = frozenset(
    set(GOAL_COUNT_METRICS)
    | set(GOAL_PERCENT_METRICS)
    | set(GOAL_CURRENCY_METRICS)
)
GOAL_KEY_ALIASES = {
    "weekly_intro_calls": "intro_meetings",
    "intro_calls": "intro_meetings",
    "monthly_intro_calls": "intro_meetings",
    "monthly_test_projects": "test_projects",
    "pilot_projects": "test_projects",
    "monthly_new_clients": "new_clients",
    "monthly_revenue": "won_value",
    "revenue": "won_value",
    "won_revenue": "won_value",
    "pipeline": "pipeline_value",
    "outreach_target": "outreach_activities",
    "outreach": "outreach_activities",
    "reply_rate_target": "reply_rate",
    "response_rate": "reply_rate",
    "follow_up_rate": "follow_up_completion_rate",
}


def canonical_goal_metric(goal_key: Optional[str]) -> Optional[str]:
    key = (goal_key or "").strip()
    if key in GOAL_METRIC_KEYS:
        return key
    return GOAL_KEY_ALIASES.get(key)


def validate_goal_metric_unit(goal_key: Optional[str], unit: Optional[str]) -> None:
    canonical = canonical_goal_metric(goal_key)
    if canonical is None:
        raise ValueError("Unsupported goal metric. Choose a metric with a documented CRM source.")
    if canonical in GOAL_CURRENCY_METRICS:
        if unit not in SUPPORTED_CURRENCIES:
            raise ValueError("Currency metrics require a supported currency unit.")
    elif canonical in GOAL_PERCENT_METRICS:
        if unit != "percent":
            raise ValueError("Percentage metrics require the percent unit.")
    elif unit != "count":
        raise ValueError("Count metrics require the count unit.")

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


def normalize_currency(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip().upper()
    return cleaned or None


def is_valid_stage_transition(current: Optional[str], new: Optional[str]) -> bool:
    """Return whether a non-outcome stage change is permitted.

    Forward moves (including skips) and one-step backward corrections are
    accepted. Terminal Won/Lost stages are only reachable through the outcome
    endpoint, and closed opportunities cannot be moved again.
    """
    if new is None or new not in OPPORTUNITY_STAGES:
        return False
    if new in OPPORTUNITY_OUTCOME_STAGES:
        return False
    if current is None:
        return True
    if current in OPPORTUNITY_OUTCOME_STAGES:
        return False
    if current == new:
        return True
    current_order = OPPORTUNITY_STAGE_ORDER.get(current)
    new_order = OPPORTUNITY_STAGE_ORDER.get(new)
    if current_order is None or new_order is None:
        return False
    if new_order > current_order:
        return True
    return current_order - new_order == 1


def is_valid_task_status_transition(current: Optional[str], new: Optional[str]) -> bool:
    if new is None or new not in TASK_STATUSES:
        return False
    if current is None:
        return True
    if current == new:
        return True
    return new in TASK_STATUS_TRANSITIONS.get(current, frozenset())


def normalize_currency_pair(
    value: Optional[float],
    currency: Optional[str],
    *,
    require_currency_with_value: bool = True,
) -> tuple[Optional[float], Optional[str]]:
    normalized = normalize_currency(currency)
    if normalized is not None and normalized not in SUPPORTED_CURRENCIES:
        raise ValueError("Unsupported currency code.")
    if value is not None and value < 0:
        raise ValueError("Estimated value cannot be negative.")
    if require_currency_with_value and value is not None and normalized is None:
        raise ValueError("A currency is required when a deal value is entered.")
    if value is None and normalized is not None:
        raise ValueError("Clear the currency when clearing the deal value.")
    return value, normalized
