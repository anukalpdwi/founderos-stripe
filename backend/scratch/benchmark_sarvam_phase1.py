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

async def benchmark_sarvam_scenario():
    print("=" * 60)
    print("🚀 BENCHMARK: Sarvam AI Outreach Scenario (Phase 1 Remediation)")
    print("=" * 60)
    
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

    print("\n" + "=" * 60)
    print("📊 BENCHMARK RESULTS")
    print("=" * 60)
    print(f"Total Pipeline Latency: {total_time:.2f}s (Baseline was 134.52s)")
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
    print(f"  Follow-ups: {len(result.get('followups', []))}")
    
    critique = result.get("critique", {})
    print(f"\nQuality Evaluation:")
    print(f"  Overall Score: {critique.get('overall_score')}/10")
    print(f"  Verdict: {critique.get('verdict')}")
    print(f"  Spam Score: {critique.get('safety', {}).get('spam_score')}")

    print("\nCircuit Breaker Status:")
    print(json.dumps(circuit_breaker.get_status(), indent=2))

if __name__ == "__main__":
    asyncio.run(benchmark_sarvam_scenario())
