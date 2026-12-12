import asyncio
import sys
import os

# Add backend directory to path
sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

# Set env vars to load mock or local services if needed
os.environ["DEEPAGENT_MODEL"] = "google-gla:gemini-flash-latest"

from app.agents.outreach_graph import run_outreach_pipeline

async def main():
    try:
        print("Running run_outreach_pipeline directly...")
        res = await run_outreach_pipeline(
            user_id="e2e-test-user",
            company_name="Stripe",
            person_name="Patrick Collison",
            role="CEO",
            campaign_goal="Schedule a 15-min demo of our AI-powered dev tools",
            tone="professional"
        )
        print("SUCCESS! Output keys:", list(res.keys()))
    except Exception as e:
        import traceback
        print("FAILED WITH ERROR:")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
