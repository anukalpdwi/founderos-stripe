"""
FounderOS Observation Engine — Monitors user behavior and records learnings.

This engine listens to events from the Event Bus (such as "draft_edited") or
receives direct trigger notifications. It compares original and edited texts,
distills preference deltas using MemoryExtractor, and writes verified or
high-confidence candidate memories through the MemoryManager.

It scales confidence incrementally: deleting a phrase multiple times raises
the confidence score and binds the memory permanently.
"""
import logging
from typing import Optional

from app.core.event_bus import FounderOSEvent, get_event_bus
from app.core.task_context import (
    MemoryImportance,
    MemorySource,
    MemoryType,
    VerificationStatus,
)
from app.learning.memory_extractor import MemoryExtractor
from app.learning.memory_manager import MemoryManager

logger = logging.getLogger("founderos.observation_engine")


class ObservationEngine:
    """
    Subscribes to EventBus to monitor edits and update memories.
    """

    def __init__(
        self,
        memory_manager: Optional[MemoryManager] = None,
        memory_extractor: Optional[MemoryExtractor] = None,
    ) -> None:
        self._mgr = memory_manager or MemoryManager()
        self._extractor = memory_extractor or MemoryExtractor()
        
        # Subscribe to Event Bus draft edit events
        get_event_bus().subscribe("draft_edited", self.handle_draft_edited)

    async def handle_draft_edited(self, event: FounderOSEvent) -> None:
        """
        Process a draft edit event from the Event Bus.
        Expected payload format:
            {
                "original_text": "Hi Bob, Hope you are doing well...",
                "edited_text": "Hi Bob, ..."
            }
        """
        user_id = event.user_id
        original = event.payload.get("original_text", "")
        edited = event.payload.get("edited_text", "")

        if not original or not edited or original == edited:
            return

        logger.info(f"👀 ObservationEngine: Processing edit event for user {user_id[:8]}...")
        await self.observe_edit(user_id, original, edited)

    async def observe_edit(self, user_id: str, original: str, edited: str) -> None:
        """
        Compare edit deltas and update/increment memory records.
        """
        candidates = self._extractor.extract_preference_from_diff(user_id, original, edited)

        for candidate in candidates:
            # Query if memory already exists
            existing = self._mgr.get(user_id, candidate.memory_type, candidate.memory_key)

            if existing:
                # Increment confidence incrementally (+0.25 per occurrence, up to 1.0)
                new_confidence = min(1.0, existing.confidence + 0.25)
                new_reason = (
                    f"Behavior observed again. Previous confidence: {existing.confidence:.2f}. "
                    f"Reason: {candidate.confidence_reason}"
                )
                importance = MemoryImportance.HIGH if new_confidence >= 0.8 else existing.importance

                self._mgr.store(
                    user_id=user_id,
                    memory_type=candidate.memory_type,
                    key=candidate.memory_key,
                    value=candidate.memory_value,
                    confidence=new_confidence,
                    confidence_reason=new_reason,
                    importance=importance,
                    verification=existing.verification_status,
                    source=MemorySource.AI_INFERENCE,
                )
                logger.info(
                    f"📈 ObservationEngine: Promoted confidence of '{candidate.memory_key}' "
                    f"to {new_confidence:.2f} for user {user_id[:8]}..."
                )
            else:
                # First time seeing this preference
                self._mgr.store(
                    user_id=user_id,
                    memory_type=candidate.memory_type,
                    key=candidate.memory_key,
                    value=candidate.memory_value,
                    confidence=candidate.confidence,
                    confidence_reason=candidate.confidence_reason,
                    importance=candidate.importance,
                    verification=candidate.verification_status,
                    source=candidate.source,
                )
                logger.info(
                    f"🌱 ObservationEngine: Logged new candidate preference '{candidate.memory_key}' "
                    f"for user {user_id[:8]}..."
                )
