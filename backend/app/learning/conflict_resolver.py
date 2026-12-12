"""
FounderOS Conflict Resolver — Enforces memory integrity rules.

Core rule: Human-verified data ALWAYS wins.

When the Company Sync crawler finds a value that conflicts with a
Verified memory, the Conflict Resolver logs a discrepancy warning
but does NOT override the human-supplied value. Only the founder
(through explicit edit) can change a Verified memory.

Resolution matrix:
    Existing            Incoming            Winner
    ────────            ────────            ──────
    None                Any                 Incoming (new memory)
    AI_Generated        AI_Generated        Higher confidence wins
    AI_Generated        Verified            Incoming (human override)
    Verified            AI_Generated        Existing (human wins)
    Verified            Verified            Incoming (latest human input)
"""
import logging
from typing import Optional

from app.core.task_context import MemoryRecord, VerificationStatus

logger = logging.getLogger("founderos.conflict_resolver")


class ConflictResolver:
    """
    Stateless resolver invoked by MemoryManager before every write.

    Returns:
        MemoryRecord — the winning record to persist.
        None         — reject the write entirely (should not happen
                       under normal circumstances).
    """

    def resolve(
        self,
        existing: Optional[MemoryRecord],
        incoming: MemoryRecord,
        source: str = "system",
    ) -> Optional[MemoryRecord]:
        """
        Apply conflict resolution rules.

        Args:
            existing: The current record in the database (or None).
            incoming: The candidate record being written.
            source:   Label for audit ("crawler", "founder", "observation", etc.)
        """
        # No conflict — first write
        if existing is None:
            return incoming

        ev = existing.verification_status
        iv = incoming.verification_status

        # Verified (human) incoming always wins (latest human truth)
        if iv == VerificationStatus.VERIFIED:
            logger.info(
                f"✅ Conflict resolved: incoming Verified wins for "
                f"{incoming.memory_type}/{incoming.memory_key} (source={source})"
            )
            # Preserve the original created_at
            incoming.created_at = existing.created_at
            return incoming

        # Existing is Verified, incoming is AI-generated → existing wins
        if ev == VerificationStatus.VERIFIED and iv == VerificationStatus.AI_GENERATED:
            if existing.memory_value != incoming.memory_value:
                logger.warning(
                    f"⚠️ Conflict: AI source '{source}' tried to override Verified memory "
                    f"{existing.memory_type}/{existing.memory_key} "
                    f"(existing='{existing.memory_value[:40]}...', "
                    f"incoming='{incoming.memory_value[:40]}...'). "
                    f"Human-verified value preserved."
                )
            return None  # Reject the AI overwrite

        # Both AI_Generated → higher confidence wins
        if existing.confidence >= incoming.confidence:
            logger.debug(
                f"📊 Conflict: existing AI memory retained "
                f"(confidence {existing.confidence:.2f} >= {incoming.confidence:.2f}) "
                f"for {incoming.memory_type}/{incoming.memory_key}"
            )
            return existing

        # Incoming AI has higher confidence
        incoming.created_at = existing.created_at
        logger.info(
            f"📈 Conflict: incoming AI memory wins with higher confidence "
            f"({incoming.confidence:.2f} > {existing.confidence:.2f}) "
            f"for {incoming.memory_type}/{incoming.memory_key}"
        )
        return incoming
