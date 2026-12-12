"""
FounderOS TaskContext — The universal context container.

Every capability in FounderOS receives a TaskContext instead of raw data.
Outreach, Marketing, Hiring, etc. extend the base TaskContext with
domain-specific fields. This ensures every future agent speaks the
same language.

Follows Pydantic v2 conventions with mode="before" validators and
None → "" coercion on all string fields per GEMINI.md rules.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class ConfidenceLevel(str, Enum):
    """Task-specific confidence policy (not a magic number)."""
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class Capability(str, Enum):
    """Stable capability identifiers — agents are implementation details."""
    LEAD_DISCOVERY = "lead_discovery"
    OUTREACH = "outreach"
    MARKETING = "marketing"
    SALES = "sales"
    RESEARCH = "research"
    HIRING = "hiring"
    SUPPORT = "support"
    FUNDRAISING = "fundraising"
    ANALYTICS = "analytics"
    GENERAL = "general"


class MemoryImportance(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class VerificationStatus(str, Enum):
    VERIFIED = "Verified"
    AI_GENERATED = "AI_Generated"


class MemoryType(str, Enum):
    COMPANY = "company"
    FOUNDER = "founder"
    PRODUCT = "product"
    CUSTOMER = "customer"
    PROSPECT = "prospect"
    CAMPAIGN = "campaign"
    WRITING_STYLE = "writing_style"
    GOAL = "goal"
    MISSION = "mission"
    PREFERENCE = "preference"
    LESSON = "lesson"
    DOCUMENT = "document"


class MemorySource(str, Enum):
    FOUNDER = "Founder"
    WEBSITE = "Website"
    PITCH_DECK = "Pitch Deck"
    CONVERSATION = "Conversation"
    CRAWLER = "Crawler"
    CRM = "CRM"
    GITHUB = "GitHub"
    EMAIL = "Email"
    DOCUMENT = "Document"
    AI_INFERENCE = "AI Inference"
    SYSTEM = "System"


# ---------------------------------------------------------------------------
# Memory record schema (shared between all modules)
# ---------------------------------------------------------------------------

class MemoryRecord(BaseModel):
    """A single memory fact stored in FounderOS Memory."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str = ""
    memory_type: MemoryType
    memory_key: str = ""
    memory_value: str = ""
    confidence: float = 0.5
    confidence_reason: str = ""
    importance: MemoryImportance = MemoryImportance.MEDIUM
    verification_status: VerificationStatus = VerificationStatus.AI_GENERATED
    source: MemorySource = MemorySource.SYSTEM
    expiry: Optional[datetime] = None
    last_used: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("user_id", "memory_key", "memory_value", "confidence_reason"):
                if values.get(field) is None:
                    values[field] = ""
            # Ensure compatibility with legacy string values in DB mapping to Enums
            if values.get("source") is None:
                values["source"] = "System"
            if values.get("importance") is None:
                values["importance"] = "Medium"
            if values.get("verification_status") is None:
                values["verification_status"] = "AI_Generated"
        return values


# ---------------------------------------------------------------------------
# Static & Dynamic Brain containers
# ---------------------------------------------------------------------------

class StaticBrain(BaseModel):
    """Rarely-changing company knowledge."""
    mission: str = ""
    vision: str = ""
    icp: str = ""
    pricing: str = ""
    features: str = ""
    roadmap: str = ""
    team: str = ""
    extra: Dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for k in ("mission", "vision", "icp", "pricing", "features", "roadmap", "team"):
                if values.get(k) is None:
                    values[k] = ""
        return values


class DynamicBrain(BaseModel):
    """Daily-changing state."""
    active_campaigns: List[str] = Field(default_factory=list)
    recent_replies: List[str] = Field(default_factory=list)
    todays_priorities: List[str] = Field(default_factory=list)
    pending_approvals: int = 0
    active_missions: List[str] = Field(default_factory=list)
    latest_opportunities: List[str] = Field(default_factory=list)
    extra: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# TaskContext — base context for ALL capabilities
# ---------------------------------------------------------------------------

class TaskContext(BaseModel):
    """
    Universal context container.

    Every capability executor receives a TaskContext (or a subclass).
    The Context Builder compiles this from FounderOS Memory + Knowledge.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str = ""
    capability: Capability = Capability.GENERAL
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM

    # Brains
    static_brain: StaticBrain = Field(default_factory=StaticBrain)
    dynamic_brain: DynamicBrain = Field(default_factory=DynamicBrain)

    # Founder preferences (writing style, tone, etc.)
    founder_preferences: Dict[str, Any] = Field(default_factory=dict)

    # Raw memories passed through by the Memory Router
    memories: List[MemoryRecord] = Field(default_factory=list)

    # Context freshness metadata
    freshness_days: int = 0
    freshness_warning: str = ""

    # Timestamps
    created_at: datetime = Field(default_factory=datetime.now)

    # Ephemeral Data passed in from capability execution
    kwargs: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            if values.get("user_id") is None:
                values["user_id"] = ""
            if values.get("freshness_warning") is None:
                values["freshness_warning"] = ""
        return values


# ---------------------------------------------------------------------------
# Capability-specific TaskContext subclasses
# ---------------------------------------------------------------------------

class OutreachTaskContext(TaskContext):
    """Extended context for Outreach capability."""
    capability: Capability = Capability.OUTREACH

    # Prospect / target info
    prospect_name: str = ""
    prospect_company: str = ""
    prospect_role: str = ""
    prospect_context: str = ""

    # Campaign metadata
    campaign_type: str = ""
    campaign_strategy: str = ""
    campaign_framework: str = ""

    # Playbook examples
    examples: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("user_id", "freshness_warning", "prospect_name",
                          "prospect_company", "prospect_role", "prospect_context",
                          "campaign_type", "campaign_strategy", "campaign_framework"):
                if values.get(field) is None:
                    values[field] = ""
        return values


class MarketingTaskContext(TaskContext):
    """Extended context for Marketing capability."""
    capability: Capability = Capability.MARKETING
    content_type: str = ""
    platform: str = ""
    brand_voice: str = ""
    target_audience: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("user_id", "freshness_warning", "content_type",
                          "platform", "brand_voice", "target_audience"):
                if values.get(field) is None:
                    values[field] = ""
        return values


# ---------------------------------------------------------------------------
# Communication Models (Sprint 3A)
# ---------------------------------------------------------------------------

class CommunicationBrief(BaseModel):
    """
    Abstracts TaskContext into a focused writing brief for the Writer capability.
    Contains strict constraints to reduce hallucinations.
    """
    goal: str = ""
    recipient: Dict[str, str] = Field(default_factory=dict)
    evidence: List[str] = Field(default_factory=list)
    cta: str = ""
    writing_style: Dict[str, str] = Field(default_factory=dict)
    constraints: Dict[str, Any] = Field(default_factory=dict)
    examples: List[str] = Field(default_factory=list)
    policies: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("goal", "cta"):
                if values.get(field) is None:
                    values[field] = ""
        return values


class CommunicationPlan(BaseModel):
    """
    The final output payload from the Communication Engine.
    Focuses on 'Winning the conversation', not just text generation.
    """
    primary_message: str = ""
    backup_message: str = ""
    followup_sequence: List[str] = Field(default_factory=list)
    recommended_channel: str = ""
    recommended_time: str = ""
    success_probability: str = ""
    biggest_risk: str = ""
    critique_json: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("primary_message", "backup_message", "recommended_channel",
                          "recommended_time", "success_probability", "biggest_risk"):
                if values.get(field) is None:
                    values[field] = ""
        return values
