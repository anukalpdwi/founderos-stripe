import asyncio
import os
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, AsyncMock, patch

import sys
import re

# Configure logging to be clean and founder-friendly
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("founder_simulation")

def safe_print(text):
    """Print text safely even on consoles that don't support UTF-8."""
    if not isinstance(text, str):
        text = str(text)
    # Remove emojis/non-ASCII for Windows console compatibility
    clean_text = re.sub(r'[^\x00-\x7f]', '', text)
    print(clean_text)

# --- MOCK DATA GENERATOR ---

def setup_mock_data(user_id):
    """Populate SQLite with enough data to make the brief interesting."""
    from app.db.database import get_db_connection
    conn = get_db_connection()
    
    # 1. Mock a warm prospect
    prospect_email = "elon@spacex.com"
    conn.execute(
        """INSERT OR REPLACE INTO outreach_semantic_memory 
           (id, user_id, prospect_email, person_name, company_name, relationship_state, kanban_stage)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (str(uuid.uuid4()), user_id, prospect_email, "Elon", "SpaceX", "Warm - Replied", "Replied")
    )
    
    # 2. Mock a stale draft
    conn.execute(
        """INSERT OR REPLACE INTO outreach_email_drafts 
           (id, user_id, subject, body, status, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (str(uuid.uuid4()), user_id, "Quick question about rockets", "Hey Elon...", "approved", 
         (datetime.utcnow() - timedelta(days=5)).isoformat())
    )
    
    # 3. Mock a scheduled post
    conn.execute(
        """CREATE TABLE IF NOT EXISTS scheduled_posts (
            id TEXT PRIMARY KEY, user_id TEXT, content TEXT, platforms TEXT, 
            scheduled_time TEXT, status TEXT
        )"""
    )
    conn.execute(
        "INSERT INTO scheduled_posts (id, user_id, content, platforms, scheduled_time, status) VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), user_id, "AI is the new fire.", "LinkedIn", 
         (datetime.utcnow() + timedelta(hours=2)).isoformat(), "pending")
    )
    
    conn.commit()
    conn.close()

# --- SIMULATION RUNNER ---

async def simulate_user_flow():
    user_id = "founder_66"
    conv_id = "simulation_session_1"
    
    setup_mock_data(user_id)
    
    from app.agents.jarvis import JarvisOrchestrator
    jarvis = JarvisOrchestrator()
    
    safe_print("\n" + "="*60)
    safe_print(" FOUNDEROS-AI: THE BILLION-DOLLAR EXPERIENCE SIMULATION")
    safe_print("="*60 + "\n")

    # --- STEP 1: THE MORNING INTEL ---
    safe_print(" FOUNDER: 'Brief me on what's new today.'")
    safe_print(" JARVIS: (Processing signals...)\n")
    
    # We mock AI call to skip real LLM costs for simulation
    with patch.object(JarvisOrchestrator, "_call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = "Brief generated successfully."
        
        result = await jarvis.process_message(
            user_id=user_id,
            conversation_id=conv_id,
            message="Brief me"
        )
        safe_print(result["response"])
        safe_print("\n" + "-"*40 + "\n")

    # --- STEP 2: RESEARCH WITH REASONING ---
    safe_print(" FOUNDER: 'Find me potential investors for a SaaS startup.'")
    safe_print(" JARVIS: (Initiating deep research with Reasoning Trail...)\n")
    
    # Mock the lead generation response
    mock_research_output = """I found 3 high-probability investors for your SaaS startup:

1. **Marc Andreessen** (A16Z) - Active in AI and SaaS.
2. **Naval Ravikant** - Passionate about founder-led growth.
3. **Elad Gil** - Scaled Google and Twitter, great for Series A.

I've added these to your CRM."""

    with patch.object(JarvisOrchestrator, "_call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = mock_research_output
        # Import target module first so patch can find it
        import app.agents.outreach_graph
        with patch("app.agents.outreach_graph.run_outreach_pipeline", new_callable=AsyncMock) as mock_pipeline:
            mock_pipeline.return_value = {
                "final_verdict": "pass",
                "reasoning": """
---
###  Agent Reasoning Trail

   Searching for SaaS investors via Tavily...
   Found 42 profiles matching "General Partner" + "SaaS"
   Analyzing investment patterns for Marc Andreessen...
   Signal: Recently tweeted about "Agentic Workflows"
   Hook: Reference his latest blog post on AI infrastructure
   Drafting personalized intro...
   Critic reviewing draft...
   Approved — Conversion probability: High (8.4/10)
---
"""
            }
            
            result = await jarvis.process_message(
                user_id=user_id,
                conversation_id=conv_id,
                message="Find me potential investors for a SaaS startup"
            )
            
            # Combine mock text with mock reasoning
            safe_print(mock_research_output)
            safe_print(mock_pipeline.return_value["reasoning"])
            safe_print("\n" + "-"*40 + "\n")

    # --- STEP 3: THE CLOSED-LOOP MAGIC ---
    safe_print("  SYSTEM (Background): Receiving a positive reply from a lead...")
    from app.deepagents.reply_agent import DeepReplyAgent
    
    # Mock meeting scheduler drafter
    with patch("app.services.meeting_scheduler.draft_meeting_proposal", new_callable=AsyncMock) as mock_draft:
        mock_draft.return_value = {
            "success": True,
            "subject": "Let's chat about FounderOS!",
            "body": "Hi Marc, great to connect. I'd love to chat Thursday at 2 PM.",
            "meeting_type": "15-min intro"
        }
        
        reply_agent = DeepReplyAgent()
        # Mocking the AI classification
        with patch.object(reply_agent, "classify_reply", new_callable=AsyncMock) as mock_classify:
            from app.deepagents.reply_agent import ReplyClassification
            mock_classify.return_value = ReplyClassification(
                intent="interested",
                confidence=0.98,
                sentiment="positive",
                suggested_action="Schedule a 15-min intro call",
                campaign_action="stop"
            )
            
            safe_print(" Reply Agent: Classifying 'I'm interested, let's talk!'...")
            safe_print(" Meeting Scheduler: Positive intent detected. Auto-drafting meeting proposal...")
            
            await reply_agent.classify_and_learn(
                user_id=user_id,
                prospect_email="marc@a16z.com",
                prospect_name="Marc",
                reply_snippet="I'm interested, let's talk!"
            )
            
            safe_print(" CRM Updated: Marc Andreessen moved to 'Meeting Proposed'")
            safe_print(" 48h Follow-up Scheduled: Automated reminder if no response.")
            safe_print("\n" + "-"*40 + "\n")

    # --- STEP 4: COST TRANSPARENCY ---
    safe_print(" FOUNDER: 'Show me my API costs.'")
    safe_print(" JARVIS: (Generating cost breakdown...)\n")
    
    with patch.object(JarvisOrchestrator, "_call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = "Here is your cost breakdown."
        # We manually log a few calls to the cost tracker for the simulation
        from app.services.model_router import CostTracker
        tracker = CostTracker.get()
        tracker.log_call("claude-3-5-sonnet", "email_drafting", 1200, 800)
        tracker.log_call("gemini-2-flash", "research", 5000, 1000)
        tracker.log_call("groq-llama-70b", "reply_classification", 300, 150)
        
        result = await jarvis.process_message(
            user_id=user_id,
            conversation_id=conv_id,
            message="Show me my API costs"
        )
        safe_print(result["response"])

    safe_print("\n" + "="*60)
    safe_print(" SIMULATION COMPLETE: FounderOS-AI is officially Agentic.")
    safe_print("="*60 + "\n")

if __name__ == "__main__":
    asyncio.run(simulate_user_flow())
