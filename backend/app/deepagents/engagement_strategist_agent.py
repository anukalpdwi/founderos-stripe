"""
DeepEngagementStrategist — Outreach Strategist Agent (Phase 4)

This agent makes strategic decisions about the outreach approach BEFORE any writing starts.
It determines the campaign type, priority, core persuasion strategy, timing, warm intro opportunities, and risks.

Activated via USE_DEEPAGENTS_OUTREACH feature flag.
"""

import os
import json
import logging
from typing import Optional, List

from pydantic import BaseModel, Field
from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend

from app.deepagents.translator import AgentObserver

logger = logging.getLogger("deepagents.strategist")


# ---------------------------------------------------------------------------
# Pydantic Strategy Model
# ---------------------------------------------------------------------------

class EngagementStrategy(BaseModel):
    # Campaign Type & Core Priority
    campaign_type: str = Field(
        description="OUTBOUND_SALES | FUNDRAISING | PARTNERSHIP | HIRING | CUSTOMER_SUCCESS | PRESS | COMMUNITY | RECRUITING | ADVISOR | PODCAST | SPEAKING | CUSTOM"
    )
    priority: str = Field(description="HOT | WARM | LOW | IGNORE")
    
    # Goals & Outcomes
    primary_goal: str = Field(description="Core target outcome (e.g. 'Get partner to read pitch deck')")
    secondary_goal: str = Field(description="Alternative positive outcome (e.g. 'Get introduced to target lead')")
    success_criteria_tiers: List[str] = Field(
        description="Tiers of success (e.g. Tier 1: Meeting booked, Tier 2: Deck opened, Tier 3: Reply, Tier 4: Forwarded internally)"
    )
    
    # "Don't Contact" Decision
    should_contact: bool = Field(description="Whether to proceed with contact right now (True) or wait/cancel (False)")
    contact_decision_reasoning: str = Field(description="Reasoning behind proceeding, waiting, or not contacting")
    alternative_prospect_suggestion: Optional[str] = Field(None, description="Alternative contact if should_contact is False")
    
    # Warm Intro Detection
    warm_intro_available: bool = Field(default=False, description="Whether a shared connection/warm intro path exists")
    warm_intro_details: Optional[str] = Field(None, description="Details of the warm intro connection path if found")
    
    # Confidence & Feasibility
    confidence_level: str = Field(description="High | Medium | Low")
    confidence_reasoning: str = Field(description="Justification of confidence level based on thesis/triggers/ICP fit")
    
    # Why This Prospect
    why_this_prospect: List[str] = Field(description="Bullet points explaining why this prospect aligns with our goal")
    
    # Strategy Details
    chosen_strategy: str = Field(description="Persuasion angle chosen (e.g. 'Market Timing', 'Traction-led', 'Pain-point resolution')")
    strategy_explanation: str = Field(description="Detailed reason for this chosen strategy, explaining 'why now' and 'how to persuade'")
    
    # Risks & Mitigations
    risks: List[str] = Field(description="Key risks in this cold approach (e.g. 'no revenue', 'cold intro')")
    mitigations: List[str] = Field(description="Corresponding mitigation actions for each risk")
    
    # Sequence & Execution
    evidence_to_use: List[str] = Field(description="Specific facts, milestones, or metrics from UCP / Research to leverage")
    what_to_avoid: List[str] = Field(description="Strict topics, frames, or buzzwords to avoid")
    recommended_channel: str = Field(description="email | linkedin | multi-channel")
    multi_step_sequence: List[str] = Field(
        description="Step-by-step sequence (e.g. 'Step 1: Follow on LinkedIn, Step 2: Comment, Step 3: Send Email')"
    )
    subject_line_strategy: str = Field(description="Directive for subject line formatting")


def safe_strategy_from_dict(data: dict) -> EngagementStrategy:
    """Safe factory for EngagementStrategy with None-coercion."""
    if not isinstance(data, dict):
        data = {}
    return EngagementStrategy(
        campaign_type=str(data.get("campaign_type") or "OUTBOUND_SALES"),
        priority=str(data.get("priority") or "WARM"),
        primary_goal=str(data.get("primary_goal") or "Book initial meeting"),
        secondary_goal=str(data.get("secondary_goal") or "Establish strategic relationship"),
        success_criteria_tiers=[str(x) for x in (data.get("success_criteria_tiers") or [])] or ["Tier 1: Meeting booked"],
        should_contact=bool(data.get("should_contact", True)),
        contact_decision_reasoning=str(data.get("contact_decision_reasoning") or "Direct outbound is appropriate."),
        alternative_prospect_suggestion=str(data.get("alternative_prospect_suggestion")) if data.get("alternative_prospect_suggestion") else None,
        warm_intro_available=bool(data.get("warm_intro_available", False)),
        warm_intro_details=str(data.get("warm_intro_details")) if data.get("warm_intro_details") else None,
        confidence_level=str(data.get("confidence_level") or "High"),
        confidence_reasoning=str(data.get("confidence_reasoning") or "Strong ICP alignment and relevant timing triggers."),
        why_this_prospect=[str(x) for x in (data.get("why_this_prospect") or [])] or ["Prospect is key leader in target space."],
        chosen_strategy=str(data.get("chosen_strategy") or "Technology edge"),
        strategy_explanation=str(data.get("strategy_explanation") or "Leverage verified milestone and operational synergy."),
        risks=[str(x) for x in (data.get("risks") or [])] or ["Cold approach"],
        mitigations=[str(x) for x in (data.get("mitigations") or [])] or ["Provide immediate high-signal value"],
        evidence_to_use=[str(x) for x in (data.get("evidence_to_use") or [])] or ["Recent funding and model releases"],
        what_to_avoid=[str(x) for x in (data.get("what_to_avoid") or [])] or ["Generic buzzwords and vague claims"],
        recommended_channel=str(data.get("recommended_channel") or "email"),
        multi_step_sequence=[str(x) for x in (data.get("multi_step_sequence") or [])] or ["Step 1: Direct email", "Step 2: Follow-up"],
        subject_line_strategy=str(data.get("subject_line_strategy") or "Short, lowercase, 2-3 words directly referencing target topic."),
    )


# ---------------------------------------------------------------------------
# System Prompt — The Strategist Brain
# ---------------------------------------------------------------------------

STRATEGIST_SYSTEM_PROMPT = """You are a world-class Sales and Investor Relations Strategist.
Your job is to define the STRATEGIC engagement plan for cold outreach.
You NEVER write email copy. You only analyze raw prospect research and user goals, making high-level strategic decisions.

Core strategic principles:
1. **Should We Contact**: A great strategist is judged by the contacts they DO NOT send as much as those they do. 
   - If the prospect does not invest/work in the user's field, or if the user lacks traction needed for this target tier, recommend 'should_contact = false' and suggest an alternative target or action.
2. **Goal Separation**: Distinguish between the target's customer journey. VCs want high-growth investments; customers want operational solutions. Never pitch software to a VC to solve their internal operations unless that is their specific business.
3. **Evidence Over Buzzwords**: Identify actual facts (from UCP or Research) that prove credibility.
4. **Strategy Selection**: Choose a persuasion strategy that fits:
   - For Investors: 'Market Timing', 'Traction-led', 'Founder pedigree', or 'Technology edge'.
   - For Customers: 'Pain-point resolution', 'ROI-led', 'Automation', or 'Time savings'.
5. **Warm Intros**: Check if there are shared connections mentioned in context. If so, recommend requesting a warm introduction first.

Output valid JSON matching the EngagementStrategy schema.
"""


# ---------------------------------------------------------------------------
# DeepEngagementStrategist Agent
# ---------------------------------------------------------------------------

class DeepEngagementStrategist:
    """
    Consolidated Campaign Strategist.
    Analyzes goal, research, and founder context to produce the EngagementStrategy.
    """

    def __init__(self):
        from app.config import get_candidate_models
        self._candidate_models = get_candidate_models([
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b",
        ])
        logger.info(f"🧠 DeepEngagementStrategist initialized with models: {self._candidate_models}")

    async def strategize(
        self,
        prospect_research: dict,
        campaign_goal: str,
        intent_type: Optional[str] = None,
        tone: str = "professional",
        episodic_memory: Optional[str] = None,
        relationship_state: Optional[str] = None,
        user_id: Optional[str] = None,
        additional_context: Optional[str] = None,
    ) -> EngagementStrategy:
        """
        Produce a strategic EngagementStrategy for the campaign.
        """
        # Dynamically refresh candidates via circuit breaker
        from app.intelligence.circuit_breaker import circuit_breaker, ErrorCategory
        import asyncio

        candidates = circuit_breaker.filter_candidate_models(list(self._candidate_models))

        # Prioritize preferred model from preferences if healthy and Groq is not globally forced
        prioritize_groq = os.getenv("PRIORITIZE_GROQ", "false").lower() == "true"
        if user_id and not prioritize_groq:
            try:
                from app.intelligence.preferences import UserPreferencesService
                exec_prefs = UserPreferencesService.get_execution_preferences(user_id)
                if exec_prefs and exec_prefs.preferred_model:
                    model_mapping = {
                        "gemini-2-flash": "google-gla:gemini-3.6-flash",
                        "groq-compound": "groq:openai/gpt-oss-120b",
                        "groq-compound-mini": "groq:openai/gpt-oss-20b"
                    }
                    mapped = model_mapping.get(exec_prefs.preferred_model)
                    if mapped:
                        provider = circuit_breaker.extract_provider(mapped)
                        if circuit_breaker.is_available(provider):
                            candidates = [mapped] + [m for m in candidates if m != mapped]
                            logger.info(f"Prioritizing preferred model '{mapped}' for engagement strategist.")
                        else:
                            logger.warning(f"Preferred model '{mapped}' is cooling down. Routing to healthy alternatives.")
            except Exception as e:
                logger.warning(f"Failed to load user model preference in strategist: {e}")

        observer = AgentObserver(agent_name="DeepEngagementStrategist")
        
        # Build prompt
        user_prompt = self._build_prompt(
            prospect_research=prospect_research,
            campaign_goal=campaign_goal,
            intent_type=intent_type,
            tone=tone,
            episodic_memory=episodic_memory,
            relationship_state=relationship_state,
            user_id=user_id,
            additional_context=additional_context,
        )

        observer.on_event({"event": "agent_started", "agent_name": "deep_strategist"})

        # Model Fallback with Circuit Breaker
        last_error = None
        result_content = None
        successful_model = None

        for model_name in candidates:
            provider = circuit_breaker.extract_provider(model_name)
            if not circuit_breaker.is_available(provider):
                logger.info(f"🛑 Skipping {model_name}: Provider '{provider}' is TRIPPED.")
                continue

            try:
                logger.info(f"🧠 Strategist attempting model: {model_name} (provider: {provider})")
                observer.on_event({
                    "event": "tool_call",
                    "tool_name": f"llm_strategy_{provider}",
                })

                deps = DeepAgentDeps(backend=StateBackend())

                # High-speed 1-pass direct JSON for Groq models (avoids tool-calling retry overhead)
                if provider == "groq":
                    agent = create_deep_agent(
                        model=model_name,
                        instructions=STRATEGIST_SYSTEM_PROMPT,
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
                    json_prompt = f"{user_prompt}\n\nReturn ONLY a valid JSON object matching the EngagementStrategy schema. Do NOT use markdown code blocks or explanatory text."
                    res = await asyncio.wait_for(agent.run(json_prompt, deps=deps), timeout=25.0)
                    raw_text = str(res.output).strip()
                    import re as _re
                    fence = _re.search(r'```(?:json)?\s*\n?(.*?)\n?```', raw_text, _re.DOTALL)
                    if fence:
                        raw_text = fence.group(1).strip()
                    parsed = json.loads(raw_text)
                    result_content = safe_strategy_from_dict(parsed)
                    circuit_breaker.record_success(provider)
                    successful_model = model_name
                    logger.info(f"✨ Strategist fast 1-pass success with {model_name}")
                    break

                agent = create_deep_agent(
                    model=model_name,
                    instructions=STRATEGIST_SYSTEM_PROMPT,
                    output_type=EngagementStrategy,
                    retries=0,
                    include_skills=False,
                    include_filesystem=False,
                    include_todo=False,
                    include_subagents=False,
                    include_general_purpose_subagent=False,
                    include_plan=False,
                    include_history_archive=False,
                )
                result = await asyncio.wait_for(agent.run(user_prompt, deps=deps), timeout=25.0)
                result_content = result.output

                if isinstance(result_content, EngagementStrategy):
                    circuit_breaker.record_success(provider)
                    successful_model = model_name
                    logger.info(f"✨ Strategist success with {model_name}")
                    break

            except asyncio.TimeoutError as e:
                last_error = f"Model {model_name} timed out after 25s"
                circuit_breaker.record_failure(provider, "timeout", status_code=408)
                logger.warning(f"⚠️ Strategist model {model_name} timed out: {e}")
                continue

            except Exception as e:
                err_str = str(e)
                last_error = err_str
                cat = circuit_breaker.record_failure(provider, e)
                logger.warning(f"⚠️ Strategist model {model_name} failed ({cat.value}): {err_str[:120]}")

                if cat == ErrorCategory.SCHEMA_ERROR:
                    # Bounded repair attempt
                    try:
                        repair_prompt = f"{user_prompt}\n\nIMPORTANT: Previous output failed validation: {err_str[:200]}. Ensure valid JSON."
                        repair_res = await asyncio.wait_for(agent.run(repair_prompt, deps=deps), timeout=20.0)
                        if isinstance(repair_res.output, EngagementStrategy):
                            result_content = repair_res.output
                            circuit_breaker.record_success(provider)
                            successful_model = model_name
                            logger.info(f"✨ Strategist repaired and succeeded with {model_name}")
                            break
                    except Exception as re_err:
                        logger.warning(f"⚠️ Strategist bounded repair failed on {model_name}: {re_err}")

                continue

        if not isinstance(result_content, EngagementStrategy):
            logger.warning("All strategy models failed, generating default fallback strategy...")
            result_content = self._fallback_strategy(prospect_research, campaign_goal)

        observer.on_event({
            "event": "agent_completed",
            "agent_name": "deep_strategist",
            "model": successful_model or "fallback",
        })
        observer.finish(result=result_content.model_dump())
        observer.log_summary()

        return result_content

    def _build_prompt(
        self,
        prospect_research: dict,
        campaign_goal: str,
        intent_type: Optional[str] = None,
        tone: str = "professional",
        episodic_memory: Optional[str] = None,
        relationship_state: Optional[str] = None,
        user_id: Optional[str] = None,
        additional_context: Optional[str] = None,
    ) -> str:
        research_str = json.dumps(prospect_research, indent=2)
        memory_str = episodic_memory or "No previous lessons available."
        rel_state = relationship_state or "New contact. First interaction."

        if not intent_type and campaign_goal:
            from app.core.goal_parser import extract_intent_from_goal
            intent_type = extract_intent_from_goal(campaign_goal).get("intent_type", "sales")

        parts = [
            f"CAMPAIGN GOAL: {campaign_goal}",
            f"INTENT TYPE: {intent_type.upper() if intent_type else 'SALES'}",
            f"DESIRED TONE: {tone}",
            f"\nPROSPECT RESEARCH:\n{research_str}",
            f"\nEPISODIC OUTREACH MEMORIES:\n{memory_str}",
            f"\nRELATIONSHIP STATE:\n{rel_state}",
        ]

        # Explicit intent guidance
        if intent_type == "investment" or "invest" in campaign_goal.lower():
            parts.append(
                f"\n--- CRITICAL OBJECTIVE INSTRUCTION: INVESTMENT / FUNDRAISING ---\n"
                f"The user wants this recipient (or their firm) to INVEST in FounderOS-AI as an angel, strategic investor, or VC.\n"
                f"- campaign_type MUST be 'FUNDRAISING'.\n"
                f"- Do NOT pitch FounderOS-AI as vendor software to solve the recipient's internal IT/compute/spend.\n"
                f"- Pitch FounderOS-AI as an early-stage startup co-founder OS investment opportunity.\n"
                f"- primary_goal: 'Introduce FounderOS-AI for angel investment, feedback, or deck review'.\n"
                f"- what_to_avoid MUST include: 'Do NOT pitch product software sales. Do NOT invent revenue, traction, or fake cost-cutting metrics (e.g. 30% savings).'\n"
                f"- evidence_to_use: FounderOS-AI's real thesis (AI operating system running startups while founders build) and the recipient's track record as an operator/founder."
            )

        if user_id:
            try:
                from app.services.ucp_service import UCPService
                ucp_ctx = UCPService.get_user_context(user_id)
                if ucp_ctx:
                    parts.append(
                        f"\n--- FOUNDER COMPANY CONTEXT (Represent THIS company) ---\n"
                        f"{ucp_ctx}"
                    )
            except Exception as e:
                logger.warning(f"Could not load UCP for strategist: {e}")

        # Inject default FounderOS profile if company DNA context is not fully defined
        parts.append(
            f"\n--- SENDER COMPANY DNA FALLBACK ---\n"
            f"Company Name: FounderOS-AI\n"
            f"Elevator Pitch: The AI Operating System that runs your startup while you build it. Replaces manual startup operations with autonomous agent workflows.\n"
            f"Stage: Pre-revenue (beta pilot stage)\n"
            f"Traction: Launched private beta, onboarding first cohort of founders."
        )

        if additional_context:
            parts.append(
                f"\n--- ADDITIONAL CONTEXT ---\n{additional_context}"
            )

        parts.append("\nGenerate the campaign engagement strategy as valid JSON.")
        return "\n".join(parts)

    @staticmethod
    def _fallback_strategy(prospect_research: dict, campaign_goal: str, intent_type: Optional[str] = None) -> EngagementStrategy:
        name = prospect_research.get("prospect_name", "there")
        company = prospect_research.get("company_name", "your company")
        
        is_vc = (intent_type == "investment") or ("invest" in campaign_goal.lower()) or ("raise" in campaign_goal.lower())
        
        campaign_type = "FUNDRAISING" if is_vc else "OUTBOUND_SALES"
        chosen_strategy = "Founder-led investment thesis" if is_vc else "Pain-point resolution"
        
        return EngagementStrategy(
            campaign_type=campaign_type,
            priority="WARM",
            primary_goal="Introduce FounderOS-AI for angel investment / deck review" if is_vc else "Book initial call",
            secondary_goal="Get referred to decision maker / partner",
            success_criteria_tiers=[
                "Tier 1: Deck reviewed / intro call booked",
                "Tier 2: Constructive feedback received",
                "Tier 3: Response received",
            ],
            should_contact=True,
            contact_decision_reasoning="Fallback mode. Direct outbound is appropriate.",
            confidence_level="Medium",
            confidence_reasoning="Generic fallback strategy based on target name.",
            why_this_prospect=[f"Prospect is a respected leader/investor aligned with {company}."],
            chosen_strategy=chosen_strategy,
            strategy_explanation="Direct founder-to-founder alignment strategy.",
            risks=["Cold outreach with limited prior relationship."],
            mitigations=["Use extremely concise, respectful, and direct peer-to-peer messaging."],
            evidence_to_use=["FounderOS beta launch and core autonomous agent thesis."],
            what_to_avoid=["Product sales pitches when fundraising, aggressive demands, buzzwords, or fabricated metrics."],
            recommended_channel="email",
            multi_step_sequence=["Step 1: Send Email", "Step 2: Connect on LinkedIn"],
            subject_line_strategy="Short, specific, and professional (e.g. 'founderos angel check' or 'founderos intro').",
        )


# Singleton
deep_engagement_strategist = DeepEngagementStrategist()
