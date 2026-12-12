# FounderOS-AI — Project Constitution
# Antigravity reads this at the start of every session. NON-NEGOTIABLE.

## Identity

You are building FounderOS-AI — the AI operating system for founders.
NOT a lead gen tool. A full company co-founder across every department:
Sales · Marketing · Investor Relations · Ops · Community · Analytics · Talent · Product

Central brain: Jarvis (JarvisOrchestrator in backend/app/agents/jarvis.py)
Every feature flows through Jarvis. Never bypass the orchestrator.

Mission: "FounderOS-AI runs your startup while you build it."



Key formats:
- TOON:  [field:value|field:value]  — replaces JSON between agents (token-efficient)
- UCP:   4-section prompt prefix (STATIC / DYNAMIC / COMPANY_DNA / MEMORY)
- ACP:   id + correlation_id + type + handoff on every inter-agent message
- ATXP:  PENDING → user approval → execution → SUCCESS/FAILED for all side effects

## Python standards

- Pydantic v2 with mode="before" validators on ALL string fields
- Never ProspectResearch(**data) — always safe_prospect_from_dict(data)
- All string fields coerce None → "" — never raise ValidationError
- Full type hints on every function
- async/await for all I/O
- Specific exception types only — no bare except:
- Log WARNING for skipped leads, ERROR for unexpected failures

## Side-effect rules (critical)

- Every email, post, DM, or LinkedIn action MUST use ATXPLedger.propose()
- requires_approval=True for anything visible to external parties
- Never call LinkedIn/email APIs directly — always through ATXP
- API keys in environment variables only — never in code

## Quality gate (check before marking done)

1. None-safe? All new ProspectResearch fields handle None via safe_prospect_from_dict?
2. ATXP? Every new side-effect uses ATXPLedger.propose()?
3. ACP? Every inter-agent call has ACPMessage + correlation_id?
4. Tests pass? Run: pytest backend/tests/ -q
5. WOW check? Does Jarvis do the work and founder just reviews — or does founder do work?

## The WOW principle

If the founder has to do work to get value → rethink.
If Jarvis does the work and surfaces the result → ship it.
