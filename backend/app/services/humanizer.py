"""
Two-Stage Humanizer Service for FounderOS.

Stage 1: Fast regex-based substitution for common AI "tells" (delve, robust, etc).
Stage 2: LLM fallback for deeper structural humanization if confidence is low.
"""
import re
import logging
from typing import Dict, Any, List

logger = logging.getLogger("founderos.humanizer")

# Common AI words to eliminate
AI_TELLS = {
    r"\bdelve\b": "look into",
    r"\brobust\b": "strong",
    r"\bleverage\b": "use",
    r"\btapestry\b": "mix",
    r"\btestament\b": "proof",
    r"\bcatalyst\b": "spark",
    r"\bseamless\b": "smooth",
    r"\bsynergy\b": "fit",
    r"\bpivotal\b": "key",
    r"\bnavigate\b": "handle",
}


class HumanizerService:
    def __init__(self):
        self._compiled_regexes = {
            re.compile(pattern, re.IGNORECASE): replacement
            for pattern, replacement in AI_TELLS.items()
        }

    async def humanize(self, text: str, stage2: bool = False) -> str:
        """
        Runs the humanization process on a draft.
        """
        # Stage 1: Fast Regex Substitution
        processed_text = text
        for pattern, replacement in self._compiled_regexes.items():
            processed_text = pattern.sub(replacement, processed_text)
            
        # Optional: Rule for sentence length variation (basic implementation)
        # We don't implement full syntax trees in regex, so we keep this simple.

        if stage2:
            processed_text = await self._stage2_llm_humanize(processed_text)

        return processed_text

    async def _stage2_llm_humanize(self, text: str) -> str:
        """
        Fallback LLM stage to rewrite text to sound less artificial.
        Used only if requested or if text is heavily flagged.
        """
        # Placeholder for LLM call. Usually uses Gemini Flash.
        logger.info("Humanizer: Running Stage 2 LLM humanization...")
        
        # In a real implementation, this would call the LLM to rewrite.
        # For now, just return the text with a minor tweak to simulate the change.
        return text.replace("In conclusion,", "Ultimately,")

