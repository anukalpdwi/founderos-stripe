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

async def benchmark_sarvam_phase2b():
    print("=" * 75)
    print("🚀 BENCHMARK: Sarvam AI Outreach Scenario — Phase 2B Professional Engine")
    print("=" * 75)
    
    circuit_breaker.reset()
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

    print("\n" + "=" * 75)
    print("📊 PHASE 2B BENCHMARK RESULTS")
    print("=" * 75)
    print(f"Total Pipeline Latency: {total_time:.2f}s (Task F was 113.26s | Baseline was 57.22s | Original was 134.52s)")
    print(f"Final Verdict: {result.get('final_verdict')}")
    print(f"Pipeline Status: {result.get('status')}")
    print(f"Is Degraded: {result.get('is_degraded')}")
    print(f"Reflexion Count: {result.get('reflexion_count')}")
    
    stage_latencies = result.get("stage_latencies", {})
    print("\n⏱️ Per-Stage Latency Breakdown:")
    for stage, sec in stage_latencies.items():
        print(f"  • {stage}: {sec}s")

    draft = result.get("email_draft", {})
    print("\n✉️ Generated Outreach Deliverable:")
    print(f"  Subject: {draft.get('subject')}")
    print(f"  Body:\n{draft.get('body')}")
    print(f"  Strategic Hook: {draft.get('strategic_hook', 'N/A')}")
    print(f"  CTA: {draft.get('cta', 'N/A')}")
    print(f"  Follow-up Sequences: {len(result.get('followups', []))}")
    
    critique = result.get("critique", {})
    print("\n🛡️ Quality Gate Evaluation (5 Independent Dimensions):")
    print(f"  Verdict: {critique.get('verdict')}")
    print(f"  Overall Score: {critique.get('overall_score')}/10")
    print(f"  Personalization Score: {critique.get('personalization_score')}/10")
    print(f"  Grounding Score (Hallucination): {1.0 - critique.get('hallucination_score', 0.0):.1f}/1.0")
    print(f"  Clarity / Writing Quality: {critique.get('clarity_score')}/10")
    print(f"  CTA / Value Prop: {critique.get('cta_score')}/10")
    print(f"  Safety Spam Score: {critique.get('safety', {}).get('spam_score')}")
    print(f"  Verification Method: {critique.get('verification_method', 'N/A')}")
    print(f"  Strengths: {critique.get('strengths', [])}")
    print(f"  Feedback: {critique.get('feedback', '')}")

    grounding = result.get("grounding", {})
    print("\n🔬 Deterministic Evidence Verification:")
    print(f"  Is Grounded: {grounding.get('is_grounded')}")
    print(f"  Grounding Score: {grounding.get('grounding_score')}/10")
    print(f"  Supported Claims: {grounding.get('supported_claims')}")
    print(f"  Conflicting Facts: {grounding.get('conflicting_facts')}")
    print(f"  Unsupported Claims: {grounding.get('unsupported_claims')}")
    print(f"  Deterministic Check Latency: {grounding.get('latency_ms')}ms")

    # Research Provenance Check
    research = result.get("prospect_research", {})
    sources_used = research.get("sources_used", [])
    print("\n🌐 Research Provenance:")
    print(f"  Sources Used: {len(sources_used)} ({sources_used[:2]})")
    print(f"  Evidence Items Collected: {len(research.get('evidence', []))}")
    print(f"  Coverage Score: {research.get('evidence_coverage_score')}")

    # Genuineness check
    has_genuine_draft = (
        bool(draft.get("subject"))
        and bool(draft.get("body"))
        and "[Company Name]" not in draft.get("body", "")
        and not result.get("is_degraded", False)
    )
    print(f"\n✅ Genuine AI Draft Generated: {has_genuine_draft}")

    print("\n⚡ Circuit Breaker Status:")
    print(json.dumps(circuit_breaker.get_status(), indent=2))

if __name__ == "__main__":
    asyncio.run(benchmark_sarvam_phase2b())
