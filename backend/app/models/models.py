import datetime
from sqlalchemy import Column, Integer, String, Text, Float, Boolean, DateTime, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship
from backend.app.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    designation = Column(String(255), default="BD Director")
    timezone = Column(String(100), default="America/New_York")
    avatar = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    leads = relationship("Lead", back_populates="owner")
    tasks = relationship("Task", back_populates="owner")

class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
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
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    leads = relationship("Lead", back_populates="company", cascade="all, delete-orphan")
    activities = relationship("Activity", back_populates="company", cascade="all, delete-orphan")
    opportunities = relationship("Opportunity", back_populates="company", cascade="all, delete-orphan")
    signals = relationship("Signal", back_populates="company", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="company", cascade="all, delete-orphan")

class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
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
    last_activity_at = Column(DateTime, nullable=True)
    next_follow_up_at = Column(DateTime, nullable=True)
    ai_relationship_summary = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    company = relationship("Company", back_populates="leads")
    owner = relationship("User", back_populates="leads")
    activities = relationship("Activity", back_populates="lead", cascade="all, delete-orphan")
    opportunities = relationship("Opportunity", back_populates="lead")
    tasks = relationship("Task", back_populates="lead", cascade="all, delete-orphan")

class Activity(Base):
    __tablename__ = "activities"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    activity_type = Column(String(100), nullable=False)
    # Types: Connection Request, Connection Accepted, LinkedIn Message, LinkedIn Reply, Email Sent, Email Reply, Meeting, Proposal, File Shared, Follow-up, Note, Status Change
    channel = Column(String(50), default="LinkedIn")  # LinkedIn, Email, Meeting, Phone, System
    subject = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)  # JSON metadata (e.g. file name, duration, post preview)
    activity_date = Column(DateTime, default=datetime.datetime.utcnow)
    created_by = Column(String(100), default="Demo Owner")

    lead = relationship("Lead", back_populates="activities")
    company = relationship("Company", back_populates="activities")

class Opportunity(Base):
    __tablename__ = "opportunities"

    id = Column(Integer, primary_key=True, index=True)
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
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    company = relationship("Company", back_populates="opportunities")
    lead = relationship("Lead", back_populates="opportunities")

class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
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
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    lead = relationship("Lead", back_populates="tasks")
    company = relationship("Company", back_populates="tasks")
    owner = relationship("User", back_populates="tasks")

class Goal(Base):
    __tablename__ = "goals"

    id = Column(Integer, primary_key=True, index=True)
    goal_key = Column(String(100), unique=True, nullable=False)  # weekly_intro_calls, monthly_test_projects, monthly_new_clients, monthly_revenue, outreach_target, reply_rate_target
    title = Column(String(255), nullable=False)
    target_value = Column(Float, default=1.0)
    current_value = Column(Float, default=0.0)
    period = Column(String(50), default="Monthly")  # Weekly, Monthly, Quarterly, Annual
    unit = Column(String(50), default="count")  # count, USD, percent
    is_active = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    signal_type = Column(String(100), nullable=False)  # Hiring, New Campaign, New Project, Company News, Leadership Post, Expansion, Partnership, LinkedIn Activity
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    source_url = Column(String(500), nullable=True)
    position_role = Column(String(150), nullable=True)  # For hiring: Senior Compositor, VFX Producer, etc.
    openings_count = Column(Integer, default=1)
    relevance_score = Column(Integer, default=90)  # 0-100
    signal_date = Column(DateTime, default=datetime.datetime.utcnow)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    company = relationship("Company", back_populates="signals")

class Setting(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), unique=True, index=True, nullable=False)
    category = Column(String(100), default="General")  # Markets, Services, Pipeline, NovaAI, Integrations, Profile
    value_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
