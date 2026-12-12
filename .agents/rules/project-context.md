# FounderOS-AI — Always-active project context

## Current state (Phase 1 — fixing foundations)

### Known bugs to fix (in priority order)
1. ProspectResearch company_name None crash → use safe_prospect_from_dict()
2. Lead deduplication missing → fingerprint on linkedin_url OR (name+company)
3. Email domain not verified against company domain → add domain ownership check

### Files most likely to need editing per task type

Lead gen bugs:
  backend/app/agents/jarvis.py         (ProspectResearch model, lead gen loop)
  backend/app/agents/scrape_company.py (scraper output, sanitise_scraper_output)
  backend/app/models/prospect.py       (if ProspectResearch is extracted here)

Outreach bugs:
  backend/app/agents/jarvis.py         (outreach pipeline, ATXP calls)
  backend/app/protocols/atxp.py        (transaction lifecycle)

Dashboard UI:
  frontend/src/components/Dashboard/   (home dashboard)
  frontend/src/components/Agents/      (agent cards)
  frontend/src/pages/Home.tsx           (main home page)

Proactive engine:
  backend/app/services/proactive_engine.py

Memory/UCP:
  backend/app/services/ucp_service.py
  backend/app/services/memory_service.py

## Tech stack

Backend:  Python 3.11, FastAPI, SQLAlchemy (async), Pydantic v2, Alembic
Frontend: React 18, TypeScript, Tailwind CSS (dark theme)
DB:       PostgreSQL
AI:       Gemini 2.0 Flash (primary), Groq Llama 3.3 70B (fallback), HuggingFace (fallback)
Search:   Tavily API
Email:    Prospeo, Hunter (Tier 1), OSINT (Tier 2), MX check (Tier 3)

## Environment variables required

GOOGLE_API_KEY      # Gemini
GROQ_API_KEY        # Groq fallback
TAVILY_API_KEY      # Web search for lead gen
PROSPEO_API_KEY     # Email discovery Tier 1
HUNTER_API_KEY      # Email discovery Tier 1
DATABASE_URL        # PostgreSQL connection string
SECRET_KEY          # JWT signing
