---
name: founderos-architecture
description: >
  Load this skill when asked to understand, explain, extend, or refactor
  any part of the FounderOS-AI system architecture — Jarvis orchestrator,
  ACP/ATXP protocols, UCP, TOON format, agent pipeline, or database schema.
  Also load when adding a new agent or integrating a new external service.
---

# FounderOS-AI Architecture Skill

## The two-tier intent classification (jarvis.py)

Tier 1 — Regex (zero latency, runs first):
  SALES_PATTERNS:   (find|generate|get|leads|prospects|founders)
  EXECUTE_PATTERNS: (post it|do it|ship it|send the email)
  BRIEF_PATTERNS:   (brief me|daily brief|any updates)

Tier 2 — Gemini semantic (runs if regex returns DIRECT_ANSWER with low confidence):
  Returns JSON: { "intent": "LEAD_GEN|CONTENT|OUTREACH|BRIEF|DIRECT", "details": {} }

## Context assembly (mega-prompt, built in ContextAssembler)

Order of assembly:
  1. UCP prefix          (ucp_service.py → 4 sections)
  2. Skill headers       (scan_skills_directory() → lightweight capability menu)
  3. Episodic memory     (memory_service.get_high_confidence_memories(min_confidence=0.6))
  4. Conversation state  (last 30 messages, TOON-compressed for messages 15-30)

## TOON format

Use TOON (not JSON) when passing data between agents:
  JSON:  {"platform": "linkedin", "content": "Hello world", "score": 95}
  TOON:  [platform:linkedin|content:Hello world|score:95]

Rules:
  - No quotes, no braces
  - Pipe-separated key:value pairs
  - Truncate long strings (news, descriptions) to 120 chars
  - Empty values omitted entirely

## ACP — inter-agent messages

Every call from Jarvis to a specialist agent:

```python
from app.protocols.acp import ACPMessage, ACPType
import uuid

msg = ACPMessage(
    id=str(uuid.uuid4()),
    correlation_id=task_correlation_id,  # links all msgs in one task chain
    type=ACPType.REQUEST,
    payload={"toon_data": prospect.to_toon()},
    sender="jarvis",
    recipient="outreach_agent",
)
```

For handoffs (transfer of "Actor" role to another agent):
  msg.type = ACPType.HANDOFF
  msg.handoff = {"new_actor": "email_agent", "context": toon_str}

## ATXP — side effects lifecycle

```
propose()     → status=PENDING   (transaction recorded, not yet executed)
     ↓
  requires_approval=True?
     ↓ Yes                      ↓ No
  Wait for user "Post it"    Auto-execute
     ↓
execute()     → status=SUCCESS or FAILED (result/error logged)
```

```python
from app.protocols.atxp import ATXPLedger

tx_id = await ATXPLedger.propose(
    user_id=user_id,
    action_type="linkedin_post",
    payload={"content": post_text, "platform": "linkedin"},
    requires_approval=True,
)
# Later, when user says "Post it":
await ATXPLedger.execute(tx_id)
```

## Database tables (key ones)

user_profiles      — long-term identity (name, bio, style_data JSON)
user_memories      — episodic memory; UPSERT on (user_id, memory_type, memory_key)
user_interactions  — raw input/output log (for future fine-tuning)
outreach_drafts    — outreach emails/messages (status: draft/approved/sent)
outreach_semantic_memory — follow-up scheduling (wake_scheduled_at)
extracted_facts    — structured facts from UCP signal extraction (hiring_signals, funding etc.)

## When adding a new agent

1. Create backend/app/agents/{agent_name}.py
2. Add intent pattern to SALES_PATTERNS or create new pattern group in jarvis.py
3. Add handler in JarvisOrchestrator._route_intent()
4. Register in scan_skills_directory() skill headers
5. All side effects through ATXPLedger.propose()
6. All calls from Jarvis wrapped in ACPMessage
7. Add tests in backend/tests/test_{agent_name}.py
