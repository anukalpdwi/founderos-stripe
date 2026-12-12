"""
Prompt Composer — Provider-Aware Prompt Formatting

The caller passes an ExecutionContext + PromptTemplate + ModelSelection.
The Prompt Composer internally determines the right format (Markdown, XML, JSON)
based on the model provider. Capabilities never touch prompt formatting.
"""

import json
import logging
from typing import Optional

from app.intelligence.context_engine import ExecutionContext
from app.intelligence.prompt_templates import PromptTemplate

logger = logging.getLogger("prompt_composer")

# ============================================================================
# PROVIDER FORMAT MAPPING
# ============================================================================

PROVIDER_FORMAT = {
    "google": "markdown",
    "anthropic": "xml",
    "openai": "json",
    "groq": "markdown",
    "huggingface": "markdown",
}

# ============================================================================
# PROMPT COMPOSER
# ============================================================================

class PromptComposer:
    """
    Converts an ExecutionContext + PromptTemplate into a model-ready prompt string.
    The composer is provider-aware: it formats differently for Gemini vs Claude vs OpenAI.
    """

    @staticmethod
    def compose(
        provider: str,
        model: str,
        context: ExecutionContext,
        template: PromptTemplate
    ) -> str:
        """
        Main entry point. Routes to the correct formatter based on provider.
        """
        fmt = PROVIDER_FORMAT.get(provider, "markdown")

        if fmt == "xml":
            return PromptComposer._compose_xml(context, template)
        elif fmt == "json":
            return PromptComposer._compose_json(context, template)
        else:
            return PromptComposer._compose_markdown(context, template)

    # ----- Markdown (Google/Gemini, Groq, HuggingFace) -----

    @staticmethod
    def _compose_markdown(context: ExecutionContext, template: PromptTemplate) -> str:
        sections = []

        # Company Profile
        profile = context.company_profile
        sections.append(f"# Company: {profile.name}")
        if profile.mission:
            sections.append(f"**Mission:** {profile.mission}")
        if profile.vision:
            sections.append(f"**Vision:** {profile.vision}")
        if profile.industry:
            sections.append(f"**Industry:** {profile.industry}")

        # Products
        if context.products:
            sections.append("\n## Products")
            for p in context.products:
                sections.append(f"- **{p.name}**: {p.description} (Pricing: {p.pricing})")

        # ICPs
        if context.icps:
            sections.append("\n## Ideal Customer Profiles")
            for icp in context.icps:
                sections.append(f"- Target: {icp.target_audience}, Size: {icp.company_size}")
                if icp.pain_points:
                    sections.append(f"  Pain Points: {', '.join(icp.pain_points)}")

        # Brand Voice
        bv = context.brand_voice
        sections.append(f"\n## Brand Voice\nTone: {bv.tone}")
        if bv.style_guidelines:
            sections.append(f"Guidelines: {', '.join(bv.style_guidelines)}")

        # Objections
        if context.objections:
            sections.append("\n## Known Objections & Rebuttals")
            for obj in context.objections:
                sections.append(f"- **{obj.objection}** → {obj.response}")

        # Competitors
        if context.competitors:
            sections.append("\n## Competitor Comparisons")
            for comp in context.competitors:
                sections.append(f"- **{comp.competitor_name}**: Advantages: {', '.join(comp.our_advantages)}")

        # Preferences
        prefs = context.preferences
        sections.append(f"\n## Execution Preferences\nTone: {prefs.tone} | Verbosity: {prefs.verbosity} | Markdown: {prefs.use_markdown}")

        # Mission
        if context.mission:
            sections.append(f"\n## Current Mission\n{json.dumps(context.mission, indent=2)}")

        # Template instruction
        sections.append(f"\n---\n## Instructions\n{template.template}")

        prompt = "\n".join(sections)
        logger.debug(f"📝 Composed Markdown prompt ({len(prompt)} chars) for template '{template.id}' v{template.version}")
        return prompt

    # ----- XML (Anthropic/Claude) -----

    @staticmethod
    def _compose_xml(context: ExecutionContext, template: PromptTemplate) -> str:
        parts = ['<context>']

        # Company
        profile = context.company_profile
        parts.append(f'  <company name="{profile.name}">')
        parts.append(f'    <mission>{profile.mission}</mission>')
        parts.append(f'    <vision>{profile.vision}</vision>')
        parts.append(f'    <industry>{profile.industry}</industry>')
        parts.append('  </company>')

        # Products
        if context.products:
            parts.append('  <products>')
            for p in context.products:
                parts.append(f'    <product name="{p.name}" pricing="{p.pricing}">{p.description}</product>')
            parts.append('  </products>')

        # ICPs
        if context.icps:
            parts.append('  <icps>')
            for icp in context.icps:
                parts.append(f'    <icp target="{icp.target_audience}" size="{icp.company_size}" />')
            parts.append('  </icps>')

        # Brand Voice
        bv = context.brand_voice
        parts.append(f'  <brand_voice tone="{bv.tone}">')
        for guideline in bv.style_guidelines:
            parts.append(f'    <guideline>{guideline}</guideline>')
        parts.append('  </brand_voice>')

        # Objections
        if context.objections:
            parts.append('  <objections>')
            for obj in context.objections:
                parts.append(f'    <objection challenge="{obj.objection}">{obj.response}</objection>')
            parts.append('  </objections>')

        # Competitors
        if context.competitors:
            parts.append('  <competitors>')
            for comp in context.competitors:
                parts.append(f'    <competitor name="{comp.competitor_name}" advantages="{", ".join(comp.our_advantages)}" />')
            parts.append('  </competitors>')

        # Preferences
        prefs = context.preferences
        parts.append(f'  <preferences tone="{prefs.tone}" verbosity="{prefs.verbosity}" markdown="{prefs.use_markdown}" />')

        # Mission
        if context.mission:
            parts.append(f'  <mission>{json.dumps(context.mission)}</mission>')

        parts.append('</context>')
        parts.append(f'\n<instructions template_id="{template.id}" version="{template.version}">')
        parts.append(f'  {template.template}')
        parts.append('</instructions>')

        prompt = "\n".join(parts)
        logger.debug(f"📝 Composed XML prompt ({len(prompt)} chars) for template '{template.id}' v{template.version}")
        return prompt

    # ----- JSON (OpenAI Tool Schema) -----

    @staticmethod
    def _compose_json(context: ExecutionContext, template: PromptTemplate) -> str:
        payload = {
            "context": {
                "company": context.company_profile.model_dump(),
                "products": [p.model_dump() for p in context.products],
                "icps": [i.model_dump() for i in context.icps],
                "brand_voice": context.brand_voice.model_dump(),
                "objections": [o.model_dump() for o in context.objections],
                "competitors": [c.model_dump() for c in context.competitors],
                "preferences": context.preferences.model_dump(),
                "mission": context.mission,
            },
            "instructions": {
                "template_id": template.id,
                "version": template.version,
                "purpose": template.purpose,
                "prompt": template.template,
            }
        }
        prompt = json.dumps(payload, indent=2)
        logger.debug(f"📝 Composed JSON prompt ({len(prompt)} chars) for template '{template.id}' v{template.version}")
        return prompt
