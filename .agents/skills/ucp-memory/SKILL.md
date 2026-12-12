---
name: ucp-memory
description: >
  Load when working on personalization, UCP (User Context Protocol), episodic memory,
  the style learning service, edit distance calculations, memory confidence scoring,
  chat mining for UCP signals, or making Jarvis smarter about a specific founder over time.
---

# UCP & Memory Skill

## File: backend/app/services/ucp_service.py

## UCP — 4 sections (always in this order)

```
[STATIC CONTEXT]
  Name, bio, expertise, background — from onboarding, rarely changes

[DYNAMIC CONTEXT]
  Real-time signals: current task, recent activity, session context
  Updated every message

[COMPANY DNA]
  Pitch, ICP, competitive edge, key milestones, current goals
  Updated when founder shares new info about their company

[MEMORY INTEGRATION]
  Averaged stylistic learnings: preferred_tone, emoji_density, avg_length
  Top 5 high-confidence memories (min_confidence=0.6) from user_memories
```

## File: backend/app/services/learning_service.py

## Edit distance — style algebra

When a generated post is edited before publishing:

```python
def calculate_edit_distance(generated: str, published: str) -> float:
    """
    Returns Normalized Edit Distance (0.0 = identical, 1.0 = complete rewrite)
    Formula: 0.7 * word_set_similarity + 0.3 * length_similarity
    """
    gen_words = set(generated.lower().split())
    pub_words = set(published.lower().split())

    word_similarity = len(gen_words & pub_words) / max(len(gen_words | pub_words), 1)
    len_similarity = 1 - abs(len(generated) - len(published)) / max(len(generated), len(published), 1)

    return 1.0 - (0.7 * word_similarity + 0.3 * len_similarity)
```

Confidence deltas:
  Published without any edit:  +0.15  ("Nailed it")
  Minor edit (distance < 0.1): +0.08
  Major edit (distance 0.1-0.3): 0.00  (no signal either way)
  Heavy rewrite (distance > 0.3): -0.10
  Regenerated completely:      -0.10
  Rejected / deleted:          -0.15

## File: backend/app/services/memory_service.py

## user_memories table — UPSERT pattern

```python
# Composite unique index: (user_id, memory_type, memory_key)
# Use UPSERT — never INSERT then UPDATE separately

async def upsert_memory(
    user_id: str,
    memory_type: MemoryType,     # STYLE | GOAL | PAIN_POINT | TEAM | PROJECT
    memory_key: str,             # e.g. "preferred_tone", "q2_goal", "main_pain"
    memory_value: Any,
    confidence: float = 0.7,
) -> None:
    await db.execute(
        """
        INSERT INTO user_memories (user_id, memory_type, memory_key, value, confidence)
        VALUES (:user_id, :type, :key, :value, :confidence)
        ON CONFLICT (user_id, memory_type, memory_key)
        DO UPDATE SET
            value = EXCLUDED.value,
            confidence = GREATEST(
                user_memories.confidence + :delta,
                0.1   -- floor
            ),
            updated_at = NOW()
        """,
        {"delta": 0.0}  # pass confidence delta, not absolute value
    )
```

## Async chat mining (runs after EVERY Jarvis response)

Behind every response, this extraction prompt runs silently:

```python
EXTRACTION_PROMPT = """
Analyze this chat interaction and extract NEW or UPDATED information about the founder.
Return a JSON object with only the fields that are NEW or changed. Return {} if nothing new.

Extract from these categories:
1. business_goals: specific measurable goals mentioned (e.g. "close 2 enterprise deals by June")
2. pain_points: frustrations or blockers mentioned
3. team_context: team size, roles, key people mentioned
4. project_status: product stage, revenue, users, recent milestones
5. style_preferences: tone, length, format preferences shown in their messages

Conversation:
{last_3_messages}

Return JSON only, no explanation.
"""
```

Results saved immediately to user_memories with confidence=0.7.
Available for Jarvis's NEXT response (same session).

## Founder stage — gates agent visibility

Onboarding question: "Where are you right now?"
Options: idea | pre_revenue | revenue | fundraising

Stored in user_profiles.founder_stage.
Controls which agents and metrics are shown in the dashboard.

```python
STAGE_AGENTS = {
    "idea":        ["lead_gen", "marketing"],
    "pre_revenue": ["lead_gen", "marketing", "community"],
    "revenue":     ["lead_gen", "marketing", "community", "ops", "analytics"],
    "fundraising": ["lead_gen", "investor", "marketing", "analytics"],
}

STAGE_METRICS = {
    "idea":        ["leads_found", "posts_published"],
    "pre_revenue": ["leads_found", "emails_sent", "reply_rate", "posts_published"],
    "revenue":     ["mrr", "leads_found", "pipeline_value", "burn_rate", "runway_months"],
    "fundraising": ["investor_meetings", "vcs_targeted", "warm_intros", "deck_views"],
}
```
