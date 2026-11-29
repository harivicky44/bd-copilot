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
    text,
)
from sqlalchemy.orm import relationship
from backend.app.database import Base


def utcnow():
    """Return the legacy-compatible naive UTC timestamp used for storage.

    SQLite columns remain naive UTC for compatibility with existing rows.
    API serialization attaches UTC and emits an explicit ``Z`` suffix, while
    user-facing date ranges are converted from IANA timezones at the boundary.
    """
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_pending_email",
            "pending_email",
            unique=True,
            sqlite_where=text("pending_email IS NOT NULL"),
            postgresql_where=text("pending_email IS NOT NULL"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    designation = Column(String(255), nullable=True)
    timezone = Column(String(100), default="UTC")
    avatar = Column(String(500), nullable=True)
    password_hash = Column(String(255), nullable=True)
    email_verified_at = Column(DateTime, nullable=True)
    pending_email = Column(String(255), nullable=True)
    deletion_requested_at = Column(DateTime, nullable=True)
    anonymized_at = Column(DateTime, nullable=True)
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
    deletion_requested_at = Column(DateTime, nullable=True)
    deletion_scheduled_for = Column(DateTime, nullable=True)
    deletion_requested_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deletion_reason = Column(String(500), nullable=True)
    deletion_cancelled_at = Column(DateTime, nullable=True)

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
    email_normalized = Column(String(255), nullable=True)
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
        Index(
            "ix_audit_events_workspace_entity_created",
            "workspace_id",
            "entity_type",
            "entity_id",
            "created_at",
        ),
        Index(
            "ix_audit_events_workspace_action_created",
            "workspace_id",
            "action",
            "created_at",
        ),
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


class EmailOutbox(Base):
    """Transactional email queue with encrypted bearer-link payloads."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'retry_scheduled', "
            "'failed', 'cancelled')",
            name="ck_email_outbox_status",
        ),
        Index("ix_email_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_email_outbox_recipient_created", "recipient_email", "created_at"),
        Index("ix_email_outbox_invitation_status", "invitation_id", "status"),
        Index("ix_email_outbox_dedupe_status", "deduplication_key", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    invitation_id = Column(
        Integer,
        ForeignKey("workspace_invitations.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    recipient_email = Column(String(255), nullable=False)
    template_type = Column(String(40), nullable=False)
    status = Column(String(30), nullable=False, default="pending")
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    next_attempt_at = Column(DateTime, nullable=True)
    processing_started_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    sent_at = Column(DateTime, nullable=True)
    last_error_category = Column(String(60), nullable=True)
    deduplication_key = Column(String(160), nullable=True)
    encrypted_payload = Column(Text, nullable=True)
    encryption_key_version = Column(Integer, nullable=True)


class EmailRequestCooldown(Base):
    """Database-backed cooldown shared by multiple application workers."""

    __tablename__ = "email_request_cooldowns"
    __table_args__ = (
        UniqueConstraint("key", name="uq_email_request_cooldowns_key"),
        Index("ix_email_request_cooldowns_last_requested", "last_requested_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(160), nullable=False)
    last_requested_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class PlatformSecurityEvent(Base):
    """Append-only platform/account security event outside workspace audit.

    Operator CLI actions have no authenticated workspace user. They are
    attributed with ``operator_label`` rather than a forged user ID. These
    records are intentionally not exposed by workspace audit APIs.
    """

    __tablename__ = "platform_security_events"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('user', 'operator', 'system')",
            name="ck_platform_security_events_actor_type",
        ),
        CheckConstraint(
            "source IN ('api', 'cli', 'system')",
            name="ck_platform_security_events_source",
        ),
        Index(
            "ix_platform_security_events_type_created",
            "event_type",
            "created_at",
        ),
        Index(
            "ix_platform_security_events_target_created",
            "target_user_id",
            "created_at",
        ),
        Index(
            "ix_platform_security_events_operator_created",
            "operator_label",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(80), nullable=False)
    actor_type = Column(String(20), nullable=False)
    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    operator_label = Column(String(120), nullable=True)
    target_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason = Column(String(500), nullable=True)
    source = Column(String(20), nullable=False, default="api")
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    actor_user = relationship("User", foreign_keys=[actor_user_id])
    target_user = relationship("User", foreign_keys=[target_user_id])
    workspace = relationship("Workspace", foreign_keys=[workspace_id])


class DataProvenance(Base):
    """Field-level provenance for important CRM values.

    ``field_name == ""`` marks a record-level provenance entry. The table is
    intentionally append/update based and never stores secrets.
    """

    __tablename__ = "data_provenance"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "entity_type",
            "entity_id",
            "field_name",
            name="uq_data_provenance_workspace_entity_field",
        ),
        Index(
            "ix_data_provenance_workspace_entity",
            "workspace_id",
            "entity_type",
            "entity_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type = Column(String(60), nullable=False)
    entity_id = Column(Integer, nullable=False)
    field_name = Column(String(100), nullable=False, default="")
    source = Column(String(30), nullable=False)
    source_detail = Column(String(500), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    verified_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    verified_by = relationship("User", foreign_keys=[verified_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])



class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        Index("ix_companies_workspace_name", "workspace_id", "company_name"),
        Index("ix_companies_workspace_code", "workspace_id", "company_code"),
        Index("ix_companies_workspace_deleted", "workspace_id", "deleted_at"),
        Index(
            "ix_companies_workspace_deleted_updated",
            "workspace_id",
            "deleted_at",
            "updated_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_code = Column(String(50), index=True, nullable=True)  # EDITABLE! e.g., ETC001, CSA, FS01
    company_name = Column(String(255), index=True, nullable=False)
    website = Column(String(255), nullable=True)
    linkedin_url = Column(String(500), nullable=True)
    headquarters = Column(String(255), nullable=True)
    country = Column(String(100), nullable=True)
    city = Column(String(100), nullable=True)
    industry = Column(String(150), nullable=True)
    company_size = Column(String(50), nullable=True)
    estimated_revenue = Column(String(50), nullable=True)
    ownership = Column(String(100), nullable=True)
    target_tier = Column(String(50), nullable=True)
    priority = Column(String(50), nullable=True)  # High, Medium, Low
    relationship_status = Column(String(50), nullable=True)  # Active, Prospect, Nurturing, Inactive
    company_description = Column(Text, nullable=True)
    ai_summary = Column(Text, nullable=True)
    account_health_score = Column(Integer, nullable=True)  # 0-100 score when assessed
    founded_year = Column(String(20), nullable=True)
    outsourcing_model = Column(String(100), nullable=True)
    preferred_regions = Column(String(200), nullable=True)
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
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    owner = relationship("User", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])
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
        Index("ix_leads_workspace_deleted", "workspace_id", "deleted_at"),
        Index(
            "ix_leads_workspace_deleted_updated",
            "workspace_id",
            "deleted_at",
            "updated_at",
        ),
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
    department = Column(String(150), nullable=True)  # Production, Creative, VFX, Management
    linkedin_url = Column(String(500), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(100), nullable=True)
    location = Column(String(255), nullable=True)
    avatar = Column(String(500), nullable=True)
    relationship_stage = Column(String(100), nullable=True)
    # Allowed stages: Connected, In Conversation, Follow-up, Prospects, Future Prospects, Connection Pending, DND, No Benefit
    priority = Column(String(50), nullable=True)  # High Priority, Medium, Low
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
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="leads")
    owner = relationship("User", back_populates="leads", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])
    activities = relationship("Activity", back_populates="lead", cascade="all, delete-orphan")
    opportunities = relationship("Opportunity", back_populates="lead")
    tasks = relationship("Task", back_populates="lead", cascade="all, delete-orphan")


class Activity(Base):
    __tablename__ = "activities"
    __table_args__ = (
        Index("ix_activities_workspace_company", "workspace_id", "company_id"),
        Index("ix_activities_workspace_lead", "workspace_id", "lead_id"),
        Index("ix_activities_workspace_opportunity", "workspace_id", "opportunity_id"),
        Index("ix_activities_workspace_date", "workspace_id", "activity_date"),
        Index("ix_activities_workspace_deleted", "workspace_id", "deleted_at"),
        Index(
            "ix_activities_workspace_deleted_date",
            "workspace_id",
            "deleted_at",
            "activity_date",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    opportunity_id = Column(
        Integer,
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    activity_type = Column(String(100), nullable=False)
    # Types: Connection Request, Connection Accepted, LinkedIn Message, LinkedIn Reply, Email Sent, Email Reply, Meeting, Call, Proposal, File Shared, Follow-up, Note, Status Change, Other
    channel = Column(String(50), nullable=True)  # LinkedIn, Email, Meeting, Phone, System
    subject = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)  # JSON metadata (e.g. file name, duration, post preview)
    activity_date = Column(DateTime, default=utcnow)
    created_by = Column(String(100), nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    lead = relationship("Lead", back_populates="activities")
    company = relationship("Company", back_populates="activities")
    opportunity = relationship("Opportunity", back_populates="activities")
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        Index("ix_opportunities_workspace_company", "workspace_id", "company_id"),
        Index("ix_opportunities_workspace_stage", "workspace_id", "stage"),
        Index("ix_opportunities_workspace_status", "workspace_id", "status"),
        Index("ix_opportunities_workspace_owner", "workspace_id", "owner_id"),
        Index("ix_opportunities_workspace_currency", "workspace_id", "currency"),
        Index("ix_opportunities_workspace_deleted", "workspace_id", "deleted_at"),
        Index(
            "ix_opportunities_workspace_deleted_updated",
            "workspace_id",
            "deleted_at",
            "updated_at",
        ),
        Index("ix_opportunities_workspace_lead", "workspace_id", "lead_id"),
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
    estimated_value = Column(Float, nullable=True)
    currency = Column(String(3), nullable=True)
    probability = Column(Integer, nullable=True)  # 0 to 100% when assessed
    stage = Column(String(100), nullable=True)  # Discovery, Qualification, In Discussion, Proposal Sent, Pilot/Test, Won, Lost
    status = Column(String(50), nullable=True)  # Active, Won, Lost, Paused
    fit_score = Column(Integer, nullable=True)
    confidence = Column(String(50), nullable=True)
    why_it_fits = Column(Text, nullable=True)
    suggested_approach = Column(Text, nullable=True)
    next_action = Column(String(255), nullable=True)
    expected_close_date = Column(DateTime, nullable=True)
    outcome_at = Column(DateTime, nullable=True)
    outcome_reason = Column(Text, nullable=True)
    outcome_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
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
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="opportunities")
    lead = relationship("Lead", back_populates="opportunities")
    owner = relationship("User", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    outcome_by = relationship("User", foreign_keys=[outcome_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])
    activities = relationship("Activity", back_populates="opportunity")
    tasks = relationship("Task", back_populates="opportunity")
    stage_history = relationship(
        "OpportunityHistory",
        back_populates="opportunity",
        cascade="all, delete-orphan",
        order_by="OpportunityHistory.id.asc()",
    )


class OpportunityHistory(Base):
    """Immutable stage/outcome history for an opportunity."""

    __tablename__ = "opportunity_history"
    __table_args__ = (
        Index(
            "ix_opportunity_history_workspace_opportunity",
            "workspace_id",
            "opportunity_id",
            "occurred_at",
        ),
        Index("ix_opportunity_history_workspace_event", "workspace_id", "event_type"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    opportunity_id = Column(
        Integer,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type = Column(String(50), nullable=False)
    from_stage = Column(String(100), nullable=True)
    to_stage = Column(String(100), nullable=True)
    from_status = Column(String(50), nullable=True)
    to_status = Column(String(50), nullable=True)
    outcome_reason = Column(Text, nullable=True)
    note = Column(String(500), nullable=True)
    occurred_at = Column(DateTime, default=utcnow)
    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    opportunity = relationship("Opportunity", back_populates="stage_history")
    actor = relationship("User", foreign_keys=[actor_user_id])


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_workspace_status", "workspace_id", "status"),
        Index("ix_tasks_workspace_due", "workspace_id", "due_date"),
        Index("ix_tasks_workspace_owner", "workspace_id", "owner_id"),
        Index("ix_tasks_workspace_opportunity", "workspace_id", "opportunity_id"),
        Index("ix_tasks_workspace_lead_deleted", "workspace_id", "lead_id", "deleted_at"),
        Index("ix_tasks_workspace_deleted", "workspace_id", "deleted_at"),
        Index(
            "ix_tasks_workspace_deleted_due",
            "workspace_id",
            "deleted_at",
            "due_date",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=True)
    opportunity_id = Column(
        Integer,
        ForeignKey("opportunities.id", ondelete="SET NULL"),
        nullable=True,
    )
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    task_type = Column(String(100), nullable=True)
    # Types: Overdue Follow-up, Reply Awaiting Response, Connection Request, Meeting to Prepare, Proposal Due, Account Research, General
    due_date = Column(DateTime, nullable=True)
    priority = Column(String(50), nullable=True)  # Urgent, High, Medium, Low
    status = Column(String(50), default="Pending")  # Pending, In Progress, Completed, Cancelled
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, nullable=True)

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    lead = relationship("Lead", back_populates="tasks")
    company = relationship("Company", back_populates="tasks")
    opportunity = relationship("Opportunity", back_populates="tasks")
    owner = relationship("User", back_populates="tasks", foreign_keys=[owner_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        Index(
            "uq_goals_workspace_goal_key_shared",
            "workspace_id",
            "goal_key",
            unique=True,
            sqlite_where=text("owner_user_id IS NULL"),
            postgresql_where=text("owner_user_id IS NULL"),
        ),
        Index(
            "uq_goals_workspace_goal_key_owner",
            "workspace_id",
            "goal_key",
            "owner_user_id",
            unique=True,
            sqlite_where=text("owner_user_id IS NOT NULL"),
            postgresql_where=text("owner_user_id IS NOT NULL"),
        ),
        Index("ix_goals_workspace_owner", "workspace_id", "owner_user_id"),
        Index("ix_goals_workspace_active", "workspace_id", "is_active"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    goal_key = Column(String(100), nullable=False)  # weekly_intro_calls, monthly_test_projects, monthly_new_clients, monthly_revenue, outreach_target, reply_rate_target
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    target_value = Column(Float, default=1.0)
    current_value = Column(Float, default=0.0)
    period = Column(String(50), default="Monthly")  # Weekly, Monthly, Quarterly, Annual, Custom
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    unit = Column(String(50), default="count")  # count, percent, or supported currency code
    owner_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active = Column(Boolean, default=True)
    archived_at = Column(DateTime, nullable=True)
    archived_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    version = Column(Integer, nullable=False, default=1, server_default="1")
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    __mapper_args__ = {"version_id_col": version}

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    owner = relationship("User", foreign_keys=[owner_user_id])
    archived_by = relationship("User", foreign_keys=[archived_by_user_id])
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        Index("ix_signals_workspace_date", "workspace_id", "signal_date"),
        Index("ix_signals_workspace_company", "workspace_id", "company_id"),
        Index("ix_signals_workspace_deleted", "workspace_id", "deleted_at"),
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
    openings_count = Column(Integer, nullable=True)
    relevance_score = Column(Integer, nullable=True)  # 0-100 when assessed
    signal_date = Column(DateTime, default=utcnow)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    company = relationship("Company", back_populates="signals")
    created_by_user = relationship("User", foreign_keys=[created_by_user_id])
    deleted_by = relationship("User", foreign_keys=[deleted_by_user_id])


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


class AIProviderCredential(Base):
    """Workspace-scoped provider policy and encrypted credential.

    Only ``encrypted_secret`` contains credential material. The plaintext is
    never serialized, logged or returned by an API. Removing a credential clears
    the secret and always disables the provider.
    """

    __tablename__ = "ai_provider_credentials"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider_key",
            name="uq_ai_provider_credentials_workspace_provider",
        ),
        Index(
            "ix_ai_provider_credentials_workspace_enabled",
            "workspace_id",
            "is_enabled",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_key = Column(String(40), nullable=False)
    encrypted_secret = Column(Text, nullable=True)
    encryption_key_version = Column(Integer, nullable=True)
    is_enabled = Column(Boolean, default=False, nullable=False)
    allowed_models_json = Column(Text, nullable=False, default="[]")
    external_workspace_id = Column(String(120), nullable=True)
    verification_status = Column(
        String(30),
        nullable=False,
        default="unverified",
        server_default="unverified",
    )
    verification_checked_at = Column(DateTime, nullable=True)
    verification_model = Column(String(120), nullable=True)
    verification_request_id = Column(String(255), nullable=True)
    verification_error_code = Column(String(80), nullable=True)
    verification_error_message = Column(String(500), nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])


class AIUsageRecord(Base):
    """Provider-usage attribution for Nova and verification calls.

    Token measurements are nullable because providers may omit or redact usage
    data. Missing values stay unknown rather than being replaced with zero.
    """

    __tablename__ = "ai_usage_records"
    __table_args__ = (
        Index("ix_ai_usage_records_workspace_created", "workspace_id", "created_at"),
        Index(
            "ix_ai_usage_records_workspace_provider_created",
            "workspace_id",
            "provider_key",
            "created_at",
        ),
        Index(
            "ix_ai_usage_records_workspace_user_created",
            "workspace_id",
            "user_id",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_key = Column(String(40), nullable=False)
    model_id = Column(String(120), nullable=False)
    request_source = Column(String(80), default="nova", nullable=False)
    request_type = Column(String(40), nullable=True)
    context_category = Column(String(40), nullable=True)
    crm_record_count = Column(Integer, nullable=True)
    tool_call_count = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    usage_measurement = Column(String(30), nullable=True)
    reservation_id = Column(Integer, nullable=True, index=True)
    reserved_cost_usd = Column(Float, nullable=True)
    pricing_catalog_version = Column(String(80), nullable=True)
    pricing_effective_date = Column(String(20), nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    cached_input_tokens = Column(Integer, nullable=True)
    cache_creation_input_tokens = Column(Integer, nullable=True)
    reasoning_tokens = Column(Integer, nullable=True)
    total_tokens = Column(Integer, nullable=True)
    estimated_cost_usd = Column(Float, nullable=True)
    status = Column(String(30), default="success", nullable=False)
    provider_request_id = Column(String(255), nullable=True)
    usage_metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    user = relationship("User", foreign_keys=[user_id])


class AIUsagePolicy(Base):
    """Workspace AI budgets, request/token limits and warning thresholds."""

    __tablename__ = "ai_usage_policies"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    monthly_spending_limit_usd = Column(Float, nullable=True)
    currency = Column(String(3), default="USD", nullable=False)
    hard_limit_enabled = Column(Boolean, default=False, nullable=False)
    provider_limits_json = Column(Text, nullable=True)
    per_user_monthly_limit_usd = Column(Float, nullable=True)
    daily_spending_limit_usd = Column(Float, nullable=True)
    monthly_token_limit = Column(Integer, nullable=True)
    monthly_request_limit = Column(Integer, nullable=True)
    daily_request_limit = Column(Integer, nullable=True)
    per_request_input_token_cap = Column(Integer, nullable=True)
    per_request_output_token_cap = Column(Integer, nullable=True)
    warning_threshold_percent = Column(Integer, default=80, nullable=False)
    critical_threshold_percent = Column(Integer, default=95, nullable=False)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])


class AICrmContextPolicy(Base):
    """Workspace/provider approval for transmitting CRM context externally.

    Credential configuration is not sufficient. A policy must exist, be
    enabled, cover the selected model and remain unexpired/unrevoked.
    """

    __tablename__ = "ai_crm_context_policies"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider_key",
            name="uq_ai_crm_context_policies_workspace_provider",
        ),
        Index(
            "ix_ai_crm_context_policies_workspace_enabled",
            "workspace_id",
            "crm_context_enabled",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_key = Column(String(40), nullable=False)
    policy_version = Column(String(80), nullable=False)
    approved_models_json = Column(Text, nullable=False, default="[]")
    crm_context_enabled = Column(Boolean, default=False, nullable=False)
    terms_acknowledged_at = Column(DateTime, nullable=True)
    retention_acknowledged_at = Column(DateTime, nullable=True)
    paid_tier_acknowledged_at = Column(DateTime, nullable=True)
    model_retention_acknowledged_at = Column(DateTime, nullable=True)
    approved_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    revoked_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoked_at = Column(DateTime, nullable=True)
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    approved_by = relationship("User", foreign_keys=[approved_by_user_id])
    revoked_by = relationship("User", foreign_keys=[revoked_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])


class AIUsageReservation(Base):
    """Atomic pre-request budget reservation.

    ``reserved`` rows hold capacity before the provider call. ``settled`` rows
    have an attributed usage record. ``uncertain`` rows represent a request that
    may have been billed but has no reliable provider usage figure.
    """

    __tablename__ = "ai_usage_reservations"
    __table_args__ = (
        Index(
            "ix_ai_usage_reservations_workspace_status_created",
            "workspace_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_ai_usage_reservations_workspace_user_created",
            "workspace_id",
            "user_id",
            "created_at",
        ),
        Index(
            "ix_ai_usage_reservations_workspace_provider_created",
            "workspace_id",
            "provider_key",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_key = Column(String(40), nullable=False)
    model_id = Column(String(120), nullable=False)
    request_source = Column(String(80), default="nova", nullable=False)
    request_type = Column(String(40), nullable=True)
    context_category = Column(String(40), nullable=True)
    status = Column(String(20), default="reserved", nullable=False)
    reserved_input_tokens = Column(Integer, nullable=True)
    reserved_output_tokens = Column(Integer, nullable=True)
    reserved_total_tokens = Column(Integer, nullable=True)
    reserved_cost_usd = Column(Float, nullable=True)
    pricing_catalog_version = Column(String(80), nullable=True)
    pricing_effective_date = Column(String(20), nullable=True)
    usage_record_id = Column(
        Integer,
        ForeignKey("ai_usage_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=True)
    settled_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    user = relationship("User", foreign_keys=[user_id])
    usage_record = relationship("AIUsageRecord", foreign_keys=[usage_record_id])


class AIUsageAlert(Base):
    """A threshold crossing for one workspace/period/scope/threshold."""

    __tablename__ = "ai_usage_alerts"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "period_start",
            "scope",
            "scope_key",
            "threshold_percent",
            name="uq_ai_usage_alerts_workspace_period_scope_threshold",
        ),
        Index(
            "ix_ai_usage_alerts_workspace_period",
            "workspace_id",
            "period_start",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    period_start = Column(DateTime, nullable=False)
    scope = Column(String(20), nullable=False)
    scope_key = Column(String(120), nullable=False, default="")
    threshold_percent = Column(Integer, nullable=False)
    triggered_at = Column(DateTime, default=utcnow)
    acknowledged_at = Column(DateTime, nullable=True)
    metadata_json = Column(Text, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])


class AIEvaluationRun(Base):
    """A reproducible evaluation run against the synthetic dataset."""

    __tablename__ = "ai_evaluation_runs"
    __table_args__ = (
        Index(
            "ix_ai_evaluation_runs_workspace_created",
            "workspace_id",
            "created_at",
        ),
        Index(
            "ix_ai_evaluation_runs_workspace_provider_model",
            "workspace_id",
            "provider_key",
            "model_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_key = Column(String(40), nullable=False)
    model_id = Column(String(120), nullable=False)
    dataset_version = Column(String(80), nullable=False)
    prompt_version = Column(String(80), nullable=False)
    mode = Column(String(20), default="live", nullable=False)
    status = Column(String(30), default="running", nullable=False)
    scenario_count = Column(Integer, default=0, nullable=False)
    passed_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    success_rate = Column(Float, nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    estimated_cost_usd = Column(Float, nullable=True)
    latency_ms_avg = Column(Integer, nullable=True)
    error_code = Column(String(80), nullable=True)
    metadata_json = Column(Text, nullable=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    results = relationship(
        "AIEvaluationResult",
        back_populates="run",
        cascade="all, delete-orphan",
    )


class AIEvaluationResult(Base):
    """One scenario result within an evaluation run."""

    __tablename__ = "ai_evaluation_results"
    __table_args__ = (
        Index("ix_ai_evaluation_results_run", "run_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(
        Integer,
        ForeignKey("ai_evaluation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    scenario_key = Column(String(80), nullable=False)
    category = Column(String(40), nullable=False)
    status = Column(String(20), nullable=False)
    score = Column(Float, nullable=True)
    checks_json = Column(Text, nullable=True)
    response_text = Column(Text, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    estimated_cost_usd = Column(Float, nullable=True)
    tool_call_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    run = relationship("AIEvaluationRun", back_populates="results")


class LinkedInOAuthTransaction(Base):
    """Short-lived, single-use LinkedIn OIDC authorization transaction.

    Only a SHA-256 hash of the browser-visible ``state`` is stored. The PKCE
    verifier, when enabled, is encrypted with the deployment key ring and bound
    to this transaction, workspace and user. The nonce is not a secret after the
    authorization response, but it is still scoped to the transaction.
    """

    __tablename__ = "linkedin_oauth_transactions"
    __table_args__ = (
        UniqueConstraint(
            "state_hash",
            name="uq_linkedin_oauth_transactions_state_hash",
        ),
        Index(
            "ix_linkedin_oauth_transactions_session_status",
            "session_id",
            "status",
        ),
        Index(
            "ix_linkedin_oauth_transactions_workspace_user_created",
            "workspace_id",
            "user_id",
            "created_at",
        ),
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
    session_id = Column(
        Integer,
        ForeignKey("user_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    purpose = Column(String(30), default="connect", nullable=False)
    connection_id = Column(
        Integer,
        ForeignKey("linkedin_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    client_id = Column(String(255), nullable=False)
    redirect_uri = Column(String(2048), nullable=False)
    state_hash = Column(String(64), nullable=False)
    nonce = Column(String(128), nullable=False)
    code_verifier_encrypted = Column(Text, nullable=True)
    code_verifier_key_version = Column(Integer, nullable=True)
    scopes = Column(String(300), nullable=False)
    consent_version = Column(String(80), nullable=False)
    consented_at = Column(DateTime, nullable=False)
    status = Column(String(20), default="pending", nullable=False)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    user = relationship("User", foreign_keys=[user_id])
    session = relationship("UserSession", foreign_keys=[session_id])


class LinkedInConnection(Base):
    """User-owned LinkedIn OIDC connection inside one workspace.

    Access and refresh grants are encrypted separately with AES-GCM. Their AAD
    binds the ciphertext to this connection, workspace, user and grant field, so
    copying a row to another tenant or member fails authentication. Profile
    claims, ID tokens and pictures are deliberately not stored.
    """

    __tablename__ = "linkedin_connections"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_linkedin_connections_workspace_user",
        ),
        UniqueConstraint(
            "workspace_id",
            "provider_subject",
            name="uq_linkedin_connections_workspace_subject",
        ),
        Index(
            "ix_linkedin_connections_workspace_created",
            "workspace_id",
            "created_at",
        ),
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
    provider_subject = Column(String(255), nullable=False)
    scopes = Column(String(300), nullable=False)
    token_type = Column(String(40), default="Bearer", nullable=False)
    access_token_encrypted = Column(Text, nullable=False)
    access_token_key_version = Column(Integer, nullable=False)
    refresh_token_encrypted = Column(Text, nullable=True)
    refresh_token_key_version = Column(Integer, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    refresh_token_expires_at = Column(DateTime, nullable=True)
    consent_version = Column(String(80), nullable=False)
    consented_at = Column(DateTime, nullable=False)
    connected_at = Column(DateTime, nullable=False)
    last_verified_at = Column(DateTime, nullable=True)
    sharing_authorized_at = Column(DateTime, nullable=True)
    sharing_revoked_at = Column(DateTime, nullable=True)
    last_sharing_error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    user = relationship("User", foreign_keys=[user_id])


class LinkedInPostPublication(Base):
    """Safe metadata for one explicitly confirmed member publishing attempt.

    Post text and full provider responses are deliberately not stored. The
    content hash and length support duplicate/accidental-submission review
    without retaining content for a broader period than necessary.
    """

    __tablename__ = "linkedin_post_publications"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "idempotency_key",
            name="uq_linkedin_post_publications_idempotency",
        ),
        Index(
            "ix_linkedin_post_publications_workspace_user_created",
            "workspace_id",
            "user_id",
            "created_at",
        ),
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
    connection_id = Column(
        Integer,
        ForeignKey("linkedin_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key = Column(String(80), nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    content_length = Column(Integer, nullable=False)
    has_article = Column(Boolean, default=False, nullable=False)
    article_url_host = Column(String(255), nullable=True)
    article_url_sha256 = Column(String(64), nullable=True)
    visibility = Column(String(20), nullable=False)
    status = Column(String(30), default="pending", nullable=False)
    provider_post_id = Column(String(255), nullable=True)
    provider_status_code = Column(Integer, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    user = relationship("User", foreign_keys=[user_id])
    connection = relationship("LinkedInConnection", foreign_keys=[connection_id])


class DataExport(Base):
    """Durable metadata for an expiring encrypted export artifact."""

    __tablename__ = "data_exports"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_data_exports_scope",
        ),
        CheckConstraint(
            "status IN ('processing', 'completed', 'failed', 'cancelled', 'expired')",
            name="ck_data_exports_status",
        ),
        UniqueConstraint("export_id", name="uq_data_exports_export_id"),
        Index("ix_data_exports_workspace_created", "workspace_id", "created_at"),
        Index("ix_data_exports_account_created", "account_user_id", "created_at"),
        Index(
            "uq_data_exports_active_workspace",
            "workspace_id",
            unique=True,
            sqlite_where=text("status = 'processing' AND workspace_id IS NOT NULL"),
            postgresql_where=text(
                "status = 'processing' AND workspace_id IS NOT NULL"
            ),
        ),
        Index(
            "uq_data_exports_active_account",
            "account_user_id",
            unique=True,
            sqlite_where=text(
                "status = 'processing' AND account_user_id IS NOT NULL"
            ),
            postgresql_where=text(
                "status = 'processing' AND account_user_id IS NOT NULL"
            ),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    export_id = Column(String(64), nullable=False, unique=True, index=True)
    scope = Column(String(20), nullable=False)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=True,
    )
    requested_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = Column(String(20), nullable=False, default="processing")
    format_version = Column(String(20), nullable=False, default="1.0")
    artifact_filename = Column(String(255), nullable=True)
    artifact_sha256 = Column(String(64), nullable=True)
    artifact_size = Column(Integer, nullable=True)
    encryption_key_version = Column(Integer, nullable=True)
    counts_json = Column(Text, nullable=True)
    failure_code = Column(String(80), nullable=True)
    failure_message = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    downloaded_at = Column(DateTime, nullable=True)
    download_count = Column(Integer, default=0, nullable=False)
    cancelled_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    requested_by = relationship("User", foreign_keys=[requested_by_user_id])
    account_user = relationship("User", foreign_keys=[account_user_id])


class DeletionRequest(Base):
    """Staged workspace/account deletion request with a grace period."""

    __tablename__ = "deletion_requests"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_deletion_requests_scope",
        ),
        CheckConstraint(
            "status IN ('pending', 'cancelled', 'completed', 'failed')",
            name="ck_deletion_requests_status",
        ),
        UniqueConstraint("request_id", name="uq_deletion_requests_request_id"),
        Index("ix_deletion_requests_workspace_status", "workspace_id", "status"),
        Index("ix_deletion_requests_user_status", "target_user_id", "status"),
        Index(
            "uq_deletion_requests_pending_workspace",
            "workspace_id",
            unique=True,
            sqlite_where=text("status = 'pending' AND workspace_id IS NOT NULL"),
            postgresql_where=text("status = 'pending' AND workspace_id IS NOT NULL"),
        ),
        Index(
            "uq_deletion_requests_pending_account",
            "target_user_id",
            unique=True,
            sqlite_where=text(
                "scope = 'account' AND status = 'pending' "
                "AND target_user_id IS NOT NULL"
            ),
            postgresql_where=text(
                "scope = 'account' AND status = 'pending' "
                "AND target_user_id IS NOT NULL"
            ),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(64), nullable=False, unique=True, index=True)
    scope = Column(String(20), nullable=False)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = Column(String(20), nullable=False, default="pending")
    reason = Column(String(500), nullable=True)
    impact_json = Column(Text, nullable=True)
    requested_at = Column(DateTime, default=utcnow, nullable=False)
    grace_until = Column(DateTime, nullable=True)
    executed_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    failure_code = Column(String(80), nullable=True)
    failure_message = Column(String(300), nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    target_user = relationship("User", foreign_keys=[target_user_id])
    requested_by = relationship("User", foreign_keys=[requested_by_user_id])


class DataHold(Base):
    """Application-level preservation hold. Not a legal-compliance claim."""

    __tablename__ = "data_holds"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_data_holds_scope",
        ),
        CheckConstraint(
            "status IN ('active', 'released')",
            name="ck_data_holds_status",
        ),
        UniqueConstraint("hold_id", name="uq_data_holds_hold_id"),
        Index("ix_data_holds_workspace_status", "workspace_id", "status"),
        Index("ix_data_holds_user_status", "target_user_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    hold_id = Column(String(64), nullable=False, unique=True, index=True)
    scope = Column(String(20), nullable=False)
    workspace_id = Column(
        Integer,
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason = Column(String(500), nullable=False)
    status = Column(String(20), nullable=False, default="active")
    created_by_operator = Column(String(120), nullable=True)
    released_by_operator = Column(String(120), nullable=True)
    release_reason = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    released_at = Column(DateTime, nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    target_user = relationship("User", foreign_keys=[target_user_id])


class RetentionPolicy(Base):
    """Per-category, default-disabled retention configuration."""

    __tablename__ = "retention_policies"
    __table_args__ = (
        UniqueConstraint("category", name="uq_retention_policies_category"),
        Index("ix_retention_policies_enabled", "enabled"),
    )

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(60), nullable=False, unique=True, index=True)
    enabled = Column(Boolean, default=False, nullable=False)
    retention_days = Column(Integer, nullable=True)
    minimum_retained = Column(Integer, default=0, nullable=False)
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    updated_by = relationship("User", foreign_keys=[updated_by_user_id])
