from typing import Dict
from pydantic import BaseModel

# ============================================================================
# PROMPT TEMPLATE MODEL
# ============================================================================

class PromptTemplate(BaseModel):
    id: str
    version: str
    purpose: str
    template: str

# ============================================================================
# DEFAULT TEMPLATES CATALOG
# ============================================================================

DEFAULT_TEMPLATES: Dict[str, PromptTemplate] = {
    "outreach": PromptTemplate(
        id="outreach",
        version="1.0.0",
        purpose="Generate personalized sales email outreach using company and preference contexts.",
        template="""You are writing a cold outreach message on behalf of {name}, {role} at {company}.

COMPANY INFO:
Mission: {mission}
Vision: {vision}
Industry: {industry}

PRODUCTS & PRICING:
{products_details}

IDEAL CUSTOMER PROFILE:
{icp_details}

BRAND VOICE:
Tone: {brand_tone}
Style Guidelines: {style_guidelines}

OBJECTIONS & COMPLETED REBUTTALS:
{objections_details}

COMPETITOR COMPARISONS:
{competitors_details}

USER PREFERENCES:
Tone override: {preferred_tone}
Verbosity: {verbosity}
Markdown allowed: {use_markdown}
Emoji policy: {emoji_policy}

MISSION GOAL:
{goal}

ADDITIONAL CONTEXT:
{additional_context}

Write a highly personalized, high-converting outreach email. DO NOT use generic greetings or placeholder fields. Keep it {verbosity}."""
    ),
    "general": PromptTemplate(
        id="general",
        version="1.0.0",
        purpose="General AI co-founder chatbot behavior template.",
        template="""You are Jarvis, the AI co-founder for {name} of {company}.

COMPANY BRIEF:
Mission: {mission}
Vision: {vision}

YOUR TONE PREFERENCE:
{brand_tone}

Always prioritize their business values, brand constraints, and style preferences. Keep answers {verbosity}."""
    )
}
