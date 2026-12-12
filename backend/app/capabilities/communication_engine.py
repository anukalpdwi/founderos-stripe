"""
Communication Engine — Coordinates Brief -> Write -> Critic -> Fix -> Humanize
"""
import logging
import json
from typing import Dict, Any, Optional

from app.capabilities.base import BaseCapability
from app.core.task_context import TaskContext, CommunicationBrief, CommunicationPlan
from app.agents.outreach_writer_agent import OutreachWriterAgent
from app.agents.critic_agent import CriticAgent
from app.services.humanizer import HumanizerService

logger = logging.getLogger("founderos.communication_engine")


class CommunicationEngine(BaseCapability):
    """
    Executes the 'Communication' capability.
    Coordinates the Brief -> Write -> Critic -> Fix -> Humanize pipeline.
    """

    def __init__(self):
        self.writer = OutreachWriterAgent()
        self.critic = CriticAgent()
        self.humanizer = HumanizerService()

    async def execute(self, context: TaskContext) -> Dict[str, Any]:
        """
        Runs the full communication pipeline.
        """
        logger.info(f"🚀 Starting Communication Engine for Context {context.id[:8]}")

        # 1. Transform TaskContext into CommunicationBrief
        brief = self._build_brief(context)
        prospect_research = context.kwargs.get("prospect_research", {})

        # 2. Write Draft
        logger.info("✍️ Engine -> Writer")
        draft = await self.writer.write_email(
            prospect_research=prospect_research,
            campaign_goal=brief.goal,
            tone=brief.writing_style.get("tone", "professional")
        )

        # 3. Critic checks Draft
        logger.info("🔍 Engine -> Critic")
        critique = await self.critic.evaluate(
            prospect_research=prospect_research,
            email_subject=draft.subject,
            email_body=draft.body,
            requested_tone=brief.writing_style.get("tone", "professional")
        )

        # 4. Fix Loop (if needed)
        fix_iterations = 0
        MAX_FIXES = 2
        while critique.verdict == "fail" and fix_iterations < MAX_FIXES:
            logger.info(f"🔧 Engine -> Fix Loop (Iteration {fix_iterations + 1})")
            draft = await self.writer.write_email(
                prospect_research=prospect_research,
                campaign_goal=brief.goal,
                tone=brief.writing_style.get("tone", "professional"),
                critic_feedback=critique.feedback
            )
            critique = await self.critic.evaluate(
                prospect_research=prospect_research,
                email_subject=draft.subject,
                email_body=draft.body,
                requested_tone=brief.writing_style.get("tone", "professional")
            )
            fix_iterations += 1

        # 5. Humanize
        logger.info("👤 Engine -> Humanizer")
        
        # Check if the critic complained about tone specifically
        needs_humanizer_stage2 = any("tone" in issue.type.lower() for issue in critique.issues)
        
        humanized_body = await self.humanizer.humanize(draft.body, stage2=needs_humanizer_stage2)
        humanized_subject = await self.humanizer.humanize(draft.subject)

        # 6. Build final CommunicationPlan
        plan = CommunicationPlan(
            primary_message=f"Subject: {humanized_subject}\n\n{humanized_body}",
            backup_message=f"Subject: {draft.subject}\n\n{draft.body}",
            success_probability="High" if critique.verdict == "pass" else "Medium",
            biggest_risk=critique.issues[0].detail if critique.issues else "None",
            critique_json=critique.model_dump() if hasattr(critique, 'model_dump') else critique
        )

        logger.info("✅ Communication Engine finished.")
        return plan.model_dump()
        
    def _build_brief(self, context: TaskContext) -> CommunicationBrief:
        """
        Converts the rich TaskContext into a strict CommunicationBrief.
        """
        recipient = {}
        goal = context.kwargs.get("goal", "Send an engaging message")
        
        if hasattr(context, "prospect_name"):
            recipient["name"] = getattr(context, "prospect_name", "")
            recipient["company"] = getattr(context, "prospect_company", "")
            recipient["role"] = getattr(context, "prospect_role", "")
            goal = getattr(context, "campaign_strategy", goal)
            
        policies = []
        if hasattr(context, "dynamic_brain") and hasattr(context.dynamic_brain, "policies"):
            policies = context.dynamic_brain.policies
            
        return CommunicationBrief(
            goal=goal,
            recipient=recipient,
            writing_style=context.founder_preferences,
            policies=policies
        )
