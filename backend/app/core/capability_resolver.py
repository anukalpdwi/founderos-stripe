"""
FounderOS Capability Registry & Resolver — Maps founder outcomes to capabilities.

Instead of hardcoding agents or capabilities, we declare structured capability
definitions in a Registry. Each capability definition lists its inputs,
outputs, required memory types, and supported natural language tasks.

The Capability Resolver queries the Registry to route requests. This keeps
Jarvis OS decoupled from specific capability implementations.
"""
import logging
from typing import Dict, List, Optional

from pydantic import BaseModel, Field
from app.core.task_context import Capability, MemoryType

logger = logging.getLogger("founderos.capability_registry")


# ---------------------------------------------------------------------------
# Capability Definition Schema
# ---------------------------------------------------------------------------

class CapabilityDefinition(BaseModel):
    """Metadata schema defining a platform capability."""
    name: Capability
    inputs: List[str] = Field(default_factory=list)
    outputs: List[str] = Field(default_factory=list)
    required_memory: List[MemoryType] = Field(default_factory=list)
    supported_tasks: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Capability Registry
# ---------------------------------------------------------------------------

class CapabilityRegistry:
    """The central registry catalog of all FounderOS capabilities."""

    def __init__(self) -> None:
        self._registry: Dict[Capability, CapabilityDefinition] = {}
        self._initialize_defaults()

    def register(self, definition: CapabilityDefinition) -> None:
        """Register a new capability definition."""
        self._registry[definition.name] = definition
        logger.info(f"🔌 Registered capability: '{definition.name.value}'")

    def get(self, name: Capability) -> Optional[CapabilityDefinition]:
        """Retrieve a capability definition by name."""
        return self._registry.get(name)

    def list_all(self) -> List[CapabilityDefinition]:
        """List all registered capabilities."""
        return list(self._registry.values())

    def _initialize_defaults(self) -> None:
        # 0. Lead Discovery Capability
        self.register(CapabilityDefinition(
            name=Capability.LEAD_DISCOVERY,
            inputs=["industry", "criteria", "count", "stage", "location"],
            outputs=["lead_list", "prospect_cards"],
            required_memory=[
                MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.PROSPECT, MemoryType.PREFERENCE
            ],
            supported_tasks=["find leads", "find founders", "prospect discovery", "list startups", "get contacts"],
            keywords=["lead", "leads", "prospects", "founders", "decision makers", "icp", "find"]
        ))

        # 1. Outreach Capability
        self.register(CapabilityDefinition(
            name=Capability.OUTREACH,
            inputs=["prospect_name", "prospect_company", "campaign_type"],
            outputs=["email_draft", "linkedin_draft"],
            required_memory=[
                MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
                MemoryType.PROSPECT, MemoryType.CAMPAIGN, MemoryType.PREFERENCE,
                MemoryType.WRITING_STYLE, MemoryType.LESSON
            ],
            supported_tasks=["cold email", "reach out", "warm intro", "follow up"],
            keywords=["outreach", "drip", "sequence", "pitch", "email campaign"]
        ))

        # 2. Marketing Capability
        self.register(CapabilityDefinition(
            name=Capability.MARKETING,
            inputs=["content_type", "platform", "topic"],
            outputs=["post_draft", "newsletter_draft"],
            required_memory=[
                MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
                MemoryType.PREFERENCE, MemoryType.WRITING_STYLE
            ],
            supported_tasks=["write post", "linkedin article", "tweet thread", "draft newsletter"],
            keywords=["marketing", "social media", "blog", "seo", "brand voice"]
        ))

        # 3. Sales Capability
        self.register(CapabilityDefinition(
            name=Capability.SALES,
            inputs=["deal_id", "opportunity_id"],
            outputs=["revenue_estimate", "negotiation_script"],
            required_memory=[
                MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
                MemoryType.CUSTOMER, MemoryType.GOAL, MemoryType.MISSION,
                MemoryType.CAMPAIGN
            ],
            supported_tasks=["track pipeline", "calculate pricing", "deal closing"],
            keywords=["sales", "deal", "pipeline", "crm", "revenue"]
        ))

        # 4. Research Capability
        self.register(CapabilityDefinition(
            name=Capability.RESEARCH,
            inputs=["search_query", "target_company"],
            outputs=["competitor_report", "industry_insights"],
            required_memory=[MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.DOCUMENT],
            supported_tasks=["find competitors", "market analysis", "lookup company"],
            keywords=["research", "search", "competitors", "market trend"]
        ))

        # 5. Fundraising Capability
        self.register(CapabilityDefinition(
            name=Capability.FUNDRAISING,
            inputs=["round_size", "investor_type"],
            outputs=["pitch_deck_outline", "investor_outreach"],
            required_memory=[
                MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.DOCUMENT,
                MemoryType.GOAL, MemoryType.MISSION
            ],
            supported_tasks=["pitch YC", "find VCs", "seed round plan"],
            keywords=["fundraise", "raise", "investor", "vc", "seed"]
        ))


# Global Registry Singleton
_registry = CapabilityRegistry()

def get_capability_registry() -> CapabilityRegistry:
    return _registry


# ---------------------------------------------------------------------------
# Resolver Lookup
# ---------------------------------------------------------------------------

def resolve_capability(user_input: str, hint: Optional[Capability] = None) -> Capability:
    """
    Resolve the capability based on hint or keyword matching against the registry.
    """
    if hint is not None:
        logger.info(f"🎯 Capability resolved via hint: {hint.value}")
        return hint

    text = user_input.lower()
    registry = get_capability_registry()
    
    best_capability = Capability.GENERAL
    best_score = 0

    for defn in registry.list_all():
        score = 0
        # Match keywords
        score += sum(2 for kw in defn.keywords if kw in text)
        # Match supported tasks
        score += sum(3 for task in defn.supported_tasks if task in text)
        
        if score > best_score:
            best_score = score
            best_capability = defn.name

    logger.info(
        f"🎯 Capability resolved: {best_capability.value} "
        f"(score={best_score} from input '{user_input[:60]}...')"
    )
    return best_capability
