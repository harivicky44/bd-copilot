from typing import List, Optional, Dict, Any
from pydantic import BaseModel, ConfigDict
from datetime import datetime

# --- USER SCHEMAS ---
class UserBase(BaseModel):
    name: str
    email: str
    designation: str = "BD Director"
    timezone: str = "America/New_York"
    avatar: Optional[str] = None

class UserCreate(UserBase):
    pass

class UserOut(UserBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- ACTIVITY SCHEMAS ---
class ActivityBase(BaseModel):
    activity_type: str
    channel: str = "LinkedIn"
    subject: Optional[str] = None
    description: str
    metadata_json: Optional[str] = None
    activity_date: Optional[datetime] = None
    created_by: str = "Demo Owner"

class ActivityCreate(ActivityBase):
    lead_id: Optional[int] = None
    company_id: int

class ActivityOut(ActivityBase):
    id: int
    lead_id: Optional[int] = None
    company_id: int
    company_name: Optional[str] = None
    lead_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# --- OPPORTUNITY SCHEMAS ---
class OpportunityBase(BaseModel):
    opportunity_type: str
    subtype: Optional[str] = None
    title: str
    description: Optional[str] = None
    estimated_value: float = 0.0
    probability: int = 50
    stage: str = "Qualification"
    status: str = "Active"
    fit_score: int = 85
    confidence: str = "High"
    why_it_fits: Optional[str] = None
    suggested_approach: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_date: Optional[datetime] = None

class OpportunityCreate(OpportunityBase):
    company_id: int
    lead_id: Optional[int] = None

class OpportunityUpdate(BaseModel):
    opportunity_type: Optional[str] = None
    subtype: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    estimated_value: Optional[float] = None
    probability: Optional[int] = None
    stage: Optional[str] = None
    status: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_date: Optional[datetime] = None

class OpportunityOut(OpportunityBase):
    id: int
    company_id: int
    lead_id: Optional[int] = None
    company_name: Optional[str] = None
    lead_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- TASK SCHEMAS ---
class TaskBase(BaseModel):
    title: str
    description: Optional[str] = None
    task_type: str = "Follow-up"
    due_date: Optional[datetime] = None
    priority: str = "High"
    status: str = "Pending"

class TaskCreate(TaskBase):
    lead_id: Optional[int] = None
    company_id: Optional[int] = None

class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    task_type: Optional[str] = None
    due_date: Optional[datetime] = None
    priority: Optional[str] = None
    status: Optional[str] = None

class TaskOut(TaskBase):
    id: int
    lead_id: Optional[int] = None
    company_id: Optional[int] = None
    lead_name: Optional[str] = None
    company_name: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

# --- LEAD SCHEMAS ---
class LeadBase(BaseModel):
    first_name: str
    last_name: str
    full_name: Optional[str] = None
    designation: str
    department: str = "Production"
    linkedin_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: str = "London, UK"
    avatar: Optional[str] = None
    relationship_stage: str = "In Conversation"
    priority: str = "High"
    is_starred: bool = False
    notes: Optional[str] = None
    next_follow_up_at: Optional[datetime] = None

class LeadCreate(LeadBase):
    company_id: int
    owner_id: Optional[int] = None

class LeadUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    designation: Optional[str] = None
    department: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    avatar: Optional[str] = None
    relationship_stage: Optional[str] = None
    priority: Optional[str] = None
    is_starred: Optional[bool] = None
    notes: Optional[str] = None
    next_follow_up_at: Optional[datetime] = None
    company_id: Optional[int] = None

class LeadOut(LeadBase):
    id: int
    company_id: int
    company_name: Optional[str] = None
    company_code: Optional[str] = None
    owner_id: Optional[int] = None
    last_activity_at: Optional[datetime] = None
    ai_relationship_summary: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    activities_count: int = 0
    tasks_count: int = 0
    opportunities_count: int = 0

    model_config = ConfigDict(from_attributes=True)

class LeadDetailOut(LeadOut):
    company_details: Optional[Dict[str, Any]] = None
    recent_activities: List[ActivityOut] = []
    tasks: List[TaskOut] = []
    opportunities: List[OpportunityOut] = []

# --- COMPANY SCHEMAS ---
class CompanyBase(BaseModel):
    company_code: Optional[str] = None  # EDITABLE!
    company_name: str
    website: Optional[str] = None
    linkedin_url: Optional[str] = None
    headquarters: Optional[str] = None
    country: str = "United Kingdom"
    city: str = "London"
    industry: str = "Advertising / Commercial Production"
    company_size: str = "51 - 200"
    estimated_revenue: str = "$10M - $50M"
    ownership: str = "Private"
    target_tier: str = "Tier 1"
    priority: str = "High"
    relationship_status: str = "Active"
    company_description: Optional[str] = None
    ai_summary: Optional[str] = None
    account_health_score: int = 85
    founded_year: str = "2006"
    outsourcing_model: str = "Project Based"
    preferred_regions: str = "Europe, North America, APAC"

class CompanyCreate(CompanyBase):
    pass

class CompanyUpdate(BaseModel):
    company_code: Optional[str] = None  # Allowed to edit
    company_name: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: Optional[str] = None
    headquarters: Optional[str] = None
    country: Optional[str] = None
    city: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    estimated_revenue: Optional[str] = None
    ownership: Optional[str] = None
    target_tier: Optional[str] = None
    priority: Optional[str] = None
    relationship_status: Optional[str] = None
    company_description: Optional[str] = None
    ai_summary: Optional[str] = None
    account_health_score: Optional[int] = None
    founded_year: Optional[str] = None
    outsourcing_model: Optional[str] = None
    preferred_regions: Optional[str] = None

class CompanyOut(CompanyBase):
    id: int
    created_at: datetime
    updated_at: datetime
    decision_makers_count: int = 0
    active_opportunities_count: int = 0
    signals_count: int = 0

    model_config = ConfigDict(from_attributes=True)

class CompanyDetailOut(CompanyOut):
    decision_makers: List[LeadOut] = []
    opportunities: List[OpportunityOut] = []
    recent_signals: List[Dict[str, Any]] = []
    activities: List[ActivityOut] = []
    fit_matrix: List[Dict[str, Any]] = []
    top_opportunity_areas: List[Dict[str, Any]] = []

# --- SIGNAL SCHEMAS ---
class SignalBase(BaseModel):
    signal_type: str
    title: str
    description: str
    source_url: Optional[str] = None
    position_role: Optional[str] = None
    openings_count: int = 1
    relevance_score: int = 90
    signal_date: Optional[datetime] = None

class SignalCreate(SignalBase):
    company_id: int

class SignalOut(SignalBase):
    id: int
    company_id: int
    company_name: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- GOAL SCHEMAS ---
class GoalBase(BaseModel):
    goal_key: str
    title: str
    target_value: float
    current_value: float
    period: str = "Monthly"
    unit: str = "count"
    is_active: bool = True

class GoalUpdate(BaseModel):
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    period: Optional[str] = None
    is_active: Optional[bool] = None

class GoalOut(GoalBase):
    id: int
    progress_percentage: float = 0.0
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- MISSION CONTROL / DASHBOARD ---
class TodayMissionMetrics(BaseModel):
    follow_ups_due: int = 8
    new_replies: int = 2
    intro_calls_scheduled: int = 1
    proposals_due: int = 1
    estimated_focus_time: str = "3h 40m"

class PipelineSnapshotItem(BaseModel):
    stage_key: str
    stage_label: str
    count: int
    badge_color: Optional[str] = None

class ActionItemOut(BaseModel):
    id: int
    title: str
    item_type: str
    count: int
    priority: str = "High"
    target_route: str
    filter_param: Optional[str] = None

class NovaMorningBrief(BaseModel):
    greeting: str
    summary: str
    top_priority: Dict[str, Any]
    suggested_focus: List[str]
    recommended_action: str

class DashboardResponse(BaseModel):
    today_mission: TodayMissionMetrics
    pipeline_snapshot: List[PipelineSnapshotItem]
    total_leads: int
    business_goals: List[GoalOut]
    action_items: List[ActionItemOut]
    morning_brief: NovaMorningBrief
    date_filter: str = "This Week"

# --- NOVA INTELLIGENCE SCHEMAS ---
class OpportunityRadarItem(BaseModel):
    company_id: int
    company_name: str
    company_code: Optional[str] = None
    country: str
    score: int
    fit_service: str
    recent_signal: str
    signal_days_ago: int
    outreach_recommendation: str

class IntelligenceCenterResponse(BaseModel):
    today_summary: str
    opportunity_radar: List[OpportunityRadarItem]
    hiring_signals: List[SignalOut]
    linkedin_signals: List[SignalOut]
    smart_recommendations: List[Dict[str, Any]]
    market_stats: Dict[str, Any]

# --- REPORTS SCHEMAS ---
class MonthOverviewKPI(BaseModel):
    revenue_current: float
    revenue_target: float
    revenue_percentage: float
    intro_calls_current: int
    intro_calls_target: int
    intro_calls_percentage: float
    pilot_projects_current: int
    pilot_projects_target: int
    pilot_projects_percentage: float
    new_clients_current: int
    new_clients_target: int
    new_clients_percentage: float
    reply_rate_current: float
    reply_rate_change: str
    bd_health_score: int
    bd_health_label: str = "Excellent"

class FunnelStage(BaseModel):
    stage_name: str
    count: int
    percentage: float

class EngagementOverview(BaseModel):
    linkedin: Dict[str, Any]
    email: Dict[str, Any]

class RegionPerformance(BaseModel):
    region: str
    meetings: int
    clients: int
    revenue: float

class ServicePerformance(BaseModel):
    service: str
    opportunities: int
    won: int
    win_rate: float

class OutreachSummary(BaseModel):
    outreach_target: int
    completed: int
    completed_percentage: float
    follow_ups_pending: int
    overdue_follow_ups: int
    new_connections: int

class MonthlyTrendPoint(BaseModel):
    month: str
    revenue: float
    meetings: int
    new_clients: int

class ReportsResponse(BaseModel):
    period: str
    month_overview: MonthOverviewKPI
    pipeline_funnel: List[FunnelStage]
    engagement: EngagementOverview
    top_regions: List[RegionPerformance]
    top_services: List[ServicePerformance]
    monthly_trend: List[MonthlyTrendPoint]
    outreach_summary: OutreachSummary
    nova_analysis: List[str]
    recommendations: List[str]

# --- SETTINGS SCHEMAS ---
class SettingsPayload(BaseModel):
    profile: Optional[Dict[str, Any]] = None
    business_goals: Optional[List[Dict[str, Any]]] = None
    target_markets: Optional[List[str]] = None
    service_portfolio: Optional[List[Dict[str, Any]]] = None
    pipeline_stages: Optional[List[Dict[str, Any]]] = None
    nova_ai: Optional[Dict[str, Any]] = None
    integrations: Optional[Dict[str, Any]] = None

# --- AI & NOVA COPILOT SCHEMAS ---
class NovaChatRequest(BaseModel):
    context_page: str  # mission_control, relationships, accounts, intelligence, reports, settings
    entity_id: Optional[int] = None  # lead_id or company_id
    prompt_action: Optional[str] = None  # connection_note, first_message, follow_up, email_draft, meeting_agenda, proposal_note, company_intel, pitch_strategy, etc.
    custom_message: Optional[str] = None

class NovaChatResponse(BaseModel):
    status: str = "success"
    context_page: str
    response_title: str
    content: str
    suggested_actions: List[str] = []
    metadata: Optional[Dict[str, Any]] = None

# --- SEARCH & IMPORT/EXPORT ---
class GlobalSearchResult(BaseModel):
    type: str  # lead, company, opportunity, activity
    id: int
    title: str
    subtitle: str
    badge: Optional[str] = None
    route: str

class ImportSummaryResponse(BaseModel):
    success: bool
    imported_count: int
    skipped_duplicates_count: int
    errors: List[str] = []
