import asyncio
import os
import sys
import time
import json
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()

from app.agents.outreach_graph_v2 import run_outreach_pipeline_v2
from app.intelligence.circuit_breaker import circuit_breaker

async def benchmark_sarvam_task_f():
    print("=" * 70)
    print("🚀 BENCHMARK: Sarvam AI Outreach Scenario — Task F Layer 2 Grounding")
    print("=" * 70)
    
    start_total = time.time()
    result = await run_outreach_pipeline_v2(
        user_id="default_founder",
        company_name="Sarvam AI",
        person_name="Vivek Raghavan",
        role="Co-founder",
        campaign_goal="Book an exploratory call to discuss sovereign Indian AI models",
        tone="professional",
        additional_context="Focus on Indian language foundational models and series A funding."
    )
    total_time = time.time() - start_total

    print("\n" + "=" * 70)
    print("📊 TASK F BENCHMARK RESULTS")
    print("=" * 70)
    print(f"Total Pipeline Latency: {total_time:.2f}s (Baseline: 57.22s | Original: 134.52s)")
    print(f"Final Verdict: {result.get('final_verdict')}")
    print(f"Status: {result.get('status')}")
    print(f"Is Degraded: {result.get('is_degraded')}")
    print(f"Reflexion Iterations: {result.get('reflexion_count')}")
    
    stage_latencies = result.get("stage_latencies", {})
    print("\nPer-Stage Latency Breakdown:")
    for stage, sec in stage_latencies.items():
        print(f"  - {stage}: {sec}s")

    draft = result.get("email_draft", {})
    print("\nGenerated Output:")
    print(f"  Subject: {draft.get('subject')}")
    print(f"  Body:\n{draft.get('body')}")
    print(f"  Strategic Hook: {draft.get('strategic_hook', 'N/A')}")
    print(f"  Follow-ups Generated: {len(result.get('followups', []))}")
    
    critique = result.get("critique", {})
    print("\nQuality Evaluation (Critic):")
    print(f"  Overall Score: {critique.get('overall_score')}/10")
    print(f"  Personalization Score: {critique.get('personalization_score')}/10")
    print(f"  Verdict: {critique.get('verdict')}")
    print(f"  Spam Score: {critique.get('safety', {}).get('spam_score')}")

    grounding = result.get("grounding", {})
    print("\nGrounding Validator Evaluation (Layer 2 Intelligence):")
    print(f"  Is Grounded: {grounding.get('is_grounded')}")
    print(f"  Grounding Score: {grounding.get('grounding_score')}/10")
    print(f"  Supported Claims: {grounding.get('supported_claims')}")
    print(f"  Unsupported Claims: {grounding.get('unsupported_claims')}")
    print(f"  Conflicting Facts: {grounding.get('conflicting_facts')}")
    print(f"  Missing Sources: {grounding.get('missing_sources')}")
    print(f"  Deterministic Check Latency: {grounding.get('latency_ms')}ms")

    # Research Provenance Check
    research = result.get("prospect_research", {})
    evidence_items = research.get("evidence", [])
    events_items = research.get("events", [])
    sources_used = research.get("sources_used", [])
    print("\nEvidence Provenance Check:")
    print(f"  Sources Used: {len(sources_used)} ({sources_used[:2]})")
    print(f"  Evidence Items Collected: {len(evidence_items)}")
    print(f"  Factual Events Identified: {len(events_items)}")
    print(f"  Evidence Coverage Score: {research.get('evidence_coverage_score')}")

    # Genuineness check
    has_genuine_draft = (
        bool(draft.get("subject"))
        and bool(draft.get("body"))
        and "[Company Name]" not in draft.get("body", "")
        and not result.get("is_degraded", False)
    )
    print(f"\nGenuine AI Draft Generated: {has_genuine_draft}")

    print("\nCircuit Breaker Status:")
    print(json.dumps(circuit_breaker.get_status(), indent=2))

if __name__ == "__main__":
    asyncio.run(benchmark_sarvam_task_f())
