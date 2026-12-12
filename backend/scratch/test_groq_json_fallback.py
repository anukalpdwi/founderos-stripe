import asyncio
import os
import sys
import json
import re
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()

from app.deepagents.outreach_writer_agent import OutreachDraft, WRITER_SYSTEM_PROMPT
from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend

async def test_groq_text_completion():
    print("Testing Groq text generation with JSON parsing...")
    agent = create_deep_agent(
        model="groq:openai/gpt-oss-120b",
        instructions=WRITER_SYSTEM_PROMPT,
        output_type=str,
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
Return ONLY valid JSON matching the OutreachDraft schema. Do NOT return markdown or explanation.
"""
    result = await agent.run(prompt, deps=deps)
    text = result.output
    print("Raw output received:")
    print(text[:300])

    # Clean markdown fences if any
    cleaned = text.strip()
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1).strip()
    
    parsed = json.loads(cleaned)
    draft = OutreachDraft(**parsed)
    print("\nSUCCESS! Successfully parsed into OutreachDraft:")
    print(f"Subject: {draft.subject}")
    print(f"Body: {draft.body}")
    print(f"Followups: {len(draft.followups)}")

if __name__ == "__main__":
    asyncio.run(test_groq_text_completion())
