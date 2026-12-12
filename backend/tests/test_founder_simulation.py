"""
Founder Simulation Tests for Sprint 2 Ingestion & Observation.

This test file simulates user and crawler interactions to verify:
1. Human-Verified pricing always takes precedence and rejects crawler updates.
2. Event Bus draft edit observations dynamically extract preference rules,
   promote confidence scores, and assign high-importance status to repeated behaviors.
"""
import asyncio
import os
import sys
import pytest

# Ensure backend folder is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.event_bus import FounderOSEvent, get_event_bus
from app.core.task_context import (
    Capability,
    MemoryImportance,
    MemorySource,
    MemoryType,
    VerificationStatus,
)
from app.db.database import init_db
from app.learning.memory_manager import MemoryManager
from app.learning.observation_engine import ObservationEngine
from app.services.company_sync import CompanySyncEngine


@pytest.fixture(autouse=True)
def setup_db():
    """Ensure database tables are fresh."""
    init_db()
    from app.db.database import get_db_connection
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM user_memories")
        conn.execute("DELETE FROM workspace_state")
        conn.execute("DELETE FROM user_profiles")
        conn.commit()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_conflict_resolver_pricing_simulation():
    """
    Scenario 1: Verified pricing wins.
    A founder edits pricing to '$149/mo'. 
    A later website sync crawls the page finding '$99/mo'. 
    The Conflict Resolver must protect the founder's verified value.
    """
    user_id = "test_founder_1"
    mgr = MemoryManager()
    sync_engine = CompanySyncEngine(memory_manager=mgr)

    # 1. Founder explicitly sets pricing to $149/mo (Verified)
    mgr.store(
        user_id=user_id,
        memory_type=MemoryType.COMPANY,
        key="pricing",
        value="$149/mo",
        confidence=1.0,
        confidence_reason="Founder explicitly confirmed pricing in settings.",
        importance=MemoryImportance.HIGH,
        verification=VerificationStatus.VERIFIED,
        source=MemorySource.FOUNDER,
    )

    # 2. Confirm the Verified value is stored
    record = mgr.get(user_id, MemoryType.COMPANY, "pricing")
    assert record is not None
    assert record.memory_value == "$149/mo"
    assert record.verification_status == VerificationStatus.VERIFIED

    # 3. Simulate crawler finding $99/mo and attempting overwrite
    await sync_engine.run_sync(user_id, "Website", "https://example.com")

    # 4. Verify value was NOT changed to the scraped $99/mo
    final_record = mgr.get(user_id, MemoryType.COMPANY, "pricing")
    assert final_record.memory_value == "$149/mo"
    assert final_record.verification_status == VerificationStatus.VERIFIED


@pytest.mark.asyncio
async def test_observation_engine_learning_simulation():
    """
    Scenario 2: Observation learning loop.
    Founder edits draft to delete "Hope you're doing well".
    Repeated edits increase confidence until the behavior is marked as HIGH importance.
    """
    user_id = "test_founder_2"
    bus = get_event_bus()
    mgr = MemoryManager()
    
    # Initialize observation engine
    engine = ObservationEngine(memory_manager=mgr)

    # 1. Publish first draft edit event (deleting the blacklisted phrase)
    event1 = FounderOSEvent(
        event_type="draft_edited",
        user_id=user_id,
        payload={
            "original_text": "Hi Bob, Hope you're doing well. I wanted to ask...",
            "edited_text": "Hi Bob, I wanted to ask..."
        },
        source="dashboard"
    )
    await bus.publish(event1)

    # Allow async loop processing
    await asyncio.sleep(0.1)

    # Check preference recorded
    pref_record = mgr.get(user_id, MemoryType.PREFERENCE, "avoid_hope_you're_doing_well")
    assert pref_record is not None
    assert pref_record.memory_value == "True"
    assert pref_record.confidence == 0.7  # Seed confidence
    assert pref_record.importance == MemoryImportance.MEDIUM

    # 2. Publish second draft edit event (repeated deletion behavior)
    event2 = FounderOSEvent(
        event_type="draft_edited",
        user_id=user_id,
        payload={
            "original_text": "Hey Alice, Hope you're doing well. Just sharing our pricing.",
            "edited_text": "Hey Alice, Just sharing our pricing."
        },
        source="dashboard"
    )
    await bus.publish(event2)
    
    await asyncio.sleep(0.1)

    # Verify confidence has been promoted to 0.95 and importance updated to HIGH
    promoted_record = mgr.get(user_id, MemoryType.PREFERENCE, "avoid_hope_you're_doing_well")
    assert promoted_record.confidence == 0.95
    assert promoted_record.importance == MemoryImportance.HIGH
    assert "Behavior observed again" in promoted_record.confidence_reason


if __name__ == "__main__":
    async def run_all():
        init_db()
        print("🚀 Executing Scenario 1 (Conflict Sync)...")
        await test_conflict_resolver_pricing_simulation()
        print("✅ Scenario 1 Passed: Verified pricing value protected against crawler override.")

        print("🚀 Executing Scenario 2 (Observation Delta Engine)...")
        await test_observation_engine_learning_simulation()
        print("✅ Scenario 2 Passed: Repeated draft edit phrase deletion successfully promoted confidence to HIGH.")
        print("\n🎉 All simulation tests passed successfully!")

    asyncio.run(run_all())
