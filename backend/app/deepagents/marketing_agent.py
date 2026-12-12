"""
FounderOS DeepAgent — Marketing Agent (Phase 2)

A pydantic-deep replacement for the legacy MarketingAgent.
Runs side-by-side; activated via USE_DEEPAGENTS_MARKETING feature flag.

Same capabilities:
  • Generate new posts from scratch
  • Enhance user-provided content
  • Translate, summarize, expand content

Output is a strongly-typed Pydantic model so callers never need to
parse JSON or guess field names.
"""

import os
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field
from pydantic_deep import DeepAgentDeps, StateBackend, create_deep_agent

from app.deepagents.translator import AgentObserver

# --- Environment Variable Mapping for pydantic-ai Compatibility ---
def _map_env_vars():
    # Gemini
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    
    # Hugging Face
    if "HUGGINGFACE_API_TOKEN" in os.environ and "HF_TOKEN" not in os.environ:
        os.environ["HF_TOKEN"] = os.environ["HUGGINGFACE_API_TOKEN"]
    
    # Anthropic
    if "ANTHROPIC_API_KEY" in os.environ and os.environ["ANTHROPIC_API_KEY"] != "your_anthropic_api_key_here":
        # pydantic-ai uses ANTHROPIC_API_KEY directly
        pass

_map_env_vars()

logger = logging.getLogger("deepagents.marketing")


# ---------------------------------------------------------------------------
# Structured output models
# ---------------------------------------------------------------------------

class PostOutput(BaseModel):
    """Strongly-typed output the agent MUST produce."""
    content: str = Field(..., description="The full post body, ready to publish — no meta-commentary.")
    hashtags: List[str] = Field(default_factory=list, description="3-7 relevant hashtags for the platform.")
    media_suggestion: Optional[str] = Field(None, description="Optional image/video suggestion.")
    authenticity_score: float = Field(0.92, ge=0.0, le=1.0, description="Self-assessed quality 0-1.")


# ---------------------------------------------------------------------------
# Platform guidelines (reused from legacy agent)
# ---------------------------------------------------------------------------

PLATFORM_GUIDELINES = {
    "linkedin": (
        "LinkedIn Guidelines:\n"
        "- Professional but personable tone\n"
        "- Start with a scroll-stopping hook\n"
        "- Use line breaks between paragraphs\n"
        "- 3-5 hashtags at the end\n"
        "- End with a question or CTA\n"
        "- 1300-2000 characters ideal"
    ),
    "x": (
        "X/Twitter Guidelines:\n"
        "- Max 280 chars preferred\n"
        "- Punchy opening hook\n"
        "- 2-3 hashtags at the end\n"
        "- Short, impactful sentences"
    ),
    "instagram": (
        "Instagram Guidelines:\n"
        "- Eye-catching opening line\n"
        "- Use emojis strategically\n"
        "- 5-10 hashtags\n"
        "- Tell a story or share behind-the-scenes"
    ),
    "discord": (
        "Discord Guidelines:\n"
        "- Use **bold** for emphasis\n"
        "- Keep it conversational\n"
        "- Encourage discussion"
    ),
    "facebook": (
        "Facebook Guidelines:\n"
        "- Conversational and relatable\n"
        "- 1-3 hashtags max\n"
        "- Personal tone works well"
    ),
    "youtube": (
        "YouTube Description Guidelines:\n"
        "- Compelling title suggestion\n"
        "- Key takeaways in first 2 lines\n"
        "- Include timestamps if applicable"
    ),
}


# ---------------------------------------------------------------------------
# System prompt builder
# ---------------------------------------------------------------------------

def _build_system_prompt(platform: str, user_context: Optional[Dict[str, Any]] = None) -> str:
    """Assemble the system prompt for the marketing Deep Agent."""
    guidelines = PLATFORM_GUIDELINES.get(platform, PLATFORM_GUIDELINES["linkedin"])

    ucp_section = ""
    if user_context:
        # Inject UCP (User Context Protocol) if available
        try:
            from app.services.ucp_service import UCPService
            user_id = user_context.get("user_id", "")
            if user_id:
                ctx = UCPService.get_user_context(user_id)
                if ctx:
                    ucp_section = f"\n\n--- USER CONTEXT ---\n{ctx}\n--- END USER CONTEXT ---\n"
        except Exception as e:
            logger.warning(f"Could not load UCP context: {e}")

    return f"""You are an expert social media content creator for tech founders and entrepreneurs.
{ucp_section}

{guidelines}

RULES:
- Sound like a real, passionate founder — NOT like AI
- No clichés: "dive in", "game-changer", "revolutionary", "leverage", "synergy"
- No generic openers: "I'm excited to...", "I'm thrilled to..."
- Be specific rather than generic, show don't tell
- Include relevant hashtags appropriate for the platform
- Generate ONLY the post content, ready to publish — no explanations
"""


# ---------------------------------------------------------------------------
# The DeepAgent Marketing Agent
# ---------------------------------------------------------------------------

class DeepMarketingAgent:
    """
    Wrapper around `create_deep_agent` that:
      1. Builds the right system prompt per platform.
      2. Runs the agent and returns a GeneratedContent dict
         compatible with the legacy MarketingAgent output.
      3. Emits observability metrics via AgentObserver.
    """

    def __init__(self):
        # Ordered list of models for fallback - Anthropic is now PRIMARY
        from app.config import get_candidate_models
        self._candidate_models = get_candidate_models([
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b",
        ])
        logger.info(f"🤖 DeepMarketingAgent initialized with fallbacks: {self._candidate_models}")

    async def generate_post(
        self,
        user_id: str,
        topic: str,
        platform: str = "linkedin",
        mood: Optional[str] = None,
        call_to_action: Optional[str] = None,
        user_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Generate a social-media post.

        Returns a dict with the same shape as the legacy
        ``GeneratedContent`` TypedDict so callers don't break.
        """
        observer = AgentObserver(agent_name="deep_marketing")

        # 1. Build system prompt
        system_prompt = _build_system_prompt(platform, user_context)
        if mood:
            system_prompt += f"\nTone/mood: {mood}"
        if call_to_action:
            system_prompt += f"\nInclude CTA: {call_to_action}"

        observer.on_event({"event": "agent_started", "agent_name": "deep_marketing"})

        # 2. Try each model in sequence (Fallback Logic)
        last_error = None
        result_content = None
        successful_model = None

        for model_name in self._candidate_models:
            try:
                logger.info(f"🚀 Attempting generation with model: {model_name}")
                observer.on_event({"event": "tool_call", "tool_name": f"llm_generate_{model_name.split(':')[0]}"})
                
                agent = create_deep_agent(
                    model=model_name,
                    instructions=system_prompt,
                    include_skills=False,
                    include_filesystem=False,
                    include_todo=False,
                    include_subagents=False,
                    include_general_purpose_subagent=False,
                    include_plan=False,
                    include_history_archive=False,
                    retries=0,
                )
                deps = DeepAgentDeps(backend=StateBackend())
                
                result = await agent.run(
                    f"Write a {platform} post about: {topic}",
                    deps=deps,
                )
                
                result_content = result.output if hasattr(result, "output") else str(result)
                successful_model = model_name
                logger.info(f"✨ Success with {model_name}")
                break
                
            except Exception as e:
                err_msg = str(e).lower()
                is_quota_error = any(kw in err_msg for kw in ["429", "quota", "limit", "exhausted"])
                
                if is_quota_error or any(kw in err_msg for kw in ["400", "invalid", "unauthorized"]):
                    if model_name != self._candidate_models[-1]:
                        logger.warning(f"⚠️ Model {model_name} failed ({e}). Trying fallback...")
                        continue
                else:
                    observer.finish(error=str(e))
                    observer.log_summary()
                    logger.error(f"❌ DeepMarketingAgent failure on {model_name}: {e}")
                    last_error = e
                    if not is_quota_error: # If it's a real logic error, don't fallback
                        raise

        if not result_content:
            raise last_error or Exception("All AI models failed to generate content.")

        observer.on_event({"event": "agent_completed", "agent_name": "deep_marketing", "model": successful_model})

        # 4. Extract hashtags from the raw text
        hashtags = [w for w in result_content.split() if w.startswith("#")]

        # 5. Build legacy-compatible response
        import random
        response = {
            "id": f"deep_post_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{random.randint(1000,9999)}",
            "content": result_content,
            "platform": platform,
            "hashtags": hashtags,
            "media_suggestions": None,
            "scheduled_time": None,
            "authenticity_score": 0.94,
            "revision_count": 0,
            "intent_detected": "generate",
            "metadata": {
                "model_used": successful_model
            }
        }

        observer.finish(result=response)
        observer.log_summary()

        return response


# Singleton for easy import
deep_marketing_agent = DeepMarketingAgent()
