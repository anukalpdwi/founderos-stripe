"""
FounderOS Context Builder — Assembles TaskContext for Capabilities.

This service coordinates memory retrieval, workspace state extraction,
and formatting into a strictly-typed TaskContext object (or a subclass
like OutreachTaskContext).

It also evaluates Context Confidence and Freshness, allowing Jarvis
to trigger Recovery Strategies if data is missing or stale.
"""
import logging
from datetime import datetime
from typing import Any, Dict, Optional, Type, TypeVar

from app.context.memory_router import MemoryRouter
from app.core.task_context import (
    Capability,
    ConfidenceLevel,
    DynamicBrain,
    StaticBrain,
    TaskContext,
    OutreachTaskContext,
    MarketingTaskContext,
    MemoryType,
)
from app.core.workspace_state import get_full_workspace
from app.learning.memory_manager import MemoryManager

logger = logging.getLogger("founderos.context_builder")

T = TypeVar("T", bound=TaskContext)


class ContextBuilder:
    """
    Compiles memory and state into a TaskContext.

    Usage:
        builder = ContextBuilder()
        ctx = builder.build(user_id, Capability.OUTREACH, OutreachTaskContext)
    """

    def __init__(
        self,
        memory_manager: Optional[MemoryManager] = None,
        memory_router: Optional[MemoryRouter] = None,
    ) -> None:
        self._mgr = memory_manager or MemoryManager()
        self._router = memory_router or MemoryRouter(self._mgr)

    def build(
        self,
        user_id: str,
        capability: Capability,
        context_class: Type[T] = TaskContext,
        kwargs: Optional[Dict[str, Any]] = None,
    ) -> T:
        """
        Assemble the full context for a capability execution.

        Args:
            user_id: The founder's ID.
            capability: The target Capability enum.
            context_class: The Pydantic model to construct.
            kwargs: Extra fields to inject directly into the context
                    (e.g., prospect_name for outreach).
        """
        logger.info(f"🏗️ Building {context_class.__name__} for capability {capability.value}")

        # 1. Fetch filtered memories
        memories = self._router.retrieve(user_id, capability)

        # 2. Build Static Brain from memories
        static_data: Dict[str, str] = {}
        prefs_data: Dict[str, Any] = {}
        oldest_update = datetime.now()

        for m in memories:
            if m.memory_type == MemoryType.COMPANY:
                static_data[m.memory_key] = m.memory_value
            elif m.memory_type in (MemoryType.PREFERENCE, MemoryType.WRITING_STYLE, MemoryType.FOUNDER):
                prefs_data[m.memory_key] = m.memory_value

            if m.updated_at < oldest_update:
                oldest_update = m.updated_at

        static_brain = StaticBrain(**static_data)

        # 3. Build Dynamic Brain from Workspace State (NOW)
        workspace = get_full_workspace(user_id)
        dynamic_brain = DynamicBrain(
            active_campaigns=self._extract_list(workspace, "campaigns", "active"),
            todays_priorities=self._extract_list(workspace, "priorities", "today"),
            active_missions=self._extract_list(workspace, "missions", "active"),
        )

        # 4. Calculate Freshness
        delta_days = (datetime.now() - oldest_update).days
        freshness_warning = ""
        if delta_days > 30:
            freshness_warning = f"Warning: Some company context is {delta_days} days old."

        # 5. Calculate Confidence (Mocked logic — expand later)
        # E.g., if mission and icp are missing, confidence is LOW
        confidence = ConfidenceLevel.MEDIUM
        if static_brain.icp and static_brain.mission:
            confidence = ConfidenceLevel.HIGH
        elif not static_brain.icp and not static_brain.mission:
            confidence = ConfidenceLevel.LOW

        # 6. Assemble Final Context
        base_kwargs = {
            "user_id": user_id,
            "capability": capability,
            "confidence": confidence,
            "static_brain": static_brain,
            "dynamic_brain": dynamic_brain,
            "founder_preferences": prefs_data,
            "memories": memories,
            "freshness_days": delta_days,
            "freshness_warning": freshness_warning,
        }
        
        # Merge overrides
        if kwargs:
            base_kwargs.update(kwargs)

        # Filter kwargs to only what the target model accepts to avoid validation errors on base TaskContext
        allowed_keys = set(context_class.model_fields.keys())
        filtered_kwargs = {k: v for k, v in base_kwargs.items() if k in allowed_keys}
        
        context = context_class(**filtered_kwargs)
        
        # Log if confidence is LOW, triggering recovery
        if context.confidence == ConfidenceLevel.LOW:
            logger.warning(
                f"🚨 Context Confidence is LOW for {capability.value}. "
                f"Recovery Engine should be engaged."
            )

        return context

    def _extract_list(self, workspace: Dict[str, Dict[str, Any]], category: str, key: str) -> list:
        """Helper to safely extract a list from workspace state."""
        val = workspace.get(category, {}).get(key, [])
        if isinstance(val, list):
            return val
        return [str(val)] if val else []
