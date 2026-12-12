# FounderOS-AI Core Architecture Skill

## Description
Loaded when working on: Jarvis orchestrator, ACP messaging, ATXP transactions,
UCP context assembly, TOON serialisation, database schema, or any cross-cutting
architectural concern. Also loaded when adding a new agent to the platform.

## The Central Brain — Jarvis Orchestrator

Jarvis lives at `backend/app/agents/jarvis.py`.
It is the ONLY entry point for all user intelligence. Nothing bypasses Jarvis.

### Intent Classification (two-tier)

**Tier 1 — Regex (zero latency)**
Runs before any LLM call. Pattern groups:
- `SALES_PATTERNS`: find|generate|get|leads|prospects|founders|investors|VCs
- `EXECUTE_PATTERNS`: post it|do it|ship it|send the email|publish|go live
- `BRIEF_PATTERNS`: brief me|daily brief|any updates|what happened|morning
- `MARKETING_PATTERNS`: write|draft|schedule|post|content|linkedin|twitter|tweet
- `OUTREACH_PATTERNS`: outreach|email|reach out|contact|follow up|sequence

**Tier 2 — LLM semantic refinement (Gemini 2.0 Flash)**
Only fires when Tier 1 returns DIRECT_ANSWER with confidence < 0.8.
Returns JSON: `{"intent": "LEAD_GEN", "details": {...}, "confidence": 0.92}`

### Context Assembler — The Mega-Prompt

Pulls from 4 sources in this exact order:
1. **Static Data** — `user_profiles` table (bio, expertise, founder stage)
2. **Episodic Memory** — `MemoryService.get_high_confidence_memories(min_confidence=0.6)`
3. **Conversation State** — last 30 messages in TOON format (older 15 condensed, last 5 full text)
4. **Skill Headers** — `scan_skills_directory()` gives Jarvis its capability menu

## ACP — Agent Communication Protocol

Every inter-agent message is an `ACPMessage`:

```python
@dataclass
class ACPMessage:
    id: str           # UUID4 — unique per message
    correlation_id: str  # CRITICAL: links all messages in one task chain
    type: Literal["REQUEST", "RESPONSE", "HANDOFF", "ERROR"]
    sender: str       # e.g. "jarvis", "lead_gen_agent"
    recipient: str    # e.g. "research_agent"
    payload: dict
    handoff: bool = False  # True when transferring Actor role
```

**Rule**: NEVER drop the correlation_id. It is how you trace a full task chain in logs.

## ATXP — Agent Transaction & Execution Protocol

Governs ALL side effects. No email, post, or connection without a ledger entry.

Transaction lifecycle:
```
propose() → PENDING → (user approval if requires_approval=True) → execute() → SUCCESS | FAILED
```

```python
# Always use this pattern for side effects:
txn_id = await ATXPLedger.propose(
    agent="marketing_agent",
    action="linkedin_post",
    payload={"content": post_text},
    requires_approval=True   # True for posts/emails, False for reads
)
# ... wait for approval signal ...
result = await ATXPLedger.execute(txn_id)
```

## TOON — Token-Oriented Object Notation

Replaces JSON for high-volume inter-agent data. Saves ~40% tokens.

Format: `[key:value|key:value|key:value]`

Conversion rules:
- Strings: `company:Sierra AI`
- Numbers: `score:90`
- Lists: `pain_points:hiring,scaling,gtm` (comma-separated within value)
- Truncate long text to 120 chars in TOON: `news:Raised $350M Series C...`

```python
# ProspectResearch has a built-in to_toon() method — always use it:
toon_str = prospect.to_toon()
# [company:Sierra AI|founder:Bret Taylor|email:bret@sierra.ai|score:90|confidence:verified_api]
```

## UCP — User Context Protocol

The personalisation engine. Generates the prompt prefix for every Jarvis call.

```
[STATIC CONTEXT]    ← user_profiles: bio, expertise, stage
[DYNAMIC CONTEXT]   ← what the user was just doing
[COMPANY DNA]       ← pitch, competitive edge, milestones
[MEMORY INTEGRATION]← averaged style learnings from user_memories
```

After EVERY chat response, run async extraction:
```python
asyncio.create_task(
    ucp_service.extract_signals(user_id, user_message, jarvis_response)
)
```
New memories land in `user_memories` with confidence=0.7, available in the next prompt.

## Learning Service — Style Algebra

Edit distance formula (Normalized, 0.0–1.0):
- `word_set_similarity × 0.7 + length_similarity × 0.3`

Confidence delta rules:
- Published without edit: **+0.15**
- Minor edit (distance < 0.1): **+0.08**
- Major rewrite (distance > 0.3): **-0.10**
- Regenerated: **-0.10**
- Rejected: **-0.15**

## Database Schema (key tables)

```
user_profiles       id, name, bio, expertise, founder_stage, style_data
user_memories       id, user_id, memory_type, memory_key, value, confidence
                    UNIQUE INDEX (user_id, memory_type, memory_key) — enables safe UPSERT
user_interactions   id, user_id, input, output, timestamp  ← for fine-tuning
outreach_drafts     id, user_id, prospect_id, status, content, updated_at
extracted_facts     id, prospect_id, key, value (JSON)    ← hiring_signals, funding, etc.
```

## Founder Stage Gate

Controls which agents are shown on the dashboard:

| Stage         | Active agents                              | Locked agents                    |
|---------------|--------------------------------------------|----------------------------------|
| idea          | Research agent                             | all others                       |
| pre-revenue   | Sales + Marketing                          | Investor, Ops, Product, Talent   |
| revenue       | Sales + Marketing + Ops + Analytics        | Investor, Product, Talent        |
| fundraising   | Sales + Marketing + Investor + Analytics   | Ops, Product, Talent             |
| scaling       | ALL agents                                 | none                             |

Unlock condition is shown on the locked card, never a generic "upgrade" message.

## Proactive Engine Scan Cycle

Runs on schedule: daily brief at 6:30 AM user local time, weekly summary Sunday evening.

```sql
-- Stale pipeline scan
SELECT name, email FROM outreach_drafts
WHERE status = 'approved' AND updated_at < datetime('now', '-7 days')

-- Follow-up wake scan
SELECT * FROM outreach_semantic_memory WHERE wake_scheduled_at <= datetime('now')

-- High-intent lead scan
SELECT * FROM extracted_facts
WHERE key IN ('hiring_signals', 'funding', 'leadership_change')
```

Signal weights: Critical=100, High=70, Medium=40
Morning brief: surface top 3 signals ranked by weight × recency.
