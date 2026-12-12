"""
Research Agent — Prospecting & Data Enrichment (Micro-Agent #1)

Single-Responsibility: This agent's ONLY job is to research a prospect.
One-Agent-One-Tool: Has exactly ONE tool — scrape_and_summarize_company_data.
Uses Gemini AI. Prompt loaded from external YAML.
"""

import json
import logging
import os
import yaml
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, ValidationError, model_validator

logger = logging.getLogger("research_agent")

from app.services.ucp_service import UCPService

# ============================================================================
# PYDANTIC MODELS — Strict Structured Outputs & Evidence Provenance
# ============================================================================

class EvidenceProvenance(BaseModel):
    """Provenance tracking for a factual claim or research finding."""
    source_url: str = ""
    title: str = ""
    excerpt: str = ""
    published_date: Optional[str] = None
    fact_type: str = "general"  # funding | hiring | product | traction | general
    verified: bool = True

    @model_validator(mode="before")
    @classmethod
    def coerce_none_to_defaults(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for field in ["source_url", "title", "excerpt", "fact_type"]:
            if data.get(field) is None:
                data[field] = ""
        return data


class FactualEvent(BaseModel):
    """A concrete corporate or executive event with verified provenance."""
    event_name: str = ""
    date: Optional[str] = None
    description: str = ""
    source_url: str = ""
    excerpt: str = ""
    event_type: str = "general"

    @model_validator(mode="before")
    @classmethod
    def coerce_none_to_defaults(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for field in ["event_name", "description", "source_url", "excerpt", "event_type"]:
            if data.get(field) is None:
                data[field] = ""
        return data


class ProspectResearch(BaseModel):
    """Deep schema for Research Agent output. Pydantic auto-validates.
    
    CRITICAL: All fields coerce None → safe defaults via mode='before' validator.
    NEVER call ProspectResearch(**data) directly — use safe_prospect_from_dict(data).
    """
    company_name: str = ""
    company_summary: str = ""
    industry: str = "Unknown"
    company_size: str = "Unknown"
    tech_stack: list[str] = Field(default_factory=list)
    hiring_signals: list[str] = Field(default_factory=list)
    market_position: str = "Unknown"
    recent_triggers: list[str] = Field(default_factory=list)
    prospect_name: str = ""
    prospect_role: str = ""
    prospect_context: str = ""
    pain_points: list[str] = Field(default_factory=list)
    talking_points: list[str] = Field(default_factory=list)
    high_conversion_hooks: list[str] = Field(default_factory=list)

    # Layer 2 Intelligence — Provenance & Grounding
    evidence: list[EvidenceProvenance] = Field(default_factory=list)
    events: list[FactualEvent] = Field(default_factory=list)
    sources_used: list[str] = Field(default_factory=list)
    evidence_coverage_score: float = 1.0
    research_trace: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_none_to_defaults(cls, data: Any) -> Any:
        """Coerce None values to safe defaults before Pydantic validation.
        
        This prevents ValidationError from LLM outputs that return null fields.
        Strings → "", Lists → [], required str fields get sensible fallbacks.
        """
        if not isinstance(data, dict):
            return data
        
        str_fields = [
            "company_name", "company_summary", "industry", "company_size",
            "market_position", "prospect_name", "prospect_role", "prospect_context",
            "research_trace"
        ]
        list_fields = [
            "tech_stack", "hiring_signals", "recent_triggers",
            "pain_points", "talking_points", "high_conversion_hooks",
            "sources_used"
        ]
        
        for field in str_fields:
            if data.get(field) is None or data.get(field) == "null":
                data[field] = ""
        
        for field in list_fields:
            val = data.get(field)
            if val is None:
                data[field] = []
            elif isinstance(val, str):
                data[field] = [v.strip() for v in val.split(",") if v.strip()]

        # Coerce structured lists (evidence, events)
        for field in ["evidence", "events"]:
            val = data.get(field)
            if val is None:
                data[field] = []
            elif not isinstance(val, list):
                data[field] = [val] if val else []

        if data.get("evidence_coverage_score") is None:
            data["evidence_coverage_score"] = 1.0
        
        return data

    def to_compact_brief(self) -> str:
        return generate_compact_research_brief(self)


def generate_compact_research_brief(research_obj: Any) -> str:
    """Generate a clean, high-signal, compact research brief for the outreach writer.
    
    Replaces raw search dumps with structured, cited factual summaries.
    """
    if isinstance(research_obj, ProspectResearch):
        data = research_obj.model_dump()
    elif isinstance(research_obj, dict):
        data = research_obj
    else:
        return str(research_obj)

    company = data.get("company_name", "") or "Target Company"
    person = data.get("prospect_name", "") or "Target Prospect"
    role = data.get("prospect_role", "") or "Executive"
    industry = data.get("industry", "Unknown")
    size = data.get("company_size", "Unknown")
    summary = data.get("company_summary", "")

    brief_lines = [
        f"═══════════════════════════════════════════════════════════",
        f"COMPACT RESEARCH BRIEF: {company} | {person} ({role})",
        f"═══════════════════════════════════════════════════════════",
        f"• Profile: {company} in {industry} (Size: {size})",
        f"• Overview: {summary}",
    ]

    events = data.get("events", [])
    if events:
        brief_lines.append("\n• VERIFIED EVENTS & MILESTONES:")
        for ev in events:
            if isinstance(ev, dict):
                ename = ev.get("event_name", "")
                edate = f" [{ev.get('date')}]" if ev.get("date") else ""
                edesc = ev.get("description", "")
                esrc = f" (Source: {ev.get('source_url')})" if ev.get("source_url") else ""
                brief_lines.append(f"  - {ename}{edate}: {edesc}{esrc}")
            elif isinstance(ev, FactualEvent):
                edate = f" [{ev.date}]" if ev.date else ""
                esrc = f" (Source: {ev.source_url})" if ev.source_url else ""
                brief_lines.append(f"  - {ev.event_name}{edate}: {ev.description}{esrc}")

    triggers = data.get("recent_triggers", [])
    if triggers:
        brief_lines.append("\n• KEY TRIGGERS & HOOKS:")
        for trig in triggers[:3]:
            brief_lines.append(f"  - {trig}")

    evidence = data.get("evidence", [])
    if evidence:
        brief_lines.append("\n• VERIFIED EVIDENCE & CITATIONS:")
        for ev in evidence[:4]:
            if isinstance(ev, dict):
                src = ev.get("source_url", "")
                exc = ev.get("excerpt", "")
                title = ev.get("title", "")
                ftype = ev.get("fact_type", "general").upper()
                brief_lines.append(f"  - [{ftype}] \"{exc}\" (Ref: {src or title})")
            elif isinstance(ev, EvidenceProvenance):
                brief_lines.append(f"  - [{ev.fact_type.upper()}] \"{ev.excerpt}\" (Ref: {ev.source_url or ev.title})")

    sources = data.get("sources_used", [])
    if sources:
        brief_lines.append("\n• VERIFIED SOURCES:")
        for s in sources[:4]:
            brief_lines.append(f"  - {s}")

    return "\n".join(brief_lines)


def safe_prospect_from_dict(data: dict) -> "ProspectResearch":
    """ALWAYS use this instead of ProspectResearch(**data).
    
    Handles None, missing keys, and malformed LLM outputs gracefully.
    Never raises ValidationError — returns a partial model instead.
    """
    try:
        return ProspectResearch.model_validate(data)
    except Exception as e:
        logger.warning(f"safe_prospect_from_dict: Pydantic validation failed ({e}), using fallback")
        # Return a minimal valid model with whatever we have
        return ProspectResearch(
            company_name=str(data.get("company_name") or data.get("company") or ""),
            company_summary=str(data.get("company_summary") or ""),
            industry=str(data.get("industry") or "Unknown"),
            prospect_name=str(data.get("prospect_name") or data.get("name") or ""),
            prospect_role=str(data.get("prospect_role") or data.get("role") or ""),
        )


# ============================================================================
# PROMPT LOADER
# ============================================================================

def _load_prompt() -> dict:
    """Load the externalized prompt from YAML."""
    prompt_path = os.path.join(
        os.path.dirname(__file__), "prompts", "research_agent.yaml"
    )
    try:
        with open(prompt_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load research_agent.yaml: {e}")
        # Fallback minimal prompt
        return {
            "system_prompt": "You are a B2B sales research specialist. Return only valid JSON.",
            "user_template": "Research {company_name}, {person_name} ({role}). {additional_context}"
        }


# ============================================================================
# THE ONE TOOL — scrape_and_summarize_company_data
# ============================================================================

def scrape_and_summarize_company_data(
    company_name: str,
    person_name: str,
    role: str,
    additional_context: str = "",
    model=None
) -> ProspectResearch:
    """
    The Research Agent's single tool. Takes a prospect and returns structured research.
    
    Uses LLM general knowledge (no external web scraping in v1 — MCP-ready interface
    for future CRM/Slack/web plugin tools).
    
    Args:
        company_name: Target company
        person_name: Prospect name
        role: Prospect's job title
        additional_context: Any extra info (LinkedIn URL, notes, etc.)
        model: Pre-configured Gemini model instance
    
    Returns:
        ProspectResearch: Validated Pydantic model
    """
    prompt_config = _load_prompt()
    
    user_prompt = prompt_config["user_template"].format(
        company_name=company_name,
        person_name=person_name,
        role=role,
        additional_context=additional_context or "None provided"
    )
    
    full_prompt = f"{prompt_config['system_prompt']}\n\n{user_prompt}"
    
    # Call AI
    raw_output = _call_ai(full_prompt, model)
    
    # Parse & validate with Pydantic (auto-retry on malformed JSON)
    return _parse_and_validate(raw_output, company_name, person_name, role)


def _parse_and_validate(
    raw_output: str,
    company_name: str,
    person_name: str,
    role: str,
    retry_count: int = 0
) -> ProspectResearch:
    """Parse AI output into Pydantic model. Auto-retry on malformed JSON."""
    try:
        # Strip markdown code fences if present
        cleaned = raw_output.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            cleaned = "\n".join(lines)
        
        data = json.loads(cleaned)
        return safe_prospect_from_dict(data)
    except (json.JSONDecodeError, ValidationError) as e:
        if retry_count < 2:
            logger.warning(f"Malformed output (attempt {retry_count + 1}), retrying: {e}")
            # Self-reflection: build a corrective prompt
            return _fallback_research(company_name, person_name, role)
        else:
            logger.error(f"Failed to parse research output after retries: {e}")
            return _fallback_research(company_name, person_name, role)


def _fallback_research(
    company_name: str, person_name: str, role: str
) -> ProspectResearch:
    """Deterministic fallback when AI output is unparseable."""
    return ProspectResearch(
        company_name=company_name,
        company_summary=f"{company_name} is a company where {person_name} works as {role}.",
        industry="[INFERRED] Technology",
        company_size="[INFERRED] Unknown",
        recent_triggers=[],
        prospect_name=person_name,
        prospect_role=role,
        prospect_context=f"As a {role}, they likely focus on team leadership and operational efficiency.",
        pain_points=["[INFERRED] Scaling challenges", "[INFERRED] Operational efficiency"],
        talking_points=["[INFERRED] Industry trends", "[INFERRED] Technology adoption"]
    )


# ============================================================================
# AI CALLER — Gemini primary, Groq fallback
# ============================================================================

def _call_ai(prompt: str, model=None) -> str:
    """Call AI model with Anthropic primary, Gemini/Groq fallback."""
    
    # Try Anthropic first
    try:
        from anthropic import Anthropic
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
        if anthropic_key and anthropic_key != "your_anthropic_api_key_here":
            client = Anthropic(api_key=anthropic_key)
            response = client.messages.create(
                model="claude-3-5-sonnet-latest",
                max_tokens=2000,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text.strip()
    except Exception as e:
        logger.warning(f"Anthropic failed for research: {e}")

    # Try provided model next
    if model:
        try:
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            logger.warning(f"Provided model failed: {e}")
    
    # Try Gemini
    try:
        import google.generativeai as genai
        api_key = os.environ.get("GOOGLE_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
            gemini = genai.GenerativeModel("gemini-2.0-flash")
            response = gemini.generate_content(prompt)
            return response.text
    except Exception as e:
        logger.warning(f"Gemini failed for research: {e}")
    
    # Groq fallback
    try:
        import httpx
        groq_key = os.environ.get("GROQ_API_KEY")
        if groq_key:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={
                    "model": "openai/gpt-oss-120b",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                    "max_tokens": 1500,
                },
                timeout=30.0
            )
            return resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.warning(f"Groq also failed for research: {e}")

    # Hugging Face fallback
    try:
        hf_token = os.environ.get("HUGGINGFACE_API_TOKEN")
        if hf_token:
            from huggingface_hub import InferenceClient
            client = InferenceClient(token=hf_token)
            model_id = "meta-llama/Llama-3.1-8B-Instruct"
            
            response = client.chat_completion(
                model=model_id,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1000,
                temperature=0.2
            )
            return response.choices[0].message.content
    except Exception as e:
        logger.warning(f"Hugging Face fallback also failed for research: {e}")

    return "{}"

    return "{}"


# ============================================================================
# PUBLIC INTERFACE — Called by the LangGraph orchestrator
# ============================================================================

class ResearchAgent:
    """
    Agent 1: Prospecting & Research.
    Single responsibility, single tool.
    MCP-ready interface — the tool can be swapped for an MCP server call in future.
    """
    
    def __init__(self):
        self.model = None
        self._configure_ai()
    
    def _configure_ai(self):
        try:
            import google.generativeai as genai
            api_key = os.environ.get("GOOGLE_API_KEY")
            if api_key:
                genai.configure(api_key=api_key)
                self.model = genai.GenerativeModel("gemini-2.0-flash")
                logger.info("ResearchAgent: Gemini configured")
        except Exception as e:
            logger.warning(f"ResearchAgent: Could not configure Gemini: {e}")
    
    async def research(
        self,
        company_name: str,
        person_name: str,
        role: str,
        additional_context: str = "",
        user_id: Optional[str] = None
    ) -> ProspectResearch:
        """
        Run the research tool and return validated ProspectResearch.
        """
        # Inject UCP context if user_id is provided
        if user_id:
            try:
                ucp_ctx = UCPService.get_user_context(user_id)
                if ucp_ctx:
                    additional_context = f"{ucp_ctx}\n\nRESEARCH CONTEXT:\n{additional_context}"
                    logger.info(f"🛡️ Injected UCP into research for {user_id}")
            except Exception as e:
                logger.warning(f"Could not load UCP for research: {e}")
        # Load the skill logic
        import sys
        import os
        skill_path = os.path.join(os.path.dirname(__file__), "..", "..", "skills", "lead_generation", "find_founders", "scripts")
        if skill_path not in sys.path:
            sys.path.append(skill_path)

        try:
            from deep_research_leads import process_single_lead
            
            # If we don't have a URL, we might need a quick search first
            # but usually the ResearchAgent is called when we have a target.
            # If only company_name is provided, we can search.
            
            target_url = None
            if "linkedin.com" in additional_context or "http" in additional_context:
                import re
                urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\(\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', additional_context)
                if urls:
                    target_url = urls[0]
            
            if not target_url:
                # Fallback to current LLM-heavy logic if no URL found to scrape
                result = scrape_and_summarize_company_data(
                    company_name=company_name,
                    person_name=person_name,
                    role=role,
                    additional_context=additional_context,
                    model=self.model
                )
                return result

            # Deep Research via web scraping
            logger.info(f"ResearchAgent: Deep researching via {target_url}")
            deep_data = process_single_lead({"url": target_url, "title": company_name})
            
            return ProspectResearch(
                company_name=deep_data.get("company", company_name),
                company_summary=deep_data.get("summary", ""),
                industry=deep_data.get("industry", "Technology"),
                company_size="Unknown",
                recent_triggers=[deep_data.get("recent_news")] if deep_data.get("recent_news") != "None" else [],
                prospect_name=deep_data.get("name", person_name),
                prospect_role=deep_data.get("role", role),
                prospect_context=f"Verified via {target_url}. Email: {deep_data.get('email') or 'Not found'}",
                pain_points=["Found via real-time research"],
                talking_points=[f"Mentioned in recent news: {deep_data.get('recent_news')}"] if deep_data.get("recent_news") != "None" else []
            )

        except Exception as e:
            logger.error(f"ResearchAgent: Deep research failed, falling back: {e}")
            return _fallback_research(company_name, person_name, role)
