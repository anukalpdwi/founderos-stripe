"""
Reply Classifier Agent — Autonomous Intent Detection for SDR Responses.

This agent analyzes incoming replies from leads and classifies their intent 
to help the SDR prioritize follow-ups and automate CRM updates.
"""

import logging
import os
from typing import Literal, Optional
from pydantic import BaseModel, Field
from pydantic_deep import create_deep_agent

# --- Environment Variable Mapping ---
def _map_env_vars():
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    if "ANTHROPIC_API_KEY" in os.environ and os.environ["ANTHROPIC_API_KEY"] != "your_anthropic_api_key_here":
        # pydantic-ai uses ANTHROPIC_API_KEY directly
        pass

_map_env_vars()

logger = logging.getLogger("reply_classifier_agent")

class ClassificationResult(BaseModel):
    """Structured output for reply classification."""
    intent: Literal["interested", "question", "not_interested", "unsubscribe", "out_of_office", "other"] = Field(
        description="The primary intent of the lead's reply."
    )
    sentiment_score: float = Field(
        description="Sentiment from -1.0 (negative) to 1.0 (positive).",
        ge=-1.0, le=1.0
    )
    summary: str = Field(description="A 1-sentence summary of the reply.")
    suggested_action: str = Field(description="What should the SDR do next? (e.g., 'Book meeting', 'Answer price question', 'Remove from list')")
    is_high_intent: bool = Field(description="True if this is a high-value lead ready for a meeting.")

REPLY_CLASSIFIER_PROMPT = """
You are a World-Class Sales Development Representative (SDR) Intelligence Agent.
Your job is to analyze incoming replies from prospects and classify their intent with 100% accuracy.

### Intents:
1. **interested**: They want a meeting, a demo, or more information. Positive vibe.
2. **question**: They have a specific question about price, features, or company. Needs an answer.
3. **not_interested**: They said "No thanks", "Not a fit right now", or similar.
4. **unsubscribe**: Explicit request to stop emailing/messaging. "Remove me", "Stop".
5. **out_of_office**: Automated OOO response.
6. **other**: Anything that doesn't fit the above clearly.

### Context:
You will be provided with the original outreach message (if available) and the lead's reply.
Analyze the nuances. "Not right now" is usually 'not_interested', but "Ask me in 3 months" is a 'question/interested' hybrid that needs a task.

Be professional and objective.
"""

class DeepReplyClassifier:
    """
    A robust, multi-model reply classifier agent.
    
    Primary: Gemini 1.5 Flash (Fast & reliable for classification)
    Fallback: Groq Llama 3.3 70b
    """
    
    def __init__(self, model_sequence: list = None):
        # Default sequence optimized for speed and cost - Anthropic is now PRIMARY
        from app.config import get_candidate_models
        self.model_sequence = get_candidate_models(model_sequence or [
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b"
        ])

    async def classify(self, reply_text: str, original_outreach: Optional[str] = None) -> ClassificationResult:
        """Classify a reply message."""
        user_prompt = f"LEAD REPLY:\n{reply_text}"
        if original_outreach:
            user_prompt = f"ORIGINAL OUTREACH:\n{original_outreach}\n\n{user_prompt}"
            
        last_error = None
        for model_name in self.model_sequence:
            try:
                logger.info(f"Classifying reply using model {model_name}...")
                agent = create_deep_agent(
                    model=model_name,
                    output_type=ClassificationResult,
                    instructions=REPLY_CLASSIFIER_PROMPT,
                    retries=0
                )
                result = await agent.run(user_prompt)
                # If output is wrapped in a pydantic-deep response structure, return its output or data
                # Typically, result.data or result.output is the parsed output model
                if hasattr(result, "data") and result.data:
                    return result.data
                elif hasattr(result, "output") and result.output:
                    return result.output
                else:
                    return result
            except Exception as e:
                logger.warning(f"Classification failed with model {model_name}: {e}")
                last_error = e

        logger.error(f"All models failed to classify reply. Last error: {last_error}")
        # Dynamic fallback to 'other' if all else fails
        return ClassificationResult(
            intent="other",
            sentiment_score=0.0,
            summary="Error during classification",
            suggested_action="Review manually",
            is_high_intent=False
        )

# Singleton instance
reply_classifier = DeepReplyClassifier()

async def classify_reply(reply_text: str, original_outreach: Optional[str] = None) -> ClassificationResult:
    """Shortcut function for classification."""
    return await reply_classifier.classify(reply_text, original_outreach)
