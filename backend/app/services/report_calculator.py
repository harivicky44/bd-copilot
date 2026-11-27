"""Workspace reports built exclusively from shared Phase 2E analytics.

The legacy response keys are retained for compatibility. Values are calculated
from CRM records; ``Goal.current_value`` is never used as progress.
"""

from __future__ import annotations

import calendar
import datetime
from collections import defaultdict

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.app.crm_constants import canonical_goal_metric
from backend.app.models.models import (
    Activity,
    Company,
    Lead,
    Opportunity,
    OpportunityHistory,
    utcnow,
)
from backend.app.services.analytics_service import (
    calculate_analytics,
    calculate_goal_results,
    resolve_period,
)
from backend.app.time_utils import (
    ensure_utc,
    local_date_range_to_naive_utc,
    parse_iana_timezone,
)

GOAL_PERIOD_TO_REPORT_KEY = {
    "Weekly": "this_week",
    "Monthly": "this_month",
    "Quarterly": "this_quarter",
    "Annual": "this_year",
}
REPORT_PERIOD_SOURCE = {
    "today": "today",
    "this_week": "this week",
    "this_month": "this month",
    "last_month": "last month",
    "this_quarter": "this quarter",
    "this_year": "this year",
    "custom": "the selected range",
}


def _aggregate_currency_values(
    values: list[tuple[float | None, str | None]],
) -> tuple[float | None, str | None, bool]:
    """Aggregate only a single known currency; never mix currencies silently."""
    by_currency: dict[str, float] = {}
    uncurrencied = 0.0
    counted = 0
    for value, currency in values:
        if value is None:
            continue
        counted += 1
        if currency:
            by_currency[currency] = by_currency.get(currency, 0.0) + float(value)
        else:
            uncurrencied += float(value)
    if counted == 0:
        return 0.0, None, False
    if uncurrencied:
        return None, None, True
    if len(by_currency) == 1:
        currency, total = next(iter(by_currency.items()))
        return round(total, 2), currency, False
    return None, None, True


def _pct(current: float | None, target: float | None) -> float | None:
    if current is None or target is None or target <= 0:
        return None
    return round((current / target) * 100.0, 1)


def _goal_for_metric(goals: list[dict], metric_key: str) -> dict | None:
    return next(
        (
            goal
            for goal in goals
            if goal.get("metric_key") == metric_key
            and goal.get("owner_user_id") is None
        ),
        None,
    )


def _goal_matches_report_period(goal: dict | None, report_key: str) -> bool:
    if goal is None:
        return False
    return GOAL_PERIOD_TO_REPORT_KEY.get(goal.get("period")) == report_key


def _goal_target(
    goals: list[dict],
    metric_key: str,
    report_key: str,
) -> tuple[float | None, dict | None]:
    goal = _goal_for_metric(goals, metric_key)
    if not _goal_matches_report_period(goal, report_key):
        return None, None
    return float(goal["target_value"]), goal


def _metric_actual(metrics: dict, key: str) -> float | int | None:
    metric = metrics.get(key) or {}
    if not metric.get("available", False):
        return None
    return metric.get("actual")


def _source(base: str, goal: dict | None) -> str:
    if goal is not None:
        return (
            f"{base}; target from the {goal.get('period', '').lower()} goal "
            f"'{goal.get('title', '')}'"
        )
    return f"{base}; no goal target matches this period"


def _month_ranges(
    timezone_name: str,
    months: int = 6,
    now: datetime.datetime | None = None,
) -> list[tuple[datetime.date, datetime.date, str]]:
    tz = parse_iana_timezone(timezone_name)
    current = ensure_utc(now) if now is not None else datetime.datetime.now(datetime.timezone.utc)
    local_today = current.astimezone(tz).date()
    cursor = local_today.replace(day=1)
    starts = []
    for _ in range(months):
        starts.append(cursor)
        cursor = (cursor - datetime.timedelta(days=1)).replace(day=1)
    starts.reverse()
    ranges = []
    for start in starts:
        if start.month == 12:
            next_month = start.replace(year=start.year + 1, month=1, day=1)
        else:
            next_month = start.replace(month=start.month + 1, day=1)
        ranges.append((start, next_month - datetime.timedelta(days=1), calendar.month_abbr[start.month]))
    return ranges


def _currency_note(currencies: dict) -> str:
    if currencies.get("won_mixed_currency"):
        return (
            "Won values are recorded in multiple currencies. They are shown by "
            "currency and never summed together."
        )
    if currencies.get("won_value_missing_currency"):
        return "Some won opportunities have a value without a currency and are excluded from totals."
    return "Won opportunity value is not recognized revenue."


def calculate_monthly_report(
    db: Session,
    workspace_id: int,
    period: str = "This Month",
    timezone_name: str = "UTC",
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    owner_id: int | None = None,
    is_demo: bool = False,
):
    period_info = resolve_period(period, timezone_name, start_date, end_date)
    analytics = calculate_analytics(db, workspace_id, period_info, owner_id=owner_id)
    metrics = analytics["metrics"]
    currencies = analytics["currency_values"]
    history = analytics["history"]
    activities = analytics["activities"]
    opportunities = analytics["opportunities"]
    tasks = analytics["tasks"]
    goals = calculate_goal_results(
        db,
        workspace_id,
        timezone_name,
        workspace_only=True,
    )

    current_leads = (
        db.query(Lead)
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
    in_conversation = len(
        [lead for lead in current_leads if lead.relationship_stage == "In Conversation"]
    )
    total_leads = len(current_leads)
    total_opportunities = len(opportunities)

    revenue_target, revenue_goal = _goal_target(goals, "won_value", period_info.key)
    revenue_currency = revenue_goal["unit"] if revenue_goal else None
    won_by_currency = currencies.get("won_value", {})
    revenue_current = None
    if revenue_currency:
        revenue_current = won_by_currency.get(revenue_currency, 0.0)
    elif len(won_by_currency) == 1:
        revenue_currency, revenue_current = next(iter(won_by_currency.items()))
    elif len(won_by_currency) > 1:
        revenue_current = None
    else:
        revenue_current = 0.0

    intro_target, intro_goal = _goal_target(goals, "intro_meetings", period_info.key)
    test_target, test_goal = _goal_target(goals, "test_projects", period_info.key)
    client_target, client_goal = _goal_target(goals, "new_clients", period_info.key)
    reply_target, reply_goal = _goal_target(goals, "reply_rate", period_info.key)

    intro_current = _metric_actual(metrics, "intro_meetings") or 0
    test_current = _metric_actual(metrics, "test_projects") or 0
    client_current = _metric_actual(metrics, "new_clients") or 0
    reply_current = _metric_actual(metrics, "reply_rate")

    month_overview = {
        "revenue_current": revenue_current,
        "revenue_target": revenue_target,
        "revenue_currency": revenue_currency,
        "revenue_percentage": _pct(revenue_current, revenue_target),
        "revenue_source": (
            f"Won opportunity value in {REPORT_PERIOD_SOURCE.get(period_info.key, 'the period')} "
            "(not recognized revenue)"
            + (
                f"; target from the {revenue_goal['period'].lower()} goal '{revenue_goal['title']}'"
                if revenue_goal
                else "; no goal target matches this period"
            )
        ),
        "intro_calls_current": intro_current,
        "intro_calls_target": intro_target,
        "intro_calls_percentage": _pct(intro_current, intro_target),
        "intro_calls_source": _source("Meeting activities", intro_goal),
        "pilot_projects_current": test_current,
        "pilot_projects_target": test_target,
        "pilot_projects_percentage": _pct(test_current, test_target),
        "pilot_projects_source": _source("Pilot/Test stage history", test_goal),
        "new_clients_current": client_current,
        "new_clients_target": client_target,
        "new_clients_percentage": _pct(client_current, client_target),
        "new_clients_source": _source("First Won outcome by company", client_goal),
        "reply_rate_current": reply_current,
        "reply_rate_target": reply_target,
        "reply_rate_percentage": _pct(reply_current, reply_target),
        "reply_rate_change": "No prior-period comparison calculated",
        "reply_rate_source": _source("Reply leads / contacted leads", reply_goal),
        "bd_health_score": None,
        "bd_health_label": "Not calculated",
        "health_source": (
            "Account health is not calculated in Phase 2E. Stored account scores "
            "are not averaged into a business health metric."
        ),
    }

    stage_counts = defaultdict(int)
    for opp in opportunities:
        stage_counts[opp.stage or "Not recorded"] += 1
    funnel = [
        {
            "stage_name": "Total Leads",
            "count": total_leads,
            "percentage": 100.0 if total_leads else 0.0,
        }
    ] + [
        {
            "stage_name": stage,
            "count": stage_counts.get(stage, 0),
            "percentage": (
                round((stage_counts.get(stage, 0) / total_opportunities) * 100, 1)
                if total_opportunities
                else 0.0
            ),
        }
        for stage in [
            "Discovery",
            "Qualification",
            "In Discussion",
            "Proposal Sent",
            "Pilot/Test",
            "Won",
            "Lost",
        ]
    ]

    linkedin_requests = len(
        [a for a in activities if a.activity_type == "Connection Request"]
    )
    linkedin_accepted = len(
        [a for a in activities if a.activity_type == "Connection Accepted"]
    )
    linkedin_replies = len([a for a in activities if a.activity_type == "LinkedIn Reply"])
    linkedin_meetings = len(
        [
            a
            for a in activities
            if a.activity_type == "Meeting" and (a.channel or "").lower() == "linkedin"
        ]
    )
    email_sent = len([a for a in activities if a.activity_type == "Email Sent"])
    email_replies = len([a for a in activities if a.activity_type == "Email Reply"])
    email_meetings = len(
        [
            a
            for a in activities
            if a.activity_type == "Meeting" and (a.channel or "").lower() == "email"
        ]
    )

    def percentage_string(numerator: int, denominator: int) -> str:
        if denominator == 0:
            return "N/A"
        return f"{round((numerator / denominator) * 100, 1)}%"

    engagement = {
        "linkedin": {
            "requests_sent": linkedin_requests,
            "accepted": linkedin_accepted,
            "accepted_pct": percentage_string(linkedin_accepted, linkedin_requests),
            "replies": linkedin_replies,
            "replies_pct": percentage_string(linkedin_replies, linkedin_requests),
            "meetings_booked": linkedin_meetings,
            "active_conversations": in_conversation,
        },
        "email": {
            "emails_sent": email_sent,
            "open_rate": "N/A",
            "replies": email_replies,
            "reply_rate": percentage_string(email_replies, email_sent),
            "meetings_generated": email_meetings,
        },
    }

    companies_by_id = {
        company.id: company
        for company in (
            db.query(Company)
            .filter(
                Company.workspace_id == workspace_id,
                Company.deleted_at.is_(None),
            )
            .all()
        )
    }
    region_stats = defaultdict(
        lambda: {"meetings": 0, "clients": set(), "values": []}
    )
    for activity in activities:
        if activity.activity_type != "Meeting":
            continue
        company = companies_by_id.get(activity.company_id)
        if company is not None:
            region_stats[company.country or "Unknown"]["meetings"] += 1
    for event in history:
        if (
            event.event_type != "outcome"
            or event.to_status != "Won"
            or event.opportunity is None
        ):
            continue
        company = companies_by_id.get(event.opportunity.company_id)
        if company is None:
            continue
        region = region_stats[company.country or "Unknown"]
        region["clients"].add(company.id)
        region["values"].append(
            (event.opportunity.estimated_value, event.opportunity.currency)
        )

    regions = []
    for region, values in region_stats.items():
        revenue, revenue_currency, mixed_currency = _aggregate_currency_values(
            values["values"]
        )
        regions.append(
            {
                "region": region,
                "meetings": values["meetings"],
                "clients": len(values["clients"]),
                "revenue": revenue,
                "currency": revenue_currency,
                "mixed_currency": mixed_currency,
            }
        )
    regions.sort(
        key=lambda item: (
            item["revenue"] if item["revenue"] is not None else -1,
            item["meetings"],
        ),
        reverse=True,
    )
    regions = regions[:5]

    period_opportunity_ids = {
        event.opportunity_id
        for event in history
        if event.opportunity_id is not None
        and event.event_type != "legacy_snapshot"
    }
    for opp in opportunities:
        created_at = opp.created_at
        if created_at is not None and period_info.start_utc <= created_at < period_info.end_utc:
            period_opportunity_ids.add(opp.id)
    won_opportunity_ids = {
        event.opportunity_id
        for event in history
        if event.event_type == "outcome"
        and event.to_status == "Won"
        and event.opportunity_id is not None
    }
    service_stats = defaultdict(lambda: {"opportunity_ids": set(), "won_ids": set()})
    for opp in opportunities:
        if opp.id in period_opportunity_ids:
            service_stats[opp.opportunity_type or "Unspecified"]["opportunity_ids"].add(opp.id)
    for opp in opportunities:
        if opp.id in won_opportunity_ids:
            service_stats[opp.opportunity_type or "Unspecified"]["won_ids"].add(opp.id)
    services = [
        {
            "service": service,
            "opportunities": len(values["opportunity_ids"]),
            "won": len(values["won_ids"]),
            "win_rate": (
                round((len(values["won_ids"]) / len(values["opportunity_ids"])) * 100, 1)
                if values["opportunity_ids"]
                else 0.0
            ),
        }
        for service, values in sorted(
            service_stats.items(),
            key=lambda item: (len(item[1]["won_ids"]), len(item[1]["opportunity_ids"])),
            reverse=True,
        )[:5]
        if values["opportunity_ids"]
    ]

    month_ranges = _month_ranges(timezone_name)
    trend_start_utc, _ = local_date_range_to_naive_utc(
        month_ranges[0][0],
        month_ranges[0][1],
        timezone_name,
    )
    _, trend_end_utc = local_date_range_to_naive_utc(
        month_ranges[-1][0],
        month_ranges[-1][1],
        timezone_name,
    )
    trend_history = (
        db.query(OpportunityHistory)
        .join(Opportunity, OpportunityHistory.opportunity_id == Opportunity.id)
        .join(Company, Opportunity.company_id == Company.id)
        .outerjoin(Lead, Opportunity.lead_id == Lead.id)
        .options(joinedload(OpportunityHistory.opportunity))
        .filter(
            OpportunityHistory.workspace_id == workspace_id,
            OpportunityHistory.occurred_at >= trend_start_utc,
            OpportunityHistory.occurred_at < trend_end_utc,
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
        .all()
    )
    all_won_history = (
        db.query(OpportunityHistory)
        .join(Opportunity, OpportunityHistory.opportunity_id == Opportunity.id)
        .join(Company, Opportunity.company_id == Company.id)
        .outerjoin(Lead, Opportunity.lead_id == Lead.id)
        .options(joinedload(OpportunityHistory.opportunity))
        .filter(
            OpportunityHistory.workspace_id == workspace_id,
            OpportunityHistory.event_type == "outcome",
            OpportunityHistory.to_status == "Won",
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
            or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
        .all()
    )
    first_won_by_company: dict[int, datetime.datetime] = {}
    for event in all_won_history:
        if event.occurred_at is None or event.opportunity is None:
            continue
        company_id = event.opportunity.company_id
        previous = first_won_by_company.get(company_id)
        if previous is None or event.occurred_at < previous:
            first_won_by_company[company_id] = event.occurred_at

    trend_activities = (
        db.query(Activity)
        .join(Company, Activity.company_id == Company.id)
        .filter(
            Activity.workspace_id == workspace_id,
            Activity.activity_date >= trend_start_utc,
            Activity.activity_date < trend_end_utc,
            Activity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )

    monthly_trend = []
    for month_start, month_end, label in month_ranges:
        start_utc, end_utc = local_date_range_to_naive_utc(
            month_start,
            month_end,
            timezone_name,
        )
        month_won = [
            event
            for event in trend_history
            if event.event_type == "outcome"
            and event.to_status == "Won"
            and event.occurred_at is not None
            and start_utc <= event.occurred_at < end_utc
            and event.opportunity is not None
        ]
        month_revenue, month_currency, month_mixed = _aggregate_currency_values(
            [
                (event.opportunity.estimated_value, event.opportunity.currency)
                for event in month_won
            ]
        )
        month_meetings = len(
            [
                activity
                for activity in trend_activities
                if activity.activity_type == "Meeting"
                and activity.activity_date is not None
                and start_utc <= activity.activity_date < end_utc
            ]
        )
        month_new_clients = len(
            [
                company_id
                for company_id, occurred_at in first_won_by_company.items()
                if start_utc <= occurred_at < end_utc
            ]
        )
        monthly_trend.append(
            {
                "month": label,
                "revenue": month_revenue,
                "currency": month_currency,
                "mixed_currency": month_mixed,
                "meetings": month_meetings,
                "new_clients": month_new_clients,
            }
        )

    outreach_target_goal = None
    outreach_target = 0
    for goal in goals:
        if (
            goal.get("metric_key") == "outreach_activities"
            and goal.get("owner_user_id") is None
            and _goal_matches_report_period(goal, period_info.key)
        ):
            outreach_target_goal = goal
            outreach_target = int(goal["target_value"] or 0)
            break
    completed_outreach = _metric_actual(metrics, "outreach_activities") or 0
    pending_follow_ups = [
        task
        for task in tasks
        if task.status == "Pending" and "follow" in (task.task_type or "").lower()
    ]
    overdue_follow_ups = [
        task
        for task in pending_follow_ups
        if task.due_date is not None and task.due_date < utcnow()
    ]
    new_connections = len(
        [a for a in activities if a.activity_type == "Connection Accepted"]
    )
    outreach = {
        "outreach_target": outreach_target,
        "outreach_target_configured": outreach_target_goal is not None,
        "completed": completed_outreach,
        "completed_percentage": _pct(completed_outreach, outreach_target),
        "follow_ups_pending": len(pending_follow_ups),
        "overdue_follow_ups": len(overdue_follow_ups),
        "new_connections": new_connections,
    }

    analysis = []
    if metrics.get("new_leads", {}).get("actual"):
        analysis.append(
            f"{metrics['new_leads']['actual']} new lead(s) were created in "
            f"{REPORT_PERIOD_SOURCE.get(period_info.key, 'the period')}."
        )
    if metrics.get("intro_meetings", {}).get("actual"):
        analysis.append(
            f"{metrics['intro_meetings']['actual']} meeting activity(ies) are recorded."
        )
    if won_by_currency:
        parts = [
            f"{code} {value:,.2f}" for code, value in sorted(won_by_currency.items())
        ]
        analysis.append(
            "Won opportunity value by currency: " + ", ".join(parts) +
            ". This is not recognized revenue."
        )
    if services:
        analysis.append(
            f"{services[0]['service']} is the leading recorded service by "
            "opportunity count in this period."
        )
    if analytics["opportunity_analytics"].get("history_incomplete"):
        analysis.append(
            "Some opportunities have incomplete legacy history; no transitions "
            "were inferred for them."
        )
    if not analysis:
        analysis.append("No CRM records are available for this workspace and period.")

    recommendations = []
    if overdue_follow_ups:
        recommendations.append(
            f"Clear {len(overdue_follow_ups)} overdue follow-up task(s)."
        )
    if metrics.get("inactive_opportunities", {}).get("actual"):
        recommendations.append(
            f"Review {metrics['inactive_opportunities']['actual']} active "
            "opportunity(ies) with no activity in the last 30 days."
        )
    missing_count = len(analytics["opportunity_analytics"].get("missing_data", []))
    if missing_count:
        recommendations.append(
            f"Complete known commercial fields on {missing_count} active opportunity(ies); "
            "leave unknown values blank."
        )
    if (
        metrics.get("proposals", {}).get("actual")
        and not metrics.get("won_opportunities", {}).get("actual")
    ):
        recommendations.append(
            "Proposals were recorded in this period but no Won outcome is recorded. "
            "Follow up on the actual proposal status rather than assuming a win."
        )
    if not goals:
        recommendations.append(
            "Configure measurable workspace goals with documented CRM sources."
        )
    if not recommendations:
        recommendations.append(
            "Keep opportunity and follow-up data current so future reports remain reconcilable."
        )

    return {
        "period": period_info.label,
        "period_info": analytics["period"],
        "month_overview": month_overview,
        "metrics": metrics,
        "goals": goals,
        "currency_values": currencies,
        "opportunity_analytics": analytics["opportunity_analytics"],
        "pipeline_funnel": funnel,
        "engagement": engagement,
        "top_regions": regions,
        "top_services": services,
        "monthly_trend": monthly_trend,
        "outreach_summary": outreach,
        "nova_analysis": analysis,
        "recommendations": recommendations,
        "data_notes": {
            "currency": _currency_note(currencies),
            "history": analytics["opportunity_analytics"].get("history_note"),
            "health": month_overview["health_source"],
            "demo_data": (
                "This workspace is marked as sample/demonstration data. Do not "
                "treat these values as live business performance."
                if is_demo
                else "This workspace is not marked as sample data."
            ),
            "demo_workspace": is_demo,
        },
    }
