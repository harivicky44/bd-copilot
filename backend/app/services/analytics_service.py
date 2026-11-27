"""Shared Phase 2E analytics, goals and opportunity-history calculations.

The functions in this module are the single implementation of the metric
semantics documented in ``docs/PHASE_2E_METRIC_MATRIX.md``. They intentionally
avoid duplicated dashboard/report logic and never read ``Goal.current_value``
as calculated progress.
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from backend.app.crm_constants import (
    GOAL_CURRENCY_METRICS,
    canonical_goal_metric,
)
from backend.app.models.models import (
    Activity,
    Company,
    Goal,
    Lead,
    Opportunity,
    OpportunityHistory,
    Task,
    utcnow,
)
from backend.app.services.provenance_service import (
    get_provenance,
    get_provenance_many,
)
from backend.app.services.workspace_scope import exclude_archived_parents
from backend.app.time_utils import (
    ensure_utc,
    local_date_range_to_naive_utc,
    parse_iana_timezone,
    utc_iso,
)

UTC = datetime.timezone.utc
OUTBOUND_TYPES = {"Connection Request", "LinkedIn Message", "Email Sent"}
REPLY_TYPES = {"LinkedIn Reply", "Email Reply"}
QUALIFYING_STAGES = {
    "Discovery",
    "Qualification",
    "In Discussion",
    "Proposal Sent",
    "Pilot/Test",
    "Won",
    "Lost",
}
CURRENCIES = {"USD", "GBP", "EUR", "CAD", "AUD", "AED", "INR", "JPY", "NZD", "SGD"}
PERIOD_KEYS = {
    "today",
    "this_week",
    "this_month",
    "last_month",
    "this_quarter",
    "this_year",
    "custom",
}


@dataclass(frozen=True)
class PeriodInfo:
    key: str
    label: str
    start_date: datetime.date
    end_date: datetime.date
    start_utc: datetime.datetime
    end_utc: datetime.datetime
    timezone: str = "UTC"


def _period_label(
    start_date: datetime.date,
    end_date: datetime.date,
    timezone_name: str,
) -> str:
    if start_date == end_date:
        return f"{start_date.isoformat()} ({timezone_name})"
    return f"{start_date.isoformat()} to {end_date.isoformat()} ({timezone_name})"


def _normalized_period_key(period: str | None) -> str:
    value = (period or "This Month").strip().lower().replace(" ", "_")
    if value == "last_month":
        return "last_month"
    if value in PERIOD_KEYS:
        return value
    raise ValueError(
        "Unsupported period. Use Today, This Week, This Month, Last Month, "
        "This Quarter, This Year or Custom."
    )


def resolve_period(
    period: str | None,
    timezone_name: str,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    now: datetime.datetime | None = None,
) -> PeriodInfo:
    """Resolve a preset/custom period into local dates and exclusive UTC bounds."""
    tz = parse_iana_timezone(timezone_name)
    current = ensure_utc(now) if now is not None else datetime.datetime.now(UTC)
    local_today = current.astimezone(tz).date()
    key = _normalized_period_key(period)

    if start_date is not None or end_date is not None:
        if start_date is None or end_date is None:
            raise ValueError("Both custom start_date and end_date are required.")
        key = "custom"
        start_local = start_date
        end_local = end_date
    elif key == "custom":
        raise ValueError("Both custom start_date and end_date are required.")
    elif key == "today":
        start_local = end_local = local_today
    elif key == "this_week":
        start_local = local_today - datetime.timedelta(days=local_today.weekday())
        end_local = local_today
    elif key == "this_month":
        start_local = local_today.replace(day=1)
        end_local = local_today
    elif key == "last_month":
        previous_month_end = local_today.replace(day=1) - datetime.timedelta(days=1)
        start_local = previous_month_end.replace(day=1)
        end_local = previous_month_end
    elif key == "this_quarter":
        quarter_month = ((local_today.month - 1) // 3) * 3 + 1
        start_local = local_today.replace(month=quarter_month, day=1)
        end_local = local_today
    elif key == "this_year":
        start_local = local_today.replace(month=1, day=1)
        end_local = local_today
    else:  # Defensive: every supported key is handled above.
        raise ValueError("Unsupported period.")

    if end_local < start_local:
        raise ValueError("end_date must be on or after start_date.")

    start_utc, end_utc = local_date_range_to_naive_utc(
        start_local,
        end_local,
        timezone_name,
    )
    return PeriodInfo(
        key,
        _period_label(start_local, end_local, timezone_name),
        start_local,
        end_local,
        start_utc,
        end_utc,
        timezone_name,
    )


def goal_period_info(
    goal: Goal,
    timezone_name: str,
    now: datetime.datetime | None = None,
) -> PeriodInfo | None:
    """Return the goal's own current period, or None for an invalid custom goal."""
    tz = parse_iana_timezone(timezone_name)
    current = ensure_utc(now) if now is not None else datetime.datetime.now(UTC)
    local_today = current.astimezone(tz).date()
    period_name = (goal.period or "").strip()

    if period_name == "Custom":
        if goal.start_date is None or goal.end_date is None:
            return None
        # Stored custom bounds are user-entered dates; do not shift them through
        # a timezone conversion. The date portion is the intended local date.
        start_local = goal.start_date.date()
        end_local = goal.end_date.date()
        if end_local < start_local:
            return None
        start_utc, end_utc = local_date_range_to_naive_utc(
            start_local,
            end_local,
            timezone_name,
        )
        return PeriodInfo(
            "custom",
            _period_label(start_local, end_local, timezone_name),
            start_local,
            end_local,
            start_utc,
            end_utc,
            timezone_name,
        )

    if period_name == "Weekly":
        start_local = local_today - datetime.timedelta(days=local_today.weekday())
        end_local = local_today
        key = "this_week"
    elif period_name == "Monthly":
        start_local = local_today.replace(day=1)
        end_local = local_today
        key = "this_month"
    elif period_name == "Quarterly":
        quarter_month = ((local_today.month - 1) // 3) * 3 + 1
        start_local = local_today.replace(month=quarter_month, day=1)
        end_local = local_today
        key = "this_quarter"
    elif period_name == "Annual":
        start_local = local_today.replace(month=1, day=1)
        end_local = local_today
        key = "this_year"
    else:
        return None

    start_utc, end_utc = local_date_range_to_naive_utc(
        start_local,
        end_local,
        timezone_name,
    )
    return PeriodInfo(
        key,
        _period_label(start_local, end_local, timezone_name),
        start_local,
        end_local,
        start_utc,
        end_utc,
        timezone_name,
    )


def _actual(
    value: float | int | None,
    source: str,
    *,
    available: bool = True,
    note: str | None = None,
) -> dict:
    return {
        "actual": value,
        "source": source,
        "available": available,
        "note": note,
    }


def _ratio(numerator: int, denominator: int, source: str) -> dict:
    if denominator == 0:
        return _actual(
            None,
            source,
            available=False,
            note="No denominator available for this conversion.",
        )
    return _actual(round((numerator / denominator) * 100.0, 1), source)


def _sum_by_currency(rows: list[tuple[float | None, str | None]]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for value, currency in rows:
        if value is None or not currency or currency not in CURRENCIES:
            continue
        totals[currency] = round(totals.get(currency, 0.0) + float(value), 2)
    return totals


def _count_missing_currency(rows: list[tuple[float | None, str | None]]) -> int:
    return len([value for value, currency in rows if value is not None and not currency])


def load_opportunity_activity_map(
    db: Session,
    workspace_id: int,
) -> dict[int, datetime.datetime]:
    rows = (
        db.query(
            Activity.opportunity_id,
            func.max(Activity.activity_date).label("last_activity_at"),
        )
        .filter(
            Activity.workspace_id == workspace_id,
            Activity.opportunity_id.is_not(None),
            Activity.deleted_at.is_(None),
        )
        .group_by(Activity.opportunity_id)
        .all()
    )
    return {opportunity_id: value for opportunity_id, value in rows if value}


def _history_quality(
    opportunities: list[Opportunity],
    history: list[OpportunityHistory],
) -> dict:
    by_opportunity: dict[int, list[OpportunityHistory]] = defaultdict(list)
    for event in history:
        by_opportunity[event.opportunity_id].append(event)

    without_history = [
        opportunity
        for opportunity in opportunities
        if opportunity.id not in by_opportunity
    ]
    legacy_count = len(
        [event for event in history if event.event_type == "legacy_snapshot"]
    )
    return {
        "history_incomplete": bool(legacy_count or without_history),
        "legacy_snapshot_count": legacy_count,
        "opportunities_without_history": len(without_history),
        "transition_event_count": len(
            [event for event in history if event.event_type != "legacy_snapshot"]
        ),
        "history_note": (
            "Some opportunities only have legacy snapshots or no recorded transition "
            "history. No stage or outcome transition is inferred for them."
            if legacy_count or without_history
            else "Every opportunity has recorded transition history."
        ),
    }


def _stage_analytics(
    opportunities: list[Opportunity],
    history: list[OpportunityHistory],
    period_history: list[OpportunityHistory],
) -> dict:
    stage_entries: dict[str, int] = defaultdict(int)
    for event in period_history:
        if event.to_stage and event.event_type != "legacy_snapshot":
            stage_entries[event.to_stage] += 1

    by_opportunity: dict[int, list[OpportunityHistory]] = defaultdict(list)
    for event in history:
        if event.occurred_at is not None:
            by_opportunity[event.opportunity_id].append(event)

    durations: dict[str, list[float]] = defaultdict(list)
    for events in by_opportunity.values():
        events.sort(key=lambda event: (event.occurred_at, event.id))
        for previous, following in zip(events, events[1:]):
            if previous.event_type == "legacy_snapshot" or following.event_type == "legacy_snapshot":
                continue
            if previous.to_stage != following.from_stage or not previous.to_stage:
                continue
            delta = (following.occurred_at - previous.occurred_at).total_seconds()
            if delta > 0:
                durations[previous.to_stage].append(delta)

    average_time_in_stage = {
        stage: round(sum(values) / len(values), 2)
        for stage, values in durations.items()
        if values
    }

    close_durations = []
    for event in period_history:
        if event.event_type != "outcome" or not event.occurred_at:
            continue
        created_at = event.opportunity.created_at if event.opportunity else None
        if created_at is None:
            continue
        delta = (event.occurred_at - created_at).total_seconds()
        if delta > 0:
            close_durations.append(delta)
    average_time_to_close = (
        round(sum(close_durations) / len(close_durations), 2)
        if close_durations
        else None
    )

    return {
        "stage_entries": dict(stage_entries),
        "average_time_in_stage_seconds": average_time_in_stage,
        "average_time_to_close_seconds": average_time_to_close,
        **_history_quality(opportunities, history),
    }


def _first_won_by_company(
    history: list[OpportunityHistory],
) -> dict[int, OpportunityHistory]:
    first_won: dict[int, OpportunityHistory] = {}
    for event in history:
        if (
            event.event_type != "outcome"
            or event.to_status != "Won"
            or event.occurred_at is None
            or event.opportunity is None
        ):
            continue
        company_id = event.opportunity.company_id
        previous = first_won.get(company_id)
        if previous is None or event.occurred_at < previous.occurred_at:
            first_won[company_id] = event
    return first_won


def calculate_analytics(
    db: Session,
    workspace_id: int,
    period: PeriodInfo,
    *,
    owner_id: int | None = None,
) -> dict[str, Any]:
    """Calculate all supported metrics once for a workspace and period."""
    now = utcnow()

    lead_query = (
        db.query(Lead)
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            Lead.created_at >= period.start_utc,
            Lead.created_at < period.end_utc,
        )
    )
    if owner_id is not None:
        lead_query = lead_query.filter(Lead.owner_id == owner_id)
    new_leads = lead_query.all()

    workspace_history = (
        db.query(OpportunityHistory)
        .join(Opportunity, OpportunityHistory.opportunity_id == Opportunity.id)
        .join(Company, Opportunity.company_id == Company.id)
        .outerjoin(Lead, Opportunity.lead_id == Lead.id)
        .options(joinedload(OpportunityHistory.opportunity))
        .filter(
            OpportunityHistory.workspace_id == workspace_id,
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
        .order_by(
            OpportunityHistory.occurred_at.asc(),
            OpportunityHistory.id.asc(),
        )
        .all()
    )
    history = (
        workspace_history
        if owner_id is None
        else [
            event
            for event in workspace_history
            if event.opportunity is not None and event.opportunity.owner_id == owner_id
        ]
    )
    period_history = [
        event
        for event in history
        if event.occurred_at is not None
        and period.start_utc <= event.occurred_at < period.end_utc
    ]

    activity_query = (
        db.query(Activity)
        .join(Company, Activity.company_id == Company.id)
        .outerjoin(Lead, Activity.lead_id == Lead.id)
        .filter(
            Activity.workspace_id == workspace_id,
            Activity.activity_date >= period.start_utc,
            Activity.activity_date < period.end_utc,
            Activity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            or_(Activity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
    )
    if owner_id is not None:
        activity_query = activity_query.filter(Activity.created_by_user_id == owner_id)
    activities = activity_query.all()

    task_query = exclude_archived_parents(
        db.query(Task).filter(
            Task.workspace_id == workspace_id,
            Task.deleted_at.is_(None),
        ),
        Task,
    )
    if owner_id is not None:
        task_query = task_query.filter(Task.owner_id == owner_id)
    tasks = task_query.all()

    opportunities_query = (
        db.query(Opportunity)
        .join(Company, Opportunity.company_id == Company.id)
        .outerjoin(Lead, Opportunity.lead_id == Lead.id)
        .filter(
            Opportunity.workspace_id == workspace_id,
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
    )
    if owner_id is not None:
        opportunities_query = opportunities_query.filter(Opportunity.owner_id == owner_id)
    opportunities = opportunities_query.all()
    active_opportunities = [opp for opp in opportunities if opp.status == "Active"]

    new_lead_ids = {lead.id for lead in new_leads}
    contacted_lead_ids = {
        activity.lead_id
        for activity in activities
        if activity.activity_type in OUTBOUND_TYPES and activity.lead_id is not None
    }
    outreach_ids = {
        activity.id for activity in activities if activity.activity_type in OUTBOUND_TYPES
    }
    reply_ids = {
        activity.id for activity in activities if activity.activity_type in REPLY_TYPES
    }
    meeting_ids = {
        activity.id for activity in activities if activity.activity_type == "Meeting"
    }
    meeting_lead_ids = {
        activity.lead_id
        for activity in activities
        if activity.activity_type == "Meeting" and activity.lead_id is not None
    }
    reply_lead_ids = {
        activity.lead_id
        for activity in activities
        if activity.activity_type in REPLY_TYPES and activity.lead_id is not None
    }

    proposal_events = [
        event
        for event in period_history
        if event.to_stage == "Proposal Sent" and event.event_type != "legacy_snapshot"
    ]
    proposal_lead_ids = {
        event.opportunity.lead_id
        for event in proposal_events
        if event.opportunity and event.opportunity.lead_id is not None
    }
    test_events = [
        event
        for event in period_history
        if event.to_stage == "Pilot/Test" and event.event_type != "legacy_snapshot"
    ]
    qualifying_lead_ids = {
        event.opportunity.lead_id
        for event in period_history
        if event.to_stage in QUALIFYING_STAGES
        and event.event_type != "legacy_snapshot"
        and event.opportunity
        and event.opportunity.lead_id is not None
    }

    won_events = [
        event
        for event in period_history
        if event.event_type == "outcome" and event.to_status == "Won"
    ]
    lost_events = [
        event
        for event in period_history
        if event.event_type == "outcome" and event.to_status == "Lost"
    ]
    won_lead_ids = {
        event.opportunity.lead_id
        for event in won_events
        if event.opportunity and event.opportunity.lead_id is not None
    }
    all_first_won = _first_won_by_company(workspace_history)
    new_client_ids = {
        company_id
        for company_id, event in all_first_won.items()
        if event.occurred_at is not None
        and period.start_utc <= event.occurred_at < period.end_utc
        and (
            owner_id is None
            or (event.opportunity is not None and event.opportunity.owner_id == owner_id)
        )
    }

    follow_completed = {
        task.id
        for task in tasks
        if task.completed_at is not None
        and period.start_utc <= task.completed_at < period.end_utc
        and "follow" in (task.task_type or "").lower()
    }
    follow_due = {
        task.id
        for task in tasks
        if task.due_date is not None
        and period.start_utc <= task.due_date < period.end_utc
        and "follow" in (task.task_type or "").lower()
    }

    won_rows = [
        (event.opportunity.estimated_value, event.opportunity.currency)
        for event in won_events
        if event.opportunity is not None
    ]
    won_by_currency = _sum_by_currency(won_rows)
    active_rows = [(opp.estimated_value, opp.currency) for opp in active_opportunities]
    pipeline_by_currency = _sum_by_currency(active_rows)
    weighted_by_currency = {
        currency: round(
            sum(
                (opp.estimated_value or 0.0) * (opp.probability or 0) / 100.0
                for opp in active_opportunities
                if opp.estimated_value is not None
                and opp.probability is not None
                and opp.currency == currency
            ),
            2,
        )
        for currency in {opp.currency for opp in active_opportunities if opp.currency}
    }
    weighted_missing_probability = len(
        [
            opp
            for opp in active_opportunities
            if opp.estimated_value is not None and opp.probability is None
        ]
    )

    overdue_opportunities = [
        opp
        for opp in active_opportunities
        if opp.expected_close_date is not None and opp.expected_close_date < now
    ]
    upcoming_close = [
        opp
        for opp in active_opportunities
        if opp.expected_close_date is not None
        and now <= opp.expected_close_date <= now + datetime.timedelta(days=14)
    ]
    last_activity_map = load_opportunity_activity_map(db, workspace_id)
    inactive_cutoff = now - datetime.timedelta(days=30)
    inactive_opportunities = [
        opp
        for opp in active_opportunities
        if last_activity_map.get(opp.id, inactive_cutoff) < inactive_cutoff
    ]

    missing_data = []
    for opp in active_opportunities:
        missing = []
        if opp.estimated_value is None:
            missing.append("estimated_value")
        if opp.currency is None and opp.estimated_value is not None:
            missing.append("currency")
        if opp.expected_close_date is None:
            missing.append("expected_close_date")
        if missing:
            missing_data.append(
                {"id": opp.id, "title": opp.title, "missing_fields": missing}
            )

    stage_analytics = _stage_analytics(opportunities, history, period_history)
    outcome_reasons: dict[str, int] = defaultdict(int)
    for event in won_events + lost_events:
        if event.outcome_reason:
            outcome_reasons[event.outcome_reason] += 1
    outcome_reason_items = [
        {"reason": reason, "count": count}
        for reason, count in sorted(
            outcome_reasons.items(),
            key=lambda item: item[1],
            reverse=True,
        )[:5]
    ]

    metrics = {
        "new_leads": _actual(len(new_lead_ids), "Lead.created_at"),
        "qualified_leads": _actual(
            len(qualifying_lead_ids),
            "OpportunityHistory.occurred_at (qualifying stages)",
        ),
        "contacted_leads": _actual(
            len(contacted_lead_ids),
            "Distinct leads with outbound activity",
        ),
        "outreach_activities": _actual(
            len(outreach_ids),
            "Outbound Activity.activity_date",
        ),
        "replies": _actual(len(reply_ids), "Reply Activity.activity_date"),
        "intro_meetings": _actual(len(meeting_ids), "Meeting Activity.activity_date"),
        "proposals": _actual(len(proposal_events), "Proposal Sent stage history"),
        "test_projects": _actual(len(test_events), "Pilot/Test stage history"),
        "won_opportunities": _actual(len(won_events), "Won outcome history"),
        "lost_opportunities": _actual(len(lost_events), "Lost outcome history"),
        "new_clients": _actual(
            len(new_client_ids),
            "First Won outcome by company across all history",
        ),
        "follow_up_completed": _actual(
            len(follow_completed),
            "Follow-up Task.completed_at",
        ),
        "follow_up_completion_rate": _ratio(
            len(follow_completed),
            len(follow_due),
            "Completed / due follow-up tasks",
        ),
        "reply_rate": _ratio(
            len(reply_lead_ids),
            len(contacted_lead_ids),
            "Reply leads / contacted leads",
        ),
        "lead_to_qualified": _ratio(
            len(qualifying_lead_ids),
            len(new_lead_ids),
            "Qualified / new leads",
        ),
        "qualified_to_meeting": _ratio(
            len(meeting_lead_ids),
            len(qualifying_lead_ids),
            "Meeting / qualified leads",
        ),
        "meeting_to_proposal": _ratio(
            len(proposal_lead_ids),
            len(meeting_lead_ids),
            "Proposal / meeting leads",
        ),
        "proposal_to_won": _ratio(
            len(won_lead_ids),
            len(proposal_lead_ids),
            "Won / proposal leads",
        ),
        "overdue_opportunities": _actual(
            len(overdue_opportunities),
            "Active Opportunity.expected_close_date < now",
        ),
        "upcoming_close_opportunities": _actual(
            len(upcoming_close),
            "Active opportunities closing within 14 days",
        ),
        "inactive_opportunities": _actual(
            len(inactive_opportunities),
            "Active opportunities inactive for 30+ days",
        ),
        "average_time_to_close_seconds": _actual(
            stage_analytics["average_time_to_close_seconds"],
            "Opportunity.created_at to outcome timestamp",
            available=stage_analytics["average_time_to_close_seconds"] is not None,
            note=(
                None
                if stage_analytics["average_time_to_close_seconds"] is not None
                else "No completed outcomes in this period."
            ),
        ),
    }

    return {
        "period": {
            "key": period.key,
            "label": period.label,
            "timezone": period.timezone,
            "start_date": period.start_date.isoformat(),
            "end_date": period.end_date.isoformat(),
            "start_utc": utc_iso(period.start_utc),
            "end_utc": utc_iso(period.end_utc),
        },
        "metrics": metrics,
        "currency_values": {
            "won_value": won_by_currency,
            "pipeline_value": pipeline_by_currency,
            "weighted_pipeline": weighted_by_currency,
            "weighted_pipeline_missing_probability": weighted_missing_probability,
            "active_value_missing_currency": _count_missing_currency(active_rows),
            "won_value_missing_currency": _count_missing_currency(won_rows),
            "pipeline_mixed_currency": len(pipeline_by_currency) > 1,
            "won_mixed_currency": len(won_by_currency) > 1,
            "snapshot_at": utc_iso(now),
            "note": (
                "Won opportunity value is not recognized revenue and is never "
                "converted or mixed across currencies."
            ),
        },
        "opportunity_analytics": {
            **stage_analytics,
            "outcome_reasons": outcome_reason_items,
            "missing_data": missing_data,
        },
        "history": period_history,
        "all_history": history,
        "activities": activities,
        "opportunities": opportunities,
        "tasks": tasks,
        "new_lead_records": new_leads,
        "new_client_ids": new_client_ids,
    }


def _metric_currency_source(metric_key: str) -> str:
    return {
        "won_value": "Won opportunity value by currency",
        "pipeline_value": "Active pipeline value by currency",
        "weighted_pipeline": "Weighted active pipeline by currency",
    }.get(metric_key, "Currency metric")


def goal_result(
    goal: Goal,
    analytics: dict[str, Any] | None,
    *,
    period_info: PeriodInfo | None = None,
    provenance: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Map a goal onto shared analytics without using legacy current_value as actual."""
    analytics = analytics or {}
    metrics = analytics.get("metrics", {})
    currencies = analytics.get("currency_values", {})
    provenance = provenance or {}
    metric_key = canonical_goal_metric(goal.goal_key)
    actual_value = None
    actual_currency = None
    available = False
    source = "Unsupported metric identifier"
    note = "Unsupported metric identifier."

    if metric_key is None:
        note = "Unsupported goal metric. Choose a metric with a documented CRM source."
    elif metric_key in GOAL_CURRENCY_METRICS:
        if goal.unit not in CURRENCIES:
            note = "Currency metrics require a supported currency unit."
        elif not analytics:
            note = "The goal period is incomplete or invalid, so no calculation was made."
        else:
            values = currencies.get(metric_key) or {}
            actual_value = values.get(goal.unit)
            actual_currency = goal.unit
            available = True
            source = _metric_currency_source(metric_key)
            if actual_value is None:
                actual_value = 0.0
                note = (
                    f"No recorded {goal.unit} amount for this metric; zero is a real "
                    "count, not an inferred exchange value."
                )
            else:
                note = None
    elif metric_key in metrics:
        result = metrics[metric_key]
        available = bool(result["available"])
        actual_value = result["actual"]
        source = result["source"]
        note = result["note"]
    else:
        note = "Metric is not available for this period."

    target_value = float(goal.target_value or 0.0)
    progress = None
    if available and target_value > 0 and actual_value is not None:
        progress = round((float(actual_value) / target_value) * 100.0, 1)
    is_complete = bool(
        available
        and target_value > 0
        and actual_value is not None
        and float(actual_value) >= target_value
    )
    if not goal.is_active:
        status = "archived"
    elif is_complete:
        status = "completed"
    else:
        status = "active"

    owner = getattr(goal, "owner", None)
    owner_user_id = getattr(goal, "owner_user_id", None)
    return {
        "id": goal.id,
        "version": getattr(goal, "version", 1),
        "goal_key": goal.goal_key,
        "metric_key": metric_key,
        "title": goal.title,
        "description": goal.description,
        "target_value": goal.target_value,
        "current_value": goal.current_value,
        "current_value_note": (
            "Legacy/manual value retained for context. It is never used as calculated "
            "progress."
        ),
        "actual_value": actual_value,
        "actual_currency": actual_currency,
        "actual_source": source,
        "actual_available": available,
        "actual_note": note,
        "progress_percentage": progress,
        "period": goal.period,
        "start_date": goal.start_date,
        "end_date": goal.end_date,
        "calculation_period": (
            {
                "key": period_info.key,
                "label": period_info.label,
                "start_date": period_info.start_date.isoformat(),
                "end_date": period_info.end_date.isoformat(),
                "start_utc": utc_iso(period_info.start_utc),
                "end_utc": utc_iso(period_info.end_utc),
            }
            if period_info is not None
            else None
        ),
        "unit": goal.unit,
        "owner_user_id": owner_user_id,
        "owner_name": owner.name if owner else None,
        "is_active": goal.is_active,
        "is_complete": is_complete,
        "status": status,
        "archived_at": getattr(goal, "archived_at", None),
        "current_value_source": provenance.get("current_value"),
        "provenance": provenance,
        "updated_at": goal.updated_at,
    }


def calculate_goal_result(
    db: Session,
    workspace_id: int,
    goal: Goal,
    timezone_name: str,
    *,
    now: datetime.datetime | None = None,
) -> dict[str, Any]:
    period_info = goal_period_info(goal, timezone_name, now)
    analytics = (
        calculate_analytics(db, workspace_id, period_info, owner_id=goal.owner_user_id)
        if period_info is not None
        else {}
    )
    provenance = get_provenance(
        db,
        workspace_id=workspace_id,
        entity_type="goal",
        entity_id=goal.id,
    )
    return goal_result(
        goal,
        analytics,
        period_info=period_info,
        provenance=provenance,
    )


def calculate_goal_results(
    db: Session,
    workspace_id: int,
    timezone_name: str,
    *,
    include_archived: bool = False,
    owner_id: int | None = None,
    viewer_user_id: int | None = None,
    can_view_all_individual: bool = False,
    workspace_only: bool = False,
    now: datetime.datetime | None = None,
) -> list[dict[str, Any]]:
    query = db.query(Goal).filter(Goal.workspace_id == workspace_id)
    if not include_archived:
        query = query.filter(Goal.is_active.is_(True))
    if owner_id is not None:
        query = query.filter(Goal.owner_user_id == owner_id)
    elif workspace_only:
        query = query.filter(Goal.owner_user_id.is_(None))
    elif not can_view_all_individual:
        query = query.filter(
            or_(
                Goal.owner_user_id.is_(None),
                Goal.owner_user_id == viewer_user_id,
            )
        )
    goals = query.order_by(Goal.is_active.desc(), Goal.id.asc()).all()
    provenance = get_provenance_many(
        db,
        workspace_id=workspace_id,
        entity_type="goal",
        entity_ids=[goal.id for goal in goals],
    )
    cache: dict[tuple, dict[str, Any]] = {}
    results = []
    for goal in goals:
        period_info = goal_period_info(goal, timezone_name, now)
        if period_info is None:
            results.append(
                goal_result(
                    goal,
                    {},
                    provenance=provenance.get(goal.id, {}),
                )
            )
            continue
        cache_key = (
            period_info.key,
            period_info.start_date,
            period_info.end_date,
            goal.owner_user_id,
        )
        if cache_key not in cache:
            cache[cache_key] = calculate_analytics(
                db,
                workspace_id,
                period_info,
                owner_id=goal.owner_user_id,
            )
        results.append(
            goal_result(
                goal,
                cache[cache_key],
                period_info=period_info,
                provenance=provenance.get(goal.id, {}),
            )
        )
    return results
