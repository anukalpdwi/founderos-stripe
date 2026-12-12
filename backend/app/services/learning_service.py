"""
Learning Service for FounderOS-AI
Analyzes user behavior and updates personalization data.
This is the engine that makes the AI continuously improve.
"""
import json
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
import re
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
env_path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
load_dotenv(env_path, override=True)

from app.services.memory_service import (
    MemoryType,
    set_memory,
    get_memory,
    update_memory_confidence,
    record_interaction,
    update_interaction_feedback,
    get_recent_interactions,
    save_learning_insight
)

logger = logging.getLogger("learning_service")


# ============================================================================
# CONFIDENCE DELTAS
# ============================================================================

class ConfidenceDelta:
    """Standard confidence adjustments for different signals."""
    PUBLISHED_WITHOUT_EDIT = 0.15    # Strong positive signal
    PUBLISHED_WITH_MINOR_EDIT = 0.05  # Weak positive signal
    PUBLISHED_WITH_MAJOR_EDIT = -0.05 # Slight negative (we were wrong)
    REGENERATED = -0.10              # User didn't like it
    REJECTED = -0.15                 # Strong negative signal


# ============================================================================
# LEARNING FROM CONTENT GENERATION
# ============================================================================

def learn_from_generation(
    user_id: str,
    generated_content: str,
    final_content: Optional[str],
    platform: str,
    action: str,  # 'published', 'edited', 'regenerated', 'rejected'
    topic: Optional[str] = None
) -> Dict[str, Any]:
    """
    Learn from a content generation interaction.
    This is called after user takes action on generated content.
    """
    learnings = {
        "recorded": False,
        "memories_updated": [],
        "analysis": {}
    }
    
    # Record the interaction
    edit_distance = None
    if final_content and generated_content:
        edit_distance = calculate_edit_distance(generated_content, final_content)
    
    interaction_id = record_interaction(
        user_id=user_id,
        interaction_type="generate",
        input_data=topic,
        output_data=generated_content,
        platform=platform,
        feedback=action,
        edit_distance=edit_distance
    )
    learnings["recorded"] = True
    
    # Analyze and learn based on action
    if action == "published":
        if edit_distance is not None:
            if edit_distance < 0.1:
                # Published with minimal edits - we nailed it!
                learnings["memories_updated"].extend(
                    _learn_successful_patterns(user_id, generated_content, platform)
                )
            elif edit_distance < 0.3:
                # Some edits - learn from differences
                learnings["analysis"] = analyze_edits(generated_content, final_content)
                learnings["memories_updated"].extend(
                    _learn_from_edits(user_id, learnings["analysis"])
                )
            else:
                # Major rewrites - we got it wrong
                _decrease_current_style_confidence(user_id)
        else:
            # Assume it was good if published without comparison data
            learnings["memories_updated"].extend(
                _learn_successful_patterns(user_id, generated_content, platform)
            )
    
    elif action == "regenerated":
        # User didn't like this one - decrease confidence in patterns used
        _decrease_current_style_confidence(user_id)
    
    elif action == "rejected":
        # Strong negative signal
        _learn_rejection(user_id, generated_content)
    
    logger.info(f"🎓 Learned from {action}: {len(learnings['memories_updated'])} memories updated")
    
    return learnings


def calculate_edit_distance(original: str, edited: str) -> float:
    """
    Calculate normalized edit distance (0-1 scale).
    0 = no changes, 1 = completely rewritten.
    Uses simple character-level comparison for speed.
    """
    if not original or not edited:
        return 1.0
    
    # Simple length-based heuristic for performance
    len_diff = abs(len(original) - len(edited))
    max_len = max(len(original), len(edited))
    
    if max_len == 0:
        return 0.0
    
    # Count character differences (simplified Levenshtein approximation)
    original_set = set(original.lower().split())
    edited_set = set(edited.lower().split())
    
    common = len(original_set & edited_set)
    total = len(original_set | edited_set)
    
    if total == 0:
        return 0.0
    
    word_similarity = common / total
    length_similarity = 1 - (len_diff / max_len)
    
    # Combine metrics
    similarity = (word_similarity * 0.7) + (length_similarity * 0.3)
    return 1 - similarity


def analyze_edits(original: str, edited: str) -> Dict[str, Any]:
    """
    Analyze what the user changed to understand their preferences.
    Returns structured learnings about user preferences.
    """
    analysis = {
        "length_change": "none",
        "emoji_change": "none",
        "hashtag_change": "none",
        "tone_shift": "none",
        "structural_changes": []
    }
    
    # Length analysis
    orig_len = len(original)
    edit_len = len(edited)
    if edit_len < orig_len * 0.8:
        analysis["length_change"] = "shortened"
    elif edit_len > orig_len * 1.2:
        analysis["length_change"] = "lengthened"
    
    # Emoji analysis
    orig_emojis = len(re.findall(r'[\U0001F300-\U0001F9FF]', original))
    edit_emojis = len(re.findall(r'[\U0001F300-\U0001F9FF]', edited))
    if edit_emojis < orig_emojis:
        analysis["emoji_change"] = "removed"
    elif edit_emojis > orig_emojis:
        analysis["emoji_change"] = "added"
    
    # Hashtag analysis
    orig_hashtags = len(re.findall(r'#\w+', original))
    edit_hashtags = len(re.findall(r'#\w+', edited))
    if edit_hashtags < orig_hashtags:
        analysis["hashtag_change"] = "removed"
    elif edit_hashtags > orig_hashtags:
        analysis["hashtag_change"] = "added"
    
    # Detect structural changes
    orig_lines = original.count('\n')
    edit_lines = edited.count('\n')
    if edit_lines > orig_lines + 2:
        analysis["structural_changes"].append("added_line_breaks")
    elif edit_lines < orig_lines - 2:
        analysis["structural_changes"].append("removed_line_breaks")
    
    # Detect bullet points
    if '•' in edited and '•' not in original:
        analysis["structural_changes"].append("added_bullets")
    elif '•' not in edited and '•' in original:
        analysis["structural_changes"].append("removed_bullets")
    
    return analysis


# ============================================================================
# INTERNAL LEARNING FUNCTIONS
# ============================================================================

def _learn_successful_patterns(user_id: str, content: str, platform: str) -> List[str]:
    """Learn what worked well from successful content."""
    updated = []
    
    # Learn platform preference
    current = get_memory(user_id, MemoryType.PATTERN, "platform_success_count")
    counts = current["memory_value"] if current else {}
    if isinstance(counts, str):
        try:
            counts = json.loads(counts)
        except:
            counts = {}
    counts[platform] = counts.get(platform, 0) + 1
    set_memory(user_id, MemoryType.PATTERN, "platform_success_count", counts, confidence=0.8)
    updated.append("platform_success_count")
    
    # Learn approximate length preference
    length_category = categorize_length(len(content))
    current_pref = get_memory(user_id, MemoryType.PREFERENCE, "preferred_length")
    if current_pref:
        update_memory_confidence(user_id, MemoryType.PREFERENCE, "preferred_length", 
                                 ConfidenceDelta.PUBLISHED_WITHOUT_EDIT if current_pref["memory_value"] == length_category else -0.05)
    else:
        set_memory(user_id, MemoryType.PREFERENCE, "preferred_length", length_category, confidence=0.6)
    updated.append("preferred_length")
    
    # Learn emoji usage pattern
    emoji_count = len(re.findall(r'[\U0001F300-\U0001F9FF]', content))
    emoji_level = "none" if emoji_count == 0 else "moderate" if emoji_count <= 3 else "frequent"
    set_memory(user_id, MemoryType.STYLE, "emoji_usage", emoji_level, confidence=0.7)
    updated.append("emoji_usage")
    
    return updated


def _learn_from_edits(user_id: str, edit_analysis: Dict[str, Any]) -> List[str]:
    """Update memories based on edit analysis."""
    updated = []
    
    # Learn length preference from edits
    if edit_analysis["length_change"] == "shortened":
        set_memory(user_id, MemoryType.PREFERENCE, "preferred_length", "concise", confidence=0.75)
        updated.append("preferred_length")
    elif edit_analysis["length_change"] == "lengthened":
        set_memory(user_id, MemoryType.PREFERENCE, "preferred_length", "detailed", confidence=0.75)
        updated.append("preferred_length")
    
    # Learn emoji preference from edits
    if edit_analysis["emoji_change"] == "removed":
        current = get_memory(user_id, MemoryType.STYLE, "emoji_usage")
        if current:
            update_memory_confidence(user_id, MemoryType.STYLE, "emoji_usage", -0.2)
        set_memory(user_id, MemoryType.FEEDBACK, "emoji_preference", "fewer emojis", confidence=0.8)
        updated.append("emoji_preference")
    elif edit_analysis["emoji_change"] == "added":
        set_memory(user_id, MemoryType.FEEDBACK, "emoji_preference", "more emojis", confidence=0.8)
        updated.append("emoji_preference")
    
    # Learn hashtag preference
    if edit_analysis["hashtag_change"] == "removed":
        set_memory(user_id, MemoryType.STYLE, "hashtag_preference", "minimal", confidence=0.8)
        updated.append("hashtag_preference")
    elif edit_analysis["hashtag_change"] == "added":
        set_memory(user_id, MemoryType.STYLE, "hashtag_preference", "heavy", confidence=0.8)
        updated.append("hashtag_preference")
    
    return updated


def _decrease_current_style_confidence(user_id: str):
    """Decrease confidence in current style preferences after negative signal."""
    style_keys = ["preferred_tone", "emoji_usage", "preferred_length", "hashtag_preference"]
    
    for key in style_keys:
        for memory_type in [MemoryType.STYLE, MemoryType.PREFERENCE]:
            update_memory_confidence(user_id, memory_type, key, ConfidenceDelta.REGENERATED)


def _learn_rejection(user_id: str, rejected_content: str):
    """Learn from rejected content - what to avoid."""
    # Extract potential patterns to avoid
    _decrease_current_style_confidence(user_id)
    
    # Store a sample of rejected content for future avoidance
    # (We don't store the full content to save space)
    if len(rejected_content) > 100:
        sample = rejected_content[:100]
    else:
        sample = rejected_content
    
    # Record that this style was rejected
    set_memory(
        user_id, 
        MemoryType.FEEDBACK, 
        "last_rejected_sample", 
        sample,
        confidence=0.9  # High confidence that this didn't work
    )


def categorize_length(char_count: int) -> str:
    """Categorize content length."""
    if char_count < 100:
        return "very_short"
    elif char_count < 280:
        return "tweet_length"
    elif char_count < 500:
        return "short"
    elif char_count < 1000:
        return "medium"
    elif char_count < 2000:
        return "detailed"
    else:
        return "long_form"


# ============================================================================
# PERIODIC ANALYSIS
# ============================================================================

def analyze_user_patterns(user_id: str) -> Dict[str, Any]:
    """
    Analyze a user's interaction history to derive patterns.
    This can be run periodically to update learning insights.
    """
    interactions = get_recent_interactions(user_id, limit=50)
    
    if len(interactions) < 5:
        return {"status": "insufficient_data", "count": len(interactions)}
    
    # Analyze patterns
    analysis = {
        "total_interactions": len(interactions),
        "platforms": {},
        "feedback_distribution": {},
        "avg_edit_distance": 0.0,
        "publishing_rate": 0.0
    }
    
    edit_distances = []
    published_count = 0
    
    for interaction in interactions:
        # Platform distribution
        platform = interaction.get("platform", "unknown")
        analysis["platforms"][platform] = analysis["platforms"].get(platform, 0) + 1
        
        # Feedback distribution
        feedback = interaction.get("feedback", "unknown")
        analysis["feedback_distribution"][feedback] = analysis["feedback_distribution"].get(feedback, 0) + 1
        
        # Track publishing
        if feedback == "published":
            published_count += 1
        
        # Track edit distances
        if interaction.get("edit_distance") is not None:
            edit_distances.append(interaction["edit_distance"])
    
    # Calculate metrics
    if edit_distances:
        analysis["avg_edit_distance"] = sum(edit_distances) / len(edit_distances)
    
    analysis["publishing_rate"] = published_count / len(interactions) if interactions else 0
    
    # Save as learning insight
    save_learning_insight(user_id, "usage_patterns", analysis)
    
    logger.info(f"📊 Pattern analysis complete for user {user_id[:8]}: {published_count}/{len(interactions)} published")
    
    return analysis

# ============================================================================
# LEARNING FROM CHAT (UCP SIGNALS)
# ============================================================================

async def extract_ucp_signals(user_id: str, message: str, response: str):
    import json as _json
    """
    Analyze a chat interaction to extract UCP signals: Goals, Pain Points, Team, etc.
    This is the core of "learning from prompts over time".
    """
    prompt = f"""
    Analyze the following chat interaction between a Founder (User) and Jarvis (AI).
    Extract any NEW or UPDATED information about the user's:
    1. **Business Goals**: What are they trying to achieve? (e.g., "Scale to 10k users", "Raise Series A")
    2. **Pain Points**: What is currently frustrating or blocking them? (e.g., "Low email open rates", "Hiring is slow")
    3. **Team Context**: Any mention of team members, roles, or structure. (e.g., "My developer Mark", "Need a marketing lead")
    4. **Project Status**: New projects or updates to existing ones.

    USER MESSAGE: "{message}"
    JARVIS RESPONSE: "{response}"

    Return ONLY a valid JSON object with the following keys (null if no new info found):
    {{
        "business_goals": "string goal or null",
        "pain_points": "string pain point or null",
        "team_structure": "string team info or null",
        "current_projects": "string project update or null"
    }}
    """

    # --- RESILIENT EXECUTION VIA MODEL ROUTER ---
    from app.services.model_router import call_ai_resilient
    
    raw_json = await call_ai_resilient(
        task="ucp_extraction",
        prompt=prompt,
        system_prompt="You are a JSON extractor. Return ONLY valid JSON."
    )

    if not raw_json:
        return

    if not raw_json:
        return

    try:
        # Clean JSON
        if raw_json.startswith("```"):
            raw_json = raw_json.split("```")[1]
            if raw_json.startswith("json"):
                raw_json = raw_json[4:]
            raw_json = raw_json.strip()
        
        data = _json.loads(raw_json)
        
        # Save to memories if found
        for key, value in data.items():
            if value:
                logger.info(f"🎓 UCP Signal Detected: {key} = {value}")
                # We use MemoryType.CONTEXT for these deep business attributes
                set_memory(user_id, MemoryType.CONTEXT, key, value, confidence=0.7)
                
    except Exception as e:
        logger.warning(f"⚠️ Failed to parse UCP signals: {e}")
