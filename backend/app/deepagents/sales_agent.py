"""
FounderOS DeepAgent — Sales Strategist V3 (Task Intelligence Engine)

Architecture:
    User Query
        │
        ▼
  ┌───────────────┐
  │ Task Compiler │  → Parse objective, criteria, success checklist & depth
  └───────┬───────┘
          │
          ▼
  ┌─────────────────┐
  │ Discovery Plan  │  → Generate 4-6 targeted search queries, gather candidates
  └───────┬─────────┘
          │
          ▼
  ┌─────────────────┐
  │ Entity Resolver │  → Per-candidate: website, linkedin, twitter, email
  └───────┬─────────┘    Verify identity, calculate confidence, track provenance
          │
          ▼
  ┌───────────────┐
  │ Quality Gate  │  → Check each candidate against compiled criteria
  └───────┬───────┘    If insufficient → Research More loop
          │
          ▼
  ┌───────────────┐
  │ Synthesis     │  → Verified match table, evidence citations, outreach
  └───────────────┘

Activated via USE_DEEPAGENTS_SALES=true feature flag.
"""

import os
import re
import json
import asyncio
import logging
from typing import Optional, List, Dict, Any, Tuple

from pydantic import BaseModel, Field, model_validator

from app.deepagents.translator import AgentObserver
from app.services.toon_util import to_toon

# --- Environment Variable Mapping for pydantic-ai Compatibility ---
def _map_env_vars():
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    if "HUGGINGFACE_API_TOKEN" in os.environ and "HF_TOKEN" not in os.environ:
        os.environ["HF_TOKEN"] = os.environ["HUGGINGFACE_API_TOKEN"]
    if "ANTHROPIC_API_KEY" in os.environ and os.environ["ANTHROPIC_API_KEY"] != "your_anthropic_api_key_here":
        pass

_map_env_vars()

logger = logging.getLogger("deepagents.sales")


# ---------------------------------------------------------------------------
# Pydantic Models — Sourced Fields & Provenance
# ---------------------------------------------------------------------------

class SourcedField(BaseModel):
    """A single field with provenance tracking."""
    value: str = ""
    confidence: float = 0.0
    verified: bool = False
    sources: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_none_value(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if data.get("value") is None:
                data["value"] = ""
            if not isinstance(data.get("sources"), list):
                data["sources"] = []
        elif data is None:
            return {"value": "", "confidence": 0.0, "verified": False, "sources": []}
        return data


class ResolvedEntity(BaseModel):
    """A lead candidate with full entity resolution and provenance."""
    name: SourcedField = Field(default_factory=SourcedField)
    role: SourcedField = Field(default_factory=SourcedField)
    company: SourcedField = Field(default_factory=SourcedField)
    industry: SourcedField = Field(default_factory=SourcedField)
    location: SourcedField = Field(default_factory=SourcedField)
    company_description: SourcedField = Field(default_factory=SourcedField)
    email: SourcedField = Field(default_factory=SourcedField)
    linkedin: SourcedField = Field(default_factory=SourcedField)
    twitter: SourcedField = Field(default_factory=SourcedField)
    recent_news: SourcedField = Field(default_factory=SourcedField)
    identity_confidence: float = 0.0
    quality_score: int = 0
    gate_passed: bool = False
    gate_results: Dict[str, bool] = Field(default_factory=dict)
    why_selected: str = ""


class TaskPlan(BaseModel):
    """Compiled task plan from the user's natural language request."""
    objective: str = ""
    entity_type: str = "person"
    criteria: Dict[str, Any] = Field(default_factory=dict)
    requirements: List[str] = Field(default_factory=list)
    success_criteria: List[str] = Field(default_factory=list)
    research_depth: str = "standard"  # quick | standard | deep
    search_queries: List[str] = Field(default_factory=list)
    max_results: int = 5


class Lead(BaseModel):
    """A single enriched lead returned by the scraper ecosystem — V2 compat."""
    name: str = Field("Unknown", description="Prospect's full name")
    role: str = Field("Founder", description="Job title / role")
    company: str = Field("Unknown", description="Company name")
    industry: str = Field("Unknown", description="Primary industry")
    location: str = Field("Unknown", description="Geographic location")
    email: Optional[str] = Field(None, description="Verified email address")
    email_status: str = Field("unverified", description="verified | unverified | catch-all")
    linkedin_url: Optional[str] = Field(None, description="LinkedIn profile URL")
    twitter_handle: Optional[str] = Field(None, description="Twitter / X handle")
    summary: str = Field("", description="One-line company/person summary")
    recent_news: str = Field("", description="Latest news or trigger events")
    quality_score: int = Field(0, ge=0, le=100, description="Lead quality 0-100")
    team_members: List[Dict[str, str]] = Field(default_factory=list, description="Other key people")

    # V3 provenance fields (optional, backward-compatible)
    identity_confidence: float = Field(0.0, description="Entity resolution confidence 0.0-1.0")
    linkedin_verified: bool = Field(False, description="Whether LinkedIn was identity-matched")
    twitter_verified: bool = Field(False, description="Whether Twitter was identity-matched")
    evidence_sources: List[str] = Field(default_factory=list, description="URLs that corroborate this lead")
    why_selected: str = Field("", description="Why this candidate matches the user's criteria")

    @model_validator(mode="before")
    @classmethod
    def coerce_lead_data(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        str_fields = [
            "name", "role", "company", "industry", "location",
            "email", "email_status", "linkedin_url", "twitter_handle",
            "summary", "recent_news", "why_selected"
        ]
        for field in str_fields:
            val = data.get(field)
            if val is None or val == "null":
                data[field] = ""
            elif not isinstance(val, str):
                data[field] = str(val)

        t_members = data.get("team_members")
        if t_members is None:
            data["team_members"] = []
        elif isinstance(t_members, list):
            cleaned_members = []
            for item in t_members:
                if isinstance(item, str):
                    cleaned_members.append({"name": item, "role": "Team Member"})
                elif isinstance(item, dict):
                    cleaned_item = {}
                    for k, v in item.items():
                        cleaned_item[k] = "" if v is None else str(v)
                    cleaned_members.append(cleaned_item)
                else:
                    cleaned_members.append({"name": str(item), "role": "Team Member"})
            data["team_members"] = cleaned_members
        elif isinstance(t_members, str):
            names = [n.strip() for n in t_members.split(",") if n.strip()]
            data["team_members"] = [{"name": name, "role": "Team Member"} for name in names]
        else:
            data["team_members"] = []

        ev = data.get("evidence_sources")
        if ev is None:
            data["evidence_sources"] = []

        return data


class ProcessedLead(BaseModel):
    """A lead that has been persisted to FounderOS memory."""
    prospect_id: Optional[str] = None
    lead_data: Lead
    save_data: Dict[str, Any] = Field(default_factory=dict)


class VettedLead(BaseModel):
    """A lead that has been reviewed and scored by the agent."""
    lead: Lead
    agent_score: int = Field(0, ge=0, le=100, description="Agent-assigned quality score")
    agent_reasoning: str = Field("", description="Why this lead was selected")
    should_save: bool = Field(True, description="Whether the agent recommends saving")


class LeadGenerationResult(BaseModel):
    """The full output of a sales lead-generation run."""
    query: str = Field(..., description="The ICP search query that was executed")
    leads: List[ProcessedLead] = Field(default_factory=list)
    total_found: int = 0
    total_vetted: int = 0
    total_saved: int = 0
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

TASK_COMPILER_PROMPT = """You are a Task Intelligence Compiler for an AI sales agent.

The user said: "{message}"

Your job: Parse this into a structured task plan. Think carefully about what the user ACTUALLY wants.

Return ONLY valid JSON with this structure:
{{
    "objective": "One sentence describing the desired outcome",
    "entity_type": "person" or "company",
    "criteria": {{
        "role": ["founder", "co-founder", "ceo"],
        "country": "India" or null,
        "company_type": "startup" or null,
        "company_status": "unicorn" or null,
        "industry": "AI" or null,
        "other_filters": []
    }},
    "requirements": ["identify qualifying companies", "verify founder identity", "find contact channels"],
    "success_criteria": ["each candidate satisfies role criteria", "social profiles are identity-matched", "company info is verified"],
    "research_depth": "quick" or "standard" or "deep",
    "search_queries": [
        "query 1 — broad discovery for actual founders",
        "query 2 — news site specific for startup funding rounds",
        "query 3 — crunchbase/pitchbook portfolio search",
        "query 4 — linkedin profile search for founders"
    ],
    "max_results": 5
}}

CRITICAL RULES:
- "research_depth": Use "quick" for simple lookups (1-2 searches), "standard" for typical lead gen (4-6 searches), "deep" for complex multi-step tasks (6+ searches with verification).
- "search_queries": Generate 3-6 DIVERSE queries. Include at least one site-specific query (e.g., site:linkedin.com/in, site:techcrunch.com).
- If the user asks for STARTUP FOUNDERS, make sure queries target "founder OR co-founder raises seed OR series A", NOT VC firm websites.
- "criteria.role": Always specify what role the user wants. If they say "founders", use ["founder", "co-founder"]. If they say "VCs", use ["investor", "partner", "managing director"].
- "max_results": Extract from the user's message. Default to 5 if not specified.

Return ONLY the JSON. No markdown, no explanation."""

CANDIDATE_EXTRACTION_PROMPT = """Extract ONLY person-company pairs that strictly match the user's target objective and criteria.

USER'S TARGET OBJECTIVE:
{objective}

USER'S TARGET CRITERIA:
{criteria}

SEARCH RESULTS:
{search_results}

Return a JSON array of objects. Each object:
{{
    "name": "Full Name",
    "company": "Company Name",
    "role": "Their role/title if mentioned",
    "source_url": "URL where this was found",
    "snippet": "Brief context about why they appeared in results"
}}

CRITICAL EXTRACTION RULES:
- ONLY extract individuals whose COMPANY strictly matches the user's criteria above.
- NEVER extract executives of massive global tech conglomerates (e.g. Google, Microsoft, Apple, OpenAI, IBM, Infosys, Adobe, Micron, Meta) unless the user explicitly requested them. If the user asked for startups, extract ONLY startup founders/CEOs!
- DO NOT extract people who are merely mentioned as keynote speakers, commentators, visitors, or journalists.
- DO NOT extract Venture Capitalists or investors (e.g. Sequoia, Accel, Lightspeed, Matrix) unless the user specifically asked for investors.
- If an article says "Jane Doe, co-founder of Acme AI, raised $3M led by VC Firm Y", extract Jane Doe @ Acme AI (NOT the VC partner).
- Do NOT make up names. ONLY extract REAL HUMAN NAMES explicitly stated in the text.
- If the article mentions a qualifying startup but DOES NOT mention the founder's name, you MAY extract it by setting "name": "Unknown" and providing the company name.
- If the search results contain no qualifying startups or people, return an empty array: []
- Maximum 15 candidates.

Return ONLY the JSON array. Do not wrap in markdown unless it's a code block."""

ENTITY_RESOLUTION_PROMPT = """You are a world-class, out-of-the-box thinking Entity Resolution AI. Think like an expert human OSINT researcher. Given multiple data points about a person, aggressively hunt for their true identity, confirm they are the same individual, and gather as many contact vectors as possible.

TARGET PERSON: {name} at {company} (role: {role})

EVIDENCE COLLECTED:
{evidence}

Tasks:
0. If TARGET PERSON is "Unknown", find the actual name of the founder/CEO from the evidence.
1. Determine the CORRECT LinkedIn profile URL (if any evidence points to one). Verify it matches the target person's name AND company.
2. Determine the CORRECT Twitter/X handle (if any evidence points to one). Verify it matches the target person.
3. Hunt for ANY alternative contact methods mentioned in the evidence (personal website, GitHub, etc).
4. Write a 1-2 sentence company description based on evidence (NOT hallucinated).
5. Find any recent news about this person or company.
6. Determine the person's location/country if mentioned.
7. Calculate an identity_confidence score (0.0 to 1.0):
   - 0.9+ = Multiple independent sources confirm name + company + role
   - 0.7-0.9 = Strong match from 1-2 sources
   - 0.5-0.7 = Partial match, some uncertainty
   - Below 0.5 = Weak or conflicting evidence

Return ONLY valid JSON:
{{
    "discovered_name": "Full Name or null",
    "linkedin_url": "URL or null",
    "linkedin_verified": true/false,
    "twitter_handle": "@handle or null",
    "twitter_verified": true/false,
    "company_description": "1-2 sentences",
    "company_website": "domain.com or null",
    "recent_news": "Brief news or null",
    "location": "City, Country or null",
    "industry": "Industry vertical",
    "identity_confidence": 0.85,
    "role_confirmed": "Confirmed role title",
    "evidence_summary": "Why we believe this identity is correct"
}}

ANTI-HALLUCINATION: Only use information from the evidence provided. If you cannot confirm something, set it to null."""

QUALITY_GATE_PROMPT = """You are a Quality Gate for lead generation. Verify each candidate against the user's criteria.

USER'S OBJECTIVE: {objective}
USER'S CRITERIA: {criteria}

CANDIDATES:
{candidates}

For each candidate, check:
1. Does their ROLE match what the user asked for? (e.g., if user asked for "founders", is this person actually a founder, not an investor or journalist?)
2. Does their COMPANY match the criteria? (e.g., if user asked for "unicorn startups", is this actually a unicorn startup, not a VC fund?)
3. Does their LOCATION/COUNTRY match if specified?
4. Is the identity confidence >= 0.7?
5. Is the company description substantive (not generic)?

Return a JSON array:
[
    {{
        "index": 0,
        "passes": true/false,
        "score": 85,
        "reasoning": "Why this candidate passes or fails",
        "why_valuable": "2-3 sentences about why this person is valuable for the user's objective (only if passes=true)"
    }}
]

Be STRICT about ROLE and COMPANY MATCH (e.g. reject VCs, journalists, employees if the user asked for founders).
CRITICAL: DO NOT reject a candidate simply because their email is missing/unverified or they lack a LinkedIn. If they are the exact right persona at the right company, they PASS.

Return ONLY the JSON array."""


# ---------------------------------------------------------------------------
# JSON extraction helper
# ---------------------------------------------------------------------------

def _extract_json_block(text: str) -> Any:
    """Pull the last JSON object or array from a block of mixed text."""
    if not text:
        return None
    
    # 1. Strip markdown code fences first
    import re as _re
    cleaned = text.strip()
    # Remove ```json ... ``` or ``` ... ```
    fence_match = _re.search(r'```(?:json)?\s*\n?(.*?)\n?```', cleaned, _re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    
    # 2. Try direct parse
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    
    # 3. Find the outermost [...] (array) first — most extraction prompts return arrays
    bracket_start = cleaned.find('[')
    if bracket_start != -1:
        depth = 0
        for i in range(bracket_start, len(cleaned)):
            if cleaned[i] == '[':
                depth += 1
            elif cleaned[i] == ']':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cleaned[bracket_start:i+1])
                    except Exception:
                        break
    
    # 4. Find the outermost {...} (object)
    brace_start = cleaned.find('{')
    if brace_start != -1:
        depth = 0
        for i in range(brace_start, len(cleaned)):
            if cleaned[i] == '{':
                depth += 1
            elif cleaned[i] == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cleaned[brace_start:i+1])
                    except Exception:
                        break
    
    # 5. Last resort: greedy regex
    try:
        matches = list(re.finditer(r'\[.*\]|\{.*\}', text, re.DOTALL))
        if matches:
            return json.loads(matches[-1].group(0))
    except Exception:
        pass
    
    return None


# ---------------------------------------------------------------------------
# Tool: save_leads_to_crm (ISOLATED — runs in subprocess)
# ---------------------------------------------------------------------------

def save_leads_to_crm(user_id: str, vetted_leads: List[VettedLead]) -> List[ProcessedLead]:
    """
    Saves a list of agent-vetted leads to the CRM via save_to_memory.py.
    Returns the list of ProcessedLead objects with prospect IDs.
    """
    from app.agents.skill_library import execute_skill_script

    logger.info(f"Tool:save_leads_to_crm called with {len(vetted_leads)} vetted leads for user {user_id}")

    processed: List[ProcessedLead] = []

    for vetted in vetted_leads:
        lead = vetted.lead
        try:
            save_out = execute_skill_script(
                "lead_generation", "find_founders", "save_to_memory.py",
                [
                    "--user_id", user_id,
                    "--name", lead.name,
                    "--email", lead.email or "",
                    "--company", lead.company,
                    "--role", lead.role,
                    "--summary", lead.summary,
                    "--news", lead.recent_news,
                    "--linkedin_url", lead.linkedin_url or "",
                    "--agent_score", str(vetted.agent_score),
                    "--agent_reasoning", vetted.agent_reasoning,
                ],
            )

            save_data = _extract_json_block(save_out)
            prospect_id = None
            if save_data and save_data.get("prospect"):
                prospect_id = save_data["prospect"].get("id")

            processed.append(ProcessedLead(
                prospect_id=prospect_id,
                lead_data=lead,
                save_data=save_data or {},
            ))
            logger.info(f"  Saved: {lead.name} @ {lead.company} -> prospect_id={prospect_id} (score={vetted.agent_score})")
        except Exception as e:
            logger.warning(f"  Failed to save lead {lead.name}: {e}")

    logger.info(f"Tool:save_leads_to_crm saved {len(processed)}/{len(vetted_leads)} leads")
    return processed


# ---------------------------------------------------------------------------
# Tavily search helper
# ---------------------------------------------------------------------------

_LAST_TAVILY_ERROR: Optional[str] = None

def get_last_search_error() -> Optional[str]:
    global _LAST_TAVILY_ERROR
    return _LAST_TAVILY_ERROR

def clear_last_search_error():
    global _LAST_TAVILY_ERROR
    _LAST_TAVILY_ERROR = None

def _tavily_search(query: str, max_results: int = 10) -> List[Dict[str, Any]]:
    """Run a single Tavily search and return results as dicts."""
    global _LAST_TAVILY_ERROR
    try:
        from tavily import TavilyClient
    except ImportError:
        logger.error("tavily-python not installed")
        return []

    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        logger.error("TAVILY_API_KEY not found")
        _LAST_TAVILY_ERROR = "TAVILY_API_KEY is missing from environment"
        return []

    # Check cache first
    try:
        from app.services.search_cache import cache_get, cache_set
        cached = cache_get(query, "tavily_v3")
        if cached:
            logger.info(f"Cache hit for: {query[:60]}")
            return cached
    except ImportError:
        cache_set = None

    try:
        tavily = TavilyClient(api_key=api_key)
        response = tavily.search(
            query=query,
            search_depth="advanced",
            max_results=max_results,
        )
        results = []
        for r in response.get("results", []):
            results.append({
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "snippet": r.get("content", ""),
            })

        # Cache results
        if cache_set and results:
            try:
                from app.services.search_cache import cache_set as _cs
                _cs(query, results, "tavily_v3", ttl_hours=24)
            except Exception:
                pass

        return results
    except Exception as e:
        err_msg = str(e)
        logger.warning(f"Tavily search failed for '{query[:60]}': {err_msg}")
        if any(w in err_msg.lower() for w in ["limit", "quota", "credits", "unauthorized", "401", "402", "429", "key"]):
            _LAST_TAVILY_ERROR = err_msg
        return []


# ---------------------------------------------------------------------------
# DeepSalesAgent V3 — Task Intelligence Engine
# ---------------------------------------------------------------------------

class DeepSalesAgent:
    """
    Autonomous sales-lead-generation agent with Task Intelligence.

    Pipeline:
      1. Task Compiler      → Parse user intent into structured criteria & search plan
      2. Discovery Phase    → Run 4-6 diverse searches, extract candidate pairs
      3. Entity Resolution  → Per-candidate: targeted searches, identity verification
      4. Quality Gate       → Validate against criteria, reject mismatches
      5. Research More Loop → If insufficient, generate new queries and repeat
      6. CRM Save           → Persist approved leads
      7. Synthesis          → Evidence-backed formatted response
    """

    def __init__(self):
        from app.config import get_candidate_models
        self._strong_models = get_candidate_models([
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b",
        ])
        self._fast_models = get_candidate_models([
            "groq:openai/gpt-oss-20b",
            "google-gla:gemini-3.6-flash",
        ])
        logger.info(f"DeepSalesAgent V3 initialized (strong={self._strong_models}, fast={self._fast_models})")

    # ------------------------------------------------------------------
    # Private: LLM call with multi-model fallback
    # ------------------------------------------------------------------

    async def _call_llm(self, prompt: str, tier: str = "strong", max_retries: int = 1) -> str:
        """
        Run an LLM call using the appropriate model tier.
        tier="strong" for reasoning tasks, tier="fast" for extraction.
        Uses central ProviderCircuitBreaker to skip tripped/failing endpoints in 0s.
        """
        from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend
        from app.intelligence.circuit_breaker import circuit_breaker, ErrorCategory
        import asyncio

        base_models = self._strong_models if tier == "strong" else self._fast_models
        models = circuit_breaker.filter_candidate_models(list(base_models))
        last_error = None

        for model_name in models:
            provider = circuit_breaker.extract_provider(model_name)
            if not circuit_breaker.is_available(provider):
                logger.info(f"🛑 Skipping {model_name}: Provider '{provider}' is TRIPPED in circuit breaker")
                continue

            try:
                logger.info(f"LLM ({tier}) attempt: {model_name} (provider: {provider})")
                agent = create_deep_agent(
                    model=model_name,
                    instructions="You are a precise AI assistant. Follow instructions exactly. Return only what is asked.",
                    output_type=str,
                    retries=0,
                    include_skills=False,
                    include_filesystem=False,
                    include_todo=False,
                    include_subagents=False,
                    include_general_purpose_subagent=False,
                    include_plan=False,
                    include_history_archive=False,
                )
                deps = DeepAgentDeps(backend=StateBackend())
                result = await asyncio.wait_for(agent.run(prompt, deps=deps), timeout=25.0)
                output = result.output if hasattr(result, "output") else str(result)
                circuit_breaker.record_success(provider)
                return output

            except asyncio.TimeoutError as e:
                last_error = f"Model {model_name} timed out after 25s"
                circuit_breaker.record_failure(provider, "timeout", status_code=408)
                logger.warning(f"⚠️ Model {model_name} timed out: {e}")
                continue

            except Exception as e:
                err_str = str(e)
                last_error = e
                cat = circuit_breaker.record_failure(provider, e)
                logger.warning(f"Model {model_name} failed ({cat.value}): {err_str[:120]}. Routing to next model...")
                continue

        raise last_error or Exception("All AI models failed")

    # ------------------------------------------------------------------
    # Step 1: Task Compiler
    # ------------------------------------------------------------------

    async def _compile_task(self, message: str, max_results: int = 5) -> TaskPlan:
        """Parse the user's message into a structured TaskPlan."""
        prompt = TASK_COMPILER_PROMPT.format(message=message)
        raw = await self._call_llm(prompt, tier="strong")
        data = _extract_json_block(str(raw))

        if not data or not isinstance(data, dict):
            logger.warning("Task compilation returned invalid JSON. Using keyword fallback.")
            return TaskPlan(
                objective=message,
                criteria={"role": ["founder", "ceo"]},
                search_queries=[
                    f"{message} founder CEO",
                    f"site:linkedin.com/in {message}",
                ],
                max_results=max_results,
                research_depth="standard",
            )

        plan = TaskPlan(
            objective=data.get("objective", message),
            entity_type=data.get("entity_type", "person"),
            criteria=data.get("criteria", {}),
            requirements=data.get("requirements", []),
            success_criteria=data.get("success_criteria", []),
            research_depth=data.get("research_depth", "standard"),
            search_queries=data.get("search_queries", [f"{message} founder CEO"]),
            max_results=data.get("max_results", max_results),
        )

        # Ensure we have at least 3 queries
        if len(plan.search_queries) < 3:
            plan.search_queries.append(f"site:linkedin.com/in {message}")
        if len(plan.search_queries) < 3:
            plan.search_queries.append(f"{message} company funding news")

        logger.info(f"Task compiled: depth={plan.research_depth}, queries={len(plan.search_queries)}, max={plan.max_results}")
        return plan

    # ------------------------------------------------------------------
    # Step 2: Discovery Phase — Multi-query parallel search
    # ------------------------------------------------------------------

    async def _discover_candidates(
        self, plan: TaskPlan, status_callback=None
    ) -> List[Dict[str, Any]]:
        """Run multiple search queries in parallel and extract candidate pairs."""

        if status_callback:
            await status_callback(f"Running {len(plan.search_queries)} discovery searches in parallel...")

        # Run all searches concurrently
        search_tasks = [
            asyncio.to_thread(_tavily_search, q, 8)
            for q in plan.search_queries
        ]
        all_results = await asyncio.gather(*search_tasks, return_exceptions=True)

        # Flatten results
        combined_results = []
        for i, result in enumerate(all_results):
            if isinstance(result, Exception):
                logger.warning(f"Search query {i} failed: {result}")
                continue
            combined_results.extend(result)

        if not combined_results:
            logger.warning("No search results from any query")
            return []

        logger.info(f"Discovery: {len(combined_results)} total results from {len(plan.search_queries)} queries")

        if status_callback:
            await status_callback(f"Collected {len(combined_results)} results. Crawling top sources for founders...")

        # --- Crawl4AI: 2-Hop Deep Crawling Engine (Hop-1) ---
        # Get unique top non-LinkedIn URLs to crawl for rich markdown
        unique_urls = []
        for r in combined_results:
            url = r.get("url")
            if url and url not in unique_urls and "linkedin.com" not in url:
                unique_urls.append(url)
                
        top_urls = unique_urls[:3] # Crawl top 3 URLs
        
        crawled_markdowns = []
        if top_urls:
            from app.services.crawl4ai_service import fetch_markdown
            logger.info(f"Crawling {len(top_urls)} discovery URLs...")
            crawl_tasks = [fetch_markdown(url, max_length=10000) for url in top_urls]
            results = await asyncio.gather(*crawl_tasks, return_exceptions=True)
            for res in results:
                if res and isinstance(res, str):
                    crawled_markdowns.append(res)
        
        # Combine standard search snippets with rich crawled markdown
        # CRITICAL: Always include search snippets even if crawling fails.
        # Tavily snippets alone contain enough info to extract person-company pairs.
        rich_context = []
        if crawled_markdowns:
            rich_context.append("--- FULL ARTICLE MARKDOWNS ---")
            rich_context.extend(crawled_markdowns)
        
        # Always include ALL search snippets with full content
        rich_context.append("\n--- SEARCH ENGINE SNIPPETS ---")
        # Include more snippet data — use 8000 chars instead of 4000
        rich_context.append(json.dumps(combined_results[:40], indent=1)[:8000])
        
        results_text = "\n\n".join(rich_context)[:12000]  # Keep under 12K to avoid 413 on Groq
        
        if not results_text.strip() or len(results_text) < 50:
            logger.warning("No usable content to extract candidates from")
            return []

        extract_prompt = CANDIDATE_EXTRACTION_PROMPT.format(
            objective=plan.objective,
            criteria=json.dumps(plan.criteria, indent=1),
            search_results=results_text
        )
        candidates = None

        # Try 1: Direct Groq API (fastest, most reliable for JSON extraction)
        try:
            from groq import AsyncGroq
            groq_key = os.getenv("GROQ_API_KEY", "")
            if groq_key:
                groq = AsyncGroq(api_key=groq_key)
                groq_resp = await groq.chat.completions.create(
                    model="openai/gpt-oss-120b",
                    messages=[
                        {"role": "system", "content": "You are a JSON extraction assistant. Return ONLY a valid JSON array. No markdown fences, no explanation, no preamble."},
                        {"role": "user", "content": extract_prompt}
                    ],
                    max_tokens=4000,
                    temperature=0.2
                )
                direct_raw = groq_resp.choices[0].message.content.strip()
                candidates = _extract_json_block(direct_raw)
                if isinstance(candidates, list):
                    logger.info(f"Direct Groq extraction succeeded: {len(candidates)} candidates")
                else:
                    logger.warning(f"Direct Groq extraction failed to parse. Raw (first 300): {direct_raw[:300]}")
                    candidates = None
        except Exception as groq_err:
            logger.warning(f"Direct Groq extraction error: {groq_err}")

        # Try 2: Direct Gemini API
        if not isinstance(candidates, list):
            try:
                import google.generativeai as genai
                api_key = os.getenv("GOOGLE_API_KEY", "")
                if api_key:
                    genai.configure(api_key=api_key)
                    model = genai.GenerativeModel("gemini-3.6-flash")
                    for attempt in range(3):
                        try:
                            resp = await model.generate_content_async(extract_prompt)
                            if resp and resp.text:
                                candidates = _extract_json_block(resp.text)
                                if isinstance(candidates, list):
                                    logger.info(f"Gemini extraction succeeded: {len(candidates)} candidates")
                                    break
                                else:
                                    logger.warning(f"Gemini extraction parse failed. Raw (first 300): {resp.text[:300]}")
                        except Exception as gem_err:
                            if "503" in str(gem_err) and attempt < 2:
                                await asyncio.sleep(3 * (attempt + 1))
                                continue
                            logger.warning(f"Gemini extraction error: {gem_err}")
                            break
            except Exception as e:
                logger.warning(f"Gemini setup failed: {e}")

        # Try 3: Fall back to pydantic_deep _call_llm (last resort)
        if not isinstance(candidates, list):
            try:
                raw = await self._call_llm(extract_prompt, tier="fast")
                raw_str = str(raw)
                candidates = _extract_json_block(raw_str)
                if isinstance(candidates, list):
                    logger.info(f"Pydantic-deep fallback extraction succeeded: {len(candidates)} candidates")
                else:
                    logger.warning(f"All extraction methods failed. Last raw (first 500): {raw_str[:500]}")
                    candidates = []
            except Exception as e:
                logger.warning(f"Pydantic-deep extraction failed: {e}")
                candidates = []

        # Deduplicate by name+company
        seen = set()
        unique = []
        for c in candidates:
            key = (c.get("name", "").lower().strip(), c.get("company", "").lower().strip())
            if key not in seen and c.get("name", "").strip() and c["name"] != "Unknown":
                seen.add(key)
                unique.append(c)

        logger.info(f"Discovery: {len(unique)} unique candidates extracted")
        return unique[:20]  # Cap at 20 candidates

    # ------------------------------------------------------------------
    # Step 3: Entity Resolution — Per-candidate investigation
    # ------------------------------------------------------------------

    async def _resolve_entity(
        self, candidate: Dict, plan: TaskPlan, status_callback=None
    ) -> ResolvedEntity:
        """
        Investigate a single candidate with targeted searches.
        Returns a fully-resolved entity with provenance.
        """
        name = candidate.get("name", "Unknown")
        company = candidate.get("company", "Unknown")
        role = candidate.get("role", "Unknown")
        source_url = candidate.get("source_url", "")
        snippet = candidate.get("snippet", "")

        logger.info(f"  Investigating: {name} @ {company}")

        # Run 2-3 targeted searches concurrently
        if name == "Unknown" or not name.strip():
            search_queries = [
                f'"{company}" (founder OR CEO OR co-founder) site:linkedin.com/in',
                f'"{company}" team about us founder',
            ]
        else:
            search_queries = [
                f'"{name}" "{company}" (founder OR CEO) site:linkedin.com/in',
                f'"{company}" company official website about',
            ]
            
        # Only search twitter & contact if we have a specific enough name
        if name != "Unknown" and " " in name:
            search_queries.append(f'"{name}" "{company}" twitter OR x.com')
            search_queries.append(f'"{name}" "{company}" contact OR email OR "personal website"')

        search_tasks = [
            asyncio.to_thread(_tavily_search, q, 3)
            for q in search_queries
        ]
        search_results = await asyncio.gather(*search_tasks, return_exceptions=True)

        # Collect all evidence
        evidence_items = []
        all_sources = [source_url] if source_url else []

        # From the original search result
        if snippet:
            evidence_items.append(f"Original search snippet: {snippet}")

        unique_evidence_urls = []
        for i, result in enumerate(search_results):
            if isinstance(result, Exception):
                continue
            for r in result:
                evidence_items.append(
                    f"Source [{r.get('url', '')}]: {r.get('title', '')} — {r.get('snippet', '')[:200]}"
                )
                url = r.get("url")
                if url:
                    all_sources.append(url)
                    if url not in unique_evidence_urls and "linkedin.com" not in url:
                        unique_evidence_urls.append(url)

        # --- Crawl4AI: 2-Hop Deep Crawling Engine (Hop-2) ---
        # Crawl the top verification URL (like the company about page)
        crawled_evidence = []
        top_evidence_urls = unique_evidence_urls[:2]
        if top_evidence_urls:
            if status_callback:
                await status_callback(f"Verifying {name} @ {company} by crawling {len(top_evidence_urls)} pages...")
            
            from app.services.crawl4ai_service import fetch_markdown
            logger.info(f"Crawling {len(top_evidence_urls)} verification URLs...")
            crawl_tasks = [fetch_markdown(url, max_length=15000) for url in top_evidence_urls]
            results = await asyncio.gather(*crawl_tasks, return_exceptions=True)
            for res in results:
                if res and isinstance(res, str):
                    crawled_evidence.append(res)
                    
        if crawled_evidence:
            evidence_items.append("\n--- FULL PAGE VERIFICATION CONTEXT ---")
            evidence_items.extend(crawled_evidence)

        # Use the strong model for entity resolution
        evidence_text = "\n".join(evidence_items)[:30000] # Increased context window
        resolution_prompt = ENTITY_RESOLUTION_PROMPT.format(
            name=name, company=company, role=role, evidence=evidence_text
        )

        raw = await self._call_llm(resolution_prompt, tier="strong")
        resolved_data = _extract_json_block(str(raw))

        if not resolved_data or not isinstance(resolved_data, dict):
            # Fallback: return with just the basic info
            return ResolvedEntity(
                name=SourcedField(value=name, confidence=0.5, sources=[source_url]),
                role=SourcedField(value=role, confidence=0.4, sources=[source_url]),
                company=SourcedField(value=company, confidence=0.5, sources=[source_url]),
                company_description=SourcedField(value=snippet[:200], confidence=0.3),
                identity_confidence=0.4,
            )

        # Build the resolved entity with provenance
        discovered_name = resolved_data.get("discovered_name")
        if discovered_name and discovered_name != "null":
            name = discovered_name
            
        identity_conf = float(resolved_data.get("identity_confidence", 0.5))

        # Try to discover email via guess_and_verify
        email_value = ""
        email_verified = False
        email_sources = []
        company_website = resolved_data.get("company_website")
        if company_website and name != "Unknown" and " " in name:
            parts = name.split()
            first_name = parts[0]
            last_name = parts[-1]
            try:
                from skills.lead_generation.find_founders.scripts.guess_and_verify_email import guess_and_verify
                email_result = await asyncio.to_thread(
                    guess_and_verify,
                    first_name=first_name,
                    last_name=last_name,
                    domain=company_website,
                    company_name=company,
                )
                if email_result.get("verified_email"):
                    email_value = email_result["verified_email"]
                    email_verified = email_result.get("status") == "verified"
                    email_sources = [f"Email discovery via {email_result.get('source', 'pattern')}"]
            except Exception as e:
                logger.warning(f"  Email discovery failed for {name}: {e}")

        linkedin_url = resolved_data.get("linkedin_url") or ""
        linkedin_verified = resolved_data.get("linkedin_verified", False)
        twitter_handle = resolved_data.get("twitter_handle") or ""
        twitter_verified = resolved_data.get("twitter_verified", False)

        # Filter out non-linkedin URLs
        if linkedin_url and "linkedin.com/in/" not in linkedin_url:
            linkedin_url = ""
            linkedin_verified = False

        entity = ResolvedEntity(
            name=SourcedField(value=name, confidence=identity_conf, verified=identity_conf >= 0.8, sources=all_sources[:3]),
            role=SourcedField(
                value=resolved_data.get("role_confirmed", role),
                confidence=identity_conf,
                sources=all_sources[:2],
            ),
            company=SourcedField(value=company, confidence=identity_conf, sources=all_sources[:3]),
            industry=SourcedField(value=resolved_data.get("industry", "Unknown"), confidence=0.7),
            location=SourcedField(value=resolved_data.get("location", "Unknown"), confidence=0.6),
            company_description=SourcedField(
                value=resolved_data.get("company_description", snippet[:200]),
                confidence=0.8 if resolved_data.get("company_description") else 0.3,
                sources=all_sources[:2],
            ),
            email=SourcedField(value=email_value, verified=email_verified, confidence=0.9 if email_verified else 0.3, sources=email_sources),
            linkedin=SourcedField(value=linkedin_url, verified=linkedin_verified, confidence=0.9 if linkedin_verified else 0.5),
            twitter=SourcedField(value=twitter_handle, verified=twitter_verified, confidence=0.8 if twitter_verified else 0.3),
            recent_news=SourcedField(value=resolved_data.get("recent_news") or "", confidence=0.6),
            identity_confidence=identity_conf,
        )

        return entity

    async def _resolve_all_entities(
        self, candidates: List[Dict], plan: TaskPlan, status_callback=None
    ) -> List[ResolvedEntity]:
        """Resolve all candidate entities concurrently with a semaphore."""
        if status_callback:
            await status_callback(f"Investigating {len(candidates)} candidates in parallel...")

        sem = asyncio.Semaphore(4)  # Max 4 concurrent investigations

        async def resolve_with_limit(candidate):
            async with sem:
                try:
                    return await self._resolve_entity(candidate, plan, status_callback=status_callback)
                except Exception as e:
                    logger.error(f"Entity resolution failed for {candidate.get('name')}: {e}")
                    return None

        tasks = [resolve_with_limit(c) for c in candidates]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]

    # ------------------------------------------------------------------
    # Step 4: Quality Gate
    # ------------------------------------------------------------------

    async def _quality_gate(
        self, entities: List[ResolvedEntity], plan: TaskPlan, status_callback=None
    ) -> List[ResolvedEntity]:
        """Validate resolved entities against the compiled criteria."""
        if status_callback:
            await status_callback(f"Running Quality Gate on {len(entities)} candidates...")

        # Prepare candidates for the LLM gate
        candidates_text = []
        for i, e in enumerate(entities):
            candidates_text.append({
                "index": i,
                "name": e.name.value,
                "role": e.role.value,
                "company": e.company.value,
                "industry": e.industry.value,
                "location": e.location.value,
                "identity_confidence": e.identity_confidence,
                "company_description": e.company_description.value[:150],
                "has_email": bool(e.email.value),
                "has_linkedin": bool(e.linkedin.value),
            })

        prompt = QUALITY_GATE_PROMPT.format(
            objective=plan.objective,
            criteria=json.dumps(plan.criteria, indent=1),
            candidates=json.dumps(candidates_text, indent=1),
        )

        raw = await self._call_llm(prompt, tier="strong")
        gate_results = _extract_json_block(str(raw))

        if not gate_results or not isinstance(gate_results, list):
            logger.warning("Quality Gate LLM returned invalid data. Using identity_confidence fallback.")
            # Fallback: pass entities with confidence >= 0.6
            for e in entities:
                e.gate_passed = e.identity_confidence >= 0.6
                e.quality_score = int(e.identity_confidence * 100)
            return [e for e in entities if e.gate_passed]

        # Apply gate results
        passed = []
        for item in gate_results:
            idx = item.get("index", -1)
            if 0 <= idx < len(entities):
                entity = entities[idx]
                entity.gate_passed = item.get("passes", False)
                entity.quality_score = item.get("score", 0)
                entity.why_selected = item.get("why_valuable", "")
                entity.gate_results = {
                    "reasoning": item.get("reasoning", ""),
                    "passes": item.get("passes", False),
                }
                if entity.gate_passed:
                    passed.append(entity)

        # Strict Enforcement: No fallback for unverified leads
        if not passed:
            logger.warning("Quality Gate rejected all candidates. Strict verification enforced, dropping all.")

        # Sort by quality score descending
        passed.sort(key=lambda e: e.quality_score, reverse=True)
        return passed

    # ------------------------------------------------------------------
    # Step 5: Research More Loop
    # ------------------------------------------------------------------

    async def _research_more(
        self, current_count: int, target: int, plan: TaskPlan, 
        existing_names: set, status_callback=None
    ) -> List[ResolvedEntity]:
        """Generate additional queries and find more candidates."""
        if status_callback:
            await status_callback(f"Need {target - current_count} more leads. Generating additional searches...")

        # Generate 2 more targeted queries
        extra_queries = []
        criteria = plan.criteria
        if criteria.get("country"):
            extra_queries.append(f"{criteria['country']} {criteria.get('industry', '')} startup founders 2025 2026 CEO")
        if criteria.get("company_status"):
            extra_queries.append(f"{criteria['company_status']} companies {criteria.get('country', '')} founders leadership team")
        if not extra_queries:
            extra_queries.append(f"{plan.objective} additional results founders")

        # Search
        search_tasks = [asyncio.to_thread(_tavily_search, q, 6) for q in extra_queries]
        results = await asyncio.gather(*search_tasks, return_exceptions=True)

        combined = []
        for r in results:
            if not isinstance(r, Exception):
                combined.extend(r)

        if not combined:
            return []

        # Extract new candidates (skip existing names)
        results_text = json.dumps(combined[:15], indent=1)[:4000]
        extract_prompt = CANDIDATE_EXTRACTION_PROMPT.format(
            objective=plan.objective,
            criteria=json.dumps(plan.criteria, indent=1),
            search_results=results_text,
        )
        raw = await self._call_llm(extract_prompt, tier="fast")
        new_candidates = _extract_json_block(str(raw))

        if not new_candidates or not isinstance(new_candidates, list):
            return []

        # Filter out already-seen names
        fresh = [
            c for c in new_candidates
            if c.get("name", "").lower().strip() not in existing_names
            and c.get("name", "").strip()
            and c.get("name") != "Unknown"
        ]

        if not fresh:
            return []

        # Resolve the new candidates
        new_entities = await self._resolve_all_entities(fresh[:8], plan, status_callback)
        return new_entities

    # ------------------------------------------------------------------
    # Convert ResolvedEntity → Lead (backward compatibility)
    # ------------------------------------------------------------------

    def _entity_to_lead(self, entity: ResolvedEntity) -> Lead:
        """Convert a ResolvedEntity to a Lead for CRM storage."""
        return Lead(
            name=entity.name.value,
            role=entity.role.value,
            company=entity.company.value,
            industry=entity.industry.value,
            location=entity.location.value,
            email=entity.email.value if entity.email.value else None,
            email_status="verified" if entity.email.verified else "unverified",
            linkedin_url=entity.linkedin.value if entity.linkedin.value else None,
            twitter_handle=entity.twitter.value if entity.twitter.value else None,
            summary=entity.company_description.value,
            recent_news=entity.recent_news.value,
            quality_score=entity.quality_score,
            team_members=[],
            identity_confidence=entity.identity_confidence,
            linkedin_verified=entity.linkedin.verified,
            twitter_verified=entity.twitter.verified,
            evidence_sources=entity.name.sources[:5],
            why_selected=entity.why_selected,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def generate_leads(
        self,
        user_id: str,
        message: str,
        max_results: int = 5,
        status_callback=None,
    ) -> LeadGenerationResult:
        """
        End-to-end lead generation pipeline with Task Intelligence.

        Steps:
          1. Task Compiler      → Parse user intent
          2. Discovery Phase    → Multi-query search, extract candidates
          3. Entity Resolution  → Per-candidate investigation
          4. Quality Gate       → Validate against criteria
          5. Research More      → If insufficient, iterate
          6. CRM Save           → Persist approved leads
        """
        observer = AgentObserver(agent_name="DeepSalesAgent_V3")
        observer.on_event({"event": "agent_started", "agent_name": "deep_sales_v3"})
        clear_last_search_error()

        # ── Step 1: Compile Task ──────────────────────────────────────
        if status_callback:
            await status_callback("Understanding request...")

        plan = await self._compile_task(message, max_results)
        observer.on_event({"event": "tool_call", "tool_name": "task_compiler"})

        if status_callback:
            await status_callback("Planning research strategy...")

        logger.info(f"Task Plan: objective='{plan.objective}', depth={plan.research_depth}, "
                     f"queries={len(plan.search_queries)}, criteria={plan.criteria}")

        # ── Step 2: Discovery Phase ───────────────────────────────────
        if status_callback:
            await status_callback(f"Searching sources & databases ({len(plan.search_queries)} queries)...")

        observer.on_event({"event": "tool_call", "tool_name": "discovery_search"})
        candidates = await self._discover_candidates(plan, status_callback)

        if not candidates:
            logger.warning("No candidates found from discovery phase")
            observer.finish(result={"leads": 0})
            observer.log_summary()
            search_err = get_last_search_error()
            return LeadGenerationResult(query=plan.objective, error=search_err)

        # ── Step 3: Entity Resolution ─────────────────────────────────
        if status_callback:
            await status_callback(f"Extracting {min(len(candidates), plan.max_results * 2)} candidates...")

        observer.on_event({"event": "agent_step"})
        # Investigate top N*2 candidates (we'll filter down)
        investigation_count = min(len(candidates), plan.max_results * 2)

        if status_callback:
            await status_callback(f"Deduplicating records...")

        if status_callback:
            await status_callback(f"Verifying identities & contact info for {investigation_count} candidates...")

        entities = await self._resolve_all_entities(
            candidates[:investigation_count], plan, status_callback
        )

        if not entities:
            logger.warning("Entity resolution returned no results")
            observer.finish(result={"leads": 0})
            observer.log_summary()
            search_err = get_last_search_error()
            return LeadGenerationResult(query=plan.objective, total_found=len(candidates), error=search_err)

        # ── Step 4: Quality Gate ──────────────────────────────────────
        if status_callback:
            await status_callback(f"Enriching data & checking evidence for {len(entities)} candidates...")

        observer.on_event({"event": "tool_call", "tool_name": "quality_gate"})

        if status_callback:
            await status_callback(f"Scoring quality & ranking fit...")

        approved = await self._quality_gate(entities, plan, status_callback)

        total_found = len(candidates)
        total_after_gate = len(approved)

        # ── Step 5: Research More Loop ────────────────────────────────
        if len(approved) < plan.max_results and plan.research_depth != "quick":
            existing_names = {e.name.value.lower().strip() for e in entities}
            more_entities = await self._research_more(
                len(approved), plan.max_results, plan, existing_names, status_callback
            )
            if more_entities:
                more_approved = await self._quality_gate(more_entities, plan)
                approved.extend(more_approved)
                total_found += len(more_entities)

        # Cap at max_results
        final_leads = approved[:plan.max_results]

        if not final_leads:
            logger.warning("No leads passed the Quality Gate (Strict Verification Enforced)")
            observer.finish(result={"leads_found": total_found, "leads_approved": 0})
            observer.log_summary()
            search_err = get_last_search_error()
            return LeadGenerationResult(
                query=plan.objective,
                total_found=total_found,
                total_vetted=0,
                total_saved=0,
                error=search_err
            )

        # ── Step 6: CRM Save ─────────────────────────────────────────
        if status_callback:
            await status_callback(f"Saving {len(final_leads)} verified leads to workspace...")

        observer.on_event({"event": "tool_call", "tool_name": "save_leads_to_crm"})

        # Convert to VettedLead for the save function
        vetted_leads = []
        for entity in final_leads:
            lead = self._entity_to_lead(entity)
            vetted_leads.append(VettedLead(
                lead=lead,
                agent_score=entity.quality_score,
                agent_reasoning=entity.why_selected or entity.gate_results.get("reasoning", ""),
                should_save=True,
            ))

        processed = await asyncio.to_thread(save_leads_to_crm, user_id, vetted_leads)

        # ── Step 7: Return Structured Result ──────────────────────────
        result = LeadGenerationResult(
            query=plan.objective,
            leads=processed,
            total_found=total_found,
            total_vetted=total_after_gate,
            total_saved=len(processed),
        )

        observer.on_event({"event": "agent_completed", "agent_name": "deep_sales_v3"})
        observer.finish(result=result.model_dump())
        observer.log_summary()

        return result


# Singleton
deep_sales_agent = DeepSalesAgent()
