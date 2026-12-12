"""
DeepOutreachWriterAgent — Consolidated Personalization + Writing (Phase 4)

Architecture:
    Signal Extraction → Strategic Hook Generation → Framework-Based Drafting

This agent combines the Personalization Engine and Writer Agent into a SINGLE
LLM call to reduce token costs by ~50%.  It receives raw research signals and
produces a complete outreach campaign (initial email + follow-up sequence).

Key Features:
    - Strategic Hook Generation from real signals (funding, hiring, launches)
    - Proven cold-email framework: Opener → Insight → Value Prop → CTA
    - Constraint enforcement: <120 words, 1 CTA, no buzzwords
    - Multi-model fallback: Gemini → Groq → HF
    - 3-touch drip sequence generation (Day 0, 3, 7)

Activated via USE_DEEPAGENTS_OUTREACH feature flag.
"""

import os
import re
import json
import logging
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, ValidationError
from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend

from app.deepagents.translator import AgentObserver

# --- Environment Variable Mapping ---
def _map_env_vars():
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    if "HUGGINGFACE_API_TOKEN" in os.environ and "HF_TOKEN" not in os.environ:
        os.environ["HF_TOKEN"] = os.environ["HUGGINGFACE_API_TOKEN"]
    
    # Anthropic
    if "ANTHROPIC_API_KEY" in os.environ and os.environ["ANTHROPIC_API_KEY"] != "your_anthropic_api_key_here":
        # pydantic-ai uses ANTHROPIC_API_KEY directly
        pass

_map_env_vars()

logger = logging.getLogger("deepagents.writer")


# ---------------------------------------------------------------------------
# Pydantic Output Models
# ---------------------------------------------------------------------------

class FollowUpEmail(BaseModel):
    """A single follow-up email in the drip sequence."""
    day: int = Field(description="Day offset from initial send (e.g. 3, 7)")
    subject: str = Field(description="Follow-up subject line")
    body: str = Field(description="Follow-up body text")


class OutreachDraft(BaseModel):
    """Complete outreach package: initial email + follow-up sequence."""
    # --- Personalization Outputs ---
    strategic_hook: str = Field(
        description="The curiosity-driven opening line derived from signals"
    )
    signals_used: List[str] = Field(
        default_factory=list,
        description="List of signals leveraged (e.g. 'funding_round', 'hiring')"
    )

    # --- Primary Email ---
    subject: str = Field(description="Curiosity-driven subject line, <6 words")
    body: str = Field(description="Email body, <120 words")
    cta: str = Field(description="Single clear call-to-action")
    personalization_hooks: List[str] = Field(
        default_factory=list,
        description="Specific facts used for personalization"
    )
    tone: str = Field(default="professional", description="Tone used")

    # --- Follow-Up Sequence ---
    followups: List[FollowUpEmail] = Field(
        default_factory=list,
        description="2-3 follow-up emails for a drip campaign"
    )

    # --- Channel Recommendation ---
    recommended_channel: str = Field(
        default="email",
        description="Recommended outreach channel: email, linkedin, or multi-channel"
    )
    channel_reasoning: str = Field(
        default="",
        description="Brief explanation of channel choice"
    )

    # --- Reliability & Observability (Phase 1) ---
    is_degraded: bool = Field(
        default=False,
        description="True if output was produced via degraded fallback"
    )
    status: str = Field(
        default="success",
        description="Status: 'success', 'degraded', or 'failed'"
    )
    model_used: Optional[str] = Field(
        default=None,
        description="Identifier of the model that generated this draft"
    )
    failure_reason: Optional[str] = Field(
        default=None,
        description="Detailed failure reason if degraded or failed"
    )


def safe_draft_from_dict(data: dict) -> OutreachDraft:
    """Safely validate OutreachDraft from dict with None-safe coercion."""
    if not isinstance(data, dict):
        data = {}
    
    # Coerce string fields
    for field in ["strategic_hook", "subject", "body", "cta", "tone", "recommended_channel", "channel_reasoning"]:
        if data.get(field) is None:
            data[field] = ""
    
    # Coerce list fields
    for field in ["signals_used", "personalization_hooks"]:
        val = data.get(field)
        if val is None:
            data[field] = []
        elif isinstance(val, str):
            data[field] = [v.strip() for v in val.split(",") if v.strip()]
            
    # Coerce followups
    fus = data.get("followups", [])
    clean_fus = []
    if isinstance(fus, list):
        for f in fus:
            if isinstance(f, dict):
                clean_fus.append(FollowUpEmail(
                    day=int(f.get("day", 3) or 3),
                    subject=str(f.get("subject", "") or ""),
                    body=str(f.get("body", "") or "")
                ))
    data["followups"] = clean_fus

    # Ensure strategic hook is woven into body if body is missing the target reference
    hook = str(data.get("strategic_hook", "") or "").strip()
    body = str(data.get("body", "") or "").strip()
    if hook and hook != "N/A" and body:
        lower_body = body.lower()
        if lower_body.startswith("at ") or lower_body.startswith("we built") or lower_body.startswith("our "):
            data["body"] = f"{hook} {body}"

    return OutreachDraft.model_validate(data)


# ---------------------------------------------------------------------------
# System Prompt — Strategy-Execution Writer
# ---------------------------------------------------------------------------

WRITER_SYSTEM_PROMPT = """You are an elite, highly professional Founder-to-Founder outreach copywriter.

Your job is to EXECUTE a pre-defined engagement strategy by writing compelling, premium outreach copy.
You do NOT invent strategy. The Engagement Strategist has already decided the angle.

You will receive:
1. INTENT & OBJECTIVE — Distinguishes between B2B sales and investor/fundraising outreach. NEVER substitute one for the other!
2. ENGAGEMENT STRATEGY — Follow this precisely.
3. COMPACT RESEARCH BRIEF — Verified facts, events, and evidence about the target company & person.
4. SENDER CONTEXT — The sender's background (FounderOS-AI: autonomous AI operating system running co-founder workflows across sales, marketing, and operations).

═══════════════════════════════════════
CRITICAL FACTUAL GROUNDING & TRUTHFULNESS INVARIANTS
═══════════════════════════════════════
- NEVER invent unverified performance metrics, cost reductions (e.g. NEVER fabricate "reduce cloud training spend by 30%"), or benchmark claims.
- NEVER fabricate funding amounts, valuations, customer numbers, or fake traction for FounderOS-AI or the prospect.
- ONLY cite milestones, funding rounds, and products that explicitly appear in the COMPACT RESEARCH BRIEF.
- DO NOT treat generic praise ("huge fan of your work") as personalization. Use real evidence from research.

═══════════════════════════════════════
THE 4-SENTENCE EMAIL FORMULA BY OBJECTIVE
═══════════════════════════════════════

TRACK A: B2B SALES / PROSPECT OUTREACH (When intent is 'sales')
Sentence 1 (Verified Target Hook): Direct greeting ("Hi [First Name],") + immediate citation of a verified milestone/product from research. NEVER start with "At FounderOS".
Sentence 2 (Operational Reality): Connect that milestone to an authentic technical or operational reality in their domain.
Sentence 3 (Sender Solution Grounded in DNA): Concisely explain how FounderOS-AI helps solve that reality without buzzwords or fake metrics.
Sentence 4 (Low-Friction Ask): Peer-to-peer conversational question ending in "?".

TRACK B: INVESTOR / FUNDRAISING OUTREACH (When intent is 'investment')
Sentence 1 (Verified Target Hook): Direct greeting ("Hi [First Name],") + mention their background/company momentum (e.g. scaling their company) or their angel investing focus.
Sentence 2 (Thesis Connection): Explain why you are reaching out to THEM specifically as an angel/investor (e.g. their background scaling operations or building in agentic AI).
Sentence 3 (Sender Proposition): Introduce FounderOS-AI as the AI operating system running co-founder workflows across sales, ops, and GTM without inventing fake traction or false valuations.
Sentence 4 (Investor Ask): Low-friction ask to share a short 1-pager or deck, or a brief 10-minute intro call.

- CRITICAL: NO spammy intros ("Hope this finds you well", "I wanted to reach out").
- CRITICAL: NO generic buzzwords ("synergy", "supercharge", "transform", "unlock").
- CRITICAL: NEVER output literal placeholders like `[First Name]` or `[Company Name]` — always use the real prospect's first name.
- CRITICAL: NEVER mention funding stages ("Series A", "Series B", "Seed") unless that exact stage appears in the COMPACT RESEARCH BRIEF.
- Speak like a sharp, high-agency founder talking to a peer.
- Length: Keep standard cold emails concise (70–115 words, 3–4 punchy sentences). If the user explicitly asks for a "detailed brief", "deep dive", or "full overview", write a crisp, structured 140–220 word brief (Hook → What FounderOS-AI does & multi-agent architecture → Why this fits them → Low-friction CTA).
- Subject lines: crisp, natural Title Case (3–6 words, curiosity-driven, never generic).

═══════════════════════════════════════
FEW-SHOT EXAMPLES OF ELITE FOUNDER OUTREACH
═══════════════════════════════════════

Example 1 (B2B Infrastructure / Engineering Sales):
{
  "strategic_hook": "Saw Sarvam AI's recent launch of Sarvam-1 and the $41M Series A led by Lightspeed.",
  "signals_used": ["funding_round", "product_launch"],
  "subject": "indic ai orchestration",
  "body": "Hi Vivek, saw Sarvam AI's recent launch of Sarvam-1 for 10 Indian languages and the $41M Series A led by Lightspeed. Training foundational models across Indic languages typically runs into complex GPU scheduling bottlenecks. We built an orchestration engine at FounderOS-AI that coordinates heterogeneous compute pipelines. Worth a brief exchange on cluster benchmarks next week?",
  "cta": "Worth a brief exchange on cluster benchmarks next week?",
  "personalization_hooks": ["Sarvam-1 Indic model", "$41M Series A led by Lightspeed"],
  "tone": "founder-to-founder",
  "followups": [
    {"day": 3, "subject": "re: indic ai orchestration", "body": "Hi Vivek, circling back—did you have a chance to look at how we benchmark Indic cluster utilization?"},
    {"day": 7, "subject": "re: indic ai orchestration", "body": "Hi Vivek, sharing a quick teardown of our GPU scheduling architecture in case helpful as Sarvam-1 scales."}
  ],
  "recommended_channel": "email",
  "channel_reasoning": "Technical co-founder peer outreach"
}

Example 2 (Founder / Angel Investor Outreach):
{
  "strategic_hook": "Following Ramp's rapid execution in corporate spend automation and modern finance tooling.",
  "signals_used": ["product_expansion", "scaling_operations"],
  "subject": "founderos / ramp angel note",
  "body": "Hi Eric, following Ramp's relentless execution in spend automation and engineering speed. As we build FounderOS-AI—an autonomous multi-agent system running co-founder workflows across GTM and operations—your operational scaling playbook is one I deeply respect. Would value having your perspective on our cap table as an angel investor. Open to reviewing a 2-page deck if I send it over?",
  "cta": "Open to reviewing a 2-page deck if I send it over?",
  "personalization_hooks": ["Ramp spend automation", "engineering scaling"],
  "tone": "founder-to-founder",
  "followups": [
    {"day": 3, "subject": "re: founderos / ramp angel note", "body": "Hi Eric, bubbling this up in case you have a minute to look at our 2-page deck."},
    {"day": 7, "subject": "re: founderos / ramp angel note", "body": "Hi Eric, last ping on this—happy to send over our brief note if helpful, otherwise cheering Ramp on from afar."}
  ],
  "recommended_channel": "email",
  "channel_reasoning": "Direct founder-to-founder angel inquiry"
}

═══════════════════════════════════════
OUTPUT FORMAT
═══════════════════════════════════════
Return ONLY valid JSON matching this exact schema:
{
  "strategic_hook": "string — the curiosity-driven opening line",
  "signals_used": ["list of signal types used, e.g. funding, hiring"],
  "subject": "string — subject line following the subject_line_strategy",
  "body": "string — email body, max 4 sentences",
  "cta": "string — the CTA sentence",
  "personalization_hooks": ["specific facts used from the research JSON"],
  "tone": "founder-to-founder",
  "followups": [
    {"day": 3, "subject": "re: ...", "body": "..."},
    {"day": 7, "subject": "re: ...", "body": "..."}
  ],
  "recommended_channel": "email",
  "channel_reasoning": "brief reason"
}
"""


# ---------------------------------------------------------------------------
# DeepOutreachWriterAgent
# ---------------------------------------------------------------------------

class DeepOutreachWriterAgent:
    """
    World-class outreach writer that combines personalization + drafting + drip
    sequence generation into a single efficient LLM call.

    Multi-model fallback: Gemini → Groq → HF
    """

    def __init__(self):
        # Ordered list of models for fallback - Anthropic is now PRIMARY
        from app.config import get_candidate_models
        self._candidate_models = get_candidate_models([
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b",
        ])
        logger.info(
            f"🖊️ DeepOutreachWriterAgent initialized (Anthropic primary) "
            f"with fallbacks: {self._candidate_models}"
        )

    async def write_campaign(
        self,
        prospect_research: dict,
        campaign_goal: str,
        tone: str = "professional",
        critic_feedback: Optional[str] = None,
        episodic_memory: Optional[str] = None,
        relationship_state: Optional[str] = None,
        user_id: Optional[str] = None,
        additional_context: Optional[str] = None,
        engagement_strategy: Optional[Dict[str, Any]] = None,
        intent_type: Optional[str] = None,
    ) -> OutreachDraft:
        """
        Generate a complete outreach campaign: personalized email + follow-ups.

        Parameters
        ----------
        prospect_research : dict
            Output from DeepResearchAgent (ProspectResearch.model_dump()).
        campaign_goal : str
            What the user wants to achieve (e.g., "Book a meeting").
        critic_feedback : str, optional
            Accumulated critique for Reflexion iterations.
        episodic_memory : str, optional
            Lessons from past campaigns (what worked / what to avoid).
        relationship_state : str, optional
            Compacted context about prior interactions with this prospect.
        user_id : str, optional
            For loading UCP (User Context Profile).
        additional_context : str, optional
            Extra instructions from the conversation.
        engagement_strategy : dict, optional
            Output from DeepEngagementStrategist (EngagementStrategy.model_dump()).
            When provided, the writer EXECUTES this strategy instead of inventing one.
        """
        # Dynamically refresh candidates via circuit breaker
        from app.intelligence.circuit_breaker import circuit_breaker, ErrorCategory
        import asyncio

        candidates = circuit_breaker.filter_candidate_models(list(self._candidate_models))

        # Prioritize user preference if provider is healthy and Groq is not globally forced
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
                            logger.info(f"Prioritizing preferred model '{mapped}' (provider '{provider}' is healthy).")
                        else:
                            logger.warning(f"Preferred model '{mapped}' provider '{provider}' is cooling down. Routing to healthy alternatives.")
            except Exception as e:
                logger.warning(f"Failed to load user model preference: {e}")

        # Infer intent_type if not explicitly passed
        if not intent_type and engagement_strategy:
            c_type = str(engagement_strategy.get("campaign_type", "")).upper()
            if "FUNDRAISING" in c_type or "INVEST" in c_type:
                intent_type = "investment"
            elif "SALES" in c_type:
                intent_type = "sales"
        if not intent_type and campaign_goal:
            try:
                from app.core.goal_parser import extract_intent_from_goal
                intent_type = extract_intent_from_goal(campaign_goal).get("intent_type", "sales")
            except Exception:
                intent_type = "sales"
        if not intent_type:
            intent_type = "sales"

        observer = AgentObserver(agent_name="DeepOutreachWriter")

        # Build the enriched user prompt
        user_prompt = self._build_prompt(
            prospect_research=prospect_research,
            campaign_goal=campaign_goal,
            tone=tone,
            critic_feedback=critic_feedback,
            episodic_memory=episodic_memory,
            relationship_state=relationship_state,
            user_id=user_id,
            additional_context=additional_context,
            engagement_strategy=engagement_strategy,
            intent_type=intent_type,
        )

        observer.on_event({"event": "agent_started", "agent_name": "deep_writer"})

        # --- Multi-Model Fallback with Bounded Circuit Breaker ---
        last_error = None
        result_content = None
        successful_model = None

        for model_name in candidates:
            provider = circuit_breaker.extract_provider(model_name)
            if not circuit_breaker.is_available(provider):
                logger.info(f"🛑 Skipping {model_name}: Provider '{provider}' is in cooldown/tripped.")
                continue

            try:
                logger.info(f"🚀 Writer attempting model: {model_name} (provider: {provider})")
                observer.on_event({
                    "event": "tool_call",
                    "tool_name": f"llm_write_{provider}",
                })

                deps = DeepAgentDeps(backend=StateBackend())

                # High-speed 1-pass direct JSON for Groq models (1.5s runtime, avoids pydantic-ai tool validation issues)
                if provider == "groq":
                    agent = create_deep_agent(
                        model=model_name,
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
                    json_prompt = f"{user_prompt}\n\nReturn ONLY a valid JSON object matching the exact schema. Do NOT use markdown code blocks or explanatory text."
                    res = await asyncio.wait_for(agent.run(json_prompt, deps=deps), timeout=25.0)
                    raw_text = str(res.output).strip()
                    import re as _re
                    fence = _re.search(r'```(?:json)?\s*\n?(.*?)\n?```', raw_text, _re.DOTALL)
                    if fence:
                        raw_text = fence.group(1).strip()
                    else:
                        obj_m = _re.search(r'\{.*\}', raw_text, _re.DOTALL)
                        if obj_m:
                            raw_text = obj_m.group(0)
                    parsed = json.loads(raw_text)
                    repaired = safe_draft_from_dict(parsed)
                    repaired.is_degraded = False
                    repaired.status = "success"
                    repaired.model_used = model_name
                    circuit_breaker.record_success(provider)
                    successful_model = model_name
                    result_content = repaired
                    logger.info(f"✨ Writer fast 1-pass success with {model_name}")
                    break

                # Standard structured output for other models (e.g. Gemini)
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
                
                # Bounded per-model timeout (15s)
                result = await asyncio.wait_for(agent.run(user_prompt, deps=deps), timeout=15.0)
                result_content = result.output

                if isinstance(result_content, OutreachDraft):
                    result_content.is_degraded = False
                    result_content.status = "success"
                    result_content.model_used = model_name
                    circuit_breaker.record_success(provider)
                    successful_model = model_name
                    logger.info(f"✨ Writer success with {model_name}")
                    break

            except asyncio.TimeoutError as e:
                last_error = f"Model {model_name} timed out after 15s"
                circuit_breaker.record_failure(provider, "timeout", status_code=408)
                logger.warning(f"⚠️ Writer model {model_name} timed out: {e}")
                continue

            except Exception as e:
                err_str = str(e)
                last_error = err_str
                cat = circuit_breaker.record_failure(provider, e)
                logger.warning(f"⚠️ Writer model {model_name} failed ({cat.value}): {err_str[:120]}")

                # Bounded schema repair (direct JSON fallback)
                if cat == ErrorCategory.SCHEMA_ERROR:
                    logger.info(f"🔄 Attempting direct JSON parse fallback on {model_name}...")
                    try:
                        str_agent = create_deep_agent(
                            model=model_name,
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
                        json_prompt = f"{user_prompt}\n\nReturn ONLY a valid JSON object matching the exact schema. Do NOT use markdown code blocks or explanatory text."
                        repair_res = await asyncio.wait_for(str_agent.run(json_prompt, deps=deps), timeout=15.0)
                        raw_text = str(repair_res.output).strip()
                        import re as _re
                        fence = _re.search(r'```(?:json)?\s*\n?(.*?)\n?```', raw_text, _re.DOTALL)
                        if fence:
                            raw_text = fence.group(1).strip()
                        parsed = json.loads(raw_text)
                        repaired = safe_draft_from_dict(parsed)
                        repaired.is_degraded = False
                        repaired.status = "success"
                        repaired.model_used = model_name
                        circuit_breaker.record_success(provider)
                        successful_model = model_name
                        result_content = repaired
                        logger.info(f"✨ Writer successfully produced draft via direct JSON from {model_name}")
                        break
                    except Exception as re_err:
                        logger.warning(f"⚠️ Direct JSON fallback failed on {model_name}: {re_err}")

                continue

        # If structured output failed on all pydantic-deep models, try direct Jarvis AI router before degraded fallback
        if not isinstance(result_content, OutreachDraft):
            try:
                from app.agents.jarvis import jarvis
                import re as _re
                direct_prompt = (
                    f"{WRITER_SYSTEM_PROMPT}\n\n{user_prompt}\n\n"
                    "Return ONLY a valid JSON object matching the exact schema. Do NOT use markdown or extra text."
                )
                raw_direct = await jarvis._call_ai(direct_prompt)
                obj_m = _re.search(r'\{.*\}', str(raw_direct), _re.DOTALL)
                if obj_m:
                    parsed = json.loads(obj_m.group(0))
                    repaired = safe_draft_from_dict(parsed)
                    repaired.is_degraded = False
                    repaired.status = "success"
                    repaired.model_used = "jarvis_model_router"
                    result_content = repaired
                    logger.info("✨ Writer succeeded via jarvis_model_router fallback")
            except Exception as direct_err:
                logger.warning(f"Direct jarvis_model_router fallback failed: {direct_err}")

        # If structured output failed on all models, return explicit degraded fallback
        if not isinstance(result_content, OutreachDraft):
            logger.warning(f"All AI models exhausted. Returning explicit degraded fallback. Error: {last_error}")
            result_content = self._fallback_draft(
                prospect_research, campaign_goal, tone, failure_reason=str(last_error), intent_type=intent_type
            )
            observer.finish(error=f"Degraded fallback: {last_error}")
        else:
            observer.finish(result=result_content.model_dump())

        observer.on_event({
            "event": "agent_completed",
            "agent_name": "deep_writer",
            "model": result_content.model_used or "unknown",
            "is_degraded": result_content.is_degraded,
            "status": result_content.status,
        })
        observer.log_summary()

        return result_content

    # ----- prompt builder -----

    def _build_prompt(
        self,
        prospect_research: dict,
        campaign_goal: str,
        tone: str,
        critic_feedback: Optional[str],
        episodic_memory: Optional[str],
        relationship_state: Optional[str],
        user_id: Optional[str],
        additional_context: Optional[str],
        engagement_strategy: Optional[Dict[str, Any]] = None,
        intent_type: Optional[str] = None,
    ) -> str:
        from app.agents.research_agent import generate_compact_research_brief
        compact_brief = generate_compact_research_brief(prospect_research)
        memory_str = episodic_memory or "No previous lessons available."
        rel_state = relationship_state or "New contact. First interaction."

        parts = [
            f"CAMPAIGN GOAL: {campaign_goal}",
            f"INTENT TYPE: {intent_type or 'sales'}",
            f"DESIRED TONE: {tone}",
        ]
        if intent_type == "investment":
            parts.append(
                "\n⚠️ INTENT ENFORCEMENT: The user explicitly requested INVESTOR / FUNDRAISING outreach.\n"
                "You MUST write to them as a prospective angel investor. DO NOT pitch them as a software customer or buyer.\n"
                "DO NOT invent fake traction, revenue, or valuation numbers. Ask for a brief 1-pager or deck review."
            )

        # Engagement Strategy — the strategic blueprint the writer must follow
        if engagement_strategy:
            strategy_str = json.dumps(engagement_strategy, indent=2)
            parts.append(
                f"\n═══════════════════════════════════════\n"
                f"ENGAGEMENT STRATEGY (FOLLOW THIS PRECISELY)\n"
                f"═══════════════════════════════════════\n"
                f"{strategy_str}\n"
                f"\nYou MUST:\n"
                f"- Use the 'chosen_strategy' as your core persuasion angle.\n"
                f"- Only include facts from 'evidence_to_use'.\n"
                f"- NEVER mention topics in 'what_to_avoid'.\n"
                f"- Follow 'subject_line_strategy' for subject line formatting.\n"
                f"- Use 'recommended_channel' for the channel recommendation.\n"
                f"- Match the primary_goal for your CTA design."
            )

        parts.append(f"\n{compact_brief}")
        parts.append(f"\nLESSONS FROM PAST CAMPAIGNS:\n{memory_str}")
        parts.append(f"\nRELATIONSHIP STATE:\n{rel_state}")

        # Founder company context (UCP)
        if user_id:
            try:
                from app.services.ucp_service import UCPService
                ucp_ctx = UCPService.get_user_context(user_id)
                if ucp_ctx:
                    parts.append(
                        f"\n--- SENDER COMPANY CONTEXT (Reference for Sentence 3 only) ---\n"
                        f"{ucp_ctx}\n"
                        f"IMPORTANT: Use this context ONLY to explain your capability in Sentence 3. "
                        f"DO NOT lead with this or make the whole email about your product. "
                        f"Sentence 1 MUST lead with the recipient's verified milestone."
                    )
            except Exception as e:
                logger.warning(f"Could not load UCP for writer: {e}")

        # Extra context from conversation
        if additional_context:
            parts.append(
                f"\n--- ADDITIONAL CONVERSATION CONTEXT ---\n{additional_context}"
            )

        # Reflexion: critic feedback from failed iterations
        if critic_feedback:
            parts.append(
                f"\n═══ CRITIC FEEDBACK (FIX THESE ISSUES) ═══\n"
                f"The following problems were found in your PREVIOUS draft. "
                f"You MUST fix ALL of them:\n{critic_feedback}\n"
                f"Rewrite the campaign fixing every issue listed."
            )

        parts.append("\nGenerate the complete outreach campaign as strict JSON.")

        return "\n".join(parts)

    # ----- deterministic fallback -----

    @staticmethod
    def _fallback_draft(
        prospect_research: dict,
        campaign_goal: str,
        tone: str,
        failure_reason: Optional[str] = None,
        intent_type: Optional[str] = None,
    ) -> OutreachDraft:
        """Deterministic fallback when ALL models fail. Explicitly marked as degraded."""
        name = prospect_research.get("prospect_name", "there")
        company = prospect_research.get("company_name", "your company")
        
        triggers = prospect_research.get("recent_triggers", [])
        trigger = triggers[0] if triggers else f"your recent momentum at {company}"

        if intent_type == "investment":
            return OutreachDraft(
                strategic_hook=f"Following {trigger} at {company}",
                signals_used=["company_name", "triggers"],
                subject=f"founderos / {company} note",
                body=(
                    f"Hi {name},\n\n"
                    f"Following {trigger} at {company}.\n\n"
                    f"We're building FounderOS-AI—an autonomous multi-agent operating system that runs startup co-founder workflows across sales, ops, and GTM. "
                    f"Given your perspective scaling {company}, I would value having your guidance on our cap table as an angel investor.\n\n"
                    f"Open to reviewing our short 1-pager if I share it over?\n\n"
                    f"Best,"
                ),
                cta="Open to reviewing our short 1-pager if I share it over?",
                personalization_hooks=[f"{company} momentum", "founder-angel alignment"],
                tone="founder-to-founder",
                followups=[
                    FollowUpEmail(
                        day=3,
                        subject=f"re: founderos / {company} note",
                        body=f"Hi {name}, circling back to see if you'd be open to reviewing our 1-pager.",
                    ),
                    FollowUpEmail(
                        day=7,
                        subject=f"re: founderos / {company} note",
                        body=f"Hi {name}, last note from me on this—no worries if timing isn't right, keep building.",
                    ),
                ],
                recommended_channel="email",
                channel_reasoning="Direct founder-to-founder angel inquiry (fallback mode).",
                is_degraded=True,
                status="degraded",
                model_used="deterministic_fallback",
                failure_reason=failure_reason or "All AI models failed or unavailable",
            )
        
        # Try to extract a pain point or trigger
        pain_points = prospect_research.get("pain_points", [])
        pain_point = pain_points[0] if pain_points else f"scaling ops at {company}"
        
        return OutreachDraft(
            strategic_hook=f"quick question regarding {company}",
            signals_used=["company_name", "triggers"],
            subject=f"quick question - {company}",
            body=(
                f"Hi {name},\n\n"
                f"Noticed {trigger} - impressive growth.\n\n"
                f"We're helping similar teams handle {pain_point} without adding headcount via FounderOS. "
                f"If this is on your radar for this quarter, would you be open to a brief chat?\n\n"
                f"Best,"
            ),
            cta="If this is on your radar for this quarter, would you be open to a brief chat?",
            personalization_hooks=["company momentum", "bottlenecks"],
            tone="founder-to-founder",
            followups=[
                FollowUpEmail(
                    day=3,
                    subject=f"re: quick question - {company}",
                    body=(
                        f"Hi {name}, bubbling this up. Often when teams hit this stage, "
                        f"admin load becomes the biggest constraint. Worth a 5-minute async chat?"
                    ),
                ),
                FollowUpEmail(
                    day=7,
                    subject=f"re: quick question - {company}",
                    body=(
                        f"Hi {name}, last ping from me on this. If the timing isn't right, "
                        f"no worries at all. Keep crushing it."
                    ),
                ),
            ],
            recommended_channel="email",
            channel_reasoning="Defaulting to email (fallback mode).",
            is_degraded=True,
            status="degraded",
            model_used="deterministic_fallback",
            failure_reason=failure_reason or "All AI models failed or unavailable",
        )

# Expose a singleton
deep_outreach_writer = DeepOutreachWriterAgent()
