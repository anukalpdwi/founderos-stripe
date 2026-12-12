import os
import sys
import time
import asyncio
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
load_dotenv()

from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend
from app.deepagents.outreach_writer_agent import OutreachDraft, WRITER_SYSTEM_PROMPT

async def test_speed():
    model = "groq:openai/gpt-oss-120b"
    print("Testing direct JSON speed on:", model)
    t0 = time.time()
    agent = create_deep_agent(
        model=model,
        instructions=WRITER_SYSTEM_PROMPT,
        output_type=str,
        include_skills=False,
        include_filesystem=False,
        include_todo=False,
        include_subagents=False,
        include_general_purpose_subagent=False,
        include_plan=False,
        include_history_archive=False,
    )
    deps = DeepAgentDeps(backend=StateBackend())
    prompt = (
        "CAMPAIGN GOAL: Book exploratory call\n"
        "DESIRED TONE: professional\n"
        "TARGET: Vivek Raghavan at Sarvam AI\n"
        "Return ONLY valid JSON matching the exact schema."
    )
    res = await agent.run(prompt, deps=deps)
    elapsed = time.time() - t0
    print(f"Elapsed: {elapsed:.2f}s")
    print("Raw Output Length:", len(str(res.output)))
    print("Preview:", str(res.output)[:200])

if __name__ == "__main__":
    asyncio.run(test_speed())
