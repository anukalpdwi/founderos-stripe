"""
FounderOS Jarvis Kernel — The single execution gateway.

Every interaction in FounderOS passes through this kernel.
It routes inputs to the Capability Registry, builds the TaskContext,
executes the target capability, and publishes lifecycle events.
"""
import logging
from typing import Any, Dict, Optional

from app.context.context_builder import ContextBuilder
from app.core.capability_resolver import resolve_capability, get_capability_registry
from app.core.event_bus import FounderOSEvent, get_event_bus
from app.core.task_context import Capability

logger = logging.getLogger("founderos.jarvis_kernel")


class JarvisKernel:
    """
    Main operating system kernel for FounderOS.
    """

    def __init__(
        self,
        context_builder: Optional[ContextBuilder] = None,
    ) -> None:
        self._context_builder = context_builder or ContextBuilder()
        self._bus = get_event_bus()

    async def execute(
        self,
        user_id: str,
        user_input: str,
        capability_hint: Optional[Capability] = None,
        inputs: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        The central gateway for all FounderOS capability execution.

        Args:
            user_id: The ID of the founder.
            user_input: Raw natural language input or outcome request.
            capability_hint: Explicit capability (if known by the UI).
            inputs: Additional structured parameters (e.g. prospect details).
        """
        inputs = inputs or {}
        
        # 1. Resolve Capability
        capability = resolve_capability(user_input, hint=capability_hint)
        logger.info(f"🧠 JarvisKernel: Resolved capability '{capability.value}' for user {user_id[:8]}...")

        # Publish resolution event
        await self._bus.publish(FounderOSEvent(
            event_type="capability_resolved",
            user_id=user_id,
            payload={"input": user_input, "capability": capability.value},
            source="jarvis_kernel"
        ))

        # 2. Build Context (NOW and FOREVER)
        context = self._context_builder.build(user_id, capability, kwargs=inputs)
        
        # Check Confidence
        if context.confidence.value == "Low":
            logger.warning(
                f"🚨 JarvisKernel: Context confidence is LOW for '{capability.value}'. "
                f"Triggering Recovery Engine..."
            )
            # Future Sprint: await self._recovery_engine.recover(context)

        # 3. Route to Capability Executor
        result = await self._dispatch(capability, context, inputs)

        # 4. Publish completion event
        await self._bus.publish(FounderOSEvent(
            event_type="capability_executed",
            user_id=user_id,
            payload={"capability": capability.value, "status": "success"},
            source="jarvis_kernel"
        ))

        return result

    async def _dispatch(self, capability: Capability, context: Any, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """
        Dispatches to the concrete implementation of the capability.
        """
        context.kwargs = inputs
        
        # We decouple implementations from the kernel here.
        # Currently routing OUTREACH to the new Communication Engine.
        if capability == Capability.OUTREACH:
            # We import here to avoid circular dependencies if capabilities import kernel tools
            from app.capabilities.communication_engine import CommunicationEngine
            engine = CommunicationEngine()
            return await engine.execute(context)
            
        logger.warning(f"⚠️ JarvisKernel: Capability '{capability.value}' not fully implemented. Returning mock.")
        return {"status": "mock", "message": f"Executed {capability.value}"}
