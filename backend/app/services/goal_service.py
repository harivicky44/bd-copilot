"""Goal calculation helpers shared by goal, dashboard and report routes."""

from __future__ import annotations

import datetime

from sqlalchemy.orm import Session

from backend.app.models.models import Goal
from backend.app.services.analytics_service import (
    PeriodInfo,
    calculate_analytics,
    calculate_goal_result,
    calculate_goal_results,
    resolve_period,
)


def analytics_for_period(
    db: Session,
    workspace_id: int,
    timezone_name: str,
    period: str = "This Month",
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    owner_id: int | None = None,
) -> tuple[PeriodInfo, dict]:
    period_info = resolve_period(period, timezone_name, start_date, end_date)
    analytics = calculate_analytics(db, workspace_id, period_info, owner_id=owner_id)
    return period_info, analytics


def computed_goal_out(
    db: Session,
    goal: Goal,
    timezone_name: str,
) -> dict:
    return calculate_goal_result(
        db,
        goal.workspace_id,
        goal,
        timezone_name,
    )


def computed_goal_list(
    db: Session,
    workspace_id: int,
    timezone_name: str,
    *,
    include_archived: bool = False,
    owner_id: int | None = None,
    viewer_user_id: int | None = None,
    can_view_all_individual: bool = False,
    workspace_only: bool = False,
) -> list[dict]:
    return calculate_goal_results(
        db,
        workspace_id,
        timezone_name,
        include_archived=include_archived,
        owner_id=owner_id,
        viewer_user_id=viewer_user_id,
        can_view_all_individual=can_view_all_individual,
        workspace_only=workspace_only,
    )
