from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from backend.app.models.models import Lead, Company, Activity, Opportunity, Signal, Task
from backend.app.services.report_calculator import calculate_monthly_report

class NovaService:
    @staticmethod
    def generate_outreach(
        action_type: str,
        lead: Lead,
        company: Company,
        db: Session,
        workspace_id: int,
        custom_situation: Optional[str] = None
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

        if action_type == "connection_note":
            title = f"LinkedIn Connection Note for {lead.full_name}"
            content = (
                f"Hi {lead.first_name},\n\n"
                f"Admiring the high-caliber creative output from {company.company_name}. "
                f"We specialize in high-end VFX, 3D asset creation, and rapid AI commercial workflows for leading creative studios. "
                f"Would love to connect here on LinkedIn!\n\n"
                f"Best,\nDemo Owner"
            )
            suggested_actions = ["Send via LinkedIn", "Copy to Clipboard", "Customize Tone"]

        elif action_type == "first_message":
            title = f"First LinkedIn Message for {lead.full_name}"
            content = (
                f"Hi {lead.first_name},\n\n"
                f"Thanks for connecting! I've been following {company.company_name}'s recent commercial campaigns with great interest.\n\n"
                f"We partner with studios as an external overflow capacity unit—handling paint & roto, complex compositing, and photorealistic 3D assets with fast UK-timezone turnaround.\n\n"
                f"Would you be open to a brief 10-minute intro call this week or next to explore if we can support upcoming deliveries?\n\n"
                f"Best,\nDemo Owner"
            )
            suggested_actions = ["Send InMail", "Schedule Send", "Attach Capability Deck"]

        elif action_type == "follow_up":
            title = f"Follow-up Message for {lead.full_name}"
            if "September" in (lead.ai_relationship_summary or "") or "September" in recent_activity_desc:
                content = (
                    f"Hi {lead.first_name},\n\n"
                    f"Hope your August commercial deliveries are going smoothly! Following up as mentioned for September.\n\n"
                    f"We currently have dedicated senior Nuke compositing and 3D asset capacity reserved for commercial overflow. "
                    f"We'd love to take on a quick 1-shot test or exploratory sequence to showcase our quality and turnaround.\n\n"
                    f"Do you have 10 minutes for a quick catch-up later this week?\n\n"
                    f"Best regards,\nDemo"
                )
            else:
                content = (
                    f"Hi {lead.first_name},\n\n"
                    f"Following up on our previous note regarding {company.company_name}'s upcoming project requirements. "
                    f"We recently completed a commercial sequence with tight turnaround and wanted to share our latest breakdown reel.\n\n"
                    f"Let me know if you'd be open to reviewing a quick test project when your schedule allows.\n\n"
                    f"Best,\nDemo"
                )
            suggested_actions = ["Copy Message", "Log Follow-up Activity", "Set Task Reminder"]

        elif action_type == "email_draft":
            title = f"Email Pitch Draft to {lead.full_name}"
            content = (
                f"Subject: VFX & Commercial Overflow Capacity for {company.company_name}\n\n"
                f"Dear {lead.first_name},\n\n"
                f"I hope this finds you well.\n\n"
                f"Given {company.company_name}'s stellar track record in high-end commercial production, I wanted to introduce Demo Studio as a dedicated visual effects & creative technology partner.\n\n"
                f"Our specialized services include:\n"
                f"• Commercial VFX (High-end Compositing, Clean-up, Roto/Paint)\n"
                f"• Photorealistic 3D Asset Creation (Hard Surface, Environment & LookDev)\n"
                f"• AI Production & Style Exploration (AI Commercials & Rapid Animatic Concepting)\n\n"
                f"We operate on a secure, ISO-aligned pipeline designed to seamlessly integrate into your existing studio workflow.\n\n"
                f"Could we schedule a brief 15-minute introductory call next Tuesday or Thursday?\n\n"
                f"Warm regards,\n\n"
                f"Demo Owner\n"
                f"BD Director | StressFree BD Copilot\n"
                f"demo.owner@example.test"
            )
            suggested_actions = ["Open in Mail Client", "Save as Template", "Copy Email"]

        elif action_type == "meeting_agenda":
            title = f"Meeting Agenda for {lead.full_name} ({company.company_name})"
            content = (
                f"**Meeting Objective:** Introductory Discovery & Vendor Onboarding Discussion\n\n"
                f"**Participants:** Demo Owner (BD Director) & {lead.full_name} ({lead.designation}, {company.company_name})\n\n"
                f"**Agenda Topics:**\n"
                f"1. **Studio Introductions (3 mins):** Brief background on Demo Studio's commercial VFX & AI capabilities.\n"
                f"2. **{company.company_name}'s Upcoming Pipeline (5 mins):** Current delivery bottlenecks, upcoming Q3/Q4 commercial & episodic slate.\n"
                f"3. **Vendor Model & Security (3 mins):** Discussion on remote overflow integration, timezone advantage, and TPN/ISO compliance.\n"
                f"4. **Pilot/Test Project Scope (3 mins):** Agreeing on an exploratory 1-shot test project or rate card agreement.\n"
                f"5. **Next Steps (1 min):** NDA sign-off and production schedule alignment."
            )
            suggested_actions = ["Add to Calendar", "Email Agenda to Lead", "Export PDF"]

        elif action_type == "proposal_note":
            title = f"Proposal Executive Note for {company.company_name}"
            content = (
                f"**Proposal Executive Summary:**\n\n"
                f"Prepared for: {lead.full_name}, {lead.designation}\n"
                f"Company: {company.company_name}\n\n"
                f"We are pleased to submit our comprehensive scope and estimate for the upcoming commercial campaign. "
                f"Our estimate reflects dedicated senior compositor allocation, supervisor reviews, and guaranteed 48-hour turnarounds on initial slap comps.\n\n"
                f"Key Milestone: 100% QA check before delivery with zero charge on minor conform revisions."
            )
            suggested_actions = ["Attach to Proposal", "Send to Lead", "Revise Terms"]

        else:
            # Situation input
            situation_text = custom_situation or "General lead review"
            title = f"Nova Strategy Recommendation for {lead.full_name}"
            content = (
                f"**Analysis of Current Situation:** '{situation_text}'\n\n"
                f"**Recommended Strategy for {lead.full_name}:**\n"
                f"1. **Acknowledge Context:** Mention their recent response or role at {company.company_name}.\n"
                f"2. **Offer Low Friction Entry:** Propose an exploratory test shot rather than a massive long-term contract.\n"
                f"3. **Leverage Studio Signals:** Reference {company.company_name}'s current expansion and offer immediate bandwidth relief."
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
                "relationship_stage": lead.relationship_stage
            }
        }

    @staticmethod
    def generate_company_intelligence(
        action_type: str,
        company: Company,
        db: Session,
        workspace_id: int,
    ) -> Dict[str, Any]:
        decision_makers = (
            db.query(Lead)
            .filter(Lead.workspace_id == workspace_id, Lead.company_id == company.id)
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
            content = (
                f"**Company:** {company.company_name} ({company.company_code or 'N/A'})\n"
                f"**Headquarters:** {company.headquarters or company.city + ', ' + company.country}\n"
                f"**Industry:** {company.industry}\n"
                f"**Estimated Size:** {company.company_size} | Revenue: {company.estimated_revenue}\n"
                f"**Account Health Score:** {company.account_health_score}/100\n\n"
                f"**Executive Summary:**\n"
                f"{company.ai_summary or company.company_description}\n\n"
                f"**Outsourcing Profile:**\n"
                f"Prefers {company.outsourcing_model} with dedicated external roster. "
                f"High potential for Traditional VFX overflow (Paint & Roto, Multi-pass Comp) and AI Commercial exploratory pilots."
            )
            suggested_actions = ["View Fit Matrix", "Contact Primary Decision Maker", "Create Opportunity"]

        elif action_type == "best_services":
            title = f"Top Services to Pitch to {company.company_name}"
            content = (
                f"Based on {company.company_name}'s project history and current market signals:\n\n"
                f"1. **Commercial VFX & Compositing (95% Fit):** Direct match for high-volume commercial turnaround.\n"
                f"2. **3D Asset Creation (88% Fit):** High demand for photorealistic product models and stylized assets.\n"
                f"3. **AI Commercial Production (84% Fit):** Studio is actively exploring hybrid generative tools for early animatics and style frames.\n"
                f"4. **2D/3D Animation (72% Fit):** Secondary opportunity for broadcast animated shorts."
            )
            suggested_actions = ["Pitch Commercial VFX", "Pitch AI Workflow", "Share Rate Card"]

        elif action_type == "who_to_contact":
            dm_names = ", ".join([f"{dm.full_name} ({dm.designation})" for dm in decision_makers[:3]])
            title = f"Decision Maker Hierarchy for {company.company_name}"
            content = (
                f"**Primary Decision Makers Identified ({len(decision_makers)} total):**\n\n"
                + "\n".join([f"• **{dm.full_name}** - {dm.designation} ({dm.department}) | Stage: {dm.relationship_stage}" for dm in decision_makers])
                + f"\n\n**Recommended Outreach Order:**\n"
                f"1. Start with **Executive Producer / Head of Production** for vendor roster approvals.\n"
                f"2. Engage **VFX Supervisor** with technical breakdown reels and quality proof."
            )
            suggested_actions = ["Open Lead Workspace", "Draft Outreach", "Log Call"]

        elif action_type == "hiring_signals":
            hiring = [s for s in signals if s.signal_type == "Hiring"]
            title = f"Hiring & Capacity Signals: {company.company_name}"
            if hiring:
                content = (
                    f"**Detected Active Openings ({len(hiring)}):**\n\n"
                    + "\n".join([f"• **{h.title}** ({h.openings_count} opening(s)) - Relevance Score: {h.relevance_score}%\n  _{h.description}_" for h in hiring])
                    + "\n\n**BD Strategic Implication:**\n"
                    "Active recruitment in production and compositing signals immediate pipeline capacity pressure. Pitch external vendor support to avoid project delays."
                )
            else:
                content = f"No active recruitment signals recorded in the last 30 days for {company.company_name}."
            suggested_actions = ["Generate Positioning Pitch", "Set Alert", "View All Signals"]

        else:
            title = f"Outreach Strategy for {company.company_name}"
            content = (
                f"**Strategic Battlecard for {company.company_name}:**\n\n"
                f"• **Key Pain Point:** Tight commercial delivery deadlines requiring reliable burst capacity.\n"
                f"• **Unique Selling Proposition:** ISO-compliant remote prep team + overnight delivery speed.\n"
                f"• **Recommended Action:** Reach out to Head of Production with a 1-shot free test proposal."
            )
            suggested_actions = ["Draft Message", "Add Task", "View Opportunities"]

        return {
            "status": "success",
            "context_page": "accounts",
            "response_title": title,
            "content": content,
            "suggested_actions": suggested_actions,
            "metadata": {"company_id": company.id, "company_name": company.company_name}
        }

    @staticmethod
    def generate_chat_response(
        context_page: str,
        entity_id: Optional[int],
        prompt_action: Optional[str],
        custom_message: Optional[str],
        db: Session,
        workspace_id: int,
    ) -> Dict[str, Any]:
        if context_page == "relationships" and entity_id:
            lead = (
                db.query(Lead)
                .filter(Lead.workspace_id == workspace_id, Lead.id == entity_id)
                .first()
            )
            if lead:
                company = (
                    db.query(Company)
                    .filter(
                        Company.workspace_id == workspace_id,
                        Company.id == lead.company_id,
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
                    )

        if context_page == "accounts" and entity_id:
            company = (
                db.query(Company)
                .filter(
                    Company.workspace_id == workspace_id,
                    Company.id == entity_id,
                )
                .first()
            )
            if company:
                return NovaService.generate_company_intelligence(
                    action_type=prompt_action or "intel",
                    company=company,
                    db=db,
                    workspace_id=workspace_id,
                )

        # General / Mission Control / Reports context
        if context_page == "reports":
            report = calculate_monthly_report(db, workspace_id)
            overview = report["month_overview"]
            top_service = report["top_services"][0] if report["top_services"] else None
            content_lines = [
                "**Workspace Performance Synthesis:**",
                "",
                f"• Revenue: ${overview['revenue_current']:,.0f} of ${overview['revenue_target']:,.0f} "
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
                "metadata": {"workspace_id": workspace_id},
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
        leads = db.query(Lead).filter(Lead.workspace_id == workspace_id).all()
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
            "metadata": {"workspace_id": workspace_id},
        }
