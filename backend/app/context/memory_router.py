"""
FounderOS Memory Router — Retrieves only task-relevant memories.

Not every task needs all memory. An outreach task needs ICP, writing
style, and prospect data — but NOT investor memories. A fundraising
task needs investor context but NOT writing preferences.

The Memory Router maps each Capability to the memory types it requires,
then queries only those, saving tokens, latency, and money.
"""
import logging
from typing import Dict, List, Optional, Set

from app.core.task_context import Capability, MemoryRecord, MemoryType
from app.learning.memory_manager import MemoryManager

logger = logging.getLogger("founderos.memory_router")


# ---------------------------------------------------------------------------
# Capability → required memory types mapping (Strict Enums)
# ---------------------------------------------------------------------------

_CAPABILITY_MEMORY_MAP: Dict[Capability, Set[MemoryType]] = {
    Capability.OUTREACH: {
        MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
        MemoryType.PROSPECT, MemoryType.CAMPAIGN, MemoryType.PREFERENCE,
        MemoryType.WRITING_STYLE, MemoryType.LESSON,
    },
    Capability.MARKETING: {
        MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
        MemoryType.PREFERENCE, MemoryType.WRITING_STYLE,
    },
    Capability.SALES: {
        MemoryType.COMPANY, MemoryType.FOUNDER, MemoryType.PRODUCT,
        MemoryType.CUSTOMER, MemoryType.GOAL, MemoryType.MISSION,
        MemoryType.CAMPAIGN,
    },
    Capability.RESEARCH: {
        MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.DOCUMENT,
    },
    Capability.HIRING: {
        MemoryType.COMPANY, MemoryType.DOCUMENT,
    },
    Capability.SUPPORT: {
        MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.CUSTOMER,
        MemoryType.DOCUMENT,
    },
    Capability.FUNDRAISING: {
        MemoryType.COMPANY, MemoryType.PRODUCT, MemoryType.DOCUMENT,
        MemoryType.GOAL, MemoryType.MISSION,
    },
    Capability.ANALYTICS: {
        MemoryType.COMPANY, MemoryType.CAMPAIGN, MemoryType.GOAL,
        MemoryType.MISSION,
    },
    Capability.GENERAL: set(),  # Fetch all
}


class MemoryRouter:
    """
    Selectively retrieves memories based on the target capability.

    Usage:
        router = MemoryRouter()
        memories = router.retrieve(user_id, Capability.OUTREACH)
    """

    def __init__(self, memory_manager: Optional[MemoryManager] = None) -> None:
        self._mgr = memory_manager or MemoryManager()

    def retrieve(
        self,
        user_id: str,
        capability: Capability,
        min_confidence: float = 0.3,
    ) -> List[MemoryRecord]:
        """
        Retrieve memories relevant to the given capability.

        For GENERAL capability, returns all memories above min_confidence.
        For specific capabilities, returns only the memory types in the map.
        """
        required_types = _CAPABILITY_MEMORY_MAP.get(capability, set())

        if not required_types:
            # GENERAL — return everything
            records = self._mgr.get_all(user_id, min_confidence=min_confidence)
            logger.info(
                f"🧠 MemoryRouter: retrieved {len(records)} memories "
                f"(all types) for {capability.value}"
            )
            return records

        all_records: List[MemoryRecord] = []
        for mem_type in required_types:
            records = self._mgr.get_all(user_id, memory_type=mem_type, min_confidence=min_confidence)
            all_records.extend(records)

        logger.info(
            f"🧠 MemoryRouter: retrieved {len(all_records)} memories "
            f"across {len(required_types)} types for {capability.value}"
        )
        return all_records
