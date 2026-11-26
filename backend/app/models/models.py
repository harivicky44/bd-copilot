import datetime
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from backend.app.database import Base


def utcnow():
    """Naive UTC timestamp matching the existing schema.

    Phase 2 will migrate the application to timezone-aware UTC. Keeping the
    legacy representation here avoids mixing datetime representations during
    the tenancy migration.
    """
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    designation = Column(String(255), default="BD Director")
    timezone = Column(String(100), default="America/New_York")
    avatar = Column(String(500), nullable=True)
    password_hash = Column(String(255), nullable=True)
    email_verified_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    last_login_at = Column(DateTime, nullable=True)
    failed_login_count = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    leads = relationship("Lead", back_populates="owner", foreign_keys="Lead.owner_id")
    tasks = relationship("Task", back_populates="owner", foreign_keys="Task.owner_id")
    workspace_memberships = relationship(
        "WorkspaceMembership",
        back_populates="user",
        foreign_keys="WorkspaceMembership.user_id",
    )
    owned_workspaces = relationship(
        "Workspace",
        back_populates="owner",
        foreign_keys="Workspace.owner_user_id",
    )
    sessions = relationship(
        "UserSession",
        back_populates="user",
        foreign_keys="UserSession.user_id",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "UserToken",
        back_populates="user",
        foreign_keys="UserToken.user_id",
        cascade="all, delete-orphan",
    )


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        Index("ix_workspaces_owner_user_id", "owner_user_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), nullable=False, unique=True, index=True)
    owner_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_demo = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    deleted_at = Column(DateTime, nullable=True)

    owner = relationship(
        "User",
        back_populates="owned_workspaces",
        foreign_keys=[owner_user_id],
    )
    memberships = relationship(
        "WorkspaceMembership",
        back_populates="workspace",
        foreign_keys="WorkspaceMembership.workspace_id",
        cascade="all, delete-orphan",
    )
    invitations = relationship(
        "WorkspaceInvitation",
        back_populates="workspace",
        foreign_keys="WorkspaceInvitation.workspace_id",
        cascade="all, delete-orphan",
    )


class WorkspaceMembership(Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_memberships_workspace_user"),
        CheckConstraint(
            "role IN ('Owner', 'Admin', 'Manager', 'Member', 'Viewer')",
            name="ck_workspace_memberships_role",
        ),
        CheckConstraint(
            "status IN ('active', 'invited', 'suspended')",
            name="ck_workspace_memberships_status",
        ),
        Index("ix_workspace_memberships_user_id", "user_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role = Column(String(20), nullable=False, default="Member")
    status = Column(String(20), nullable=False, default="active")
    invited_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    joined_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship(
        "Workspace",
        back_populates="memberships",
        foreign_keys=[workspace_id],
    )
    user = relationship(
        "User",
        back_populates="workspace_memberships",
        foreign_keys=[user_id],
    )
    invited_by = relationship("User", foreign_keys=[invited_by_user_id])


class WorkspaceInvitation(Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (
        CheckConstraint(
            "role IN ('Admin', 'Manager', 'Member', 'Viewer')",
            name="ck_workspace_invitations_role",
        ),
        Index("ix_workspace_invitations_workspace_email", "workspace_id", "email_normalized"),
        Index("ix_workspace_invitations_expires_at", "expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    email_normalized = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="Member")
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    invited_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    accepted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship(
        "Workspace",
        back_populates="invitations",
        foreign_keys=[workspace_id],
    )
    invited_by = relationship("User", foreign_keys=[invited_by_user_id])
    accepted_by = relationship("User", foreign_keys=[accepted_by_user_id])


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_id", "user_id"),
        Index("ix_user_sessions_expires_at", "expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    csrf_token_hash = Column(String(128), nullable=False)
    active_workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    last_seen_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(500), nullable=True)

    user = relationship(
        "User",
        back_populates="sessions",
        foreign_keys=[user_id],
    )
    active_workspace = relationship("Workspace", foreign_keys=[active_workspace_id])


class UserToken(Base):
    __tablename__ = "user_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('email_verification', 'password_reset')",
            name="ck_user_tokens_purpose",
        ),
        Index("ix_user_tokens_user_id", "user_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    purpose = Column(String(50), nullable=False)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    user = relationship(
        "User",
        back_populates="tokens",
        foreign_keys=[user_id],
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_workspace_created", "workspace_id", "created_at"),
        Index("ix_audit_events_workspace_actor", "workspace_id", "actor_user_id"),
        Index("ix_audit_events_action_created", "action", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action = Column(String(100), nullable=False)
    entity_type = Column(String(100), nullable=True)
    entity_id = Column(Integer, nullable=True)
    metadata_json = Column(Text, nullable=True)
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    actor = relationship("User", foreign_keys=[actor_user_id])


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        Index("ix_companies_workspace_name", "workspace_id", "company_name"),
        Index("ix_companies_workspace_code", "workspace_id", "company_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_code = Column(String(50), index=True, nullable=True)  # EDITABLE! e.g., DEMO01, CSA, DEMO02
    company_name = Column(String(255), index=True, nullable=False)
    website = Column(String(255), nullable=True)
    linkedin_url = Column(String(500), nullable=True)
    headquarters = Column(String(255), nullable=True)
    country = Column(String(100), default="United Kingdom")
    city = Column(String(100), default="London")
    industry = Column(String(150), default="Advertising / Commercial Production")
    company_size = Column(String(50), default="51 - 200")
    estimated_revenue = Column(String(50), default="$10M - $50M")
    ownership = Column(String(100), default="Private")
    target_tier = Column(String(50), default="Tier 1")
    priority = Column(String(50), default="High")  # High, Medium, Low
    relationship_status = Column(String(50), default="Active")  # Active, Prospect, Nurturing, Inactive
    company_description = Column(Text, nullable=True)
    ai_summary = Column(Text, nullable=True)
    account_health_score = Column(Integer, default=85)  # 0-100 score
    founded_year = Column(String(20), default="2006")
    outsourcing_model = Column(String(100), default="Project Based")
    preferred_regions = Column(String(200), default="Europe, North America, APAC")
    owner_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    owner = relationship("User", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    leads = relationship("Lead", back_populates="company", cascade="all, delete-orphan")
    activities = relationship("Activity", back_populates="company", cascade="all, delete-orphan")
    opportunities = relationship("Opportunity", back_populates="company", cascade="all, delete-orphan")
    signals = relationship("Signal", back_populates="company", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="company", cascade="all, delete-orphan")


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_workspace_company", "workspace_id", "company_id"),
        Index("ix_leads_workspace_stage", "workspace_id", "relationship_stage"),
        Index("ix_leads_workspace_owner", "workspace_id", "owner_id"),
        Index("ix_leads_workspace_email", "workspace_id", "email"),
        Index("ix_leads_workspace_linkedin", "workspace_id", "linkedin_url"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    full_name = Column(String(255), index=True, nullable=False)
    designation = Column(String(255), nullable=False)  # e.g., Executive Producer, Head of Production
    department = Column(String(150), default="Production")  # Production, Creative, VFX, Management
    linkedin_url = Column(String(500), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(100), nullable=True)
    location = Column(String(255), default="London, UK")
    avatar = Column(String(500), nullable=True)
    relationship_stage = Column(String(100), default="In Conversation")
    # Allowed stages: Connected, In Conversation, Follow-up, Prospects, Future Prospects, Connection Pending, DND, No Benefit
    priority = Column(String(50), default="High")  # High Priority, Medium, Low
    is_starred = Column(Boolean, default=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_activity_at = Column(DateTime, nullable=True)
    next_follow_up_at = Column(DateTime, nullable=True)
    ai_relationship_summary = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="leads")
    owner = relationship("User", back_populates="leads", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    activities = relationship("Activity", back_populates="lead", cascade="all, delete-orphan")
    opportunities = relationship("Opportunity", back_populates="lead")
    tasks = relationship("Task", back_populates="lead", cascade="all, delete-orphan")


class Activity(Base):
    __tablename__ = "activities"
    __table_args__ = (
        Index("ix_activities_workspace_company", "workspace_id", "company_id"),
        Index("ix_activities_workspace_lead", "workspace_id", "lead_id"),
        Index("ix_activities_workspace_date", "workspace_id", "activity_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    activity_type = Column(String(100), nullable=False)
    # Types: Connection Request, Connection Accepted, LinkedIn Message, LinkedIn Reply, Email Sent, Email Reply, Meeting, Proposal, File Shared, Follow-up, Note, Status Change
    channel = Column(String(50), default="LinkedIn")  # LinkedIn, Email, Meeting, Phone, System
    subject = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)  # JSON metadata (e.g. file name, duration, post preview)
    activity_date = Column(DateTime, default=utcnow)
    created_by = Column(String(100), default="Demo Owner")
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    lead = relationship("Lead", back_populates="activities")
    company = relationship("Company", back_populates="activities")
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        Index("ix_opportunities_workspace_company", "workspace_id", "company_id"),
        Index("ix_opportunities_workspace_stage", "workspace_id", "stage"),
        Index("ix_opportunities_workspace_status", "workspace_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    opportunity_type = Column(String(100), nullable=False)
    # Types: Commercial VFX, 3D Asset Creation, Paint & Roto, Animation, AI Production, VR/XR
    subtype = Column(String(150), nullable=True)
    # AI subtypes: AI Commercial, AI Product Film, AI 2D Animation, AI 3D Animation, AI Hybrid Production, AI Concept Development
    # Asset subtypes: 2D Asset, 3D Asset
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    estimated_value = Column(Float, default=0.0)
    probability = Column(Integer, default=50)  # 0 to 100%
    stage = Column(String(100), default="Qualification")  # Discovery, Qualification, In Discussion, Proposal Sent, Pilot/Test, Won, Lost
    status = Column(String(50), default="Active")  # Active, Won, Lost, Paused
    fit_score = Column(Integer, default=85)
    confidence = Column(String(50), default="High")
    why_it_fits = Column(Text, nullable=True)
    suggested_approach = Column(Text, nullable=True)
    next_action = Column(String(255), nullable=True)
    expected_close_date = Column(DateTime, nullable=True)
    owner_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="opportunities")
    lead = relationship("Lead", back_populates="opportunities")
    owner = relationship("User", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_workspace_status", "workspace_id", "status"),
        Index("ix_tasks_workspace_due", "workspace_id", "due_date"),
        Index("ix_tasks_workspace_owner", "workspace_id", "owner_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    task_type = Column(String(100), default="Follow-up")
    # Types: Overdue Follow-up, Reply Awaiting Response, Connection Request, Meeting to Prepare, Proposal Due, Account Research, General
    due_date = Column(DateTime, nullable=True)
    priority = Column(String(50), default="High")  # Urgent, High, Medium, Low
    status = Column(String(50), default="Pending")  # Pending, In Progress, Completed, Cancelled
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    lead = relationship("Lead", back_populates="tasks")
    company = relationship("Company", back_populates="tasks")
    owner = relationship("User", back_populates="tasks", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        UniqueConstraint("workspace_id", "goal_key", name="uq_goals_workspace_goal_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    goal_key = Column(String(100), nullable=False)  # weekly_intro_calls, monthly_test_projects, monthly_new_clients, monthly_revenue, outreach_target, reply_rate_target
    title = Column(String(255), nullable=False)
    target_value = Column(Float, default=1.0)
    current_value = Column(Float, default=0.0)
    period = Column(String(50), default="Monthly")  # Weekly, Monthly, Quarterly, Annual
    unit = Column(String(50), default="count")  # count, USD, percent
    is_active = Column(Boolean, default=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        Index("ix_signals_workspace_date", "workspace_id", "signal_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    signal_type = Column(String(100), nullable=False)  # Hiring, New Campaign, New Project, Company News, Leadership Post, Expansion, Partnership, LinkedIn Activity
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    source_url = Column(String(500), nullable=True)
    position_role = Column(String(150), nullable=True)  # For hiring: Senior Compositor, VFX Producer, etc.
    openings_count = Column(Integer, default=1)
    relevance_score = Column(Integer, default=90)  # 0-100
    signal_date = Column(DateTime, default=utcnow)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="signals")
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Setting(Base):
    __tablename__ = "settings"
    __table_args__ = (
        UniqueConstraint("workspace_id", "key", name="uq_settings_workspace_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    key = Column(String(100), nullable=False)
    category = Column(String(100), default="General")  # Markets, Services, Pipeline, NovaAI, Integrations, Profile
    value_json = Column(Text, nullable=False)
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])
