import asyncio
import os
import sys
import time
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.deepagents.outreach_writer_agent import OutreachDraft, WRITER_SYSTEM_PROMPT
from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend

load_dotenv()

async def test_writer_model(model_name: str):
    print(f"\n--- Testing Writer with model: {model_name} ---", flush=True)
    
    if "openai:" in model_name:
        os.environ["OPENAI_API_KEY"] = os.getenv("OMNIROUTE_API_KEY", "")
        os.environ["OPENAI_BASE_URL"] = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
    else:
        os.environ.pop("OPENAI_BASE_URL", None)

    start = time.time()
    try:
        agent = create_deep_agent(
            model=model_name,
            instructions=WRITER_SYSTEM_PROMPT,
            output_type=OutreachDraft,
            retries=0,
            include_skills=False,
            include_filesystem=False,
            include_todo=False,
            include_subagents=False,
            include_general_purpose_subagent=False,
            include_plan=False,
            include_history_archive=False,
        )
        deps = DeepAgentDeps(backend=StateBackend())
        prompt = """
CAMPAIGN GOAL: Book an exploratory call
DESIRED TONE: professional
PROSPECT RESEARCH:
{
  "prospect_name": "Vivek Raghavan",
  "company_name": "Sarvam AI",
  "role": "Co-founder",
  "recent_news": "Sarvam AI raised $41M Series A led by Lightspeed to build full-stack GenAI platform for India.",
  "company_summary": "Building foundational models for Indian languages and sovereign AI."
}
Generate the complete outreach campaign as strict JSON.
"""
        res = await asyncio.wait_for(agent.run(prompt, deps=deps), timeout=25.0)
        elapsed = time.time() - start
        print(f"[SUCCESS] in {elapsed:.2f}s!", flush=True)
        draft = res.output
        print(f"Subject: {draft.subject}", flush=True)
        print(f"Body: {draft.body[:120]}...", flush=True)
        print(f"Followups: {len(draft.followups)}", flush=True)
        return True, elapsed
    except Exception as e:
        elapsed = time.time() - start
        print(f"[FAILED] in {elapsed:.2f}s with error: {type(e).__name__}: {e}", flush=True)
        return False, elapsed

async def main():
    models_to_test = [
        "google-gla:gemini-3.6-flash",
        "openai:auto/best-chat",
        "openai:gemini/gemini-3.6-flash",
        "groq:openai/gpt-oss-120b",
        "groq:openai/gpt-oss-20b"
    ]
    for m in models_to_test:
        await test_writer_model(m)

if __name__ == "__main__":
    asyncio.run(main())
