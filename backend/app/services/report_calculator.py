import calendar
import datetime
from collections import defaultdict

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.models.models import (
    Activity,
    Company,
    Goal,
    Lead,
    Opportunity,
    Task,
    utcnow,
)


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


def _goal(db: Session, workspace_id: int, goal_key: str):
    return (
        db.query(Goal)
        .filter(Goal.workspace_id == workspace_id, Goal.goal_key == goal_key)
        .first()
    )


def _pct(current: float, target: float) -> float:
    return round((current / target) * 100, 1) if target > 0 else 0.0


def _month_start(value: datetime.datetime) -> datetime.datetime:
    return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(value: datetime.datetime) -> datetime.datetime:
    if value.month == 12:
        return value.replace(year=value.year + 1, month=1, day=1)
    return value.replace(month=value.month + 1, day=1)


def _percentage_string(numerator: int, denominator: int) -> str:
    return f"{round((numerator / denominator) * 100, 1)}%" if denominator else "N/A"


def calculate_monthly_report(
    db: Session,
    workspace_id: int,
    period: str = "This Month",
):
    now = utcnow()
    companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    leads = (
        db.query(Lead)
        .filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None))
        .all()
    )
    activities = (
        db.query(Activity)
        .join(Company, Activity.company_id == Company.id)
        .filter(
            Activity.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    opportunities = (
        db.query(Opportunity)
        .join(Company, Opportunity.company_id == Company.id)
        .filter(
            Opportunity.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    tasks = (
        db.query(Task)
        .outerjoin(Company, Task.company_id == Company.id)
        .outerjoin(Lead, Task.lead_id == Lead.id)
        .filter(
            Task.workspace_id == workspace_id,
            or_(Task.company_id.is_(None), Company.deleted_at.is_(None)),
            or_(Task.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
        .all()
    )

    revenue_goal = _goal(db, workspace_id, "monthly_revenue")
    intro_goal = _goal(db, workspace_id, "weekly_intro_calls")
    test_proj_goal = _goal(db, workspace_id, "monthly_test_projects")
    new_client_goal = _goal(db, workspace_id, "monthly_new_clients")
    reply_rate_goal = _goal(db, workspace_id, "reply_rate")

    rev_target = revenue_goal.target_value if revenue_goal else 0.0
    rev_curr = revenue_goal.current_value if revenue_goal else 0.0
    intro_target = int(intro_goal.target_value) if intro_goal else 0
    intro_curr = int(intro_goal.current_value) if intro_goal else 0
    test_target = int(test_proj_goal.target_value) if test_proj_goal else 0
    test_curr = int(test_proj_goal.current_value) if test_proj_goal else 0
    client_target = int(new_client_goal.target_value) if new_client_goal else 0
    client_curr = int(new_client_goal.current_value) if new_client_goal else 0
    reply_rate_curr = reply_rate_goal.current_value if reply_rate_goal else 0.0

    total_leads = len(leads)
    in_conversation = len([lead for lead in leads if lead.relationship_stage == "In Conversation"])
    meetings = len([activity for activity in activities if activity.activity_type == "Meeting"])
    proposals = len([opp for opp in opportunities if opp.stage == "Proposal Sent"])
    won = len([opp for opp in opportunities if opp.status == "Won"])
    funnel = [
        {"stage_name": "Total Leads", "count": total_leads, "percentage": 100.0 if total_leads else 0.0},
        {"stage_name": "In Conversation", "count": in_conversation, "percentage": round((in_conversation / total_leads) * 100, 1) if total_leads else 0.0},
        {"stage_name": "Meetings", "count": meetings, "percentage": round((meetings / total_leads) * 100, 1) if total_leads else 0.0},
        {"stage_name": "Proposals", "count": proposals, "percentage": round((proposals / total_leads) * 100, 1) if total_leads else 0.0},
        {"stage_name": "Won", "count": won, "percentage": round((won / total_leads) * 100, 1) if total_leads else 0.0},
    ]

    linkedin_requests = len([a for a in activities if a.activity_type == "Connection Request"])
    linkedin_accepted = len([a for a in activities if a.activity_type == "Connection Accepted"])
    linkedin_replies = len([a for a in activities if a.activity_type == "LinkedIn Reply"])
    linkedin_meetings = len(
        [a for a in activities if a.activity_type == "Meeting" and (a.channel or "").lower() == "linkedin"]
    )
    email_sent = len([a for a in activities if a.activity_type == "Email Sent"])
    email_replies = len([a for a in activities if a.activity_type == "Email Reply"])
    email_meetings = len(
        [a for a in activities if a.activity_type == "Meeting" and (a.channel or "").lower() == "email"]
    )
    engagement = {
        "linkedin": {
            "requests_sent": linkedin_requests,
            "accepted": linkedin_accepted,
            "accepted_pct": _percentage_string(linkedin_accepted, linkedin_requests),
            "replies": linkedin_replies,
            "replies_pct": _percentage_string(linkedin_replies, linkedin_requests),
            "meetings_booked": linkedin_meetings,
            "active_conversations": in_conversation,
        },
        "email": {
            "emails_sent": email_sent,
            # Opens are not available from CRM records; do not invent them.
            "open_rate": "N/A",
            "replies": email_replies,
            "reply_rate": _percentage_string(email_replies, email_sent),
            "meetings_generated": email_meetings,
        },
    }

    companies_by_id = {company.id: company for company in companies}
    region_stats = defaultdict(lambda: {"meetings": 0, "clients": 0, "values": []})
    for activity in activities:
        if activity.activity_type != "Meeting":
            continue
        company = companies_by_id.get(activity.company_id)
        if company is not None:
            region_stats[company.country or "Unknown"]["meetings"] += 1
    for opp in opportunities:
        if opp.status != "Won":
            continue
        company = companies_by_id.get(opp.company_id)
        if company is None:
            continue
        region = region_stats[company.country or "Unknown"]
        region["clients"] += 1
        region["values"].append((opp.estimated_value, opp.currency))

    regions = []
    for region, values in region_stats.items():
        revenue, revenue_currency, mixed_currency = _aggregate_currency_values(
            values["values"]
        )
        regions.append(
            {
                "region": region,
                "meetings": values["meetings"],
                "clients": values["clients"],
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

    service_stats = defaultdict(lambda: {"opportunities": 0, "won": 0})
    for opp in opportunities:
        service = opp.opportunity_type or "Unspecified"
        service_stats[service]["opportunities"] += 1
        if opp.status == "Won":
            service_stats[service]["won"] += 1
    services = [
        {
            "service": service,
            "opportunities": values["opportunities"],
            "won": values["won"],
            "win_rate": round((values["won"] / values["opportunities"]) * 100, 1)
            if values["opportunities"]
            else 0.0,
        }
        for service, values in sorted(
            service_stats.items(),
            key=lambda item: (item[1]["won"], item[1]["opportunities"]),
            reverse=True,
        )[:5]
    ]

    monthly_trend = []
    month_cursor = _month_start(now)
    for offset in range(5, -1, -1):
        cursor = month_cursor
        for _ in range(offset):
            cursor = _month_start(cursor - datetime.timedelta(days=1))
        month_start = cursor
        month_end = _next_month(cursor)
        month_won = [
            opp
            for opp in opportunities
            if opp.status == "Won"
            and (opp.expected_close_date or opp.updated_at or opp.created_at)
            and month_start <= (opp.expected_close_date or opp.updated_at or opp.created_at) < month_end
        ]
        month_revenue, month_currency, month_mixed = _aggregate_currency_values(
            [(opp.estimated_value, opp.currency) for opp in month_won]
        )
        month_meetings = len(
            [
                activity
                for activity in activities
                if activity.activity_type == "Meeting"
                and activity.activity_date
                and month_start <= activity.activity_date < month_end
            ]
        )
        month_clients = len(month_won)
        monthly_trend.append(
            {
                "month": calendar.month_abbr[month_start.month],
                "revenue": month_revenue,
                "currency": month_currency,
                "mixed_currency": month_mixed,
                "meetings": month_meetings,
                "new_clients": month_clients,
            }
        )

    outreach_target_goal = _goal(db, workspace_id, "outreach_target")
    outreach_target = int(outreach_target_goal.target_value) if outreach_target_goal else 0
    completed_outreach = len(
        [
            activity
            for activity in activities
            if activity.activity_type in {"Connection Request", "LinkedIn Message", "Email Sent"}
        ]
    )
    follow_ups_pending = len(
        [
            task
            for task in tasks
            if task.status == "Pending" and "follow" in (task.task_type or "").lower()
        ]
    )
    overdue_follow_ups = len(
        [
            task
            for task in tasks
            if task.status == "Pending"
            and "follow" in (task.task_type or "").lower()
            and task.due_date is not None
            and task.due_date < now
        ]
    )
    new_connections = len(
        [
            activity
            for activity in activities
            if activity.activity_type == "Connection Accepted"
            and activity.activity_date
            and activity.activity_date >= now - datetime.timedelta(days=30)
        ]
    )
    outreach = {
        "outreach_target": outreach_target,
        "completed": completed_outreach,
        "completed_percentage": _pct(completed_outreach, outreach_target) if outreach_target else 0.0,
        "follow_ups_pending": follow_ups_pending,
        "overdue_follow_ups": overdue_follow_ups,
        "new_connections": new_connections,
    }

    health_scores = [company.account_health_score for company in companies if company.account_health_score is not None]
    bd_health_score = round(sum(health_scores) / len(health_scores)) if health_scores else None
    if bd_health_score is None:
        bd_health_label = "No data"
    elif bd_health_score >= 80:
        bd_health_label = "Excellent"
    elif bd_health_score >= 60:
        bd_health_label = "Good"
    else:
        bd_health_label = "Needs attention"

    nova_analysis = []
    recommendations = []
    if total_leads:
        nova_analysis.append(
            f"The workspace has {total_leads} leads, with {in_conversation} in active conversation."
        )
    if revenue_goal:
        nova_analysis.append(
            f"Revenue goal progress is {_pct(rev_curr, rev_target)}% of the configured monthly target."
        )
    if services:
        top_service = services[0]
        nova_analysis.append(
            f"{top_service['service']} is the leading service by opportunity count."
        )
    if not nova_analysis:
        nova_analysis.append("No CRM records are available for this workspace yet.")

    if rev_target > 0 and rev_curr < rev_target:
        recommendations.append("Review the remaining revenue target with the team.")
    if overdue_follow_ups:
        recommendations.append(f"Clear {overdue_follow_ups} overdue follow-up task(s).")
    if proposals:
        recommendations.append("Review opportunities with proposals sent.")
    if not recommendations:
        recommendations.append("Keep the workspace pipeline current and add the next action.")

    return {
        "period": period,
        "month_overview": {
            "revenue_current": rev_curr,
            "revenue_target": rev_target,
            "revenue_percentage": _pct(rev_curr, rev_target),
            "revenue_source": (
                "Stored goal progress (manual)"
                if revenue_goal
                else "No revenue goal configured"
            ),
            "intro_calls_current": intro_curr,
            "intro_calls_target": intro_target,
            "intro_calls_percentage": _pct(intro_curr, intro_target),
            "intro_calls_source": (
                "Stored goal progress (manual)"
                if intro_goal
                else "No intro call goal configured"
            ),
            "pilot_projects_current": test_curr,
            "pilot_projects_target": test_target,
            "pilot_projects_percentage": _pct(test_curr, test_target),
            "pilot_projects_source": (
                "Stored goal progress (manual)"
                if test_proj_goal
                else "No pilot project goal configured"
            ),
            "new_clients_current": client_curr,
            "new_clients_target": client_target,
            "new_clients_percentage": _pct(client_curr, client_target),
            "new_clients_source": (
                "Stored goal progress (manual)"
                if new_client_goal
                else "No new client goal configured"
            ),
            "reply_rate_current": reply_rate_curr,
            "reply_rate_change": "No comparison available",
            "reply_rate_source": (
                "Stored goal progress (manual)"
                if reply_rate_goal
                else "No reply-rate goal configured"
            ),
            "bd_health_score": bd_health_score,
            "bd_health_label": bd_health_label,
            "health_source": (
                "Average of stored account health scores (not independently verified)"
                if health_scores
                else "No account health scores recorded"
            ),
        },
        "pipeline_funnel": funnel,
        "engagement": engagement,
        "top_regions": regions,
        "top_services": services,
        "monthly_trend": monthly_trend,
        "outreach_summary": outreach,
        "nova_analysis": nova_analysis,
        "recommendations": recommendations,
    }
