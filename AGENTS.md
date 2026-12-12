# FounderOS-AI — Cross-tool Rules (AGENTS.md)
# Works in Antigravity, Cursor, Claude Code. GEMINI.md overrides when both exist.

## Project context

FounderOS-AI is a multi-agent platform for founders.
Backend: Python/FastAPI. Frontend: React/TypeScript. DB: PostgreSQL (async SQLAlchemy).
Primary AI: Gemini 2.0 Flash with Groq/HuggingFace fallbacks.

## Universal rules

- Read GEMINI.md first — it contains the full architecture map
- Never modify jarvis.py intent router without reading the full classification logic
- Never create database migrations without checking existing schema in alembic/versions/
- All new endpoints must have a corresponding Pydantic request + response model
- Frontend components must use the existing design token system (dark theme, purple accents)
- Run tests before reporting a task complete

## Commit message format

feat(agent): add morning brief to ProactiveEngine
fix(validation): coerce None in ProspectResearch company_name
refactor(ucp): extract COMPANY_DNA section to separate method
test(lead-gen): add deduplication edge cases
