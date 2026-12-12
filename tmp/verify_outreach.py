import asyncio
import json
import os
from dotenv import load_dotenv

# Ensure we are in the backend directory
if os.path.exists("backend"):
    os.chdir("backend")

load_dotenv()

from app.agents.outreach_writer_agent import OutreachWriterAgent

async def test_quality():
    writer = OutreachWriterAgent()
    
    # Mock research for a real person (Matt Gray from Founders OS as seen in screenshot)
    research = {
        "prospect_name": "Matt Gray",
        "company_name": "Founders OS",
        "role": "Founder",
        "company_summary": "Founders OS is a system that helps founders build successful businesses without sacrificing their well-being.",
        "industry": "Education / Coaching / SaaS",
        "recent_triggers": ["Recently spoke about AI automation for solopreneurs on X", "Launched a new course on community building"],
        "pain_points": ["Time management", "Scaling content production"],
        "talking_points": ["Your recent post about AI solopreneurs really hit home", "Impression of the Founder OS blueprint"]
    }
    
    print(f"--- Generating Email for {research['prospect_name']} ---")
    
    draft = await writer.write_email(
        prospect_research=research,
        campaign_goal="Partner with Founders OS to provide AI agents to their community",
        tone="bold",
        user_id="51dac731-bc2a-4fc5-982d-9f1dfb46ad08" # Demo ID
    )
    
    print("\n[SUBJECT]:", draft.subject)
    print("\n[BODY]:\n", draft.body)
    print("\n[HOOKS USED]:", draft.personalization_hooks)

if __name__ == "__main__":
    asyncio.run(test_quality())
