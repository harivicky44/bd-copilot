import datetime
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.roles import GOALS_MANAGE
from backend.app.database import get_db
from backend.app.models.models import Company, Lead, utcnow
from backend.app.schemas.schemas import (
    ActionItemOut,
    DashboardResponse,
    NovaMorningBrief,
    PipelineSnapshotItem,
    TodayMissionMetrics,
)
from backend.app.services.analytics_service import (
    calculate_analytics,
    calculate_goal_results,
    resolve_period,
)
from backend.app.services.intelligence_service import get_priorities
from backend.app.services.workspace_scope import scoped_query
from backend.app.time_utils import local_today_range_naive_utc

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

FOCUS_MINUTES_PER_OPEN_TASK = 25


@router.get("", response_model=DashboardResponse)
def get_dashboard_metrics(
    period: str = Query("This Week", description="Time period filter"),
    start_date: datetime.date | None = Query(None),
    end_date: datetime.date | None = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    now = utcnow()
    timezone_name = ctx.user.timezone or "UTC"
    try:
        period_info = resolve_period(period, timezone_name, start_date, end_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    analytics = calculate_analytics(db, ctx.workspace.id, period_info)
    goals = calculate_goal_results(
        db,
        ctx.workspace.id,
        timezone_name,
        viewer_user_id=ctx.user.id,
        can_view_all_individual=GOALS_MANAGE in ctx.permissions,
    )
    priorities = get_priorities(db, ctx.workspace.id, timezone_name=timezone_name)

    tasks = analytics["tasks"]
    leads = scoped_query(db, Lead, ctx).all()
    today_start, today_end, _ = local_today_range_naive_utc(timezone_name, now)

    open_tasks = [
        task
        for task in tasks
        if task.status in {"Pending", "In Progress"}
    ]
    follow_ups_due_today = [
        task
        for task in open_tasks
        if "follow" in (task.task_type or "").lower()
        and task.due_date is not None
        and today_start <= task.due_date < today_end
    ]
    overdue_follow_ups = [
        task
        for task in open_tasks
        if "follow" in (task.task_type or "").lower()
        and task.due_date is not None
        and task.due_date < now
    ]
    overdue_tasks = [
        task
        for task in open_tasks
        if task.due_date is not None and task.due_date < now
    ]
    due_today_tasks = [
        task
        for task in open_tasks
        if task.due_date is not None and today_start <= task.due_date < today_end
    ]
    meeting_tasks = [
        task for task in open_tasks if "meeting" in (task.task_type or "").lower()
    ]

    new_replies = analytics["metrics"]["replies"]["actual"] or 0
    intro_meetings = analytics["metrics"]["intro_meetings"]["actual"] or 0
    proposals = analytics["metrics"]["proposals"]["actual"] or 0
    closing_soon = analytics["metrics"]["upcoming_close_opportunities"]["actual"] or 0
    inactive_opportunities = analytics["metrics"]["inactive_opportunities"]["actual"] or 0

    focus_minutes = FOCUS_MINUTES_PER_OPEN_TASK * (
        len(due_today_tasks) + len(overdue_tasks)
    )
    estimated_focus_time = f"{focus_minutes // 60}h {focus_minutes % 60:02d}m"

    stage_counts = Counter(lead.relationship_stage for lead in leads)
    total_leads = len(leads)

    pipeline_snapshot = [
        PipelineSnapshotItem(
            stage_key="total_leads",
            stage_label="Total Leads",
            count=total_leads,
            badge_color="#6366F1",
        ),
        PipelineSnapshotItem(
            stage_key="connected",
            stage_label="Connected",
            count=stage_counts.get("Connected", 0),
            badge_color="#3B82F6",
        ),
        PipelineSnapshotItem(
            stage_key="in_conversation",
            stage_label="In Conversation",
            count=stage_counts.get("In Conversation", 0),
            badge_color="#8B5CF6",
        ),
        PipelineSnapshotItem(
            stage_key="follow_up",
            stage_label="Follow-up",
            count=stage_counts.get("Follow-up", 0),
            badge_color="#F59E0B",
        ),
        PipelineSnapshotItem(
            stage_key="prospects",
            stage_label="Prospects",
            count=stage_counts.get("Prospects", 0),
            badge_color="#10B981",
        ),
        PipelineSnapshotItem(
            stage_key="future_prospects",
            stage_label="Future Prospects",
            count=stage_counts.get("Future Prospects", 0),
            badge_color="#06B6D4",
        ),
        PipelineSnapshotItem(
            stage_key="connection_pending",
            stage_label="Connection Pending",
            count=stage_counts.get("Connection Pending", 0),
            badge_color="#EC4899",
        ),
        PipelineSnapshotItem(
            stage_key="dnd",
            stage_label="DND",
            count=stage_counts.get("DND", 0),
            badge_color="#EF4444",
        ),
        PipelineSnapshotItem(
            stage_key="no_benefit",
            stage_label="No Benefit",
            count=stage_counts.get("No Benefit", 0),
            badge_color="#6B7280",
        ),
    ]

    company_ids_with_leads = {
        company_id
        for (company_id,) in (
            db.query(Lead.company_id)
            .filter(
                Lead.workspace_id == ctx.workspace.id,
                Lead.deleted_at.is_(None),
            )
            .distinct()
            .all()
        )
        if company_id is not None
    }
    companies = (
        scoped_query(db, Company, ctx)
        .filter(Company.deleted_at.is_(None))
        .all()
    )
    accounts_without_decision_makers = len(
        [company for company in companies if company.id not in company_ids_with_leads]
    )

    action_items = [
        ActionItemOut(
            id=1,
            title="Overdue Follow-ups",
            item_type="overdue_followup",
            count=len(overdue_follow_ups),
            priority="Urgent",
            target_route="#tasks",
            filter_param="due=overdue",
        ),
        ActionItemOut(
            id=2,
            title="Tasks Due Today",
            item_type="due_today",
            count=len(due_today_tasks),
            priority="High",
            target_route="#tasks",
            filter_param="due=due_today",
        ),
        ActionItemOut(
            id=3,
            title="Opportunities Closing in 14 Days",
            item_type="closing_soon",
            count=closing_soon,
            priority="High",
            target_route="#opportunities",
            filter_param="status=Active",
        ),
        ActionItemOut(
            id=4,
            title="Inactive Opportunities",
            item_type="inactive_opportunity",
            count=inactive_opportunities,
            priority="High",
            target_route="#opportunities",
            filter_param="status=Active",
        ),
        ActionItemOut(
            id=5,
            title="Proposals Sent in Period",
            item_type="proposals",
            count=proposals,
            priority="Medium",
            target_route="#opportunities",
            filter_param="status=Active",
        ),
        ActionItemOut(
            id=6,
            title="Accounts Without Decision Makers",
            item_type="account_research",
            count=accounts_without_decision_makers,
            priority="Medium",
            target_route="#accounts",
            filter_param="",
        ),
    ]

    if priorities:
        first = priorities[0]
        top_priority = {
            "title": first["title"],
            "note": first["reason"],
            "entity_type": first["entity_type"],
            "entity_id": first["entity_id"],
            "action_route": first["action_route"],
            "suggested_action": first["suggested_action"],
            "severity": first["severity"],
            "dedupe_key": first["dedupe_key"],
            "evidence": first["evidence"],
        }
        recommended_action = first["suggested_action"]
    else:
        top_priority = {}
        recommended_action = "Review the workspace pipeline for the next action."

    suggested_focus = [
        f"{item.title}: {item.count}"
        for item in action_items
        if item.count
    ][:3]
    if not suggested_focus:
        suggested_focus = (
            ["Review active relationships", "Check the pipeline for stuck stages"]
            if total_leads
            else ["Add a target account or decision maker to begin"]
        )

    morning_brief = NovaMorningBrief(
        greeting=(
            f"Good morning, {ctx.user.name.split()[0]}!"
            if ctx.user.name and ctx.user.name.split()
            else "Good morning!"
        ),
        summary=(
            f"You have {len(overdue_tasks)} overdue task(s) and "
            f"{len(due_today_tasks)} task(s) due today. "
            f"{new_replies} reply activity(ies) are recorded in the selected period."
        ),
        top_priority=top_priority,
        suggested_focus=suggested_focus,
        recommended_action=recommended_action,
    )

    return DashboardResponse(
        today_mission=TodayMissionMetrics(
            follow_ups_due=len(follow_ups_due_today),
            new_replies=new_replies,
            intro_calls_scheduled=intro_meetings,
            proposals_due=proposals,
            estimated_focus_time=estimated_focus_time,
        ),
        pipeline_snapshot=pipeline_snapshot,
        total_leads=total_leads,
        business_goals=goals,
        action_items=action_items,
        morning_brief=morning_brief,
        metrics=analytics["metrics"],
        currency_values=analytics["currency_values"],
        opportunity_analytics=analytics["opportunity_analytics"],
        priorities=priorities,
        period_info=analytics["period"],
        date_filter=period,
    )
