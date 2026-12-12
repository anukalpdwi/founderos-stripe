"""
Glass Box Agent Reasoning — "Show Your Work" System (Phase 3)

Founders trust AI more when they can SEE the thinking process.
This module provides a structured way to capture, format, and stream
agent reasoning breadcrumbs to the frontend in real-time.

Instead of a boring "Loading..." spinner, founders see:

  🔍 Searching for SaaS founders in San Francisco...
  📊 Found 12 companies matching your ICP
  🧬 Analyzing TechStack for Acme Corp... React, Node.js, AWS
  📈 Growth Signal: Hiring 3 engineers — expansion mode
  🎯 Personalization Hook: They use your competitor's product
  ✍️ Drafting cold email with "competitor displacement" angle...
  🔬 Critic reviewing draft (iteration 1)...
  ✅ Draft approved — Hallucination score: 0.12

This is the "ZoomInfo on Steroids" experience that creates WOW factor.
"""

import time
import logging
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

logger = logging.getLogger("glass_box")


# =============================================================================
# REASONING STEP TYPES
# =============================================================================

class ReasoningType:
    """Categories of reasoning that can be displayed."""
    SEARCH = "search"           # 🔍 Searching for data
    DISCOVERY = "discovery"     # 📊 Found results
    ANALYSIS = "analysis"       # 🧬 Analyzing data
    SIGNAL = "signal"           # 📈 Growth/intent signal detected
    HOOK = "hook"               # 🎯 Personalization hook found
    WRITING = "writing"         # ✍️ Generating content
    REVIEW = "review"           # 🔬 Critic reviewing
    APPROVAL = "approval"       # ✅ Approved/passed
    REJECTION = "rejection"     # ❌ Failed/rejected
    MEMORY = "memory"           # 🧠 Accessing memory
    SECURITY = "security"       # 🛡️ Security check
    LEARNING = "learning"       # 📚 Learning from feedback
    SCHEDULING = "scheduling"   # ⏰ Scheduling action
    CRM = "crm"                 # 📋 CRM update


REASONING_ICONS = {
    ReasoningType.SEARCH:     "🔍",
    ReasoningType.DISCOVERY:  "📊",
    ReasoningType.ANALYSIS:   "🧬",
    ReasoningType.SIGNAL:     "📈",
    ReasoningType.HOOK:       "🎯",
    ReasoningType.WRITING:    "✍️",
    ReasoningType.REVIEW:     "🔬",
    ReasoningType.APPROVAL:   "✅",
    ReasoningType.REJECTION:  "❌",
    ReasoningType.MEMORY:     "🧠",
    ReasoningType.SECURITY:   "🛡️",
    ReasoningType.LEARNING:   "📚",
    ReasoningType.SCHEDULING: "⏰",
    ReasoningType.CRM:        "📋",
}


# =============================================================================
# REASONING STEP
# =============================================================================

@dataclass
class ReasoningStep:
    """A single reasoning breadcrumb for the Glass Box UI."""
    type: str
    message: str
    elapsed_ms: float = 0.0
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    def to_display(self) -> str:
        icon = REASONING_ICONS.get(self.type, "⚙️")
        time_str = f" ({self.elapsed_ms:.0f}ms)" if self.elapsed_ms > 0 else ""
        return f"{icon} {self.message}{time_str}"


# =============================================================================
# REASONING TRACKER — Collects steps for a single agent run
# =============================================================================

class ReasoningTracker:
    """
    Collects reasoning steps during an agent pipeline run.
    
    Usage:
        tracker = ReasoningTracker("outreach_pipeline")
        tracker.add(ReasoningType.SEARCH, "Searching for SaaS founders in SF...")
        tracker.add(ReasoningType.DISCOVERY, "Found 12 matching companies", data={"count": 12})
        ...
        breadcrumbs = tracker.format_for_chat()
    """

    def __init__(self, pipeline_name: str = "agent"):
        self.pipeline_name = pipeline_name
        self.steps: List[ReasoningStep] = []
        self._start_time = time.time()
        self._last_step_time = time.time()
        self._callback: Optional[Callable] = None

    def set_callback(self, callback: Callable):
        """Set a real-time callback for streaming reasoning to the frontend."""
        self._callback = callback

    def add(self, step_type: str, message: str, data: Dict[str, Any] = None):
        """Add a reasoning step."""
        now = time.time()
        elapsed = round((now - self._last_step_time) * 1000, 1)
        self._last_step_time = now

        step = ReasoningStep(
            type=step_type,
            message=message,
            elapsed_ms=elapsed,
            data=data or {}
        )
        self.steps.append(step)

        # Real-time callback (for WebSocket streaming)
        if self._callback:
            try:
                self._callback(step)
            except Exception as e:
                logger.warning(f"Reasoning callback error: {e}")

        logger.debug(f"[GlassBox] {step.to_display()}")

    def total_elapsed_ms(self) -> float:
        return round((time.time() - self._start_time) * 1000, 1)

    def format_for_chat(self, include_timing: bool = True) -> str:
        """
        Format all reasoning steps as a beautiful markdown block
        suitable for inclusion in a Jarvis chat response.
        """
        if not self.steps:
            return ""

        lines = ["", "---", "### 🔎 Agent Reasoning Trail", ""]

        for step in self.steps:
            icon = REASONING_ICONS.get(step.type, "⚙️")
            timing = f" `{step.elapsed_ms:.0f}ms`" if include_timing and step.elapsed_ms > 100 else ""
            lines.append(f"  {icon} {step.message}{timing}")

        total = self.total_elapsed_ms()
        lines.append("")
        lines.append(f"  ⏱️ *Total pipeline time: {total/1000:.1f}s*")
        lines.append("---")

        return "\n".join(lines)

    def to_metadata(self) -> Dict[str, Any]:
        """Export as metadata dict for the response payload."""
        return {
            "reasoning_steps": [s.to_dict() for s in self.steps],
            "total_elapsed_ms": self.total_elapsed_ms(),
            "step_count": len(self.steps),
            "pipeline": self.pipeline_name,
        }


# =============================================================================
# PIPELINE INTEGRATION HELPERS
# =============================================================================

def create_outreach_tracker() -> ReasoningTracker:
    """Create a tracker pre-configured for the outreach pipeline."""
    return ReasoningTracker("outreach_pipeline")


def create_research_tracker() -> ReasoningTracker:
    """Create a tracker pre-configured for the research pipeline."""
    return ReasoningTracker("research_pipeline")


def create_brief_tracker() -> ReasoningTracker:
    """Create a tracker pre-configured for the proactive brief pipeline."""
    return ReasoningTracker("proactive_brief")


# =============================================================================
# FORMAT COMPACT REASONING FOR LEAD GEN RESPONSES
# =============================================================================

def format_lead_reasoning(research_data: dict, tracker: Optional[ReasoningTracker] = None) -> str:
    """
    Generate a compact reasoning trail from research data for the lead gen response.
    Used when we don't have a live tracker but want to show reasoning retroactively.
    """
    lines = ["", "---", "### 🔎 How I Found This Lead", ""]

    # Simulate reasoning from the research data
    company = research_data.get("company_name", "Unknown")
    person = research_data.get("person_name", "Unknown")
    tech = research_data.get("tech_stack", [])
    hiring = research_data.get("hiring_signals", [])
    triggers = research_data.get("recent_triggers", [])
    hooks = research_data.get("high_conversion_hooks", [])

    lines.append(f"  🔍 Searched for {person} at {company}")

    if research_data.get("company_summary"):
        summary = research_data["company_summary"][:80]
        lines.append(f"  📊 Company Profile: {summary}...")

    if tech:
        lines.append(f"  🧬 Tech Stack: {', '.join(tech[:5])}")

    if hiring:
        lines.append(f"  📈 Hiring Signal: {', '.join(hiring[:3])}")

    if triggers:
        for t in triggers[:2]:
            lines.append(f"  📈 Growth Signal: {t[:60]}")

    if hooks:
        for h in hooks[:2]:
            lines.append(f"  🎯 Conversion Hook: {h[:60]}")

    if research_data.get("pain_points"):
        pains = research_data["pain_points"]
        if isinstance(pains, list) and pains:
            lines.append(f"  💡 Pain Point: {pains[0][:60]}")

    lines.append("")
    lines.append("---")

    return "\n".join(lines)
