"""
FounderOS Memory Extractor — Distills structural insights from user behaviors.

This service parses raw text changes, edit deltas, or user feedback, and extracts
structured candidate memories (such as preferred tone, negative preferences,
or core company details) with assigned confidence levels and reasons.
"""
import logging
import re
from typing import Any, Dict, List, Optional

from app.core.task_context import (
    MemoryImportance,
    MemoryRecord,
    MemorySource,
    MemoryType,
    VerificationStatus,
)

logger = logging.getLogger("founderos.memory_extractor")

# Common buzzwords or phrases founders tend to strip out
BLACKLIST_PATTERNS = [
    "hope you're doing well",
    "hope this email finds you well",
    "i am reaching out",
    "worth exploring",
    "synergy",
    "leverage",
    "delighted to",
    "groundbreaking",
]


class MemoryExtractor:
    """
    Analyzes content to extract candidate memory records.
    """

    def extract_preference_from_diff(
        self,
        user_id: str,
        original: str,
        edited: str,
    ) -> List[MemoryRecord]:
        """
        Compare the original and edited drafts to find deletions / additions of phrases.
        Returns a list of candidate MemoryRecord objects.
        """
        candidates: List[MemoryRecord] = []
        orig_lower = original.lower()
        edit_lower = edited.lower()

        # Check for blacklist phrase deletions
        for phrase in BLACKLIST_PATTERNS:
            if phrase in orig_lower and phrase not in edit_lower:
                logger.info(f"🧠 Extractor: Detected deletion of blacklisted phrase: '{phrase}'")
                
                # Create a candidate preference memory
                candidates.append(MemoryRecord(
                    user_id=user_id,
                    memory_type=MemoryType.PREFERENCE,
                    memory_key=f"avoid_{phrase.replace(' ', '_')}",
                    memory_value="True",
                    confidence=0.7,
                    confidence_reason=f"Founder deleted the phrase '{phrase}' from draft.",
                    importance=MemoryImportance.MEDIUM,
                    verification_status=VerificationStatus.AI_GENERATED,
                    source=MemorySource.AI_INFERENCE,
                ))

        # Check for email greeting style preference changes
        # E.g. did they replace "Hi [Name]," with "Hey [Name]," or "Hello [Name]"
        for greeting in ["hi", "hello", "hey", "dear"]:
            if re.search(rf"\b{greeting}\b", orig_lower) and not re.search(rf"\b{greeting}\b", edit_lower):
                # Find what greeting they replaced it with
                for new_greeting in ["hi", "hello", "hey"]:
                    if re.search(rf"\b{new_greeting}\b", edit_lower):
                        logger.info(f"🧠 Extractor: Detected greeting shift from '{greeting}' to '{new_greeting}'")
                        candidates.append(MemoryRecord(
                            user_id=user_id,
                            memory_type=MemoryType.PREFERENCE,
                            memory_key="preferred_greeting",
                            memory_value=new_greeting.capitalize(),
                            confidence=0.6,
                            confidence_reason=f"Founder shifted greeting from '{greeting}' to '{new_greeting}'.",
                            importance=MemoryImportance.MEDIUM,
                            verification_status=VerificationStatus.AI_GENERATED,
                            source=MemorySource.AI_INFERENCE,
                        ))
                        break

        # Check signoff preferences
        for signoff in ["best regards", "sincerely", "thanks", "cheers", "best"]:
            if re.search(rf"\b{signoff}\b", orig_lower) and not re.search(rf"\b{signoff}\b", edit_lower):
                for new_signoff in ["best regards", "sincerely", "thanks", "cheers", "best"]:
                    if re.search(rf"\b{new_signoff}\b", edit_lower):
                        logger.info(f"🧠 Extractor: Detected signoff shift from '{signoff}' to '{new_signoff}'")
                        candidates.append(MemoryRecord(
                            user_id=user_id,
                            memory_type=MemoryType.PREFERENCE,
                            memory_key="preferred_signoff",
                            memory_value=new_signoff.capitalize(),
                            confidence=0.6,
                            confidence_reason=f"Founder shifted signoff from '{signoff}' to '{new_signoff}'.",
                            importance=MemoryImportance.MEDIUM,
                            verification_status=VerificationStatus.AI_GENERATED,
                            source=MemorySource.AI_INFERENCE,
                        ))
                        break

        return candidates
