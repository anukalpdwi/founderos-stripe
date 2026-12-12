"""
Planner Cache — Caches ExecutionPlans keyed by context + goal + capability version.

If context_hash changes (Company Brain updated), cache invalidates.
If goal_hash changes (new mission), cache invalidates.
If capability_version changes (registry update), cache invalidates.
"""

import hashlib
import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger("planner_cache")

# ============================================================================
# CACHE KEY
# ============================================================================

class CacheKey(BaseModel):
    context_hash: str
    goal_hash: str
    capability_version: str

    def composite_key(self) -> str:
        """Generate a single composite key from all three dimensions."""
        raw = f"{self.context_hash}:{self.goal_hash}:{self.capability_version}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

# ============================================================================
# EXECUTION PLAN (Cached artifact)
# ============================================================================

class ExecutionPlan(BaseModel):
    capability_id: str
    skill_ids: list = Field(default_factory=list)
    model_name: str = ""
    provider: str = ""
    retry_policy: Dict[str, Any] = Field(default_factory=dict)
    context_hash: str = ""
    goal_hash: str = ""

# ============================================================================
# PLANNER CACHE
# ============================================================================

class PlannerCache:
    """
    In-memory cache for ExecutionPlans.
    Keyed by the composite of context_hash + goal_hash + capability_version.
    """

    def __init__(self, max_size: int = 128) -> None:
        self._cache: Dict[str, ExecutionPlan] = {}
        self._max_size = max_size

    def get(self, key: CacheKey) -> Optional[ExecutionPlan]:
        """Retrieve a cached plan, or None if miss."""
        composite = key.composite_key()
        plan = self._cache.get(composite)
        if plan:
            logger.debug(f"✅ PlannerCache HIT for {composite[:16]}...")
        else:
            logger.debug(f"❌ PlannerCache MISS for {composite[:16]}...")
        return plan

    def put(self, key: CacheKey, plan: ExecutionPlan) -> None:
        """Store a plan in cache. Evicts oldest entry if at capacity."""
        composite = key.composite_key()
        if len(self._cache) >= self._max_size:
            # Simple FIFO eviction
            oldest_key = next(iter(self._cache))
            del self._cache[oldest_key]
            logger.debug(f"🗑️ PlannerCache evicted oldest entry")
        self._cache[composite] = plan
        logger.debug(f"💾 PlannerCache stored plan for {composite[:16]}...")

    def invalidate(self, key: CacheKey) -> bool:
        """Explicitly invalidate a cached plan."""
        composite = key.composite_key()
        if composite in self._cache:
            del self._cache[composite]
            logger.info(f"🔄 PlannerCache invalidated {composite[:16]}...")
            return True
        return False

    def clear(self) -> None:
        """Clear the entire cache."""
        self._cache.clear()
        logger.info("🔄 PlannerCache cleared")

    @property
    def size(self) -> int:
        return len(self._cache)

# ============================================================================
# SINGLETON
# ============================================================================

planner_cache = PlannerCache()
