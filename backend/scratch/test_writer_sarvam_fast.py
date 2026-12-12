import os
import sys
import time
import json
import asyncio
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()

from app.deepagents.outreach_writer_agent import DeepOutreachWriterAgent, OutreachDraft
from app.agents.research_agent import ProspectResearch, EvidenceProvenance, FactualEvent

async def test_writer():
    writer = DeepOutreachWriterAgent()
    
    research = ProspectResearch(
        company_name="Sarvam AI",
        prospect_name="Vivek Raghavan",
        prospect_role="Co-founder",
        industry="Artificial Intelligence",
        company_size="50-100",
        company_summary="Sarvam AI is developing full-stack sovereign generative AI models and platforms tailored for Indian languages.",
        recent_triggers=[
            "Raised $41M in Series A funding led by Lightspeed Venture Partners",
            "Launched Sarvam-1 open language model for 10 Indian languages",
        ],
        evidence=[
            EvidenceProvenance(
                source_url="https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
                title="Sarvam AI raises $41M Series A for Indian LLMs",
                excerpt="Sarvam AI announced a $41M Series A funding round led by Lightspeed.",
                published_date="2023-12-07",
                fact_type="funding",
                verified=True,
            ),
            EvidenceProvenance(
                source_url="https://sarvam.ai/blog/sarvam-1-release",
                title="Introducing Sarvam 1: Indic LLM",
                excerpt="Sarvam 1 is a 2B parameter foundational language model optimized for Indian languages.",
                published_date="2024-08-15",
                fact_type="product",
                verified=True,
            ),
        ],
        sources_used=["https://techcrunch.com/2023/12/07/sarvam-ai-series-a/"]
    )
    
    strategy = {
        "chosen_strategy": "peer_founder_insight",
        "primary_goal": "Book exploratory call on Indic AI model orchestration",
        "evidence_to_use": ["Sarvam-1 Indic model launch", "$41M Series A funding"],
        "what_to_avoid": ["generic sales pitches", "buzzwords"],
        "subject_line_strategy": "lowercase 2-4 words"
    }

    t0 = time.time()
    draft = await writer.write_campaign(
        prospect_research=research.model_dump(),
        campaign_goal="Book an exploratory call to discuss sovereign Indian AI models",
        tone="professional",
        user_id="default_founder",
        engagement_strategy=strategy,
    )
    elapsed = time.time() - t0
    print(f"Writer elapsed time: {elapsed:.2f}s")
    print(f"Model used: {draft.model_used}")
    print(f"Is degraded: {draft.is_degraded}")
    print(f"Subject: {draft.subject}")
    print(f"Body:\n{draft.body}")
    print(f"Hook: {draft.strategic_hook}")
    print(f"CTA: {draft.cta}")

if __name__ == "__main__":
    asyncio.run(test_writer())
