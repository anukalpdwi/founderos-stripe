"""
Outreach Pipeline Graph (v2) — Budget-Optimized AI SDR Pipeline

4-Node Architecture:
    Research → Writing (Personalized) → Safety (Critique+Spam+Firewall) → Reflexion Loop

Improvements over v1:
    - Consolidated Personalization + Writing into a single LLM call
    - Consolidated Critique + Validation + Spam into a single LLM call
    - Multi-metric scoring (Curiosity, Personalization, Clarity, CTA)
    - Full drip sequence generation (Day 0, 3, 7)
    - Channel routing (Email vs LinkedIn vs Multi-channel)
    - ~50% token cost reduction vs 7-agent architecture

Uses DeepAgents with multi-model fallback (Gemini → Groq → HF).
Activated when USE_DEEPAGENTS_OUTREACH=true.
"""

import json
import logging
import asyncio
from typing import Optional, Dict, Any, TypedDict, Literal

from app.deepagents.research_agent import DeepResearchAgent
from app.deepagents.outreach_writer_agent import DeepOutreachWriterAgent, OutreachDraft
from app.deepagents.critic_agent import DeepCriticAgent, OutreachCritique
from app.deepagents.engagement_strategist_agent import DeepEngagementStrategist, EngagementStrategy
from app.agents.protocols import ACPRouter, AgentRole
from app.services.trace_logger import AgentTrace, save_trace

import time
logger = logging.getLogger("outreach_graph_v2")

MAX_REFLEXION_ITERATIONS = 1


# ============================================================================
# GRAPH STATE — Enhanced with signals, drip, and channel data
# ============================================================================

class OutreachStateV2(TypedDict, total=False):
    """State that flows through the AI SDR pipeline."""
    # ----- Input -----
    user_id: str
    company_name: str
    person_name: str
    role: str
    additional_context: str
    campaign_goal: str
    intent_type: str
    tone: str
    episodic_memory: str
    recipient_email: str
    relationship_state: str

    # ----- Research output -----
    prospect_research: dict

    # ----- Strategist output -----
    engagement_strategy: dict

    # ----- Writer output (full campaign) -----
    outreach_draft: dict  # OutreachDraft.model_dump()

    # ----- Legacy compat: email_draft dict (subject/body/cta) -----
    email_draft: dict

    # ----- Critique output -----
    critique: dict  # OutreachCritique.model_dump()

    # ----- Control flow -----
    reflexion_count: int
    critic_feedback_history: str
    final_verdict: str
    is_degraded: bool
    failure_reason: str

    # ----- SDR Intelligence -----
    signals: dict        # Extracted trigger events
    channel: str         # Recommended channel
    followups: list      # Follow-up sequence

    # ----- Trace & Latency -----
    trace_id: str
    trace_steps: list
    stage_latencies: dict


# ============================================================================
# SINGLETON AGENTS (Deep versions)
# ============================================================================

_deep_research = None
_deep_strategist = None
_deep_writer = None
_deep_critic = None


def _get_deep_research() -> DeepResearchAgent:
    global _deep_research
    if _deep_research is None:
        _deep_research = DeepResearchAgent()
    return _deep_research


def _get_deep_strategist() -> DeepEngagementStrategist:
    global _deep_strategist
    if _deep_strategist is None:
        _deep_strategist = DeepEngagementStrategist()
    return _deep_strategist


def _get_deep_writer() -> DeepOutreachWriterAgent:
    global _deep_writer
    if _deep_writer is None:
        _deep_writer = DeepOutreachWriterAgent()
    return _deep_writer


def _get_deep_critic() -> DeepCriticAgent:
    global _deep_critic
    if _deep_critic is None:
        _deep_critic = DeepCriticAgent()
    return _deep_critic


# ============================================================================
# NODE 1: RESEARCH (Signal Extraction)
# ============================================================================

async def research_node_v2(state: OutreachStateV2) -> OutreachStateV2:
    """Research the prospect and extract strategic signals."""
    agent = _get_deep_research()
    correlation_id = state.get("trace_id", "")

    ACPRouter.create_handoff(
        from_agent=AgentRole.JARVIS.value,
        to_agent=AgentRole.RESEARCH.value,
        payload={"company": state["company_name"], "person": state["person_name"]},
        correlation_id=correlation_id,
    )

    result = await agent.research(
        company_name=state["company_name"],
        person_name=state["person_name"],
        role=state["role"],
        additional_context=state.get("additional_context", ""),
    )

    research_data = result.model_dump()
    state["prospect_research"] = research_data

    # Extract signals from research for the Writer
    state["signals"] = _extract_signals(research_data)

    # Initialize Mem0
    if state.get("recipient_email"):
        try:
            from app.services.email_outreach_service import Mem0
            Mem0.upsert_semantic_memory(
                user_id=state["user_id"],
                prospect_email=state["recipient_email"],
                company_name=state["company_name"],
                person_name=state["person_name"],
                extracted_facts={"research_summary": result.company_summary},
            )
        except Exception as e:
            logger.warning(f"Mem0 init failed: {e}")

    ACPRouter.create_response(
        from_agent=AgentRole.RESEARCH.value,
        to_agent=AgentRole.WRITER.value,
        payload={"signals": state["signals"]},
        correlation_id=correlation_id,
    )

    logger.info(
        f"✅ Research complete for {state['person_name']} at {state['company_name']}. "
        f"Signals: {list(state['signals'].keys())}"
    )
    return state


def _extract_signals(research: dict) -> dict:
    """Extract structured trigger-event signals from research data."""
    signals = {}

    # Funding
    for field in ("recent_news", "company_summary", "competitive_landscape"):
        text = str(research.get(field, "")).lower()
        for kw in ("raised", "series", "seed", "funding", "round", "million", "$"):
            if kw in text:
                signals["funding"] = research.get(field, "")[:200]
                break

    # Hiring
    for field in ("recent_news", "company_summary"):
        text = str(research.get(field, "")).lower()
        for kw in ("hiring", "growing", "new roles", "engineers", "team"):
            if kw in text:
                signals["hiring"] = research.get(field, "")[:200]
                break

    # Product launches
    for field in ("recent_news", "company_summary"):
        text = str(research.get(field, "")).lower()
        for kw in ("launch", "released", "announced", "new product", "beta"):
            if kw in text:
                signals["product_launch"] = research.get(field, "")[:200]
                break

    # If no signals found, use company summary as a generic signal
    if not signals and research.get("company_summary"):
        signals["company_context"] = research["company_summary"][:200]

    return signals


# ============================================================================
# NODE 2: ENGAGEMENT STRATEGIST
# ============================================================================

async def strategist_node_v2(state: OutreachStateV2) -> OutreachStateV2:
    """Determine the optimal persuasion angle before writing."""
    agent = _get_deep_strategist()
    correlation_id = state.get("trace_id", "")

    result: EngagementStrategy = await agent.strategize(
        prospect_research=state["prospect_research"],
        campaign_goal=state["campaign_goal"],
        intent_type=state.get("intent_type"),
        user_id=state.get("user_id"),
        additional_context=state.get("additional_context"),
    )

    state["engagement_strategy"] = result.model_dump()

    ACPRouter.create_response(
        from_agent="engagement_strategist",
        to_agent=AgentRole.WRITER.value,
        payload={
            "chosen_strategy": result.chosen_strategy,
            "primary_goal": result.primary_goal,
        },
        correlation_id=correlation_id,
    )

    logger.info(
        f"🎯 Strategy: {result.chosen_strategy} (goal={result.primary_goal}) "
        f"for {state['person_name']}"
    )
    return state


# ============================================================================
# NODE 3: WRITING (Strategy-Driven + Drip Sequence)
# ============================================================================

async def writer_node_v2(state: OutreachStateV2) -> OutreachStateV2:
    """Generate the complete outreach campaign with hooks and follow-ups."""

    # Run Context Compactor on first iteration if needed
    if (
        state.get("recipient_email")
        and "relationship_state" not in state
        and state.get("reflexion_count", 0) == 0
    ):
        try:
            from app.agents.context_compactor import ContextCompactorAgent
            compactor = ContextCompactorAgent()
            rel_state = await compactor.summarize_relationship(
                state["user_id"], state["recipient_email"]
            )
            if rel_state:
                state["relationship_state"] = rel_state.summary
        except Exception as e:
            logger.warning(f"Compactor failed: {e}")

    agent = _get_deep_writer()

    critic_feedback = (
        state.get("critic_feedback_history")
        if state.get("reflexion_count", 0) > 0
        else None
    )

    draft: OutreachDraft = await agent.write_campaign(
        prospect_research=state["prospect_research"],
        campaign_goal=state["campaign_goal"],
        tone=state.get("tone", "professional"),
        critic_feedback=critic_feedback,
        episodic_memory=state.get("episodic_memory"),
        relationship_state=state.get("relationship_state"),
        user_id=state.get("user_id"),
        additional_context=state.get("additional_context"),
        engagement_strategy=state.get("engagement_strategy"),
        intent_type=state.get("intent_type"),
    )

    draft_data = draft.model_dump()
    state["outreach_draft"] = draft_data
    state["is_degraded"] = getattr(draft, "is_degraded", False)
    if state["is_degraded"]:
        state["failure_reason"] = getattr(draft, "failure_reason", "AI provider failure")
        state["final_verdict"] = "degraded"

    # Legacy compat: populate email_draft for the approval queue
    state["email_draft"] = {
        "subject": draft.subject,
        "body": draft.body,
        "cta": draft.cta,
        "personalization_hooks": draft.personalization_hooks,
        "tone": draft.tone,
        "is_degraded": state["is_degraded"],
    }

    # SDR Intelligence
    state["channel"] = draft.recommended_channel
    state["followups"] = [fu.model_dump() for fu in draft.followups]

    logger.info(
        f"📝 Campaign generated (iter {state.get('reflexion_count', 0) + 1}, degraded={state['is_degraded']}): "
        f"hook='{draft.strategic_hook[:60]}...', "
        f"channel={draft.recommended_channel}"
    )
    return state


# ============================================================================
# NODE 3: SAFETY (Critique + Spam + Firewall)
# ============================================================================

async def safety_node_v2(state: OutreachStateV2) -> OutreachStateV2:
    """Evaluate the draft: quality, spam, and security in one pass."""
    correlation_id = state.get("trace_id", "")

    # If writer generated an explicitly degraded draft, skip expensive AI critique
    if state.get("is_degraded"):
        logger.warning("Skipping LLM safety critique for explicitly degraded draft.")
        state["critique"] = {
            "verdict": "degraded",
            "overall_score": 5.0,
            "personalization_score": 5.0,
            "curiosity_score": 5.0,
            "clarity_score": 7.0,
            "cta_score": 7.0,
            "strategy_alignment_score": 5.0,
            "feedback": f"Degraded fallback produced: {state.get('failure_reason', 'AI models unavailable')}",
            "issues": [{"type": "degraded_fallback", "detail": state.get("failure_reason", "AI offline"), "severity": "medium"}],
            "strengths": ["Deterministic safe baseline"],
            "safety": {"spam_score": 0.0, "spam_triggers": [], "has_placeholders": False, "has_injection": False}
        }
        state["final_verdict"] = "degraded"
        return state

    agent = _get_deep_critic()

    ACPRouter.create_handoff(
        from_agent=AgentRole.WRITER.value,
        to_agent=AgentRole.CRITIC.value,
        payload={"subject": state["email_draft"].get("subject", "")},
        correlation_id=correlation_id,
    )

    draft = state["email_draft"]
    followups = state.get("followups")

    critique: OutreachCritique = await agent.evaluate(
        prospect_research=state["prospect_research"],
        email_subject=draft["subject"],
        email_body=draft["body"],
        requested_tone=state.get("tone", "professional"),
        followups=followups,
        engagement_strategy=state.get("engagement_strategy"),
        campaign_goal=state.get("campaign_goal", ""),
        intent_type=state.get("intent_type", ""),
    )

    state["critique"] = critique.model_dump()

    if critique.verdict == "fail":
        count = state.get("reflexion_count", 0) + 1
        state["reflexion_count"] = count

        # Accumulate feedback for Reflexion
        prev = state.get("critic_feedback_history", "")
        issues_str = ", ".join(
            i.get("detail", "") if isinstance(i, dict) else str(i)
            for i in state["critique"].get("issues", [])
        )
        new_feedback = (
            f"\n--- Iteration {count} feedback ---\n"
            f"Overall Score: {critique.overall_score}/10\n"
            f"Personalization: {critique.personalization_score}/10\n"
            f"Curiosity: {critique.curiosity_score}/10\n"
            f"Clarity: {critique.clarity_score}/10\n"
            f"CTA: {critique.cta_score}/10\n"
            f"Spam Score: {critique.safety.spam_score}\n"
            f"Feedback: {critique.feedback}\n"
            f"Issues: {issues_str}"
        )
        state["critic_feedback_history"] = prev + new_feedback

        ACPRouter.create_response(
            from_agent=AgentRole.CRITIC.value,
            to_agent=AgentRole.WRITER.value,
            payload={"verdict": "fail", "iteration": count, "score": critique.overall_score},
            correlation_id=correlation_id,
        )
        logger.info(
            f"❌ Safety FAILED (iter {count}): score={critique.overall_score}, "
            f"spam={critique.safety.spam_score}"
        )
    else:
        state["final_verdict"] = "pass"
        ACPRouter.create_handoff(
            from_agent=AgentRole.CRITIC.value,
            to_agent=AgentRole.VALIDATOR.value,
            payload={
                "verdict": "pass",
                "score": critique.overall_score,
                "spam_score": critique.safety.spam_score,
            },
            correlation_id=correlation_id,
        )
        logger.info(
            f"✅ Safety PASSED: score={critique.overall_score}/10, "
            f"spam={critique.safety.spam_score}"
        )

    return state


# ============================================================================
# CONDITIONAL ROUTING
# ============================================================================

def should_retry_v2(state: OutreachStateV2) -> str:
    """Decide: retry (Reflexion) or finalize."""
    if state.get("is_degraded"):
        return "done"

    critique = state.get("critique", {})
    count = state.get("reflexion_count", 0)

    if critique.get("verdict") == "pass":
        return "done"

    if count >= MAX_REFLEXION_ITERATIONS:
        logger.warning(
            f"Max bounded reflexion iterations ({MAX_REFLEXION_ITERATIONS}) reached. "
            f"Proceeding to finalize."
        )
        state["final_verdict"] = "pass_with_warnings" if critique.get("overall_score", 0) >= 5.5 else "escalated"
        return "done"

    return "writer"


# ============================================================================
# PIPELINE RUNNER V2
# ============================================================================

async def run_outreach_pipeline_v2(
    user_id: str,
    company_name: str,
    person_name: str,
    role: str,
    campaign_goal: str,
    tone: str = "professional",
    additional_context: str = "",
    episodic_memory: str = "",
    recipient_email: str = "",
    intent_type: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute the full AI SDR pipeline:
        Research → Write (Personalized+Drip) → Safety (Critique+Spam+Firewall) → Reflexion

    Returns the final state with draft, critique, follow-ups, and channel recommendation.
    """
    if not intent_type and campaign_goal:
        try:
            from app.core.goal_parser import extract_intent_from_goal
            intent_type = extract_intent_from_goal(campaign_goal).get("intent_type", "sales")
        except Exception:
            intent_type = "sales"
    elif not intent_type:
        intent_type = "sales"

    state: OutreachStateV2 = {
        "user_id": user_id,
        "company_name": company_name,
        "person_name": person_name,
        "role": role,
        "additional_context": additional_context,
        "campaign_goal": campaign_goal,
        "intent_type": intent_type,
        "tone": tone,
        "episodic_memory": episodic_memory,
        "recipient_email": recipient_email,
        "prospect_research": {},
        "engagement_strategy": {},
        "outreach_draft": {},
        "email_draft": {},
        "critique": {},
        "reflexion_count": 0,
        "critic_feedback_history": "",
        "final_verdict": "",
        "is_degraded": False,
        "failure_reason": "",
        "signals": {},
        "channel": "email",
        "followups": [],
        "trace_id": "",
        "trace_steps": [],
        "stage_latencies": {},
    }

    trace = AgentTrace(user_id=user_id, prospect_name=person_name)
    state["trace_id"] = trace.trace_id

    total_start_time = time.time()
    stage_latencies = {
        "research_sec": 0.0,
        "strategist_sec": 0.0,
        "writer_sec": 0.0,
        "critic_sec": 0.0,
        "total_pipeline_sec": 0.0,
    }

    try:
        # ─── Node 1: Research + Signal Extraction ───
        t0 = time.time()
        with trace.step("DeepResearchAgent", "research_and_signals", "gemini-2.0-flash") as step:
            step.input_summary = f"Research {person_name} at {company_name} ({role})"
            state = await research_node_v2(state)
            signals_str = ", ".join(state.get("signals", {}).keys()) or "none"
            step.complete(output_summary=f"Signals: {signals_str}")
        stage_latencies["research_sec"] = round(time.time() - t0, 2)

        # ─── Node 2: Engagement Strategist ───
        t0 = time.time()
        with trace.step("EngagementStrategist", "determine_strategy", "gemini-2.0-flash") as step:
            step.input_summary = f"Determine best persuasion angle for goal: {campaign_goal}"
            state = await strategist_node_v2(state)
            strat = state.get("engagement_strategy", {})
            step.complete(
                output_summary=f"Strategy: {strat.get('chosen_strategy', 'N/A')} | Goal: {strat.get('primary_goal', 'N/A')}"
            )
        stage_latencies["strategist_sec"] = round(time.time() - t0, 2)

        # ─── Reflexion Loop: Write → Safety → (retry?) ───
        while True:
            iteration = state.get("reflexion_count", 0)

            # Node 2: Writer (Personalization + Drafting + Drip)
            t0 = time.time()
            with trace.step(
                "DeepWriterAgent",
                f"write_campaign_iter_{iteration + 1}",
                "gemini-2.0-flash",
            ) as step:
                step.input_summary = (
                    f"Goal: {campaign_goal}, Tone: {tone}, Iteration: {iteration + 1}"
                )
                state = await writer_node_v2(state)
                step.complete(
                    output_summary=(
                        f"Subject: {state['email_draft'].get('subject', 'N/A')}, "
                        f"Channel: {state.get('channel', 'email')}, "
                        f"Follow-ups: {len(state.get('followups', []))}"
                    )
                )
            stage_latencies["writer_sec"] = round(stage_latencies.get("writer_sec", 0.0) + (time.time() - t0), 2)

            # Node 2.5: Deterministic Grounding Validator (Layer 2 Intelligence)
            t_ground = time.time()
            from app.intelligence.grounding_validator import GroundingValidator
            draft_obj = state.get("email_draft", {})
            grounding_res = GroundingValidator.validate(
                research_data=state.get("prospect_research", {}),
                draft_subject=draft_obj.get("subject", ""),
                draft_body=draft_obj.get("body", ""),
                followups=state.get("followups"),
            )
            state["grounding"] = grounding_res.model_dump()
            stage_latencies["grounding_sec"] = round(stage_latencies.get("grounding_sec", 0.0) + (time.time() - t_ground), 4)
            logger.info(
                f"🛡️ Grounding Validator (iter {iteration + 1}): score={grounding_res.grounding_score}/10, "
                f"grounded={grounding_res.is_grounded}, latency={grounding_res.latency_ms}ms"
            )

            # Node 3: Safety (Critique + Spam + Firewall)
            t0 = time.time()
            with trace.step(
                "DeepCriticAgent",
                f"safety_check_iter_{iteration + 1}",
                "llama-3.3-70b",
            ) as step:
                step.input_summary = f"Evaluating campaign iteration {iteration + 1}"
                state = await safety_node_v2(state)
                crit = state["critique"]
                step.complete(
                    output_summary=(
                        f"Verdict: {crit.get('verdict')}, "
                        f"Score: {crit.get('overall_score')}/10, "
                        f"Spam: {crit.get('safety', {}).get('spam_score', '?')}"
                    )
                )
            stage_latencies["critic_sec"] = round(stage_latencies.get("critic_sec", 0.0) + (time.time() - t0), 2)

            # Decide: retry or done
            next_action = should_retry_v2(state)
            trace.reflexion_count = state.get("reflexion_count", 0)

            if next_action == "done":
                break

        stage_latencies["total_pipeline_sec"] = round(time.time() - total_start_time, 2)
        state["stage_latencies"] = stage_latencies

        # Complete trace
        trace.complete(verdict=state.get("final_verdict", "unknown"))
        save_trace(trace)

    except Exception as e:
        logger.error(f"Pipeline error: {e}")
        trace.complete(verdict="error")
        save_trace(trace)
        raise

    return {
        "trace_id": trace.trace_id,
        "prospect_research": state["prospect_research"],
        "email_draft": state["email_draft"],
        "outreach_draft": state.get("outreach_draft", {}),
        "critique": state["critique"],
        "reflexion_count": state.get("reflexion_count", 0),
        "final_verdict": state.get("final_verdict", "unknown"),
        "is_degraded": state.get("is_degraded", False),
        "failure_reason": state.get("failure_reason", None),
        "status": "degraded" if state.get("is_degraded") else "success",
        "stage_latencies": stage_latencies,
        # SDR Intelligence
        "signals": state.get("signals", {}),
        "channel": state.get("channel", "email"),
        "followups": state.get("followups", []),
        "engagement_strategy": state.get("engagement_strategy", {}),
        "grounding": state.get("grounding", {}),
    }
