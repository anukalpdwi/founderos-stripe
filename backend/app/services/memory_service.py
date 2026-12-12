"""
Memory Service for FounderOS-AI
Manages persistent user memories and personalization data.
This is the brain of the personalization system.
"""
import uuid
import json
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List

from app.db.database import get_db_connection

logger = logging.getLogger("memory_service")


# ============================================================================
# MEMORY TYPES
# ============================================================================

class MemoryType:
    """Types of memories we store about users."""
    PREFERENCE = "preference"   # User preferences (tone, length, emoji usage)
    PATTERN = "pattern"         # Behavioral patterns (posting times, topics)
    STYLE = "style"             # Writing style characteristics
    FEEDBACK = "feedback"       # Direct feedback (likes, dislikes, rejections)
    CONTEXT = "context"         # Contextual info (current projects, expertise)


# ============================================================================
# USER MEMORY OPERATIONS
# ============================================================================

def get_user_memories(user_id: str, memory_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Retrieve all memories for a user, optionally filtered by type.
    Returns list of memory objects with key, value, confidence.
    """
    conn = get_db_connection()
    
    if memory_type:
        rows = conn.execute(
            "SELECT * FROM user_memories WHERE user_id = ? AND memory_type = ? ORDER BY confidence DESC",
            (user_id, memory_type)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM user_memories WHERE user_id = ? ORDER BY memory_type, confidence DESC",
            (user_id,)
        ).fetchall()
    
    conn.close()
    
    return [dict(row) for row in rows]


def get_memory(user_id: str, memory_type: str, key: str) -> Optional[Dict[str, Any]]:
    """Get a specific memory by type and key."""
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM user_memories WHERE user_id = ? AND memory_type = ? AND memory_key = ?",
        (user_id, memory_type, key)
    ).fetchone()
    conn.close()
    
    if row:
        memory = dict(row)
        # Parse JSON value if possible
        try:
            memory["memory_value"] = json.loads(memory["memory_value"])
        except (json.JSONDecodeError, TypeError):
            pass
        return memory
    return None


def set_memory(user_id: str, memory_type: str, key: str, value: Any, confidence: float = 0.5) -> Dict[str, Any]:
    """
    Create or update a memory.
    Uses UPSERT to avoid duplicates.
    Returns the created/updated memory.
    """
    memory_id = str(uuid.uuid4())
    value_str = json.dumps(value) if not isinstance(value, str) else value
    
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO user_memories (id, user_id, memory_type, memory_key, memory_value, confidence, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, memory_type, memory_key) 
        DO UPDATE SET memory_value = ?, confidence = ?, updated_at = ?
    """, (
        memory_id, user_id, memory_type, key, value_str, confidence, datetime.now(),
        value_str, confidence, datetime.now()
    ))
    conn.commit()
    conn.close()
    
    logger.info(f"💾 Memory saved: {memory_type}/{key} for user {user_id[:8]}... (confidence: {confidence:.2f})")
    
    return {
        "user_id": user_id,
        "memory_type": memory_type,
        "memory_key": key,
        "memory_value": value,
        "confidence": confidence
    }


def update_memory_confidence(user_id: str, memory_type: str, key: str, delta: float) -> Optional[float]:
    """
    Adjust confidence of a memory by a delta value.
    Clamps result between 0 and 1.
    Returns new confidence value.
    """
    memory = get_memory(user_id, memory_type, key)
    if not memory:
        return None
    
    new_confidence = max(0.0, min(1.0, memory["confidence"] + delta))
    
    conn = get_db_connection()
    conn.execute(
        "UPDATE user_memories SET confidence = ?, updated_at = ? WHERE user_id = ? AND memory_type = ? AND memory_key = ?",
        (new_confidence, datetime.now(), user_id, memory_type, key)
    )
    conn.commit()
    conn.close()
    
    return new_confidence


def delete_memory(user_id: str, memory_type: str, key: str) -> bool:
    """Delete a specific memory."""
    conn = get_db_connection()
    cursor = conn.execute(
        "DELETE FROM user_memories WHERE user_id = ? AND memory_type = ? AND memory_key = ?",
        (user_id, memory_type, key)
    )
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


# ============================================================================
# HIGH-CONFIDENCE MEMORIES (For AI Prompts)
# ============================================================================

def get_high_confidence_memories(user_id: str, min_confidence: float = 0.6) -> Dict[str, Any]:
    """
    Get all memories with confidence above threshold, organized by type.
    This is the main function used to build AI context.
    """
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM user_memories WHERE user_id = ? AND confidence >= ? ORDER BY memory_type, confidence DESC",
        (user_id, min_confidence)
    ).fetchall()
    conn.close()
    
    memories = {}
    for row in rows:
        memory_type = row["memory_type"]
        if memory_type not in memories:
            memories[memory_type] = {}
        
        try:
            value = json.loads(row["memory_value"])
        except (json.JSONDecodeError, TypeError):
            value = row["memory_value"]
        
        memories[memory_type][row["memory_key"]] = {
            "value": value,
            "confidence": row["confidence"]
        }
    
    return memories


# ============================================================================
# USER INTERACTION TRACKING
# ============================================================================

def record_interaction(
    user_id: str,
    interaction_type: str,
    input_data: Optional[str] = None,
    output_data: Optional[str] = None,
    platform: Optional[str] = None,
    feedback: Optional[str] = None,
    edit_distance: Optional[float] = None
) -> str:
    """
    Record an AI interaction for learning.
    Returns the interaction ID.
    """
    interaction_id = str(uuid.uuid4())
    
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO user_interactions (id, user_id, interaction_type, input_data, output_data, platform, feedback, edit_distance, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        interaction_id, user_id, interaction_type, input_data, output_data, 
        platform, feedback, edit_distance, datetime.now()
    ))
    conn.commit()
    conn.close()
    
    logger.debug(f"📊 Interaction recorded: {interaction_type} for user {user_id[:8]}...")
    
    return interaction_id


def update_interaction_feedback(interaction_id: str, feedback: str, edit_distance: Optional[float] = None):
    """Update feedback for an existing interaction."""
    conn = get_db_connection()
    if edit_distance is not None:
        conn.execute(
            "UPDATE user_interactions SET feedback = ?, edit_distance = ? WHERE id = ?",
            (feedback, edit_distance, interaction_id)
        )
    else:
        conn.execute(
            "UPDATE user_interactions SET feedback = ? WHERE id = ?",
            (feedback, interaction_id)
        )
    conn.commit()
    conn.close()


def get_recent_interactions(user_id: str, limit: int = 10, interaction_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get recent interactions for a user."""
    conn = get_db_connection()
    
    if interaction_type:
        rows = conn.execute(
            "SELECT * FROM user_interactions WHERE user_id = ? AND interaction_type = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, interaction_type, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM user_interactions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit)
        ).fetchall()
    
    conn.close()
    return [dict(row) for row in rows]


# ============================================================================
# PERSONALIZATION CONTEXT BUILDER
# ============================================================================

def build_personalization_context(user_id: str) -> str:
    """
    Build a complete personalization context string for AI prompts.
    This is the core function that makes AI personalized.
    """
    memories = get_high_confidence_memories(user_id, min_confidence=0.5)
    
    if not memories:
        return ""
    
    context_parts = []
    context_parts.append("=" * 60)
    context_parts.append("AI'S LEARNINGS ABOUT THIS USER")
    context_parts.append("=" * 60)
    
    # User context section (from onboarding: name, bio, expertise, projects, etc.)
    if MemoryType.CONTEXT in memories:
        ctx = memories[MemoryType.CONTEXT]
        context_parts.append("\n👤 USER CONTEXT:")
        for key, data in ctx.items():
            context_parts.append(f"  • {key.replace('_', ' ').title()}: {data['value']}")
    
    # Preferences section
    if MemoryType.PREFERENCE in memories:
        prefs = memories[MemoryType.PREFERENCE]
        context_parts.append("\n📋 PREFERENCES:")
        for key, data in prefs.items():
            context_parts.append(f"  • {key.replace('_', ' ').title()}: {data['value']}")
    
    # Writing style section
    if MemoryType.STYLE in memories:
        styles = memories[MemoryType.STYLE]
        context_parts.append("\n✍️ WRITING STYLE:")
        for key, data in styles.items():
            context_parts.append(f"  • {key.replace('_', ' ').title()}: {data['value']}")
    
    # Patterns section
    if MemoryType.PATTERN in memories:
        patterns = memories[MemoryType.PATTERN]
        context_parts.append("\n📈 BEHAVIORAL PATTERNS:")
        for key, data in patterns.items():
            context_parts.append(f"  • {key.replace('_', ' ').title()}: {data['value']}")
    
    # Feedback section (things to avoid)
    if MemoryType.FEEDBACK in memories:
        feedback = memories[MemoryType.FEEDBACK]
        if any("rejected" in k or "avoid" in k for k in feedback.keys()):
            context_parts.append("\n🚫 THINGS TO AVOID:")
            for key, data in feedback.items():
                if "rejected" in key or "avoid" in key:
                    context_parts.append(f"  • {data['value']}")
    
    context_parts.append("=" * 60)
    
    return "\n".join(context_parts)


# ============================================================================
# ONBOARDING DATA INTEGRATION
# ============================================================================

def save_onboarding_data(user_id: str, onboarding_data: Dict[str, Any]):
    """
    Save onboarding answers as memories with high initial confidence.
    This seeds the personalization system.
    """
    context_mappings = {
        "name": (MemoryType.CONTEXT, "name"),
        "bio": (MemoryType.CONTEXT, "bio"),
        "current_projects": (MemoryType.CONTEXT, "current_projects"),
        "expertise": (MemoryType.CONTEXT, "expertise"),
        "background": (MemoryType.CONTEXT, "background"),
        "achievements": (MemoryType.CONTEXT, "achievements"),
        "content_pillars": (MemoryType.CONTEXT, "content_pillars"),
        "style": (MemoryType.PREFERENCE, "content_style"),
        "platforms": (MemoryType.PREFERENCE, "preferred_platforms"),
        "posting_frequency": (MemoryType.PREFERENCE, "posting_frequency"),
        "tone": (MemoryType.STYLE, "preferred_tone"),
        "emoji_usage": (MemoryType.STYLE, "emoji_usage"),
        "hashtag_preference": (MemoryType.STYLE, "hashtag_preference"),
    }
    
    for key, value in onboarding_data.items():
        if key in context_mappings and value:
            memory_type, memory_key = context_mappings[key]
            # Onboarding data gets high confidence since user explicitly told us
            set_memory(user_id, memory_type, memory_key, value, confidence=0.9)
    
    logger.info(f"✅ Onboarding data saved as memories for user {user_id[:8]}...")


# ============================================================================
# LEARNING INSIGHTS
# ============================================================================

def save_learning_insight(user_id: str, insight_type: str, insight_data: Dict[str, Any]) -> str:
    """
    Save an AI-derived insight about the user.
    This is for storing complex analysis results.
    """
    insight_id = str(uuid.uuid4())
    
    # Get current version for this insight type
    conn = get_db_connection()
    row = conn.execute(
        "SELECT MAX(version) as max_version FROM learning_insights WHERE user_id = ? AND insight_type = ?",
        (user_id, insight_type)
    ).fetchone()
    version = (row["max_version"] or 0) + 1
    
    conn.execute("""
        INSERT INTO learning_insights (id, user_id, insight_type, insight_data, version, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (insight_id, user_id, insight_type, json.dumps(insight_data), version, datetime.now()))
    conn.commit()
    conn.close()
    
    logger.info(f"🧠 Learning insight saved: {insight_type} v{version} for user {user_id[:8]}...")
    
    return insight_id


def get_latest_insight(user_id: str, insight_type: str) -> Optional[Dict[str, Any]]:
    """Get the latest version of an insight."""
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM learning_insights WHERE user_id = ? AND insight_type = ? ORDER BY version DESC LIMIT 1",
        (user_id, insight_type)
    ).fetchone()
    conn.close()
    
    if row:
        insight = dict(row)
        try:
            insight["insight_data"] = json.loads(insight["insight_data"])
        except (json.JSONDecodeError, TypeError):
            pass
        return insight
    return None
