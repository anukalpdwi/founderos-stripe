"""
Outreach Pipeline Graph — LangGraph Orchestrator

Manages the stateful, directed graph for the email outreach pipeline:
    Research Agent → Writer Agent → Critic Agent → (Reflexion loop or HITL Queue)

Uses LangGraph for:
- Explicit control over the cyclic Reflexion flow (Writer ↔ Critic)
- Conditional routing (PASS → approval queue, FAIL → back to Writer)
- State persistence across iterations
"""

import json
import logging
import asyncio
from typing import Optional, Dict, Any, TypedDict, Literal
from dataclasses import dataclass, field

from app.deepagents.research_agent import DeepResearchAgent as ResearchAgent, ProspectResearch
from app.deepagents.outreach_writer_agent import DeepOutreachWriterAgent as OutreachWriterAgent, OutreachDraft as EmailDraft
from app.deepagents.critic_agent import DeepCriticAgent as CriticAgent, OutreachCritique as CritiqueResult
from app.deepagents.engagement_strategist_agent import DeepEngagementStrategist, EngagementStrategy
from app.agents.context_compactor import ContextCompactorAgent, RelationshipState
from app.agents.validator_agent import ValidatorAgent, ValidationResult
from app.services.trace_logger import AgentTrace, save_trace
from app.agents.protocols import ACPRouter, AgentRole, MessageType
from app.services.glass_box import ReasoningTracker, ReasoningType, create_outreach_tracker

logger = logging.getLogger("outreach_graph")

MAX_REFLEXION_ITERATIONS = 3


# ============================================================================
# GRAPH STATE — Shared state across all nodes
# ============================================================================

class OutreachState(TypedDict, total=False):
    """State that flows through the LangGraph pipeline."""
    # Input
    user_id: str
    company_name: str
    person_name: str
    role: str
    additional_context: str
    campaign_goal: str
    tone: str
    episodic_memory: str
    recipient_email: str
    relationship_state: str
    
    # Research output
    prospect_research: dict
    
    # Strategist output
    engagement_strategy: dict
    
    # Writer output
    email_draft: dict
    
    # Critic output
    critique: dict
    
    # Control flow
    reflexion_count: int
    critic_feedback_history: str
    final_verdict: str
    
    # Firewall Security
    validation: dict
    
    # Trace
    trace_id: str
    trace_steps: list


# ============================================================================
# SINGLETON AGENTS
# ============================================================================

_research_agent = None
_strategist_agent = None
_writer_agent = None
_critic_agent = None
_compactor_agent = None
_validator_agent = None

def _get_validator_agent() -> ValidatorAgent:
    global _validator_agent
    if _validator_agent is None:
        _validator_agent = ValidatorAgent()
    return _validator_agent

def _get_compactor_agent() -> ContextCompactorAgent:
    global _compactor_agent
    if _compactor_agent is None:
        _compactor_agent = ContextCompactorAgent()
    return _compactor_agent


def _get_research_agent() -> ResearchAgent:
    global _research_agent
    if _research_agent is None:
        _research_agent = ResearchAgent()
    return _research_agent


def _get_strategist_agent() -> DeepEngagementStrategist:
    global _strategist_agent
    if _strategist_agent is None:
        _strategist_agent = DeepEngagementStrategist()
    return _strategist_agent


def _get_writer_agent() -> OutreachWriterAgent:
    global _writer_agent
    if _writer_agent is None:
        _writer_agent = OutreachWriterAgent()
    return _writer_agent


def _get_critic_agent() -> CriticAgent:
    global _critic_agent
    if _critic_agent is None:
        _critic_agent = CriticAgent()
    return _critic_agent


# ============================================================================
# GRAPH NODES — Each node is a micro-agent invocation
# ============================================================================

async def research_node(state: OutreachState) -> OutreachState:
    """Node 1: Research Agent — enriches prospect data."""
    agent = _get_research_agent()
    
    # ACP: Log the request to Research Agent
    correlation_id = state.get("trace_id", "")
    ACPRouter.create_handoff(
        from_agent=AgentRole.JARVIS.value,
        to_agent=AgentRole.RESEARCH.value,
        payload={"company": state["company_name"], "person": state["person_name"]},
        correlation_id=correlation_id
    )
    
    result: ProspectResearch = await agent.research(
        company_name=state["company_name"],
        person_name=state["person_name"],
        role=state["role"],
        additional_context=state.get("additional_context", "")
    )
    
    # result is already a ProspectResearch object from the new DeepResearchAgent
    state["prospect_research"] = result.model_dump()
    
    # ACP: Log the response from Research Agent
    ACPRouter.create_response(
        from_agent=AgentRole.RESEARCH.value,
        to_agent=AgentRole.WRITER.value,
        payload={"company_summary": result.company_summary[:200]},
        correlation_id=correlation_id
    )
    
    # Phase 3: Initialize Semantic Memory for the new prospect
    if state.get("recipient_email"):
        from app.services.email_outreach_service import Mem0
        Mem0.upsert_semantic_memory(
            user_id=state["user_id"],
            prospect_email=state["recipient_email"],
            company_name=state["company_name"],
            person_name=state["person_name"],
            extracted_facts={
                "research_summary": result.company_summary,
                "signals": result.recent_triggers,
                "pain_points": result.pain_points
            }
        )
        
    logger.info(f"Research complete for {state['person_name']} at {state['company_name']}")
    return state


async def strategist_node(state: OutreachState) -> OutreachState:
    """Node 2: Engagement Strategist — determines the persuasion angle."""
    agent = _get_strategist_agent()
    correlation_id = state.get("trace_id", "")
    
    # ACP: Research → Strategist handoff
    ACPRouter.create_handoff(
        from_agent=AgentRole.RESEARCH.value,
        to_agent="engagement_strategist",
        payload={"company": state["company_name"]},
        correlation_id=correlation_id
    )
    
    result: EngagementStrategy = await agent.strategize(
        prospect_research=state["prospect_research"],
        campaign_goal=state["campaign_goal"],
        user_id=state.get("user_id"),
        additional_context=state.get("additional_context"),
    )
    
    state["engagement_strategy"] = result.model_dump()
    
    # ACP: Strategist → Writer handoff
    ACPRouter.create_response(
        from_agent="engagement_strategist",
        to_agent=AgentRole.WRITER.value,
        payload={
            "chosen_strategy": result.chosen_strategy,
            "primary_goal": result.primary_goal,
        },
        correlation_id=correlation_id
    )
    
    logger.info(
        f"Strategy complete for {state['person_name']}: "
        f"{result.chosen_strategy} (goal={result.primary_goal})"
    )
    return state


async def writer_node(state: OutreachState) -> OutreachState:
    """Node 3: Writer Agent — generates email draft using the engagement strategy."""
    
    # Run Context Compactor if we have an email and haven't run it yet
    if state.get("recipient_email") and "relationship_state" not in state and state.get("reflexion_count", 0) == 0:
        compactor = _get_compactor_agent()
        rel_state = await compactor.summarize_relationship(state["user_id"], state["recipient_email"])
        if rel_state:
            state["relationship_state"] = rel_state.summary
    
    agent = _get_writer_agent()
    
    # On Reflexion iterations, pass accumulated critic feedback
    critic_feedback = state.get("critic_feedback_history") if state.get("reflexion_count", 0) > 0 else None
    
    result: EmailDraft = await agent.write_campaign(
        prospect_research=state["prospect_research"],
        campaign_goal=state["campaign_goal"],
        tone=state.get("tone", "professional"),
        critic_feedback=critic_feedback,
        episodic_memory=state.get("episodic_memory"),
        relationship_state=state.get("relationship_state"),
        user_id=state.get("user_id"),
        additional_context=state.get("additional_context"),
        engagement_strategy=state.get("engagement_strategy"),
    )
    
    state["email_draft"] = result.model_dump()
    logger.info(f"Draft generated (iteration {state.get('reflexion_count', 0) + 1})")
    return state


async def critic_node(state: OutreachState) -> OutreachState:
    """Node 3: Critic Agent — evaluates draft against research."""
    agent = _get_critic_agent()
    correlation_id = state.get("trace_id", "")
    
    # ACP: Writer → Critic handoff
    ACPRouter.create_handoff(
        from_agent=AgentRole.WRITER.value,
        to_agent=AgentRole.CRITIC.value,
        payload={"subject": state["email_draft"].get("subject", "")},
        correlation_id=correlation_id
    )
    
    draft = state["email_draft"]
    
    result: CritiqueResult = await agent.evaluate(
        prospect_research=state["prospect_research"],
        email_subject=draft["subject"],
        email_body=draft["body"],
        requested_tone=state.get("tone", "professional"),
        engagement_strategy=state.get("engagement_strategy"),
        user_id=state.get("user_id"),
    )
    
    state["critique"] = result.model_dump()
    
    # Update reflexion state
    if result.verdict == "fail":
        count = state.get("reflexion_count", 0) + 1
        state["reflexion_count"] = count
        
        # Accumulate feedback history for Reflexion
        prev_feedback = state.get("critic_feedback_history", "")
        new_feedback = f"\n--- Iteration {count} feedback ---\n{result.feedback}\nIssues: {', '.join(i.detail for i in result.issues if hasattr(i, 'detail'))}"
        
        # Handle dict issues (after model_dump)
        if isinstance(state["critique"].get("issues"), list):
            issues_str = ", ".join(
                i["detail"] if isinstance(i, dict) else str(i) 
                for i in state["critique"]["issues"]
            )
            new_feedback = f"\n--- Iteration {count} feedback ---\n{result.feedback}\nIssues: {issues_str}"
        
        state["critic_feedback_history"] = prev_feedback + new_feedback
        
        # ACP: Critic sends feedback BACK to Writer (Reflexion loop)
        ACPRouter.create_response(
            from_agent=AgentRole.CRITIC.value,
            to_agent=AgentRole.WRITER.value,
            payload={"verdict": "fail", "iteration": count},
            correlation_id=correlation_id
        )
        logger.info(f"Critic FAILED draft (iteration {count}): {result.feedback[:100]}")
    else:
        state["final_verdict"] = "pass"
        # ACP: Critic approves → forward to Validator
        ACPRouter.create_handoff(
            from_agent=AgentRole.CRITIC.value,
            to_agent=AgentRole.VALIDATOR.value,
            payload={"verdict": "pass", "score": result.hallucination_score},
            correlation_id=correlation_id
        )
        logger.info(f"Critic PASSED draft (score: {result.hallucination_score})")
    
    return state


async def validator_node(state: OutreachState) -> OutreachState:
    """Node 4: Validator / LLM Firewall."""
    agent = _get_validator_agent()
    draft = state["email_draft"]
    
    result: ValidationResult = await agent.validate_draft(draft["subject"], draft["body"])
    state["validation"] = result.model_dump()
    
    if result.verdict == "fail":
        logger.error(f"🔥 FIREWALL BLOCKED DRAFT: {result.violations}")
        state["final_verdict"] = "failed_validation"
    else:
        logger.info("🛡️ Firewall PASSED email draft.")
        
    return state


def should_retry(state: OutreachState) -> str:
    """
    Conditional routing: Check if we should retry (Reflexion) or move to approval.
    
    Returns:
        "writer" — retry with critic feedback
        "done" — draft passed, move to HITL queue
    """
    critique = state.get("critique", {})
    reflexion_count = state.get("reflexion_count", 0)
    
    if critique.get("verdict") == "pass":
        return "done"
    
    if reflexion_count >= MAX_REFLEXION_ITERATIONS:
        logger.warning(f"Max reflexion iterations ({MAX_REFLEXION_ITERATIONS}) reached. Escalating to human.")
        state["final_verdict"] = "escalated"
        return "done"
    
    return "writer"


# ============================================================================
# PIPELINE RUNNER — Executes the graph sequentially
# ============================================================================

async def run_outreach_pipeline(
    user_id: str,
    company_name: str,
    person_name: str,
    role: str,
    campaign_goal: str,
    tone: str = "professional",
    additional_context: str = "",
    episodic_memory: str = "",
    recipient_email: str = ""
) -> Dict[str, Any]:
    """
    Execute the full outreach pipeline:
    Research → Writer → Critic → (Reflexion loop) → Result
    
    Returns the final state with draft, critique, and trace.
    """
    # Initialize state
    state: OutreachState = {
        "user_id": user_id,
        "company_name": company_name,
        "person_name": person_name,
        "role": role,
        "additional_context": additional_context,
        "campaign_goal": campaign_goal,
        "tone": tone,
        "episodic_memory": episodic_memory,
        "recipient_email": recipient_email,
        "prospect_research": {},
        "engagement_strategy": {},
        "email_draft": {},
        "critique": {},
        "validation": {},
        "reflexion_count": 0,
        "critic_feedback_history": "",
        "final_verdict": "",
        "trace_id": "",
        "trace_steps": []
    }
    
    # Glass Box: Initialize reasoning tracker
    reasoning = create_outreach_tracker()
    
    # Initialize trace
    trace = AgentTrace(user_id=user_id, prospect_name=person_name)
    state["trace_id"] = trace.trace_id
    
    try:
        # ─── Node 1: Research ───
        reasoning.add(ReasoningType.SEARCH, f"Researching {person_name} at {company_name}...")
        with trace.step("ResearchAgent", "scrape_and_summarize", "gemini-2.0-flash") as step:
            step.input_summary = f"Research {person_name} at {company_name} ({role})"
            state = await research_node(state)
            step.complete(
                output_summary=json.dumps(state["prospect_research"])[:500]
            )
        
        # Glass Box: Emit research findings
        research = state.get("prospect_research", {})
        if research.get("company_summary"):
            reasoning.add(ReasoningType.DISCOVERY, f"Company Profile: {research['company_summary'][:80]}...")
        if research.get("tech_stack"):
            reasoning.add(ReasoningType.ANALYSIS, f"Tech Stack: {', '.join(research['tech_stack'][:4])}")
        if research.get("hiring_signals"):
            reasoning.add(ReasoningType.SIGNAL, f"Hiring: {', '.join(research['hiring_signals'][:2])}")
        if research.get("recent_triggers"):
            for t in research["recent_triggers"][:2]:
                reasoning.add(ReasoningType.SIGNAL, f"Trigger: {str(t)[:60]}")
        if research.get("high_conversion_hooks"):
            reasoning.add(ReasoningType.HOOK, f"Hook: {research['high_conversion_hooks'][0][:60]}")
        if research.get("pain_points") and isinstance(research["pain_points"], list) and research["pain_points"]:
            reasoning.add(ReasoningType.HOOK, f"Pain Point: {research['pain_points'][0][:60]}")
        
        # ─── Node 2: Engagement Strategist ───
        reasoning.add(ReasoningType.ANALYSIS, f"Strategist determining persuasion angle for {person_name}...")
        with trace.step("EngagementStrategist", "determine_strategy", "gemini-2.0-flash") as step:
            step.input_summary = f"Analyze research and determine best outreach strategy for goal: {campaign_goal}"
            state = await strategist_node(state)
            strategy = state.get("engagement_strategy", {})
            step.complete(
                output_summary=f"Strategy: {strategy.get('chosen_strategy', 'N/A')} | Goal: {strategy.get('primary_goal', 'N/A')}"
            )
        
        # Glass Box: Emit strategy decisions
        strategy = state.get("engagement_strategy", {})
        if strategy.get("chosen_strategy"):
            reasoning.add(ReasoningType.ANALYSIS, f"Persuasion Angle: {strategy['chosen_strategy']}")
        if strategy.get("evidence_to_use"):
            for ev in strategy["evidence_to_use"][:2]:
                reasoning.add(ReasoningType.HOOK, f"Evidence: {str(ev)[:60]}")
        if strategy.get("what_to_avoid"):
            reasoning.add(ReasoningType.ANALYSIS, f"Avoiding: {', '.join(strategy['what_to_avoid'][:3])}")
        
        # ─── Reflexion Loop: Writer → Critic → (retry?) ───
        while True:
            iteration = state.get("reflexion_count", 0)
            
            # Node 2: Writer
            reasoning.add(ReasoningType.WRITING, f"Drafting email (iteration {iteration + 1})... Goal: {campaign_goal[:50]}")
            with trace.step("WriterAgent", f"generate_email_iter_{iteration + 1}", "gemini-2.0-flash") as step:
                step.input_summary = f"Goal: {campaign_goal}, Tone: {tone}, Iteration: {iteration + 1}"
                state = await writer_node(state)
                step.complete(
                    output_summary=f"Subject: {state['email_draft'].get('subject', 'N/A')}"
                )
            
            reasoning.add(ReasoningType.WRITING, f"Subject: \"{state['email_draft'].get('subject', 'N/A')}\"")
            
            # Node 3: Critic
            reasoning.add(ReasoningType.REVIEW, f"Critic reviewing draft (iteration {iteration + 1})...")
            with trace.step("CriticAgent", f"evaluate_draft_iter_{iteration + 1}", "llama-3.3-70b") as step:
                step.input_summary = f"Evaluating draft iteration {iteration + 1}"
                state = await critic_node(state)
                critique = state["critique"]
                step.complete(
                    output_summary=f"Verdict: {critique.get('verdict')}, Score: {critique.get('hallucination_score')}"
                )
            
            # Glass Box: Emit critic verdict
            critique = state["critique"]
            if critique.get("verdict") == "pass":
                reasoning.add(ReasoningType.APPROVAL, f"Draft approved! Score: {critique.get('hallucination_score', 'N/A')}")
            else:
                reasoning.add(ReasoningType.REJECTION, f"Draft needs revision: {critique.get('feedback', '')[:60]}...")
            
            # Conditional routing
            next_action = should_retry(state)
            trace.reflexion_count = state.get("reflexion_count", 0)
            
            if next_action == "done":
                break
                
        # ─── Node 4: Validator (LLM Firewall) ───
        if state.get("final_verdict") != "escalated":
            reasoning.add(ReasoningType.SECURITY, "Running security firewall check...")
            with trace.step("ValidatorAgent", "firewall_check", "gemini-2.0-flash") as step:
                step.input_summary = "Running Draft through Security Firewall"
                state = await validator_node(state)
                val_result = state["validation"]
                step.complete(
                    output_summary=f"Verdict: {val_result.get('verdict')}, Violations: {len(val_result.get('violations', []))}"
                )
            if state.get("validation", {}).get("verdict") == "pass":
                reasoning.add(ReasoningType.SECURITY, "Firewall passed — email is safe to send.")
            else:
                reasoning.add(ReasoningType.REJECTION, f"Firewall blocked: {state.get('validation', {}).get('violations', [])}")
        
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
        "critique": state["critique"],
        "validation": state.get("validation", {}),
        "reflexion_count": state.get("reflexion_count", 0),
        "final_verdict": state.get("final_verdict", "unknown"),
        "reasoning": reasoning.format_for_chat(),
        "reasoning_metadata": reasoning.to_metadata(),
    }
