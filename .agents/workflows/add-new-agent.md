---
name: add-new-agent
description: Add a new specialist agent to FounderOS-AI (Marketing, Investor, Ops, etc.)
trigger: /new-agent
---

# Workflow: Add New Agent

## Steps

1. Load skills: founderos-architecture + jarvis-orchestrator
2. Create backend/app/agents/{agent_name}.py with the agent class
3. Add intent regex pattern to jarvis.py Tier 1 patterns
4. Add handler _handle_{intent} in JarvisOrchestrator
5. Register in _route_intent() switch block
6. Create .agents/skills/{agent-name}/SKILL.md for future use
7. Add STAGE_AGENTS entry in ucp_service.py for stage gating
8. Add agent card to dashboard frontend (active or locked per stage)
9. Write tests: backend/tests/test_{agent_name}.py
10. Run: pytest backend/tests/ -q — all must pass
11. WOW check: does the founder just set a goal and Jarvis activates the agent?
