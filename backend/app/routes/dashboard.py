import datetime
from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Goal, Lead, Task, utcnow
from backend.app.schemas.schemas import (
    ActionItemOut,
    DashboardResponse,
    GoalOut,
    NovaMorningBrief,
    PipelineSnapshotItem,
    TodayMissionMetrics,
)
from backend.app.services.workspace_scope import exclude_archived_parents, scoped_query
from backend.app.time_utils import local_today_range_naive_utc

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


def _count_tasks(tasks, *, task_type: str, due_before=None) -> int:
    count = 0
    for task in tasks:
        if task_type.lower() not in (task.task_type or "").lower():
            continue
        if due_before is not None and (task.due_date is None or task.due_date > due_before):
            continue
        count += 1
    return count


@router.get("", response_model=DashboardResponse)
def get_dashboard_metrics(
    period: str = Query("This Week", description="Time period filter"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    now = utcnow()
    week_ago = now - datetime.timedelta(days=7)
    _, today_end, _ = local_today_range_naive_utc(
        ctx.user.timezone or "UTC",
        now,
    )

    tasks = (
        exclude_archived_parents(scoped_query(db, Task, ctx), Task)
        .filter(Task.status == "Pending")
        .all()
    )
    leads = scoped_query(db, Lead, ctx).all()
    goals = (
        scoped_query(db, Goal, ctx)
        .filter(Goal.is_active.is_(True))
        .all()
    )

    follow_ups = [
        task
        for task in tasks
        if "follow" in (task.task_type or "").lower()
        and task.due_date is not None
        and task.due_date < today_end
    ]
    overdue_follow_ups = [
        task for task in follow_ups if task.due_date is not None and task.due_date < now
    ]
    meetings_to_prepare = [
        task for task in tasks if "meeting" in (task.task_type or "").lower()
    ]
    proposals_due = [
        task for task in tasks if "proposal" in (task.task_type or "").lower()
    ]
    new_replies = (
        exclude_archived_parents(scoped_query(db, Activity, ctx), Activity)
        .filter(
            Activity.activity_type.in_(["LinkedIn Reply", "Email Reply"]),
            Activity.activity_date >= week_ago,
        )
        .count()
    )

    focus_minutes = 25 * (
        len(follow_ups) + len(meetings_to_prepare) + len(proposals_due)
    )
    estimated_focus_time = f"{focus_minutes // 60}h {focus_minutes % 60:02d}m"

    stage_counts = Counter(lead.relationship_stage for lead in leads)
    total_leads = len(leads)

    pipeline_snapshot = [
        PipelineSnapshotItem(stage_key="total_leads", stage_label="Total Leads", count=total_leads, badge_color="#6366F1"),
        PipelineSnapshotItem(stage_key="connected", stage_label="Connected", count=stage_counts.get("Connected", 0), badge_color="#3B82F6"),
        PipelineSnapshotItem(stage_key="in_conversation", stage_label="In Conversation", count=stage_counts.get("In Conversation", 0), badge_color="#8B5CF6"),
        PipelineSnapshotItem(stage_key="follow_up", stage_label="Follow-up", count=stage_counts.get("Follow-up", 0), badge_color="#F59E0B"),
        PipelineSnapshotItem(stage_key="prospects", stage_label="Prospects", count=stage_counts.get("Prospects", 0), badge_color="#10B981"),
        # The legacy UI renders a second Prospects card; keep its count tied to
        # the same real records rather than a fabricated reference number.
        PipelineSnapshotItem(stage_key="prospects_pool", stage_label="Prospects", count=stage_counts.get("Prospects", 0), badge_color="#10B981"),
        PipelineSnapshotItem(stage_key="future_prospects", stage_label="Future Prospects", count=stage_counts.get("Future Prospects", 0), badge_color="#06B6D4"),
        PipelineSnapshotItem(stage_key="connection_pending", stage_label="Connection Pending", count=stage_counts.get("Connection Pending", 0), badge_color="#EC4899"),
        PipelineSnapshotItem(stage_key="dnd", stage_label="DND", count=stage_counts.get("DND", 0), badge_color="#EF4444"),
        PipelineSnapshotItem(stage_key="no_benefit", stage_label="No Benefit", count=stage_counts.get("No Benefit", 0), badge_color="#6B7280"),
    ]

    goal_outs = []
    for goal in goals:
        pct = (goal.current_value / goal.target_value * 100.0) if goal.target_value > 0 else 0.0
        goal_outs.append(
            GoalOut(
                id=goal.id,
                goal_key=goal.goal_key,
                title=goal.title,
                target_value=goal.target_value,
                current_value=goal.current_value,
                period=goal.period,
                unit=goal.unit,
                is_active=goal.is_active,
                progress_percentage=round(pct, 1),
                updated_at=goal.updated_at,
            )
        )

    research_accounts = (
        scoped_query(db, Company, ctx)
        .filter(Company.relationship_status.in_(["Prospect", "Nurturing"]))
        .count()
    )
    action_items = [
        ActionItemOut(id=1, title="Overdue Follow-ups", item_type="overdue_followup", count=len(overdue_follow_ups), priority="Urgent", target_route="#relationships", filter_param="follow_up"),
        ActionItemOut(id=2, title="Replies Awaiting Response", item_type="replies_awaiting", count=stage_counts.get("In Conversation", 0), priority="High", target_route="#relationships", filter_param="in_conversation"),
        ActionItemOut(id=3, title="Connection Requests", item_type="connection_requests", count=stage_counts.get("Connection Pending", 0), priority="Medium", target_route="#relationships", filter_param="connection_pending"),
        ActionItemOut(id=4, title="Meetings to Prepare", item_type="meetings_to_prep", count=len(meetings_to_prepare), priority="High", target_route="#relationships", filter_param="in_conversation"),
        ActionItemOut(id=5, title="Proposals Due", item_type="proposals_due", count=len(proposals_due), priority="Urgent", target_route="#accounts", filter_param="active"),
        ActionItemOut(id=6, title="Accounts Needing Research", item_type="account_research", count=research_accounts, priority="Medium", target_route="#accounts", filter_param="all"),
    ]

    prioritized_leads = sorted(
        [lead for lead in leads if lead.next_follow_up_at is not None],
        key=lambda lead: lead.next_follow_up_at,
    )
    top_lead = prioritized_leads[0] if prioritized_leads else (leads[0] if leads else None)
    top_priority = {}
    recommended_action = "Review the workspace pipeline for the next action."
    if top_lead is not None:
        top_company = (
            top_lead.company
            if top_lead.company and top_lead.company.workspace_id == ctx.workspace.id
            else None
        )
        top_priority = {
            "company_name": top_company.company_name if top_company else "",
            "contact_name": top_lead.full_name,
            "note": "Review the latest activity and next follow-up for this contact.",
            "lead_id": top_lead.id,
        }
        recommended_action = f"Review {top_lead.full_name} and the latest workspace activity."

    if len(follow_ups) or len(proposals_due):
        suggested_focus = ["Clear due follow-ups", "Review pending proposals"]
    elif total_leads:
        suggested_focus = ["Review active relationships", "Check the pipeline for stuck stages"]
    else:
        suggested_focus = ["Add a target account or decision maker to begin"]

    morning_brief = NovaMorningBrief(
        greeting=(
            f"Good morning, {ctx.user.name.split()[0]}!"
            if ctx.user.name and ctx.user.name.split()
            else "Good morning!"
        ),
        summary=(
            f"You have {len(follow_ups)} follow-ups due and {new_replies} recent replies "
            "in this workspace."
        ),
        top_priority=top_priority,
        suggested_focus=suggested_focus,
        recommended_action=recommended_action,
    )

    return DashboardResponse(
        today_mission=TodayMissionMetrics(
            follow_ups_due=len(follow_ups),
            new_replies=new_replies,
            intro_calls_scheduled=len(meetings_to_prepare),
            proposals_due=len(proposals_due),
            estimated_focus_time=estimated_focus_time,
        ),
        pipeline_snapshot=pipeline_snapshot,
        total_leads=total_leads,
        business_goals=goal_outs,
        action_items=action_items,
        morning_brief=morning_brief,
        date_filter=period,
    )
