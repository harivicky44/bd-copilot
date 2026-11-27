"""Deterministic, evidence-based intelligence and search.

Every signal is derived from workspace CRM records. No external AI provider,
company-name branch or hardcoded fit score is used. Signal dedupe keys are
stable so a condition produces at most one active item per evaluation.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.app.models.models import (
    Activity,
    Company,
    Lead,
    Opportunity,
    OpportunityHistory,
    Signal,
    Task,
    utcnow,
)
from backend.app.services.analytics_service import load_opportunity_activity_map
from backend.app.services.workspace_scope import exclude_archived_parents
from backend.app.time_utils import local_today_range_naive_utc, utc_iso


_SEVERITY_ORDER = {"urgent": 0, "high": 1, "medium": 2, "info": 3}
_SEARCH_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "at",
    "been",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "is",
    "of",
    "on",
    "or",
    "show",
    "that",
    "the",
    "this",
    "to",
    "which",
    "with",
}


def _signal(
    *,
    signal_type: str,
    severity: str,
    entity_type: str,
    entity_id: int,
    title: str,
    reason: str,
    evidence: dict,
    occurred_at: Any,
    action_route: str,
    suggested_action: str,
    dedupe_key: str,
    entity_name: str | None = None,
    company_id: int | None = None,
    lead_id: int | None = None,
    opportunity_id: int | None = None,
    status: str = "active",
) -> dict:
    return {
        "signal_type": signal_type,
        "severity": severity,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "entity_name": entity_name,
        "company_id": company_id,
        "lead_id": lead_id,
        "opportunity_id": opportunity_id,
        "title": title,
        "reason": reason,
        "evidence": evidence,
        "occurred_at": utc_iso(occurred_at),
        "action_route": action_route,
        "suggested_action": suggested_action,
        "dedupe_key": dedupe_key,
        "status": status,
    }


def _sort_signals(signals: list[dict]) -> list[dict]:
    return sorted(
        signals,
        key=lambda item: (
            _SEVERITY_ORDER.get(item["severity"], 99),
            item["occurred_at"] or "",
        ),
    )


def _dedupe(signals: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for signal in signals:
        if signal["dedupe_key"] in seen:
            continue
        seen.add(signal["dedupe_key"])
        result.append(signal)
    return _sort_signals(result)


def _active_opportunities(db: Session, workspace_id: int) -> list[Opportunity]:
    return (
        db.query(Opportunity)
        .join(Company, Opportunity.company_id == Company.id)
        .outerjoin(Lead, Opportunity.lead_id == Lead.id)
        .filter(
            Opportunity.workspace_id == workspace_id,
            Opportunity.deleted_at.is_(None),
            Opportunity.status == "Active",
            Company.deleted_at.is_(None),
            or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
        )
        .all()
    )


def build_intelligence_items(
    db: Session,
    workspace_id: int,
    now: datetime.datetime | None = None,
    timezone_name: str = "UTC",
) -> dict:
    now = now or utcnow()
    today_start, today_end, _ = local_today_range_naive_utc(timezone_name, now)
    tasks = exclude_archived_parents(
        db.query(Task).filter(
            Task.workspace_id == workspace_id,
            Task.deleted_at.is_(None),
            Task.status.in_(["Pending", "In Progress"]),
        ),
        Task,
    ).all()
    leads = (
        db.query(Lead)
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
    opportunities = _active_opportunities(db, workspace_id)
    history = (
        db.query(OpportunityHistory)
        .join(Opportunity, OpportunityHistory.opportunity_id == Opportunity.id)
        .join(Company, Opportunity.company_id == Company.id)
        .options(joinedload(OpportunityHistory.opportunity))
        .filter(
            OpportunityHistory.workspace_id == workspace_id,
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .order_by(OpportunityHistory.occurred_at.desc(), OpportunityHistory.id.desc())
        .limit(500)
        .all()
    )
    activities = (
        db.query(Activity)
        .join(Company, Activity.company_id == Company.id)
        .filter(
            Activity.workspace_id == workspace_id,
            Activity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .order_by(Activity.activity_date.desc())
        .limit(1000)
        .all()
    )
    last_activity_by_opportunity: dict[int, datetime.datetime] = {}
    for activity in activities:
        if activity.opportunity_id and activity.activity_date is not None:
            current = last_activity_by_opportunity.get(activity.opportunity_id)
            if current is None or activity.activity_date > current:
                last_activity_by_opportunity[activity.opportunity_id] = activity.activity_date

    signals = []

    for task in tasks:
        if task.due_date is not None and task.due_date < now:
            signals.append(
                _signal(
                    signal_type="overdue_task",
                    severity="urgent",
                    entity_type="task",
                    entity_id=task.id,
                    title=task.title,
                    reason=f"Task is overdue by {(now - task.due_date).days} day(s).",
                    evidence={
                        "due_date": utc_iso(task.due_date),
                        "status": task.status,
                        "owner_id": task.owner_id,
                        "task_type": task.task_type,
                    },
                    occurred_at=task.due_date,
                    action_route="#tasks?due=overdue",
                    suggested_action="Open and complete or reschedule the overdue task.",
                    dedupe_key=f"overdue_task:{task.id}",
                )
            )
        elif task.due_date is not None and today_start <= task.due_date < today_end:
            signals.append(
                _signal(
                    signal_type="due_today_task",
                    severity="high",
                    entity_type="task",
                    entity_id=task.id,
                    title=task.title,
                    reason="Task is due today in the user's local timezone.",
                    evidence={
                        "due_date": utc_iso(task.due_date),
                        "status": task.status,
                        "owner_id": task.owner_id,
                        "task_type": task.task_type,
                    },
                    occurred_at=task.due_date,
                    action_route="#tasks?due=due_today",
                    suggested_action="Complete the task today or move its due date.",
                    dedupe_key=f"due_today_task:{task.id}",
                )
            )

    for lead in leads:
        if lead.next_follow_up_at is not None and lead.next_follow_up_at < now:
            signals.append(
                _signal(
                    signal_type="lead_followup_overdue",
                    severity="urgent",
                    entity_type="lead",
                    entity_id=lead.id,
                    entity_name=lead.full_name,
                    lead_id=lead.id,
                    company_id=lead.company_id,
                    title=f"Follow up: {lead.full_name}",
                    reason=(
                        "The scheduled follow-up date passed on "
                        f"{lead.next_follow_up_at.date().isoformat()}."
                    ),
                    evidence={
                        "next_follow_up_at": utc_iso(lead.next_follow_up_at),
                        "relationship_stage": lead.relationship_stage,
                        "owner_id": lead.owner_id,
                    },
                    occurred_at=lead.next_follow_up_at,
                    action_route=f"#relationships?id={lead.id}",
                    suggested_action="Open the contact and log the next interaction.",
                    dedupe_key=f"lead_followup_overdue:{lead.id}",
                )
            )
        open_opportunity = next(
            (
                opp
                for opp in opportunities
                if opp.lead_id == lead.id and opp.status == "Active"
            ),
            None,
        )
        if open_opportunity is None and lead.relationship_stage in {
            "Connected",
            "In Conversation",
            "Follow-up",
        }:
            signals.append(
                _signal(
                    signal_type="relationship_without_opportunity",
                    severity="medium",
                    entity_type="lead",
                    entity_id=lead.id,
                    entity_name=lead.full_name,
                    lead_id=lead.id,
                    company_id=lead.company_id,
                    title=f"No open opportunity: {lead.full_name}",
                    reason="The relationship has an active stage but no open opportunity.",
                    evidence={
                        "relationship_stage": lead.relationship_stage,
                        "open_opportunity_count": 0,
                    },
                    occurred_at=lead.updated_at or lead.created_at,
                    action_route=f"#relationships?id={lead.id}",
                    suggested_action=(
                        "Review the contact and create an opportunity only if a real "
                        "commercial need exists."
                    ),
                    dedupe_key=f"relationship_without_opportunity:{lead.id}",
                )
            )

    for opportunity in opportunities:
        if opportunity.expected_close_date is not None:
            if opportunity.expected_close_date < now:
                signals.append(
                    _signal(
                        signal_type="opportunity_close_overdue",
                        severity="urgent",
                        entity_type="opportunity",
                        entity_id=opportunity.id,
                        entity_name=opportunity.title,
                        company_id=opportunity.company_id,
                        lead_id=opportunity.lead_id,
                        opportunity_id=opportunity.id,
                        title=opportunity.title,
                        reason=(
                            "Expected close date passed on "
                            f"{opportunity.expected_close_date.date().isoformat()}."
                        ),
                        evidence={
                            "expected_close_date": utc_iso(opportunity.expected_close_date),
                            "stage": opportunity.stage,
                            "status": opportunity.status,
                        },
                        occurred_at=opportunity.expected_close_date,
                        action_route=f"#opportunities?id={opportunity.id}",
                        suggested_action="Update the close plan or record the actual outcome.",
                        dedupe_key=f"opportunity_close_overdue:{opportunity.id}",
                    )
                )
            elif opportunity.expected_close_date <= now + datetime.timedelta(days=14):
                signals.append(
                    _signal(
                        signal_type="opportunity_close_upcoming",
                        severity="high",
                        entity_type="opportunity",
                        entity_id=opportunity.id,
                        entity_name=opportunity.title,
                        company_id=opportunity.company_id,
                        lead_id=opportunity.lead_id,
                        opportunity_id=opportunity.id,
                        title=opportunity.title,
                        reason=(
                            "Expected close is approaching on "
                            f"{opportunity.expected_close_date.date().isoformat()}."
                        ),
                        evidence={
                            "expected_close_date": utc_iso(opportunity.expected_close_date),
                            "stage": opportunity.stage,
                        },
                        occurred_at=opportunity.expected_close_date,
                        action_route=f"#opportunities?id={opportunity.id}",
                        suggested_action="Prepare the next step and confirm the close plan.",
                        dedupe_key=f"opportunity_close_upcoming:{opportunity.id}",
                    )
                )

        latest_activity_at = last_activity_by_opportunity.get(opportunity.id)
        if (
            latest_activity_at is None
            or latest_activity_at < now - datetime.timedelta(days=30)
        ):
            signals.append(
                _signal(
                    signal_type="opportunity_inactive",
                    severity="high",
                    entity_type="opportunity",
                    entity_id=opportunity.id,
                    entity_name=opportunity.title,
                    company_id=opportunity.company_id,
                    lead_id=opportunity.lead_id,
                    opportunity_id=opportunity.id,
                    title=opportunity.title,
                    reason="No activity recorded in the last 30 days.",
                    evidence={
                        "last_activity_at": utc_iso(latest_activity_at),
                        "stage": opportunity.stage,
                        "owner_id": opportunity.owner_id,
                    },
                    occurred_at=(
                        latest_activity_at
                        if latest_activity_at is not None
                        else opportunity.updated_at or opportunity.created_at
                    ),
                    action_route=f"#opportunities?id={opportunity.id}",
                    suggested_action="Review the opportunity and log the next real interaction.",
                    dedupe_key=f"opportunity_inactive:{opportunity.id}",
                )
            )

        missing = []
        if opportunity.estimated_value is None:
            missing.append("estimated_value")
        if opportunity.currency is None and opportunity.estimated_value is not None:
            missing.append("currency")
        if opportunity.expected_close_date is None:
            missing.append("expected_close_date")
        if missing:
            signals.append(
                _signal(
                    signal_type="opportunity_missing_data",
                    severity="medium",
                    entity_type="opportunity",
                    entity_id=opportunity.id,
                    entity_name=opportunity.title,
                    company_id=opportunity.company_id,
                    lead_id=opportunity.lead_id,
                    opportunity_id=opportunity.id,
                    title=opportunity.title,
                    reason=f"Required commercial data is missing: {', '.join(missing)}.",
                    evidence={"missing_fields": missing},
                    occurred_at=opportunity.updated_at or opportunity.created_at,
                    action_route=f"#opportunities?id={opportunity.id}",
                    suggested_action="Complete only the known fields; leave unknown values blank.",
                    dedupe_key=(
                        f"opportunity_missing_data:{opportunity.id}:"
                        f"{':'.join(missing)}"
                    ),
                )
            )

    for event in history:
        if (
            event.event_type in {"stage_changed", "outcome"}
            and event.occurred_at is not None
            and event.occurred_at >= now - datetime.timedelta(days=7)
            and event.opportunity is not None
        ):
            signals.append(
                _signal(
                    signal_type="stage_advance",
                    severity="info",
                    entity_type="opportunity",
                    entity_id=event.opportunity_id,
                    entity_name=event.opportunity.title,
                    company_id=event.opportunity.company_id,
                    lead_id=event.opportunity.lead_id,
                    opportunity_id=event.opportunity_id,
                    title=event.opportunity.title,
                    reason=(
                        f"Stage changed from {event.from_stage or 'not recorded'} to "
                        f"{event.to_stage or event.to_status or 'not recorded'}."
                    ),
                    evidence={
                        "from_stage": event.from_stage,
                        "to_stage": event.to_stage,
                        "to_status": event.to_status,
                        "occurred_at": utc_iso(event.occurred_at),
                        "actor_user_id": event.actor_user_id,
                        "history_id": event.id,
                    },
                    occurred_at=event.occurred_at,
                    action_route=f"#opportunities?id={event.opportunity_id}",
                    suggested_action="Review the stage history and confirm the next action.",
                    dedupe_key=f"stage_advance:{event.id}",
                )
            )

    for activity in activities[:25]:
        if (
            activity.activity_date is not None
            and activity.activity_date >= now - datetime.timedelta(days=14)
        ):
            signals.append(
                _signal(
                    signal_type="recent_engagement",
                    severity="info",
                    entity_type="activity",
                    entity_id=activity.id,
                    entity_name=activity.subject or activity.activity_type,
                    company_id=activity.company_id,
                    lead_id=activity.lead_id,
                    opportunity_id=activity.opportunity_id,
                    title=activity.subject or activity.activity_type,
                    reason="Recent interaction recorded within the last 14 days.",
                    evidence={
                        "activity_type": activity.activity_type,
                        "activity_date": utc_iso(activity.activity_date),
                        "channel": activity.channel,
                        "company_id": activity.company_id,
                        "lead_id": activity.lead_id,
                        "opportunity_id": activity.opportunity_id,
                    },
                    occurred_at=activity.activity_date,
                    action_route=(
                        f"#relationships?id={activity.lead_id}"
                        if activity.lead_id
                        else f"#accounts?id={activity.company_id}"
                    ),
                    suggested_action=(
                        "Review the interaction and record the next follow-up if needed."
                    ),
                    dedupe_key=f"recent_engagement:{activity.id}",
                )
            )

    resolved = []
    completed_tasks = (
        db.query(Task)
        .filter(
            Task.workspace_id == workspace_id,
            Task.status == "Completed",
            Task.completed_at.is_not(None),
        )
        .order_by(Task.completed_at.desc())
        .limit(20)
        .all()
    )
    for task in completed_tasks:
        if "follow" not in (task.task_type or "").lower():
            continue
        resolved.append(
            _signal(
                signal_type="resolved_followup",
                severity="info",
                entity_type="task",
                entity_id=task.id,
                title=task.title,
                reason="Follow-up task is completed; the condition is resolved.",
                evidence={
                    "completed_at": utc_iso(task.completed_at),
                    "due_date": utc_iso(task.due_date),
                    "owner_id": task.owner_id,
                },
                occurred_at=task.completed_at,
                action_route="#tasks",
                suggested_action="No action required unless a new follow-up is needed.",
                dedupe_key=f"resolved_followup:{task.id}",
                status="resolved",
            )
        )

    return {
        "active_signals": _dedupe(signals),
        "resolved_signals": _dedupe(resolved),
    }


def _latest_activity_by_company(
    db: Session,
    workspace_id: int,
) -> dict[int, datetime.datetime]:
    from sqlalchemy import func

    rows = (
        db.query(Activity.company_id, func.max(Activity.activity_date).label("last_at"))
        .filter(
            Activity.workspace_id == workspace_id,
            Activity.deleted_at.is_(None),
        )
        .group_by(Activity.company_id)
        .all()
    )
    return {company_id: last_at for company_id, last_at in rows if last_at}


def get_intelligence_overview(db: Session, workspace_id: int, timezone_name: str = "UTC"):
    items = build_intelligence_items(db, workspace_id, timezone_name=timezone_name)
    now = utcnow()
    companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    opportunities = _active_opportunities(db, workspace_id)
    signals = (
        db.query(Signal)
        .join(Company, Signal.company_id == Company.id)
        .filter(
            Signal.workspace_id == workspace_id,
            Signal.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .order_by(Signal.signal_date.desc())
        .all()
    )
    hiring_signals = [signal for signal in signals if signal.signal_type == "Hiring"]
    linkedin_signals = [signal for signal in signals if signal.signal_type != "Hiring"]
    last_activity_by_company = _latest_activity_by_company(db, workspace_id)
    last_activity_by_opportunity = load_opportunity_activity_map(db, workspace_id)

    radar = []
    for company in companies:
        company_opportunities = [
            opp for opp in opportunities if opp.company_id == company.id
        ]
        latest_at = last_activity_by_company.get(company.id)
        overdue_close = next(
            (
                opp
                for opp in company_opportunities
                if opp.expected_close_date is not None
                and opp.expected_close_date < now
            ),
            None,
        )
        inactive = next(
            (
                opp
                for opp in company_opportunities
                if last_activity_by_opportunity.get(opp.id)
                is None
                or last_activity_by_opportunity[opp.id]
                < now - datetime.timedelta(days=30)
            ),
            None,
        )
        if overdue_close:
            reason = (
                "Expected close passed on "
                f"{overdue_close.expected_close_date.date().isoformat()}."
            )
            recommendation = "Update the close plan or record the actual outcome."
        elif inactive:
            reason = "An active opportunity has no activity in the last 30 days."
            recommendation = "Review the opportunity and log the next real interaction."
        elif company_opportunities:
            reason = (
                f"{len(company_opportunities)} active opportunity(ies); "
                f"last engagement {((now - latest_at).days if latest_at else 'unknown')} days ago."
            )
            recommendation = "Review the open opportunity and log the next interaction if needed."
        elif latest_at:
            reason = f"Latest recorded engagement was {(now - latest_at).days} days ago."
            recommendation = "Review account engagement and choose the next relevant contact."
        else:
            reason = "No open opportunities or recorded engagement."
            recommendation = (
                "Research the account and add a real decision maker before planning outreach."
            )
        radar.append(
            {
                "company_id": company.id,
                "company_name": company.company_name,
                "company_code": company.company_code,
                "country": company.country or "Not recorded",
                "score": None,
                "fit_service": (
                    company_opportunities[0].opportunity_type
                    if company_opportunities
                    else None
                ),
                "recent_signal": reason,
                "signal_days_ago": (now - latest_at).days if latest_at else None,
                "outreach_recommendation": recommendation,
                "priority_reason": reason,
                "evidence": {
                    "active_opportunity_count": len(company_opportunities),
                    "last_activity_at": utc_iso(latest_at),
                    "has_recorded_engagement": latest_at is not None,
                    "has_inactive_opportunity": inactive is not None,
                    "has_overdue_close": overdue_close is not None,
                    "stored_fit_score": None,
                },
                "last_activity_at": latest_at,
                "next_action": f"#accounts?id={company.id}",
            }
        )
    radar.sort(
        key=lambda item: (
            item["last_activity_at"] is None,
            item["last_activity_at"] or datetime.datetime.min,
        )
    )
    radar = radar[:8]

    new_signals_this_week = len(
        [
            signal
            for signal in signals
            if signal.signal_date is not None
            and signal.signal_date >= now - datetime.timedelta(days=7)
        ]
    )
    country_counts: Counter[str] = Counter(
        company.country or "Unknown" for company in companies
    )
    top_country = country_counts.most_common(1)[0][0] if country_counts else "No data"
    overdue_task_count = len(
        [
            task
            for task in db.query(Task)
            .filter(
                Task.workspace_id == workspace_id,
                Task.deleted_at.is_(None),
                Task.status.in_(["Pending", "In Progress"]),
                Task.due_date.is_not(None),
                Task.due_date < now,
            )
            .all()
        ]
    )

    today_summary = (
        f"{len(items['active_signals'])} active rule-based signal(s) across the workspace; "
        f"{len(items['resolved_signals'])} recently resolved follow-up task(s)."
    )
    return {
        "today_summary": today_summary,
        "opportunity_radar": radar,
        "hiring_signals": hiring_signals,
        "linkedin_signals": linkedin_signals,
        "smart_recommendations": items["active_signals"][:10],
        "intelligence_items": items["active_signals"],
        "active_signals": items["active_signals"],
        "resolved_signals": items["resolved_signals"],
        "rule_based": True,
        "market_stats": {
            "accounts_with_hiring_signals": len({s.company_id for s in hiring_signals}),
            "new_signals_this_week": new_signals_this_week,
            "active_opportunities": len(opportunities),
            "overdue_tasks": overdue_task_count,
            "active_rule_signals": len(items["active_signals"]),
            "resolved_followups": len(items["resolved_signals"]),
            "health_basis": "Rule-based evidence counts, not a company fit score",
            "top_market": top_country,
        },
    }


def get_priorities(
    db: Session,
    workspace_id: int,
    *,
    limit: int = 8,
    timezone_name: str = "UTC",
) -> list[dict]:
    return build_intelligence_items(
        db,
        workspace_id,
        timezone_name=timezone_name,
    )["active_signals"][:limit]


def _tokens(query_text: str) -> list[str]:
    tokens = [
        token
        for token in re.split(r"[^a-z0-9@._+-]+", (query_text or "").lower())
        if token and token not in _SEARCH_STOPWORDS
    ]
    if "uk" in tokens and "united kingdom" not in tokens:
        tokens.append("united kingdom")
    if "usa" in tokens or "us" in tokens:
        tokens.append("united states")
    return tokens


def _matches(haystack: str, tokens: list[str]) -> bool:
    text = (haystack or "").lower()
    return any(token in text for token in tokens)


def process_natural_language_search(query_text: str, db: Session, workspace_id: int):
    q = (query_text or "").strip()
    tokens = _tokens(q)
    if not tokens:
        return {
            "query": query_text,
            "ai_interpretation": "Enter a name, location, stage, currency or filter such as hiring, overdue or inactive.",
            "matched_companies": [],
            "matched_leads": [],
            "matched_signals": [],
            "matched_opportunities": [],
            "deterministic": True,
            "filters": [],
        }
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
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
    opportunities = (
        db.query(Opportunity)
        .join(Company, Opportunity.company_id == Company.id)
        .filter(
            Opportunity.workspace_id == workspace_id,
            Opportunity.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
    active_opportunities = [opp for opp in opportunities if opp.status == "Active"]
    signals = (
        db.query(Signal)
        .join(Company, Signal.company_id == Company.id)
        .filter(
            Signal.workspace_id == workspace_id,
            Signal.deleted_at.is_(None),
            Company.deleted_at.is_(None),
        )
        .all()
    )
    last_activity_by_opportunity = load_opportunity_activity_map(db, workspace_id)

    filters: list[str] = []
    wanted_hiring = "hiring" in tokens or "jobs" in tokens or "recruiting" in tokens
    wanted_inactive = (
        "inactive" in tokens
        or "uncontacted" in tokens
        or ("30" in tokens and "days" in tokens)
        or "no" in tokens and "activity" in tokens
    )
    wanted_overdue = "overdue" in tokens or "due" in tokens
    wanted_closing = (
        "closing" in tokens
        or "soon" in tokens
        or ("next" in tokens and "14" in tokens)
    )
    wanted_missing = "missing" in tokens or "incomplete" in tokens

    matched_companies = [
        company
        for company in companies
        if _matches(
            " ".join(
                [
                    company.company_name or "",
                    company.company_code or "",
                    company.country or "",
                    company.city or "",
                    company.headquarters or "",
                    company.company_description or "",
                ]
            ),
            tokens,
        )
    ]
    matched_leads = [
        lead
        for lead in leads
        if _matches(
            " ".join(
                [
                    lead.full_name or "",
                    lead.designation or "",
                    lead.location or "",
                    lead.email or "",
                    lead.relationship_stage or "",
                ]
            ),
            tokens,
        )
    ]
    matched_opportunities = [
        opp
        for opp in opportunities
        if _matches(
            " ".join(
                [
                    opp.title or "",
                    opp.opportunity_type or "",
                    opp.subtype or "",
                    opp.stage or "",
                    opp.status or "",
                    opp.currency or "",
                ]
            ),
            tokens,
        )
    ]
    matched_signals = [
        signal
        for signal in signals
        if _matches(
            " ".join(
                [
                    signal.title or "",
                    signal.description or "",
                    signal.signal_type or "",
                    signal.position_role or "",
                ]
            ),
            tokens,
        )
    ]

    if wanted_hiring:
        filters.append("recorded Hiring signals")
        hiring = [
            signal
            for signal in signals
            if signal.signal_type == "Hiring"
            and (
                _matches(
                    " ".join(
                        [
                            signal.title or "",
                            signal.description or "",
                            signal.position_role or "",
                        ]
                    ),
                    [token for token in tokens if token not in {"hiring", "jobs", "recruiting"}],
                )
                if [token for token in tokens if token not in {"hiring", "jobs", "recruiting"}]
                else True
            )
        ]
        matched_signals.extend(hiring)
        hiring_company_ids = {signal.company_id for signal in hiring}
        matched_companies.extend(
            company for company in companies if company.id in hiring_company_ids
        )

    if wanted_inactive:
        filters.append("no recorded activity for 30+ days or overdue follow-up")
        inactive_cutoff = now - datetime.timedelta(days=30)
        inactive_leads = [
            lead
            for lead in leads
            if (lead.next_follow_up_at is not None and lead.next_follow_up_at < now)
            or (
                lead.last_activity_at is not None
                and lead.last_activity_at < inactive_cutoff
            )
            or (
                lead.last_activity_at is None
                and lead.created_at is not None
                and lead.created_at < inactive_cutoff
            )
        ]
        matched_leads.extend(inactive_leads)
        inactive_company_ids = {lead.company_id for lead in inactive_leads}
        matched_companies.extend(
            company for company in companies if company.id in inactive_company_ids
        )
        inactive_opportunities = [
            opp
            for opp in active_opportunities
            if last_activity_by_opportunity.get(opp.id) is None
            or last_activity_by_opportunity[opp.id] < inactive_cutoff
        ]
        matched_opportunities.extend(inactive_opportunities)

    if wanted_overdue:
        filters.append("overdue dates")
        overdue_leads = [
            lead
            for lead in leads
            if lead.next_follow_up_at is not None and lead.next_follow_up_at < now
        ]
        matched_leads.extend(overdue_leads)
        overdue_opportunities = [
            opp
            for opp in active_opportunities
            if opp.expected_close_date is not None and opp.expected_close_date < now
        ]
        matched_opportunities.extend(overdue_opportunities)

    if wanted_closing:
        filters.append("expected close within 14 days")
        closing_opportunities = [
            opp
            for opp in active_opportunities
            if opp.expected_close_date is not None
            and now <= opp.expected_close_date <= now + datetime.timedelta(days=14)
        ]
        matched_opportunities.extend(closing_opportunities)

    if wanted_missing:
        filters.append("active opportunities missing commercial fields")
        matched_opportunities.extend(
            opp
            for opp in active_opportunities
            if opp.estimated_value is None
            or (opp.estimated_value is not None and opp.currency is None)
            or opp.expected_close_date is None
        )

    def unique_by_id(items):
        seen = set()
        result = []
        for item in items:
            if item.id in seen:
                continue
            seen.add(item.id)
            result.append(item)
        return result[:50]

    matched_companies = unique_by_id(matched_companies)
    matched_leads = unique_by_id(matched_leads)
    matched_signals = unique_by_id(matched_signals)
    matched_opportunities = unique_by_id(matched_opportunities)

    company_ids = {company.id for company in matched_companies}
    matched_companies.extend(
        company
        for company in companies
        if company.id in {lead.company_id for lead in matched_leads}
        and company.id not in company_ids
    )
    company_ids = {company.id for company in matched_companies}
    matched_companies.extend(
        company
        for company in companies
        if company.id in {opp.company_id for opp in matched_opportunities}
        and company.id not in company_ids
    )
    company_ids = {company.id for company in matched_companies}
    matched_companies.extend(
        company
        for company in companies
        if company.id in {signal.company_id for signal in matched_signals}
        and company.id not in company_ids
    )
    matched_companies = unique_by_id(matched_companies)

    interpretation_bits = [
        "Deterministic workspace search over recorded CRM fields."
    ]
    if filters:
        interpretation_bits.append("Applied filters: " + "; ".join(filters) + ".")
    else:
        interpretation_bits.append("Matched: " + ", ".join(tokens) + ".")
    return {
        "query": query_text,
        "ai_interpretation": " ".join(interpretation_bits),
        "matched_companies": matched_companies,
        "matched_leads": matched_leads,
        "matched_signals": matched_signals,
        "matched_opportunities": matched_opportunities,
        "deterministic": True,
        "filters": filters,
    }
