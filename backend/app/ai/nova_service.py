from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.app.models.models import Activity, Company, Lead, Opportunity, Signal, Task, User
from backend.app.services.company_assessment import (
    build_company_assessment,
    get_configured_services,
)
from backend.app.services.report_calculator import calculate_monthly_report


def _clean(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _signature(user: Optional[User]) -> str:
    """Build a signature from the authenticated user only.

    Missing identity fields are omitted rather than replaced with sample data.
    """
    lines = ["Best,"]
    if user is not None:
        name = _clean(user.name)
        designation = _clean(user.designation)
        email = _clean(user.email)
        if name:
            lines.append(name)
        if designation:
            lines.append(designation)
        if email:
            lines.append(email)
    return "\n".join(lines)


def _meeting_participants(user: Optional[User], lead: Lead) -> str:
    lead_text = f"{lead.full_name} ({lead.designation})"
    if user is None:
        return lead_text
    name = _clean(user.name)
    designation = _clean(user.designation)
    if not name:
        return lead_text
    if designation:
        return f"{name} ({designation}) & {lead_text}"
    return f"{name} & {lead_text}"


def _configured_services_text(db: Session, workspace_id: int) -> str:
    services = get_configured_services(db, workspace_id)
    if services:
        return ", ".join(services[:-1] + [f"and {services[-1]}"]) if len(services) > 1 else services[0]
    return "the services configured in this workspace"


class NovaService:
    @staticmethod
    def generate_outreach(
        action_type: str,
        lead: Lead,
        company: Company,
        db: Session,
        workspace_id: int,
        custom_situation: Optional[str] = None,
        user: Optional[User] = None,
        workspace_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        # Gathers real context
        activities = (
            db.query(Activity)
            .filter(Activity.workspace_id == workspace_id, Activity.lead_id == lead.id)
            .order_by(Activity.activity_date.desc())
            .all()
        )
        signals = (
            db.query(Signal)
            .filter(Signal.workspace_id == workspace_id, Signal.company_id == company.id)
            .all()
        )
        hiring = [s for s in signals if s.signal_type == "Hiring"]
        recent_activity_desc = activities[0].description if activities else "No recent communication recorded."
        signature = _signature(user)
        studio = _clean(workspace_name) or "our studio"
        service_text = _configured_services_text(db, workspace_id)

        if action_type == "connection_note":
            title = f"LinkedIn Connection Note for {lead.full_name}"
            content = (
                f"Hi {lead.first_name},\n\n"
                f"Admiring the work from {company.company_name}. "
                f"We provide {service_text} for creative studios. "
                f"Would love to connect here on LinkedIn!\n\n"
                f"{signature}"
            )
            suggested_actions = ["Send via LinkedIn", "Copy to Clipboard", "Customize Tone"]

        elif action_type == "first_message":
            title = f"First LinkedIn Message for {lead.full_name}"
            content = (
                f"Hi {lead.first_name},\n\n"
                f"Thanks for connecting! I've been following {company.company_name}'s recent work with interest.\n\n"
                f"We partner with studios as an external capacity unit, covering {service_text}.\n\n"
                f"Would you be open to a brief 10-minute intro call this week or next to explore whether we can support upcoming deliveries?\n\n"
                f"{signature}"
            )
            suggested_actions = ["Send InMail", "Schedule Send", "Attach Capability Deck"]

        elif action_type == "follow_up":
            title = f"Follow-up Message for {lead.full_name}"
            content = (
                f"Hi {lead.first_name},\n\n"
                f"Following up on our previous note regarding {company.company_name}'s upcoming project requirements. "
                f"We can share recent work in {service_text} and would be glad to discuss a small test project when your schedule allows.\n\n"
                f"Do you have 10 minutes for a quick catch-up later this week?\n\n"
                f"{signature}"
            )
            suggested_actions = ["Copy Message", "Log Follow-up Activity", "Set Task Reminder"]

        elif action_type == "email_draft":
            title = f"Email Pitch Draft to {lead.full_name}"
            content = (
                f"Subject: {service_text} capacity for {company.company_name}\n\n"
                f"Dear {lead.first_name},\n\n"
                f"I hope this finds you well.\n\n"
                f"Given {company.company_name}'s work in the industry, I wanted to introduce {studio} as a potential partner.\n\n"
                f"Services configured for this workspace:\n"
                f"{service_text}\n\n"
                f"Could we schedule a brief 15-minute introductory call next week?\n\n"
                f"{signature}"
            )
            suggested_actions = ["Open in Mail Client", "Save as Template", "Copy Email"]

        elif action_type == "meeting_agenda":
            title = f"Meeting Agenda for {lead.full_name} ({company.company_name})"
            content = (
                f"**Meeting Objective:** Introductory discovery and vendor onboarding discussion\n\n"
                f"**Participants:** {_meeting_participants(user, lead)}\n\n"
                f"**Agenda Topics:**\n"
                f"1. **Introductions:** Background on {studio} and the workspace service portfolio.\n"
                f"2. **{company.company_name}'s Upcoming Pipeline:** Current delivery bottlenecks and upcoming slate.\n"
                f"3. **Vendor Model & Security:** Discussion on remote overflow integration, timezone coverage, and compliance requirements.\n"
                f"4. **Pilot/Test Project Scope:** Agreeing on an exploratory test project or rate card discussion.\n"
                f"5. **Next Steps:** Confirm owners and follow-up dates."
            )
            suggested_actions = ["Add to Calendar", "Email Agenda to Lead", "Export PDF"]

        elif action_type == "proposal_note":
            title = f"Proposal Executive Note for {company.company_name}"
            content = (
                f"**Proposal Executive Summary:**\n\n"
                f"Prepared for: {lead.full_name}, {lead.designation}\n"
                f"Company: {company.company_name}\n\n"
                f"Scope, estimate, schedule, and revision terms have not been generated from CRM data. "
                f"Complete these from the approved commercial terms before sending.\n\n"
                f"Services under discussion: {service_text}."
            )
            suggested_actions = ["Attach to Proposal", "Send to Lead", "Revise Terms"]

        else:
            situation_text = custom_situation or "General lead review"
            title = f"Nova Strategy Recommendation for {lead.full_name}"
            content = (
                f"**Analysis of Current Situation:** '{situation_text}'\n\n"
                f"**Recorded context:**\n"
                f"- Contact: {lead.full_name}, {lead.designation} at {company.company_name}\n"
                f"- Relationship stage: {lead.relationship_stage or 'Not recorded'}\n"
                f"- Most recent activity: {recent_activity_desc}\n"
                f"- Recorded hiring signals: {len(hiring)}\n\n"
                f"**Suggested next step:** Confirm the contact's current priorities and propose a small, "
                f"clearly scoped test rather than assuming budget or project details."
            )
            suggested_actions = ["Generate Follow-up Message", "Schedule Task Reminder", "View Lead Timeline"]

        return {
            "status": "success",
            "context_page": "relationships",
            "response_title": title,
            "content": content,
            "suggested_actions": suggested_actions,
            "metadata": {
                "lead_id": lead.id,
                "lead_name": lead.full_name,
                "company_name": company.company_name,
                "relationship_stage": lead.relationship_stage,
                "template_based": True,
                "provider": "template",
            },
        }

    @staticmethod
    def generate_company_intelligence(
        action_type: str,
        company: Company,
        db: Session,
        workspace_id: int,
        user: Optional[User] = None,
        workspace_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        decision_makers = (
            db.query(Lead)
            .filter(
                Lead.workspace_id == workspace_id,
                Lead.company_id == company.id,
                Lead.deleted_at.is_(None),
            )
            .all()
        )
        signals = (
            db.query(Signal)
            .filter(Signal.workspace_id == workspace_id, Signal.company_id == company.id)
            .all()
        )
        opps = (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == workspace_id,
                Opportunity.company_id == company.id,
            )
            .all()
        )

        if action_type == "company_intel":
            title = f"Nova Intelligence Dossier: {company.company_name}"
            location = company.headquarters or ", ".join(
                part for part in (company.city, company.country) if part
            ) or "Not recorded"
            content = (
                f"**Company:** {company.company_name} ({company.company_code or 'No code'})\n"
                f"**Headquarters:** {location}\n"
                f"**Industry:** {company.industry or 'Not recorded'}\n"
                f"**Company size:** {company.company_size or 'Not recorded'} | "
                f"**Estimated revenue:** {company.estimated_revenue or 'Not recorded'}\n"
                f"**Account health score:** "
                f"{f'{company.account_health_score}/100' if company.account_health_score is not None else 'Not assessed'}\n\n"
                f"**Recorded summary:**\n"
                f"{company.ai_summary or company.company_description or 'No company summary has been recorded.'}\n\n"
                f"**Outsourcing profile:**\n"
                f"{f'Recorded model: {company.outsourcing_model}.' if company.outsourcing_model else 'No outsourcing model has been recorded.'}\n"
                f"CRM records linked to this account: {len(decision_makers)} decision maker(s), "
                f"{len(opps)} opportunity(ies), {len(signals)} signal(s)."
            )
            suggested_actions = ["View Fit Matrix", "Contact Primary Decision Maker", "Create Opportunity"]

        elif action_type == "best_services":
            assessment = build_company_assessment(db, workspace_id, company)
            title = f"Top Services to Pitch to {company.company_name}"
            if assessment["assessment_status"] == "insufficient_data" or not assessment["fit_matrix"]:
                content = (
                    f"**Insufficient CRM data for a service assessment.**\n\n"
                    f"{assessment['assessment_note']}\n\n"
                    f"Add a workspace service portfolio and record service-specific opportunities "
                    f"before treating any service as a strong fit."
                )
                suggested_actions = ["Configure Service Portfolio", "Create Opportunity"]
            else:
                lines = [
                    "This is a rule-based summary from the workspace service portfolio and "
                    "recorded opportunities, not an externally verified fit score.",
                    "",
                ]
                for row in assessment["fit_matrix"]:
                    lines.append(
                        f"- **{row['service']}:** {row['opportunity_count']} recorded "
                        f"opportunity(ies), {row['open_opportunity_count']} active, "
                        f"pipeline value {row['pipeline_value']:.2f}."
                    )
                if assessment.get("assessment_note"):
                    lines.extend(["", assessment["assessment_note"]])
                content = "\n".join(lines)
                suggested_actions = ["View Fit Matrix", "Create Opportunity"]
        elif action_type == "who_to_contact":
            title = f"Decision Maker Hierarchy for {company.company_name}"
            if decision_makers:
                lines = [
                    f"**Recorded decision makers ({len(decision_makers)} total):**",
                    "",
                ]
                for dm in decision_makers:
                    lines.append(
                        f"• **{dm.full_name}** - {dm.designation} "
                        f"({dm.department or 'department not recorded'}) | "
                        f"Stage: {dm.relationship_stage or 'not recorded'}"
                    )
                lines.extend(
                    [
                        "",
                        "**Suggested next step:** Review the recorded roles and select the contact "
                        "most relevant to the current opportunity; do not assume decision-making "
                        "authority from job title alone.",
                    ]
                )
                content = "\n".join(lines)
                suggested_actions = ["Open Lead Workspace", "Draft Outreach", "Log Call"]
            else:
                content = (
                    f"No decision makers are recorded for {company.company_name}. "
                    "Add a contact before planning outreach."
                )
                suggested_actions = ["Add Decision Maker"]
        elif action_type == "hiring_signals":
            hiring = [s for s in signals if s.signal_type == "Hiring"]
            title = f"Hiring & Capacity Signals: {company.company_name}"
            if hiring:
                lines = [f"**Recorded hiring signals ({len(hiring)}):**", ""]
                for signal in hiring:
                    relevance = (
                        f" - Relevance: {signal.relevance_score}%"
                        if signal.relevance_score is not None
                        else ""
                    )
                    openings = (
                        f" ({signal.openings_count} opening(s))"
                        if signal.openings_count is not None
                        else ""
                    )
                    lines.append(
                        f"• **{signal.title}**{openings}{relevance}\n  _{signal.description}_"
                    )
                lines.extend(
                    [
                        "",
                        "These are user-recorded signals, not live LinkedIn data. "
                        "Validate relevance before using them in outreach.",
                    ]
                )
                content = "\n".join(lines)
            else:
                content = f"No hiring signals are recorded for {company.company_name}."
            suggested_actions = ["Generate Positioning Pitch", "Set Alert", "View All Signals"]

        else:
            title = f"Recorded Account Context for {company.company_name}"
            content = (
                f"**Account context from CRM records:**\n\n"
                f"- Decision makers: {len(decision_makers)}\n"
                f"- Opportunities: {len(opps)}\n"
                f"- Signals: {len(signals)}\n"
                f"- Industry: {company.industry or 'Not recorded'}\n"
                f"- Relationship status: {company.relationship_status or 'Not recorded'}\n\n"
                f"Insufficient recorded evidence for a specialised strategy. "
                f"Add account research and opportunity context before drafting a pitch."
            )
            suggested_actions = ["Draft Message", "Add Task", "View Opportunities"]

        return {
            "status": "success",
            "context_page": "accounts",
            "response_title": title,
            "content": content,
            "suggested_actions": suggested_actions,
            "metadata": {
                "company_id": company.id,
                "company_name": company.company_name,
                "template_based": True,
                "provider": "template",
                "workspace_name": workspace_name,
            },
        }

    @staticmethod
    def generate_chat_response(
        context_page: str,
        entity_id: Optional[int],
        prompt_action: Optional[str],
        custom_message: Optional[str],
        db: Session,
        workspace_id: int,
        user: Optional[User] = None,
        workspace_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        if context_page == "relationships" and entity_id:
            lead = (
                db.query(Lead)
                .filter(
                    Lead.workspace_id == workspace_id,
                    Lead.id == entity_id,
                    Lead.deleted_at.is_(None),
                )
                .first()
            )
            if lead:
                company = (
                    db.query(Company)
                    .filter(
                        Company.workspace_id == workspace_id,
                        Company.id == lead.company_id,
                        Company.deleted_at.is_(None),
                    )
                    .first()
                )
                if company:
                    return NovaService.generate_outreach(
                        action_type=prompt_action or "situation",
                        lead=lead,
                        company=company,
                        db=db,
                        workspace_id=workspace_id,
                        custom_situation=custom_message,
                        user=user,
                        workspace_name=workspace_name,
                    )

        if context_page == "accounts" and entity_id:
            company = (
                db.query(Company)
                .filter(
                    Company.workspace_id == workspace_id,
                    Company.id == entity_id,
                    Company.deleted_at.is_(None),
                )
                .first()
            )
            if company:
                return NovaService.generate_company_intelligence(
                    action_type=prompt_action or "intel",
                    company=company,
                    db=db,
                    workspace_id=workspace_id,
                    user=user,
                    workspace_name=workspace_name,
                )

        # General / Mission Control / Reports context
        if context_page == "reports":
            report = calculate_monthly_report(db, workspace_id)
            overview = report["month_overview"]
            top_service = report["top_services"][0] if report["top_services"] else None
            content_lines = [
                "**Workspace Performance Synthesis:**",
                "",
                f"• Revenue goal progress: ${overview['revenue_current']:,.0f} of ${overview['revenue_target']:,.0f} "
                f"({overview['revenue_percentage']}%).",
                f"• Pipeline leads: {report['pipeline_funnel'][0]['count']}.",
                f"• Overdue follow-ups: {report['outreach_summary']['overdue_follow_ups']}.",
            ]
            if top_service:
                content_lines.append(
                    f"• Top service by opportunities: {top_service['service']} "
                    f"({top_service['opportunities']} opportunities)."
                )
            content_lines.append(
                "• Use the Reports workspace for the full scoped funnel, regions and services."
            )
            return {
                "status": "success",
                "context_page": "reports",
                "response_title": "Nova Workspace Performance Brief",
                "content": "\n".join(content_lines),
                "suggested_actions": ["View Full Funnel", "Export CSV Report", "Open Relationships"],
                "metadata": {
                    "workspace_id": workspace_id,
                    "template_based": True,
                    "provider": "template",
                },
            }

        # Default Mission Control Copilot
        pending_tasks = (
            db.query(Task)
            .filter(Task.workspace_id == workspace_id, Task.status == "Pending")
            .all()
        )
        follow_ups = [
            task
            for task in pending_tasks
            if "follow" in (task.task_type or "").lower()
            and task.due_date is not None
        ]
        leads = (
            db.query(Lead)
            .filter(
                Lead.workspace_id == workspace_id,
                Lead.deleted_at.is_(None),
            )
            .all()
        )
        top_lead = sorted(
            [lead for lead in leads if lead.next_follow_up_at is not None],
            key=lambda lead: lead.next_follow_up_at,
        )[0] if any(lead.next_follow_up_at is not None for lead in leads) else (leads[0] if leads else None)

        if top_lead is not None:
            top_company = (
                db.query(Company)
                .filter(
                    Company.workspace_id == workspace_id,
                    Company.id == top_lead.company_id,
                )
                .first()
            )
            top_priority_line = (
                f"• **{top_lead.full_name}**"
                + (f" at **{top_company.company_name}**" if top_company else "")
                + " is the next relationship to review."
            )
            recommended = f"Open {top_lead.full_name}'s relationship record."
        else:
            top_priority_line = "• No active lead context is available in this workspace."
            recommended = "Add a company or lead to begin the workspace pipeline."

        return {
            "status": "success",
            "context_page": "mission_control",
            "response_title": "Workspace Morning Brief",
            "content": (
                f"You have **{len(follow_ups)} follow-up tasks** and "
                f"**{len(leads)} workspace leads**.\n\n"
                "**Top Priority:**\n"
                f"{top_priority_line}\n\n"
                "**Suggested Focus:**\n"
                "• Review due follow-ups.\n"
                "• Update the next action on active opportunities.\n"
                "• Keep relationship notes current."
            ),
            "suggested_actions": ["Start Working", "View Overdue Follow-ups", "Open Relationships"],
            "metadata": {
                "workspace_id": workspace_id,
                "template_based": True,
                "provider": "template",
            },
        }
