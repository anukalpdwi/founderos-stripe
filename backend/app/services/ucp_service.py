"""
User Context Protocol (UCP) Service
Centralized personalization engine for FounderOS-AI.
Manages Static Context, Dynamic Context, and Memory Integration per user.
"""

import logging
from typing import Dict, Any, List, Optional
from datetime import datetime

from app.services.memory_service import (
    get_high_confidence_memories,
    get_recent_interactions,
    build_personalization_context as build_memory_context,
    MemoryType
)
from app.services.toon_util import to_toon

logger = logging.getLogger("ucp_service")

class UCPService:
    """
    The brain of personalization.
    Ensures agents understand the "who", "what", and "why" for every user.
    """

    @staticmethod
    def get_user_context(user_id: str, conversation_id: Optional[str] = None) -> str:
        """
        Assemble the full UCP context using ContextEngine and PromptComposer.
        Falls back to legacy format if an error occurs.
        """
        try:
            from app.intelligence.context_engine import ContextEngine
            from app.intelligence.prompt_composer import PromptComposer
            from app.intelligence.prompt_templates import PromptTemplate
            from app.intelligence.model_router import ModelRouterService
            
            # 1. Build the ExecutionContext using the ContextEngine
            context = ContextEngine.build_context(user_id)
            
            # 2. Select model dynamically based on preferences
            selection = ModelRouterService.select_model(
                task="general",
                preferred_model=context.preferences.preferred_model,
                temperature=context.preferences.temperature,
                reasoning_level=context.preferences.reasoning_level
            )
            
            # 3. Create a wrapper prompt template
            template = PromptTemplate(
                id="ucp_context",
                version="1.0.0",
                purpose="System UCP injection prompt wrapper",
                template="CRITICAL: Act as a representative of this specific user. Use the context above to prioritize their goals and constraints."
            )
            
            # 4. Compose the formatted string
            prompt = PromptComposer.compose(
                provider=selection.provider,
                model=selection.model_id,
                context=context,
                template=template
            )
            return prompt
        except Exception as e:
            logger.warning(f"Failed to assemble context via ContextEngine: {e}. Falling back to legacy assembly.")
            
        sections = []
        sections.append("=" * 60)
        sections.append("USER CONTEXT PROTOCOL (UCP) - ACTIVE PERSONALIZATION")
        sections.append("=" * 60)

        # 1. STATIC CONTEXT (Who the user is)
        static_context = UCPService._get_static_context(user_id)
        if static_context:
            sections.append("\n👤 STATIC CONTEXT (Long-term Identity):")
            sections.append(static_context)

        # 2. DYNAMIC CONTEXT (Current status & Recent actions)
        dynamic_context = UCPService._get_dynamic_context(user_id, conversation_id)
        if dynamic_context:
            sections.append("\n📈 DYNAMIC CONTEXT (Real-time Signals):")
            sections.append(dynamic_context)

        # 3. COMPANY DNA (Business Identity)
        company_dna = UCPService._get_company_dna(user_id)
        if company_dna:
            sections.append("\n🏢 COMPANY DNA (Business Identity):")
            sections.append(company_dna)

        # 4. MEMORY BRIDGE (Cross-session learnings)
        memory_bridge = UCPService._get_memory_bridge(user_id)
        if memory_bridge:
            sections.append("\n🧠 MEMORY INTEGRATION (Averaged Learnings):")
            sections.append(memory_bridge)

        # 5. PROACTIVE SIGNALS (What's happening right now)
        proactive_ctx = UCPService._get_proactive_context(user_id)
        if proactive_ctx:
            sections.append("\n🔔 LIVE SIGNALS (Proactive Intelligence):")
            sections.append(proactive_ctx)

        sections.append("\n" + "=" * 60)
        sections.append("CRITICAL: Act as a representative of this specific user.")
        sections.append("Use the context above to prioritize their goals and constraints.")
        sections.append("=" * 60)

        return "\n".join(sections)

    @staticmethod
    def _get_static_context(user_id: str) -> str:
        """Get long-term data like name, role, bio, and fixed preferences."""
        try:
            # We leverage memory_service's high-confidence memories which include onboarding data
            memories = get_high_confidence_memories(user_id, min_confidence=0.8)
            if not memories or MemoryType.CONTEXT not in memories:
                return ""
            
            ctx = memories[MemoryType.CONTEXT]
            lines = []
            if "name" in ctx: lines.append(f"  • Name: {ctx['name']['value']}")
            if "bio" in ctx: lines.append(f"  • Bio: {ctx['bio']['value']}")
            if "expertise" in ctx: lines.append(f"  • Expertise: {ctx['expertise']['value']}")
            if "background" in ctx: lines.append(f"  • Background: {ctx['background']['value']}")
            
            # --- NEW: BUSINESS GOALS & PAIN POINTS ---
            if "business_goals" in ctx: lines.append(f"  • Business Goals: {ctx['business_goals']['value']}")
            if "pain_points" in ctx: lines.append(f"  • Current Pain Points: {ctx['pain_points']['value']}")
            if "team_structure" in ctx: lines.append(f"  • Team: {ctx['team_structure']['value']}")
            
            # Preferences that are essentially static
            if MemoryType.PREFERENCE in memories:
                prefs = memories[MemoryType.PREFERENCE]
                if "content_style" in prefs: lines.append(f"  • Preferred Style: {prefs['content_style']['value']}")
                if "preferred_tone" in prefs: lines.append(f"  • Core Tone: {prefs['preferred_tone']['value']}")

            return "\n".join(lines)
        except Exception as e:
            logger.error(f"Error fetching static context for {user_id}: {e}")
            return ""

    @staticmethod
    def _get_dynamic_context(user_id: str, conversation_id: Optional[str] = None) -> str:
        """Get real-time data like current projects, recent interactions, and session status."""
        try:
            lines = []
            
            # 1. Current Projects (From context memories, but often updated)
            memories = get_high_confidence_memories(user_id, min_confidence=0.5)
            if MemoryType.CONTEXT in memories:
                ctx = memories[MemoryType.CONTEXT]
                if "current_projects" in ctx:
                    lines.append(f"  • Active Projects: {ctx['current_projects']['value']}")

            # 2. Recent Interactions (What were they just doing?)
            interactions = get_recent_interactions(user_id, limit=3)
            if interactions:
                lines.append("  • Recent Actions:")
                for inter in interactions:
                    timestamp = inter.get("created_at", "")
                    if isinstance(timestamp, datetime):
                        timestamp = timestamp.strftime("%H:%M")
                    lines.append(f"    - [{timestamp}] {inter.get('interaction_type')}: {inter.get('feedback') or 'Completed'}")

            # 3. Session specific context could be added here if passed via conversation_id
            
            return "\n".join(lines)
        except Exception as e:
            logger.error(f"Error fetching dynamic context for {user_id}: {e}")
            return ""

    @staticmethod
    def _get_company_dna(user_id: str) -> str:
        """Get the founder's company identity: pitch, values, ICP, milestones."""
        try:
            memories = get_high_confidence_memories(user_id, min_confidence=0.5)
            if not memories or MemoryType.CONTEXT not in memories:
                return ""

            ctx = memories[MemoryType.CONTEXT]
            lines = []
            if "company_pitch" in ctx:
                lines.append(f"  • Elevator Pitch: {ctx['company_pitch']['value']}")
            if "company_values" in ctx:
                lines.append(f"  • Core Values: {ctx['company_values']['value']}")
            if "ideal_customer" in ctx:
                lines.append(f"  • Ideal Customer Profile (ICP): {ctx['ideal_customer']['value']}")
            if "current_milestone" in ctx:
                lines.append(f"  • Current Milestone: {ctx['current_milestone']['value']}")
            if "revenue_stage" in ctx:
                lines.append(f"  • Revenue Stage: {ctx['revenue_stage']['value']}")
            if "competitive_edge" in ctx:
                lines.append(f"  • Competitive Edge: {ctx['competitive_edge']['value']}")

            return "\n".join(lines)
        except Exception as e:
            logger.error(f"Error fetching company DNA for {user_id}: {e}")
            return ""

    @staticmethod
    def _get_memory_bridge(user_id: str) -> str:
        """Bridge to long-term memory: behavioral patterns and style nuances."""
        try:
            memory_ctx = build_memory_context(user_id)
            lines = memory_ctx.split("\n")
            filtered_lines = [l for l in lines if "=" not in l and "AI'S LEARNINGS" not in l]
            return "\n".join(filtered_lines).strip()
        except Exception as e:
            logger.error(f"Error fetching memory bridge for {user_id}: {e}")
            return ""

    @staticmethod
    def _get_proactive_context(user_id: str) -> str:
        """Inject latest proactive signals so agents are aware of live events."""
        try:
            from app.services.proactive_engine import ProactiveEngine
            brief = ProactiveEngine.get_latest_brief(user_id)
            if not brief:
                return ""

            brief_data = brief.get("brief", {})
            signals = brief_data.get("signals", [])
            if not signals:
                return ""

            return to_toon(signals[:5], "live_signals")
        except Exception as e:
            logger.error(f"Error fetching proactive context for {user_id}: {e}")
            return ""
