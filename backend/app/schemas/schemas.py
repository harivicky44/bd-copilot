from datetime import datetime
from typing import Generic, List, Optional, Dict, Any, TypeVar

from pydantic import ConfigDict, Field, field_validator, model_validator

from backend.app.crm_constants import (
    ACTIVITY_CHANNELS,
    ACTIVITY_TYPES,
    COMPANY_PRIORITIES,
    COMPANY_RELATIONSHIP_STATUSES,
    COMPANY_TARGET_TIERS,
    GOAL_PERIODS,
    GOAL_UNITS,
    canonical_goal_metric,
    validate_goal_metric_unit,
    LEAD_PRIORITIES,
    LEAD_STAGES,
    OPPORTUNITY_CONFIDENCES,
    OPPORTUNITY_STAGES,
    OPPORTUNITY_STATUSES,
    SIGNAL_TYPES,
    SUPPORTED_CURRENCIES,
    TASK_PRIORITIES,
    TASK_STATUSES,
    TASK_TYPES,
    clean_optional_text,
    is_email,
    is_http_url,
    normalize_currency,
    normalize_currency_pair,
)
from backend.app.schemas.ai import AIUsageOut
from backend.app.schemas.common import APIModel as BaseModel
from backend.app.schemas.team import AuditEventOut

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: List[T]
    total: int
    page: int
    page_size: int
    total_pages: int

# --- USER SCHEMAS ---
class UserBase(BaseModel):
    name: str
    email: str
    designation: Optional[str] = None
    timezone: str = "UTC"
    avatar: Optional[str] = None

class UserCreate(UserBase):
    pass

class UserOut(UserBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- ACTIVITY SCHEMAS ---
class ActivityCreate(BaseModel):
    activity_type: str
    channel: Optional[str] = None
    subject: Optional[str] = None
    description: str
    activity_date: Optional[datetime] = None
    lead_id: Optional[int] = None
    company_id: int
    opportunity_id: Optional[int] = None

    @field_validator("activity_type")
    @classmethod
    def validate_activity_type(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Activity type is required.")
        if cleaned not in ACTIVITY_TYPES:
            raise ValueError("Unsupported activity type.")
        return cleaned

    @field_validator("channel")
    @classmethod
    def validate_channel(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in ACTIVITY_CHANNELS:
            raise ValueError("Unsupported activity channel.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Activity description is required.")
        return cleaned


class ActivityUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
    activity_type: Optional[str] = None
    channel: Optional[str] = None
    subject: Optional[str] = None
    description: Optional[str] = None
    activity_date: Optional[datetime] = None
    lead_id: Optional[int] = None
    company_id: Optional[int] = None
    opportunity_id: Optional[int] = None

    @field_validator("activity_type")
    @classmethod
    def validate_activity_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if cleaned not in ACTIVITY_TYPES:
            raise ValueError("Unsupported activity type.")
        return cleaned

    @field_validator("channel")
    @classmethod
    def validate_channel(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in ACTIVITY_CHANNELS:
            raise ValueError("Unsupported activity channel.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Activity description cannot be empty.")
        return cleaned


class ActivityOut(BaseModel):
    version: int = 1
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    activity_type: str
    channel: Optional[str] = None
    subject: Optional[str] = None
    description: str
    metadata_json: Optional[str] = None
    activity_date: Optional[datetime] = None
    created_by: Optional[str] = None
    created_by_user_id: Optional[int] = None
    id: int
    lead_id: Optional[int] = None
    company_id: int
    opportunity_id: Optional[int] = None
    company_name: Optional[str] = None
    lead_name: Optional[str] = None
    opportunity_name: Optional[str] = None
    provenance: Dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class ActivityDetailOut(ActivityOut):
    audit_events: List[AuditEventOut] = []


# --- OPPORTUNITY SCHEMAS ---
class OpportunityBase(BaseModel):
    opportunity_type: str
    subtype: Optional[str] = None
    title: str
    description: Optional[str] = None
    estimated_value: Optional[float] = None
    currency: Optional[str] = None
    probability: Optional[int] = None
    stage: Optional[str] = None
    status: Optional[str] = None
    fit_score: Optional[int] = None
    confidence: Optional[str] = None
    why_it_fits: Optional[str] = None
    suggested_approach: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_date: Optional[datetime] = None

    @field_validator("opportunity_type", "title")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("estimated_value")
    @classmethod
    def validate_value(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and value < 0:
            raise ValueError("Estimated value cannot be negative.")
        return value

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: Optional[str]) -> Optional[str]:
        cleaned = normalize_currency(value)
        if cleaned and cleaned not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported currency code.")
        return cleaned

    @field_validator("probability", "fit_score")
    @classmethod
    def validate_percentage(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Percentage values must be between 0 and 100.")
        return value

    @field_validator("stage")
    @classmethod
    def validate_stage(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_STAGES:
            raise ValueError("Unsupported opportunity stage.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_STATUSES:
            raise ValueError("Unsupported opportunity status.")
        return cleaned

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_CONFIDENCES:
            raise ValueError("Unsupported opportunity confidence.")
        return cleaned


class OpportunityCreate(OpportunityBase):
    company_id: int
    lead_id: Optional[int] = None
    owner_id: Optional[int] = None

    @model_validator(mode="after")
    def validate_value_currency(self):
        try:
            normalize_currency_pair(self.estimated_value, self.currency)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return self


class OpportunityUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
    opportunity_type: Optional[str] = None
    subtype: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    estimated_value: Optional[float] = None
    currency: Optional[str] = None
    probability: Optional[int] = None
    stage: Optional[str] = None
    status: Optional[str] = None
    fit_score: Optional[int] = None
    confidence: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_date: Optional[datetime] = None
    outcome_reason: Optional[str] = None
    outcome_at: Optional[datetime] = None
    owner_id: Optional[int] = None

    @field_validator("estimated_value")
    @classmethod
    def validate_value(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and value < 0:
            raise ValueError("Estimated value cannot be negative.")
        return value

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: Optional[str]) -> Optional[str]:
        cleaned = normalize_currency(value)
        if cleaned and cleaned not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported currency code.")
        return cleaned

    @field_validator("probability", "fit_score")
    @classmethod
    def validate_percentage(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Percentage values must be between 0 and 100.")
        return value

    @field_validator("stage")
    @classmethod
    def validate_stage(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_STAGES:
            raise ValueError("Unsupported opportunity stage.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_STATUSES:
            raise ValueError("Unsupported opportunity status.")
        return cleaned

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in OPPORTUNITY_CONFIDENCES:
            raise ValueError("Unsupported opportunity confidence.")
        return cleaned


class OpportunityHistoryOut(BaseModel):
    id: int
    event_type: str
    from_stage: Optional[str] = None
    to_stage: Optional[str] = None
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    outcome_reason: Optional[str] = None
    note: Optional[str] = None
    occurred_at: Optional[datetime] = None
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class OpportunityOut(OpportunityBase):
    id: int
    version: int = 1
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    company_id: int
    lead_id: Optional[int] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_by_name: Optional[str] = None
    outcome_at: Optional[datetime] = None
    outcome_reason: Optional[str] = None
    outcome_by_user_id: Optional[int] = None
    outcome_by_name: Optional[str] = None
    company_name: Optional[str] = None
    lead_name: Optional[str] = None
    provenance: Dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StageTransitionRequest(BaseModel):
    stage: str
    expected_version: Optional[int] = Field(default=None, ge=1)
    note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("stage")
    @classmethod
    def validate_stage(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if cleaned not in OPPORTUNITY_STAGES:
            raise ValueError("Unsupported opportunity stage.")
        return cleaned


class OutcomeRequest(BaseModel):
    status: str
    expected_version: Optional[int] = Field(default=None, ge=1)
    outcome_reason: str = Field(min_length=1, max_length=2000)
    outcome_at: datetime
    final_value: Optional[float] = None
    currency: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if cleaned not in {"Won", "Lost"}:
            raise ValueError("Outcome status must be Won or Lost.")
        return cleaned

    @field_validator("outcome_reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("An outcome reason is required.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: Optional[str]) -> Optional[str]:
        cleaned = normalize_currency(value)
        if cleaned and cleaned not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported currency code.")
        return cleaned


# --- TASK SCHEMAS ---
class TaskBase(BaseModel):
    title: str
    description: Optional[str] = None
    task_type: Optional[str] = None
    due_date: Optional[datetime] = None
    priority: Optional[str] = None
    status: str = "Pending"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Task title is required.")
        return cleaned

    @field_validator("task_type")
    @classmethod
    def validate_task_type(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in TASK_TYPES:
            raise ValueError("Unsupported task type.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in TASK_PRIORITIES:
            raise ValueError("Unsupported task priority.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in TASK_STATUSES:
            raise ValueError("Unsupported task status.")
        return value

class TaskCreate(TaskBase):
    lead_id: Optional[int] = None
    company_id: Optional[int] = None
    opportunity_id: Optional[int] = None
    owner_id: Optional[int] = None

class TaskUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
    title: Optional[str] = None
    description: Optional[str] = None
    task_type: Optional[str] = None
    due_date: Optional[datetime] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    owner_id: Optional[int] = None
    lead_id: Optional[int] = None
    company_id: Optional[int] = None
    opportunity_id: Optional[int] = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        return cleaned

    @field_validator("task_type")
    @classmethod
    def validate_task_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if cleaned not in TASK_TYPES:
            raise ValueError("Unsupported task type.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in TASK_PRIORITIES:
            raise ValueError("Unsupported task priority.")
        return value

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in TASK_STATUSES:
            raise ValueError("Unsupported task status.")
        return value

class TaskOut(TaskBase):
    id: int
    version: int = 1
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    lead_id: Optional[int] = None
    company_id: Optional[int] = None
    opportunity_id: Optional[int] = None
    lead_name: Optional[str] = None
    company_name: Optional[str] = None
    opportunity_name: Optional[str] = None
    owner_name: Optional[str] = None
    created_by_name: Optional[str] = None
    due_state: str = "no_due_date"
    is_overdue: bool = False
    created_at: datetime
    completed_at: Optional[datetime] = None
    provenance: Dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class TaskDetailOut(TaskOut):
    audit_events: List[AuditEventOut] = []


class OpportunityDetailOut(OpportunityOut):
    stage_history: List[OpportunityHistoryOut] = []
    activities: List[ActivityOut] = []
    tasks: List[TaskOut] = []
    audit_events: List[AuditEventOut] = []


# --- LEAD SCHEMAS ---
class LeadBase(BaseModel):
    first_name: str
    last_name: str
    full_name: Optional[str] = None
    designation: str
    department: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    avatar: Optional[str] = None
    relationship_stage: Optional[str] = None
    priority: Optional[str] = None
    is_starred: bool = False
    notes: Optional[str] = None
    next_follow_up_at: Optional[datetime] = None

    @field_validator("first_name", "last_name", "designation")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("relationship_stage")
    @classmethod
    def validate_stage(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in LEAD_STAGES:
            raise ValueError("Unsupported lead relationship stage.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in LEAD_PRIORITIES:
            raise ValueError("Unsupported lead priority.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_email(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned.lower() if cleaned else None

    @field_validator("linkedin_url", "avatar")
    @classmethod
    def validate_url(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("URLs must use http or https.")
        return cleaned

class LeadCreate(LeadBase):
    company_id: int
    owner_id: Optional[int] = None
    allow_duplicate: bool = False

class LeadUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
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
    owner_id: Optional[int] = None
    allow_duplicate: bool = False

    @field_validator("first_name", "last_name", "designation")
    @classmethod
    def validate_required_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("This field cannot be empty.")
        return cleaned

    @field_validator("relationship_stage")
    @classmethod
    def validate_stage(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in LEAD_STAGES:
            raise ValueError("Unsupported lead relationship stage.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in LEAD_PRIORITIES:
            raise ValueError("Unsupported lead priority.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_email(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned.lower() if cleaned else None

    @field_validator("linkedin_url", "avatar")
    @classmethod
    def validate_url(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("URLs must use http or https.")
        return cleaned

class LeadOut(LeadBase):
    id: int
    version: int = 1
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    company_id: int
    company_name: Optional[str] = None
    company_code: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_by_name: Optional[str] = None
    last_activity_at: Optional[datetime] = None
    ai_relationship_summary: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    activities_count: int = 0
    tasks_count: int = 0
    opportunities_count: int = 0
    provenance: Dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class LeadSummaryOut(BaseModel):
    total: int
    stage_counts: Dict[str, int] = Field(default_factory=dict)


class LeadDetailOut(LeadOut):
    company_details: Optional[Dict[str, Any]] = None
    recent_activities: List[ActivityOut] = []
    tasks: List[TaskOut] = []
    opportunities: List[OpportunityOut] = []
    audit_events: List[AuditEventOut] = []

# --- COMPANY SCHEMAS ---
class CompanyBase(BaseModel):
    company_code: Optional[str] = None
    company_name: str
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

    @field_validator("company_name")
    @classmethod
    def validate_company_name(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Company name is required.")
        return cleaned

    @field_validator("company_code")
    @classmethod
    def validate_company_code(cls, value: Optional[str]) -> Optional[str]:
        return clean_optional_text(value)

    @field_validator("website", "linkedin_url")
    @classmethod
    def validate_urls(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("URLs must use http or https.")
        return cleaned

    @field_validator("account_health_score")
    @classmethod
    def validate_health(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Account health score must be between 0 and 100.")
        return value

    @field_validator("founded_year")
    @classmethod
    def validate_founded_year(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned is None:
            return None
        if not cleaned.isdigit() or len(cleaned) != 4 or not 1800 <= int(cleaned) <= 2100:
            raise ValueError("Founded year must be a four-digit year between 1800 and 2100.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_PRIORITIES:
            raise ValueError("Unsupported company priority.")
        return cleaned

    @field_validator("relationship_status")
    @classmethod
    def validate_relationship_status(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_RELATIONSHIP_STATUSES:
            raise ValueError("Unsupported company relationship status.")
        return cleaned

    @field_validator("target_tier")
    @classmethod
    def validate_target_tier(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_TARGET_TIERS:
            raise ValueError("Unsupported target tier.")
        return cleaned

class CompanyCreate(CompanyBase):
    owner_id: Optional[int] = None
    allow_duplicate: bool = False

class CompanyUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
    company_code: Optional[str] = None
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
    owner_id: Optional[int] = None
    allow_duplicate: bool = False

    @field_validator("company_name")
    @classmethod
    def validate_company_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Company name cannot be empty.")
        return cleaned

    @field_validator("company_code")
    @classmethod
    def validate_company_code(cls, value: Optional[str]) -> Optional[str]:
        return clean_optional_text(value)

    @field_validator("website", "linkedin_url")
    @classmethod
    def validate_urls(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("URLs must use http or https.")
        return cleaned

    @field_validator("account_health_score")
    @classmethod
    def validate_health(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Account health score must be between 0 and 100.")
        return value

    @field_validator("founded_year")
    @classmethod
    def validate_founded_year(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned is None:
            return None
        if not cleaned.isdigit() or len(cleaned) != 4 or not 1800 <= int(cleaned) <= 2100:
            raise ValueError("Founded year must be a four-digit year between 1800 and 2100.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_PRIORITIES:
            raise ValueError("Unsupported company priority.")
        return cleaned

    @field_validator("relationship_status")
    @classmethod
    def validate_relationship_status(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_RELATIONSHIP_STATUSES:
            raise ValueError("Unsupported company relationship status.")
        return cleaned

    @field_validator("target_tier")
    @classmethod
    def validate_target_tier(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and cleaned not in COMPANY_TARGET_TIERS:
            raise ValueError("Unsupported target tier.")
        return cleaned

class CompanyOut(CompanyBase):
    id: int
    version: int = 1
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    created_by_user_id: Optional[int] = None
    created_by_name: Optional[str] = None
    account_health_score_source: Optional[str] = None
    provenance: Dict[str, str] = Field(default_factory=dict)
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
    audit_events: List[AuditEventOut] = []
    assessment_status: str = "insufficient_data"
    assessment_note: Optional[str] = None
    fit_matrix: List[Dict[str, Any]] = Field(default_factory=list)
    top_opportunity_areas: List[Dict[str, Any]] = Field(default_factory=list)


# --- SIGNAL SCHEMAS ---
class SignalBase(BaseModel):
    signal_type: str
    title: str
    description: str
    source_url: Optional[str] = None
    position_role: Optional[str] = None
    openings_count: Optional[int] = None
    relevance_score: Optional[int] = None
    signal_date: Optional[datetime] = None

    @field_validator("signal_type")
    @classmethod
    def validate_signal_type(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if cleaned not in SIGNAL_TYPES:
            raise ValueError("Unsupported signal type.")
        return cleaned

    @field_validator("title", "description")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("relevance_score")
    @classmethod
    def validate_relevance(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Relevance score must be between 0 and 100.")
        return value

    @field_validator("openings_count")
    @classmethod
    def validate_openings(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value < 0:
            raise ValueError("Openings count cannot be negative.")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("Source URL must use http or https.")
        return cleaned

class SignalCreate(SignalBase):
    company_id: int


class SignalUpdate(BaseModel):
    signal_type: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    source_url: Optional[str] = None
    position_role: Optional[str] = None
    openings_count: Optional[int] = None
    relevance_score: Optional[int] = None
    signal_date: Optional[datetime] = None

    @field_validator("signal_type")
    @classmethod
    def validate_signal_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if cleaned not in SIGNAL_TYPES:
            raise ValueError("Unsupported signal type.")
        return cleaned

    @field_validator("title", "description")
    @classmethod
    def validate_required_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("This field cannot be empty.")
        return cleaned

    @field_validator("relevance_score")
    @classmethod
    def validate_relevance(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("Relevance score must be between 0 and 100.")
        return value

    @field_validator("openings_count")
    @classmethod
    def validate_openings(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value < 0:
            raise ValueError("Openings count cannot be negative.")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_optional_text(value)
        if cleaned and not is_http_url(cleaned):
            raise ValueError("Source URL must use http or https.")
        return cleaned


class SignalOut(SignalBase):
    id: int
    company_id: int
    company_name: Optional[str] = None
    provenance: Dict[str, str] = Field(default_factory=dict)
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

# --- GOAL SCHEMAS ---
class GoalBase(BaseModel):
    version: int = 1
    goal_key: str
    title: str
    description: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = 0.0
    period: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    unit: Optional[str] = None
    owner_user_id: Optional[int] = None
    is_active: bool = True


class GoalCreate(GoalBase):
    target_value: float
    current_value: float = 0.0
    period: str = "Monthly"
    unit: str = "count"

    @field_validator("goal_key")
    @classmethod
    def validate_goal_key(cls, value: str) -> str:
        if canonical_goal_metric(value) is None:
            raise ValueError(
                "Unsupported goal metric. Choose a metric with a documented CRM source."
            )
        return value

    @field_validator("target_value")
    @classmethod
    def validate_target(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("Goal target must be greater than zero.")
        return value

    @field_validator("current_value")
    @classmethod
    def validate_non_negative(cls, value: float) -> float:
        if value < 0:
            raise ValueError("Goal values cannot be negative.")
        return value

    @field_validator("period")
    @classmethod
    def validate_period(cls, value: str) -> str:
        if value not in GOAL_PERIODS:
            raise ValueError("Unsupported goal period.")
        return value

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str) -> str:
        if value not in GOAL_UNITS:
            raise ValueError("Unsupported goal unit.")
        return value

    @model_validator(mode="after")
    def validate_definition(self):
        if self.period == "Custom" and (self.start_date is None or self.end_date is None):
            raise ValueError("Custom goals require both start_date and end_date.")
        if self.start_date is not None and self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("Goal end_date must be on or after start_date.")
        validate_goal_metric_unit(self.goal_key, self.unit)
        return self


class GoalUpdate(BaseModel):
    expected_version: Optional[int] = Field(default=None, ge=1)
    title: Optional[str] = None
    description: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    period: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    unit: Optional[str] = None
    owner_user_id: Optional[int] = None
    is_active: Optional[bool] = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("Goal title cannot be empty.")
        return value.strip() if value is not None else value

    @field_validator("target_value")
    @classmethod
    def validate_target(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and value <= 0:
            raise ValueError("Goal target must be greater than zero.")
        return value

    @field_validator("current_value")
    @classmethod
    def validate_non_negative(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and value < 0:
            raise ValueError("Goal values cannot be negative.")
        return value

    @field_validator("period")
    @classmethod
    def validate_period(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in GOAL_PERIODS:
            raise ValueError("Unsupported goal period.")
        return value

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in GOAL_UNITS:
            raise ValueError("Unsupported goal unit.")
        return value

    @model_validator(mode="after")
    def validate_custom_period(self):
        if self.period == "Custom" and (self.start_date is None or self.end_date is None):
            raise ValueError("Custom goals require both start_date and end_date.")
        if self.start_date is not None and self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("Goal end_date must be on or after start_date.")
        return self


class GoalOut(GoalBase):
    id: int
    metric_key: Optional[str] = None
    actual_value: Optional[float] = None
    actual_currency: Optional[str] = None
    actual_source: Optional[str] = None
    actual_available: bool = False
    actual_note: Optional[str] = None
    progress_percentage: Optional[float] = None
    calculation_period: Optional[Dict[str, Any]] = None
    current_value_source: Optional[str] = None
    current_value_note: Optional[str] = None
    owner_name: Optional[str] = None
    is_complete: bool = False
    status: str = "active"
    archived_at: Optional[datetime] = None
    provenance: Dict[str, str] = Field(default_factory=dict)
    audit_events: List[AuditEventOut] = Field(default_factory=list)
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

# --- MISSION CONTROL / DASHBOARD ---
class TodayMissionMetrics(BaseModel):
    follow_ups_due: int = 0
    new_replies: int = 0
    intro_calls_scheduled: int = 0
    proposals_due: int = 0
    estimated_focus_time: str = "0h 00m"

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
    metrics: Dict[str, Any] = Field(default_factory=dict)
    currency_values: Dict[str, Any] = Field(default_factory=dict)
    opportunity_analytics: Dict[str, Any] = Field(default_factory=dict)
    priorities: List[Dict[str, Any]] = Field(default_factory=list)
    period_info: Optional[Dict[str, Any]] = None
    date_filter: str = "This Week"

# --- NOVA INTELLIGENCE SCHEMAS ---
class OpportunityRadarItem(BaseModel):
    company_id: int
    company_name: str
    company_code: Optional[str] = None
    country: str
    score: Optional[int] = None
    fit_service: Optional[str] = None
    recent_signal: str
    signal_days_ago: Optional[int] = None
    outreach_recommendation: str
    priority_reason: Optional[str] = None
    evidence: Optional[Dict[str, Any]] = None
    last_activity_at: Optional[datetime] = None
    next_action: Optional[str] = None

class IntelligenceCenterResponse(BaseModel):
    today_summary: str
    opportunity_radar: List[OpportunityRadarItem]
    hiring_signals: List[SignalOut]
    linkedin_signals: List[SignalOut]
    smart_recommendations: List[Dict[str, Any]]
    market_stats: Dict[str, Any]
    intelligence_items: List[Dict[str, Any]] = []
    active_signals: List[Dict[str, Any]] = []
    resolved_signals: List[Dict[str, Any]] = []
    rule_based: bool = True

# --- REPORTS SCHEMAS ---
class MonthOverviewKPI(BaseModel):
    revenue_current: Optional[float] = None
    revenue_target: Optional[float] = None
    revenue_currency: Optional[str] = None
    revenue_percentage: Optional[float] = None
    revenue_source: str = "No goal configured"
    intro_calls_current: int = 0
    intro_calls_target: Optional[float] = None
    intro_calls_percentage: Optional[float] = None
    intro_calls_source: str = "No goal configured"
    pilot_projects_current: int = 0
    pilot_projects_target: Optional[float] = None
    pilot_projects_percentage: Optional[float] = None
    pilot_projects_source: str = "No goal configured"
    new_clients_current: int = 0
    new_clients_target: Optional[float] = None
    new_clients_percentage: Optional[float] = None
    new_clients_source: str = "No goal configured"
    reply_rate_current: Optional[float] = None
    reply_rate_target: Optional[float] = None
    reply_rate_percentage: Optional[float] = None
    reply_rate_change: str = "No prior-period comparison calculated"
    reply_rate_source: str = "No goal configured"
    bd_health_score: Optional[int] = None
    bd_health_label: str = "Not calculated"
    health_source: str = "Account health is not calculated in Phase 2E"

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
    revenue: Optional[float] = None
    currency: Optional[str] = None
    mixed_currency: bool = False

class ServicePerformance(BaseModel):
    service: str
    opportunities: int
    won: int
    win_rate: float

class OutreachSummary(BaseModel):
    outreach_target: int = 0
    outreach_target_configured: bool = False
    completed: int = 0
    completed_percentage: Optional[float] = None
    follow_ups_pending: int = 0
    overdue_follow_ups: int = 0
    new_connections: int = 0

class MonthlyTrendPoint(BaseModel):
    month: str
    revenue: Optional[float] = None
    currency: Optional[str] = None
    mixed_currency: bool = False
    meetings: int
    new_clients: int

class ReportsResponse(BaseModel):
    period: str
    period_info: Optional[Dict[str, Any]] = None
    month_overview: MonthOverviewKPI
    metrics: Dict[str, Any] = Field(default_factory=dict)
    goals: List[GoalOut] = Field(default_factory=list)
    currency_values: Dict[str, Any] = Field(default_factory=dict)
    opportunity_analytics: Dict[str, Any] = Field(default_factory=dict)
    pipeline_funnel: List[FunnelStage]
    engagement: EngagementOverview
    top_regions: List[RegionPerformance]
    top_services: List[ServicePerformance]
    monthly_trend: List[MonthlyTrendPoint]
    outreach_summary: OutreachSummary
    nova_analysis: List[str]
    recommendations: List[str]
    data_notes: Dict[str, Any] = Field(default_factory=dict)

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
    entity_id: Optional[int] = None  # lead_id or company_id for template mode only
    prompt_action: Optional[str] = None  # connection_note, first_message, follow_up, email_draft, meeting_agenda, proposal_note, company_intel, pitch_strategy, etc.
    custom_message: Optional[str] = Field(default=None, max_length=8000)
    mode: Optional[str] = Field(default="template", pattern="^(template|provider)$")
    provider: Optional[str] = Field(default=None, max_length=40)
    model: Optional[str] = Field(default=None, max_length=120)
    source_text: Optional[str] = Field(default=None, max_length=16000)
    response_format: Optional[str] = Field(
        default="text",
        pattern="^(text|json_schema)$",
    )
    json_schema: Optional[Dict[str, Any]] = None
    crm_context: bool = False
    context_scope: Optional[str] = Field(
        default="none",
        pattern="^(none|selected|workspace)$",
    )
    context_record_type: Optional[str] = Field(default=None, max_length=40)
    context_categories: List[str] = Field(default_factory=list)
    context_fingerprint: Optional[str] = Field(default=None, max_length=128)
    include_free_text: bool = False
    redact_sensitive: bool = True
    confirm_unredacted_sensitive: bool = False
    max_tool_calls: Optional[int] = Field(default=None, ge=0, le=10)

class NovaReportAnalysisRequest(NovaChatRequest):
    context_page: str = "reports"
    prompt_action: Optional[str] = "analysis"


class NovaChatResponse(BaseModel):
    status: str = "success"
    context_page: str
    response_title: str
    content: str
    suggested_actions: List[str] = []
    metadata: Optional[Dict[str, Any]] = None
    mode: str = "template"
    provider_key: Optional[str] = None
    model_id: Optional[str] = None
    usage: Optional[AIUsageOut] = None
    request_id: Optional[str] = None
    usage_recorded: Optional[bool] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    context: Optional[Dict[str, Any]] = None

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
    status: str = "completed"
    preview: bool = False
    processed_count: int = 0
    imported_count: int = 0
    would_import_count: int = 0
    skipped_duplicates_count: int = 0
    failed_count: int = 0
    errors: List[str] = []
    warnings: List[str] = []
    row_errors: List[Dict[str, Any]] = []
    row_warnings: List[Dict[str, Any]] = []


# --- LIFECYCLE / DUPLICATE SCHEMAS ---
class NoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=5000)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        cleaned = clean_optional_text(value)
        if not cleaned:
            raise ValueError("Note text is required.")
        return cleaned


class DeletionImpact(BaseModel):
    record_type: str
    record_id: int
    record_name: str
    counts: Dict[str, int] = Field(default_factory=dict)
    total_references: int = 0
    requires_confirmation: bool = False
    soft_delete: bool = True


class DuplicateMatch(BaseModel):
    id: int
    record_type: str
    name: str
    confidence: str
    reason: str
    matched_fields: List[str] = []
    matched_values: Dict[str, Any] = Field(default_factory=dict)


class DuplicateCheckResponse(BaseModel):
    exact_matches: List[DuplicateMatch] = []
    possible_matches: List[DuplicateMatch] = []
    checked_fields: List[str] = []
