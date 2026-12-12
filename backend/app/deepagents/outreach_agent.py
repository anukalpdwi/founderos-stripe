"""
DeepOutreachAgent — AI SDR Supervisor (Phase 4)

This is the SINGLE entry point that Jarvis calls for all outreach tasks.
It wraps the budget-optimized LangGraph pipeline (outreach_graph_v2) and
manages the interaction with the ApprovalQueue and Mem0.

Architecture:
    Jarvis → DeepOutreachAgent.run() → outreach_graph_v2 pipeline
                                         │
                                    ┌────┴────┐
                                    │Research  │ (Signal Extraction)
                                    ├─────────┤
                                    │Writer   │ (Personalized + Drip)
                                    ├─────────┤
                                    │Critic   │ (Quality + Spam + Firewall)
                                    └────┬────┘
                                         │
                                    ApprovalQueue + Mem0

Activated via USE_DEEPAGENTS_OUTREACH feature flag.
"""

import json
import logging
from typing import Optional, Dict, Any, List

from app.deepagents.translator import AgentObserver

logger = logging.getLogger("deepagents.outreach")


class DeepOutreachAgent:
    """
    High-level Outreach Supervisor.

    Manages:
    - Pipeline execution (graph_v2)
    - Draft persistence (ApprovalQueue)
    - Follow-up scheduling
    - Multi-prospect batch processing
    """

    def __init__(self):
        logger.info("🚀 DeepOutreachAgent (AI SDR Supervisor) initialized")

    async def run(
        self,
        user_id: str,
        company_name: str,
        person_name: str,
        role: str,
        campaign_goal: str,
        tone: str = "professional",
        additional_context: str = "",
        episodic_memory: str = "",
        recipient_email: str = "",
    ) -> Dict[str, Any]:
        """
        Execute the full AI SDR pipeline for a single prospect.

        Returns a dict with the draft, critique, follow-ups, signals, and channel.
        """
        observer = AgentObserver(agent_name="DeepOutreachAgent")
        observer.on_event({"event": "agent_started", "agent_name": "deep_outreach"})

        try:
            from app.agents.outreach_graph_v2 import run_outreach_pipeline_v2

            result = await run_outreach_pipeline_v2(
                user_id=user_id,
                company_name=company_name,
                person_name=person_name,
                role=role,
                campaign_goal=campaign_goal,
                tone=tone,
                additional_context=additional_context,
                episodic_memory=episodic_memory,
                recipient_email=recipient_email,
            )

            observer.on_event({
                "event": "agent_completed",
                "agent_name": "deep_outreach",
                "verdict": result.get("final_verdict"),
            })
            observer.finish(result={"verdict": result.get("final_verdict")})
            observer.log_summary()

            return result

        except Exception as e:
            logger.error(f"DeepOutreachAgent pipeline failed: {e}")
            observer.finish(error=str(e))
            observer.log_summary()
            raise

    async def run_batch(
        self,
        user_id: str,
        prospects: List[Dict[str, Any]],
        episodic_memory: str = "",
        additional_context: str = "",
    ) -> List[Dict[str, Any]]:
        """
        Process a batch of prospects sequentially to avoid rate limits.

        Parameters
        ----------
        prospects : list of dict
            Each dict should have: company_name, person_name, role,
            campaign_goal, recipient_email (optional).
        """
        import asyncio

        results = []
        for i, prospect in enumerate(prospects):
            try:
                logger.info(
                    f"📬 Processing prospect {i+1}/{len(prospects)}: "
                    f"{prospect.get('person_name', 'Unknown')}"
                )

                result = await self.run(
                    user_id=user_id,
                    company_name=prospect.get("company_name", "Unknown"),
                    person_name=prospect.get("person_name", "the prospect"),
                    role=prospect.get("role", "Decision Maker"),
                    campaign_goal=prospect.get("campaign_goal", "Book a meeting"),
                    tone=prospect.get("tone", "professional"),
                    additional_context=additional_context,
                    episodic_memory=episodic_memory,
                    recipient_email=prospect.get("recipient_email", ""),
                )
                results.append(result)

                # Stagger between prospects to avoid rate limits
                if i < len(prospects) - 1:
                    await asyncio.sleep(2)

            except Exception as e:
                logger.error(
                    f"Failed to process prospect {prospect.get('person_name')}: {e}"
                )
                results.append({
                    "error": str(e),
                    "person_name": prospect.get("person_name"),
                    "final_verdict": "error",
                })

        return results

    def format_sdr_plan(self, result: Dict[str, Any], prospect_name: str) -> str:
        """
        Format the pipeline result into a user-friendly Strategic SDR Plan.

        This is used by Jarvis to present the plan in the chat UI.
        """
        draft = result.get("email_draft", {})
        critique = result.get("critique", {})
        signals = result.get("signals", {})
        strategy = result.get("engagement_strategy", {})
        channel = result.get("channel", "email")
        followups = result.get("followups", [])
        verdict = result.get("final_verdict", "unknown")

        # Verdict emoji
        if verdict == "pass":
            verdict_display = "✅ Passed"
        elif verdict == "escalated":
            verdict_display = "⚠️ Escalated"
        else:
            verdict_display = "🔄 " + verdict

        # Signals display
        signals_display = ""
        if signals:
            signals_list = []
            for sig_type, sig_value in signals.items():
                label = sig_type.replace("_", " ").title()
                signals_list.append(f"  • **{label}**: {sig_value[:80]}...")
            signals_display = "\n".join(signals_list)
        else:
            signals_display = "  • No specific signals detected"

        # Strategy display
        strategy_display = ""
        if strategy and strategy.get("chosen_strategy"):
            goal_label = strategy.get("primary_goal", "unknown").replace("_", " ").title()
            strategy_display = f"""
**🎯 Engagement Strategy**
  • **Goal:** {goal_label}
  • **Persuasion Angle:** {strategy.get('chosen_strategy', 'N/A')}
  • **Rationale:** {strategy.get('strategy_rationale', 'N/A')}
  • **Evidence Used:** {', '.join(strategy.get('evidence_to_use', [])[:3]) or 'N/A'}
  • **Avoiding:** {', '.join(strategy.get('what_to_avoid', [])[:3]) or 'N/A'}
"""

        # Score display
        overall = critique.get("overall_score", "?")
        spam = critique.get("safety", {}).get("spam_score", "?")
        alignment = critique.get("strategy_alignment_score", "?")

        # Channel display
        channel_emoji = {"email": "📧", "linkedin": "🔗", "multi-channel": "📧🔗"}
        channel_display = f"{channel_emoji.get(channel, '📧')} {channel.replace('-', ' ').title()}"

        # Follow-up display
        followup_lines = []
        for fu in followups:
            followup_lines.append(f"  • **Day {fu.get('day', '?')}**: {fu.get('subject', 'N/A')}")

        email_to = "(no email on file)" if not draft.get("recipient_email") else draft.get("recipient_email", "")

        plan = f"""📬 **Strategic SDR Plan for {prospect_name}** {verdict_display}

**🔍 Intelligence Signals**
{signals_display}
{strategy_display}
**📧 Primary Outreach** ({channel_display})
**To:** {email_to}
**Subject:** {draft.get('subject', 'N/A')}

{draft.get('body', '')}

**📊 Quality Score:** {overall}/10 | **Strategy Alignment:** {alignment}/10 | **Spam Risk:** {spam}
"""

        if followup_lines:
            plan += f"""
**📅 Follow-Up Sequence**
{chr(10).join(followup_lines)}
"""

        return plan


# Singleton
deep_outreach_agent = DeepOutreachAgent()
