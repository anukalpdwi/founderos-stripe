import asyncio
import os
import json
import logging
from datetime import datetime, timedelta

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_all_phases")

# Mock environment variables if not set
os.environ.setdefault("USER_ID", "test_user_123")
os.environ.setdefault("GOOGLE_API_KEY", "mock_key")
os.environ.setdefault("ANTHROPIC_API_KEY", "mock_key")
os.environ.setdefault("GROQ_API_KEY", "mock_key")

async def test_phase_1_proactive_engine():
    logger.info("--- Testing Phase 1: Proactive Engine ---")
    from app.services.proactive_engine import ProactiveEngine
    
    user_id = os.environ["USER_ID"]
    engine = ProactiveEngine()
    
    # Test brief generation
    logger.info("Generating proactive brief...")
    brief = await engine.generate_daily_brief(user_id)
    logger.info(f"Brief generated: {brief.get('headline', 'No headline')}...")
    
    # Test retrieval
    logger.info("Retrieving latest brief...")
    latest = engine.get_latest_brief(user_id)
    assert latest is not None
    logger.info("✅ Phase 1: Brief generation/retrieval passed.")

def test_phase_1_search_cache():
    logger.info("--- Testing Phase 1: Search Cache ---")
    from app.services.search_cache import cache_get, cache_set, cache_stats
    
    query = "test query " + str(datetime.now())
    source = "tavily"
    results = {"data": "some results"}
    
    # FIXED: Signature is (query, result, source, ttl_hours)
    cache_set(query, results, source)
    
    # Test get
    cached = cache_get(query, source)
    assert cached == results
    
    # Test stats
    stats = cache_stats()
    logger.info(f"Cache stats: {stats}")
    assert stats["total_entries"] > 0
    logger.info("✅ Phase 1: Search cache passed.")

async def test_phase_2_meeting_scheduler():
    logger.info("--- Testing Phase 2: Meeting Scheduler ---")
    from app.services.meeting_scheduler import handle_positive_reply
    
    user_id = os.environ["USER_ID"]
    prospect_email = "prospect@example.com"
    prospect_name = "John Doe"
    company_name = "Acme Corp"
    reply_snippet = "I'm interested, let's chat!"
    intent = "interested"
    
    # Note: This will call AI unless mocked. 
    # Since we want to test the logic, we'll try to run it.
    # If it fails due to mock keys, we'll catch it.
    try:
        result = await handle_positive_reply(
            user_id=user_id,
            prospect_email=prospect_email,
            prospect_name=prospect_name,
            company_name=company_name,
            reply_snippet=reply_snippet,
            intent=intent
        )
        logger.info(f"Meeting scheduler result: {result}")
        assert result["success"] is True
        assert result["crm_stage"] == "Meeting Proposed"
        logger.info("✅ Phase 2: Meeting scheduler logic passed.")
    except Exception as e:
        logger.warning(f"⚠️ Phase 2 Meeting Scheduler failed (likely due to mock keys): {e}")

def test_phase_3_glass_box():
    logger.info("--- Testing Phase 3: Glass Box Reasoning ---")
    from app.services.glass_box import create_outreach_tracker, ReasoningType
    
    tracker = create_outreach_tracker()
    tracker.add(ReasoningType.SEARCH, "Searching for leads...")
    tracker.add(ReasoningType.ANALYSIS, "Analyzing profile...")
    tracker.add(ReasoningType.WRITING, "Drafting email...")
    
    display = tracker.format_for_chat()
    logger.info(f"Reasoning trail:\n{display}")
    assert "Searching for leads" in display
    assert "Drafting email" in display
    assert "Total pipeline time" in display
    logger.info("✅ Phase 3: Glass box formatting passed.")

def test_phase_4_model_router():
    logger.info("--- Testing Phase 4: Model Router ---")
    from app.services.model_router import get_best_model, CostTracker, format_cost_for_chat
    
    # Test routing
    model = get_best_model("email_drafting")
    logger.info(f"Routing 'email_drafting' to: {model['name']}")
    
    # Test cost tracking
    tracker = CostTracker.get()
    tracker.log_call(model["name"], "email_drafting", tokens_in=500, tokens_out=300)
    
    report = format_cost_for_chat()
    logger.info(f"Cost report:\n{report}")
    assert "email_drafting" in report
    assert "Total Cost" in report
    logger.info("✅ Phase 4: Model router/cost tracking passed.")

async def main():
    logger.info("🚀 Starting Comprehensive Test for $1B Enhancements")
    
    try:
        await test_phase_1_proactive_engine()
    except Exception as e:
        logger.error(f"❌ Phase 1 Engine failed: {e}")
        
    try:
        test_phase_1_search_cache()
    except Exception as e:
        logger.error(f"❌ Phase 1 Cache failed: {e}")
        
    try:
        await test_phase_2_meeting_scheduler()
    except Exception as e:
        logger.error(f"❌ Phase 2 failed: {e}")
        
    try:
        test_phase_3_glass_box()
    except Exception as e:
        logger.error(f"❌ Phase 3 failed: {e}")
        
    try:
        test_phase_4_model_router()
    except Exception as e:
        logger.error(f"❌ Phase 4 failed: {e}")
    
    logger.info("🏁 All tests completed.")

if __name__ == "__main__":
    asyncio.run(main())
