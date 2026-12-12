---
name: jarvis-orchestrator
description: >
  Load when modifying the Jarvis intent classifier, context assembler,
  mega-prompt construction, fallback chain (Gemini→Groq→HuggingFace),
  adding new intent types, or debugging why Jarvis routed a request incorrectly.
---

# Jarvis Orchestrator Skill

## File: backend/app/agents/jarvis.py

## Intent classification — Tier 1 regex patterns

```python
SALES_PATTERNS = re.compile(
    r'\b(find|generate|get|show|list|give me|research)\b.{0,40}'
    r'\b(leads?|prospects?|founders?|ceos?|investors?|vcs?|startup)\b',
    re.IGNORECASE
)
EXECUTE_PATTERNS = re.compile(
    r'\b(post it|do it|ship it|send (the |it|the email)|publish|go ahead|approve)\b',
    re.IGNORECASE
)
BRIEF_PATTERNS = re.compile(
    r'\b(brief me|daily brief|any updates?|what.s new|morning brief|whats? happening)\b',
    re.IGNORECASE
)
OUTREACH_PATTERNS = re.compile(
    r'\b(email|outreach|reach out|contact|message|dm|connect)\b.{0,40}'
    r'\b(to |with )?\b[A-Z][a-z]+\b',
    re.IGNORECASE
)
MARKETING_PATTERNS = re.compile(
    r'\b(write|create|draft|generate|post|publish)\b.{0,30}'
    r'\b(linkedin|twitter|x\.com|content|post|article|thread|newsletter)\b',
    re.IGNORECASE
)
```

## Fallback chain

```python
async def call_llm_with_fallback(prompt: str) -> str:
    """
    Tries Gemini 2.0 Flash first. Falls back to Groq, then HuggingFace.
    Never raises — always returns a string (may be a graceful error message).
    """
    try:
        return await gemini_client.generate(prompt)
    except (RateLimitError, ServiceUnavailableError):
        logger.warning("Gemini unavailable, trying Groq")
    try:
        return await groq_client.generate(prompt, model="llama-3.3-70b")
    except Exception:
        logger.warning("Groq unavailable, trying HuggingFace")
    try:
        return await hf_client.generate(prompt)
    except Exception as e:
        logger.error(f"All LLM providers failed: {e}")
        return FALLBACK_MESSAGE  # "I'm having trouble connecting to my AI brain..."
```

## Context assembler — mega-prompt construction order

```python
async def assemble_context(user_id: str, conversation: list) -> str:
    # 1. UCP prefix (always first)
    ucp = await ucp_service.generate_prefix(user_id)

    # 2. Skill headers (lightweight capability menu)
    skill_headers = scan_skills_directory()

    # 3. High-confidence episodic memories
    memories = await memory_service.get_high_confidence_memories(
        user_id=user_id,
        min_confidence=0.6
    )

    # 4. Conversation state
    # Last 5 messages: plain text
    # Messages 6-30: TOON-compressed
    recent = format_recent_messages(conversation[-5:])
    older = compress_to_toon(conversation[-30:-5])

    return f"{ucp}\n\n{skill_headers}\n\n{memories}\n\n{older}\n\n{recent}"
```

## Adding a new intent

1. Add regex pattern to Tier 1 patterns
2. Add semantic label to Tier 2 prompt
3. Add handler method: async def _handle_{intent}(self, details, user_id, conversation)
4. Register in _route_intent() switch/match block
5. Update scan_skills_directory() to include new agent's header
6. Write test: test_intent_routes_to_{intent}()

## The WOW check (run before marking any Jarvis task done)

Ask: "If the founder types this message, does Jarvis respond with immediate value
      OR does it ask clarifying questions?"

Good: "Find me 10 AI founders in SF" → Jarvis runs lead gen immediately
Bad:  "Find me 10 AI founders in SF" → Jarvis asks "What industry? What stage?"

Jarvis should assume reasonable defaults and act. It can refine on follow-up.
