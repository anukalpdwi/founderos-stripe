"""
DeepReplyAgent — Reply Intelligence & Learning Loop (Phase 4)

Architecture:
    Incoming Reply → Intent Classification → Action Recommendation → Mem0 Update

This agent classifies incoming email replies and feeds the outcome back into
the system's episodic memory (Mem0) to improve future outreach.

Key Features:
    - Intent Classification: Interested, Meeting Request, Pricing, Rejection, etc.
    - Confidence scoring for each classification
    - Suggested next action (book meeting, send more info, stop campaign)
    - Learning Loop: feeds intent + outcome back into Mem0 for future campaigns
    - Multi-model fallback: Gemini → Groq → HF

Activated via USE_DEEPAGENTS_OUTREACH feature flag.
"""

import os
import json
import logging
from typing import Optional, List

from pydantic import BaseModel, Field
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

logger = logging.getLogger("deepagents.reply")


# ---------------------------------------------------------------------------
# Pydantic Output Models
# ---------------------------------------------------------------------------

class ReplyClassification(BaseModel):
    """Structured output from reply analysis."""
    intent: str = Field(
        description="Primary intent: interested | meeting_request | pricing_question | "
                    "needs_info | objection | not_interested | unsubscribe | auto_reply | other"
    )
    confidence: float = Field(
        ge=0.0, le=1.0,
        description="Confidence in the classification (0.0 - 1.0)"
    )
    sentiment: str = Field(
        default="neutral",
        description="Overall sentiment: positive | neutral | negative"
    )
    key_points: List[str] = Field(
        default_factory=list,
        description="Key information extracted from the reply"
    )
    suggested_action: str = Field(
        description="Recommended next step (e.g., 'Schedule meeting', 'Send pricing', 'Stop campaign')"
    )
    campaign_action: str = Field(
        default="continue",
        description="What to do with the drip campaign: continue | pause | stop"
    )
    urgency: str = Field(
        default="normal",
        description="How quickly to act: high | normal | low"
    )


# ---------------------------------------------------------------------------
# System Prompt
# ---------------------------------------------------------------------------

REPLY_SYSTEM_PROMPT = """You are an expert B2B sales assistant analyzing inbound email replies.

Your job is to classify the reply intent, assess sentiment, and recommend the
optimal next action for the sales team.

═══════════════════════════════════════
INTENT CATEGORIES
═══════════════════════════════════════
Classify the reply into ONE of these categories:

  - **interested**: Positive response, wants to learn more
  - **meeting_request**: Explicitly asks for a call/meeting/demo
  - **pricing_question**: Asking about cost, plans, or pricing
  - **needs_info**: Wants more details before committing
  - **objection**: Has concerns but hasn't rejected outright
  - **not_interested**: Polite decline, not the right time
  - **unsubscribe**: Explicitly asks to stop receiving emails
  - **auto_reply**: OOO, auto-responder, or system-generated reply
  - **other**: Doesn't fit any category

═══════════════════════════════════════
CAMPAIGN ACTIONS
═══════════════════════════════════════
Based on intent, decide what happens to the drip campaign:

  - interested, meeting_request, pricing_question → **stop** (human takes over)
  - needs_info, objection → **pause** (wait for human decision)
  - not_interested, unsubscribe → **stop** (respect their wishes)
  - auto_reply → **continue** (they haven't seen it yet)
  - other → **continue**

═══════════════════════════════════════
SUGGESTED ACTIONS
═══════════════════════════════════════
Be specific and actionable:

  BAD: "Follow up with the prospect"
  GOOD: "Sarah expressed interest in pricing. Send the pricing page link and offer a 15-min walkthrough."

  BAD: "They want a meeting"
  GOOD: "Patrick wants to meet Thursday. Generate a Calendly link for Thursday 2-4 PM."

═══════════════════════════════════════
OUTPUT FORMAT (strict JSON)
═══════════════════════════════════════
{
  "intent": "string",
  "confidence": float,
  "sentiment": "positive|neutral|negative",
  "key_points": ["extracted key info"],
  "suggested_action": "specific actionable recommendation",
  "campaign_action": "continue|pause|stop",
  "urgency": "high|normal|low"
}
"""


# ---------------------------------------------------------------------------
# DeepReplyAgent
# ---------------------------------------------------------------------------

class DeepReplyAgent:
    """
    Classifies incoming email replies and recommends next actions.

    Feeds the classification back into Mem0 for the learning loop:
    successful intents improve future outreach style.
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
            f"📩 DeepReplyAgent initialized (Anthropic primary) "
            f"with fallbacks: {self._candidate_models}"
        )

    async def classify_reply(
        self,
        prospect_name: str,
        reply_snippet: str,
        original_subject: Optional[str] = None,
        original_body: Optional[str] = None,
    ) -> ReplyClassification:
        """
        Classify an incoming email reply.

        Parameters
        ----------
        prospect_name : str
            Name of the person who replied.
        reply_snippet : str
            The text of their reply.
        original_subject : str, optional
            Subject line of the original outreach email.
        original_body : str, optional
            Body of the original outreach email (for context).
        """
        observer = AgentObserver(agent_name="DeepReplyAgent")

        user_prompt = self._build_prompt(
            prospect_name, reply_snippet, original_subject, original_body
        )

        observer.on_event({"event": "agent_started", "agent_name": "deep_reply"})

        last_error = None
        result_content = None

        for model_name in self._candidate_models:
            try:
                logger.info(f"📩 Reply classifier attempting: {model_name}")
                observer.on_event({
                    "event": "tool_call",
                    "tool_name": f"llm_reply_{model_name.split(':')[0]}",
                })

                agent = create_deep_agent(
                    model=model_name,
                    instructions=REPLY_SYSTEM_PROMPT,
                    output_type=ReplyClassification,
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
                result = await agent.run(user_prompt, deps=deps)
                result_content = result.output
                logger.info(
                    f"✨ Reply classified: intent={result_content.intent}, "
                    f"confidence={result_content.confidence}"
                )
                break

            except Exception as e:
                logger.warning(f"⚠️ Reply model {model_name} failed: {e}")
                last_error = e

                if model_name != self._candidate_models[-1]:
                    logger.warning(f"🔄 Trying next model in fallback sequence...")
                    continue
                else:
                    logger.error(f"❌ Reply classifier critical failure on last model {model_name}: {e}")
                    break # Go to safe default

        if not isinstance(result_content, ReplyClassification):
            logger.warning("All reply models failed. Using safe default.")
            result_content = ReplyClassification(
                intent="other",
                confidence=0.3,
                sentiment="neutral",
                key_points=["Could not classify reply — please review manually"],
                suggested_action=f"{prospect_name} replied. Please review the email manually.",
                campaign_action="pause",
                urgency="normal",
            )

        observer.finish(result=result_content.model_dump())
        observer.log_summary()

        return result_content

    async def classify_and_learn(
        self,
        user_id: str,
        prospect_email: str,
        prospect_name: str,
        reply_snippet: str,
        original_subject: Optional[str] = None,
        original_body: Optional[str] = None,
    ) -> ReplyClassification:
        """
        Classify the reply AND update Mem0 with the outcome.

        This is the Learning Loop: each reply teaches the system what
        outreach style works and what doesn't.
        """
        classification = await self.classify_reply(
            prospect_name=prospect_name,
            reply_snippet=reply_snippet,
            original_subject=original_subject,
            original_body=original_body,
        )

        # --- Learning Loop: Feed back into Mem0 ---
        try:
            from app.services.email_outreach_service import Mem0, EpisodicMemory

            # 1. Log the reply as an episodic event
            Mem0.log_episodic_event(
                user_id=user_id,
                prospect_email=prospect_email,
                action="received_reply",
                context_data={
                    "intent": classification.intent,
                    "confidence": classification.confidence,
                    "sentiment": classification.sentiment,
                    "key_points": classification.key_points,
                },
            )

            # 2. Update relationship state
            intent_to_state = {
                "interested": "Warm — interested",
                "meeting_request": "Hot — meeting requested",
                "pricing_question": "Warm — pricing inquiry",
                "needs_info": "Warm — needs info",
                "objection": "Lukewarm — has objections",
                "not_interested": "Cold — declined",
                "unsubscribe": "Dead — unsubscribed",
                "auto_reply": "Unknown — auto-reply",
            }
            new_state = intent_to_state.get(classification.intent, "Unknown")

            # Determine kanban stage from intent
            intent_to_kanban = {
                "interested": "Engaged",
                "meeting_request": "Meeting",
                "pricing_question": "Engaged",
                "needs_info": "Engaged",
                "objection": "Engaged",
                "not_interested": "Lost",
                "unsubscribe": "Lost",
            }
            kanban_stage = intent_to_kanban.get(classification.intent)

            Mem0.update_relationship_state(
                user_id=user_id,
                prospect_email=prospect_email,
                state=new_state,
                next_action=classification.suggested_action,
                kanban_stage=kanban_stage,
            )

            # === PHASE 2: AUTO-TRIGGER MEETING SCHEDULER ===
            if classification.intent in ("interested", "meeting_request"):
                try:
                    from app.services.meeting_scheduler import handle_positive_reply
                    import asyncio
                    # Get company info from semantic memory
                    from app.db.database import get_db_connection
                    conn = get_db_connection()
                    mem_row = conn.execute(
                        "SELECT company_name, person_name FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?",
                        (user_id, prospect_email)
                    ).fetchone()
                    conn.close()
                    
                    company = dict(mem_row).get("company_name", "Unknown") if mem_row else "Unknown"
                    
                    meeting_result = await handle_positive_reply(
                        user_id=user_id,
                        prospect_email=prospect_email,
                        prospect_name=prospect_name,
                        company_name=company,
                        reply_snippet=reply_snippet,
                        intent=classification.intent
                    )
                    logger.info(f"🤝 Meeting auto-proposed for {prospect_name}: {meeting_result.get('draft_id', 'N/A')}")
                except Exception as meet_err:
                    logger.warning(f"Auto-meeting proposal failed: {meet_err}")

            # 3. Store a lesson for future campaigns
            if classification.sentiment == "positive":
                EpisodicMemory.learn_from_approval(
                    user_id=user_id,
                    draft_id="reply_learning",  # Special marker
                    was_edited=False,
                )
            elif classification.intent in ("not_interested", "unsubscribe"):
                EpisodicMemory.learn_from_rejection(
                    user_id=user_id,
                    draft_id="reply_learning",
                    feedback=f"Prospect {prospect_name} replied with intent '{classification.intent}'. "
                             f"Key points: {', '.join(classification.key_points)}",
                )

            logger.info(
                f"🧠 Learning loop complete: {prospect_name} → "
                f"{classification.intent} → state={new_state}"
            )

        except Exception as e:
            logger.error(f"Failed to update Mem0 from reply: {e}")

        return classification

    @staticmethod
    def _build_prompt(
        prospect_name: str,
        reply_snippet: str,
        original_subject: Optional[str],
        original_body: Optional[str],
    ) -> str:
        parts = [
            f"PROSPECT NAME: {prospect_name}",
            f"\nEMAIL REPLY:\n\"{reply_snippet}\"",
        ]
        if original_subject:
            parts.append(f"\nORIGINAL OUTREACH SUBJECT: {original_subject}")
        if original_body:
            # Truncate to save tokens
            body_preview = original_body[:500]
            parts.append(f"\nORIGINAL OUTREACH BODY (excerpt):\n{body_preview}")

        parts.append("\nClassify this reply and recommend next action as strict JSON.")
        return "\n".join(parts)


# Expose a singleton
deep_reply_agent = DeepReplyAgent()
