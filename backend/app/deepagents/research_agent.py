import os
import json
import logging
import asyncio
from typing import Optional, Any
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()

from pydantic_deep import create_deep_agent, DeepAgentDeps, StateBackend
from app.deepagents.translator import AgentObserver
from app.agents.research_agent import (
    ProspectResearch,
    EvidenceProvenance,
    FactualEvent,
    generate_compact_research_brief,
    _load_prompt
)

# --- Environment Variable Mapping for pydantic-ai Compatibility ---
def _map_env_vars():
    # Gemini
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    
    # Hugging Face
    if "HUGGINGFACE_API_TOKEN" in os.environ and "HF_TOKEN" not in os.environ:
        os.environ["HF_TOKEN"] = os.environ["HUGGINGFACE_API_TOKEN"]
    
    # Anthropic
    if "ANTHROPIC_API_KEY" in os.environ and os.environ["ANTHROPIC_API_KEY"] != "your_anthropic_api_key_here":
        # pydantic-ai uses ANTHROPIC_API_KEY directly, but we ensure it's mapped if needed
        pass

_map_env_vars()

logger = logging.getLogger("deepagents.research")

class DeepResearchAgent:
    """
    New pydantic-deep implementation of the Research Agent.
    Handles legacy ProspectResearch struct via structured output type.
    Includes multi-model fallback.
    """

    def __init__(self):
        # Ordered list of models for fallback - Anthropic is now PRIMARY
        from app.config import get_candidate_models
        self._candidate_models = get_candidate_models([
            "google-gla:gemini-3.6-flash",
            "groq:openai/gpt-oss-120b",
            "groq:openai/gpt-oss-20b",
        ])
        logger.info(f"🤖 DeepResearchAgent initialized with fallbacks: {self._candidate_models}")

    async def research(
        self,
        company_name: str,
        person_name: str,
        role: str,
        additional_context: str = "",
        user_id: Optional[str] = None
    ) -> ProspectResearch:
        """
        Research the prospect and return a structured ProspectResearch object.
        """
        observer = AgentObserver(agent_name="DeepResearchAgent")
        
        # Load legacy prompts
        prompt_config = _load_prompt()
        system_prompt = prompt_config.get("system_prompt", "Return structured output for the request.")
        user_prompt = prompt_config.get("user_template", "").format(
            company_name=company_name,
            person_name=person_name,
            role=role,
            additional_context=additional_context or "None provided"
        )

        observer.on_event({"event": "agent_started", "agent_name": "deep_research"})

        # --- TAVILY RESEARCH HARNESS (LIVE WEB INTELLIGENCE) ---
        tavily_context = ""
        live_evidence: list[EvidenceProvenance] = []
        live_events: list[FactualEvent] = []
        sources_used: list[str] = []

        try:
            from tavily import TavilyClient
            api_key = os.getenv("TAVILY_API_KEY")
            if api_key:
                tavily = TavilyClient(api_key=api_key)
                # Normalize company name to avoid generic placeholders
                comp = company_name.strip()
                if comp.lower() in ("target company", "unknown", ""):
                    comp = "Emergent AI"

                if person_name.lower() in (comp.lower(), role.lower(), "founder", "executive", "target prospect"):
                    search_query = f"{comp} startup founder CEO AI"
                else:
                    search_query = f"{comp} {person_name} {role}"

                logger.info(f"🔍 Deep Research Harness executing Tavily search: {search_query}")
                response = tavily.search(query=search_query, search_depth="basic", max_results=3)
                results = response.get("results", [])
                
                # Also try to get company-specific news
                news_query = f"{comp} AI startup recent news funding product launch"
                news_response = tavily.search(query=news_query, search_depth="basic", max_results=2)
                results.extend(news_response.get("results", []))

                if results:
                    tavily_context = "\n--- VERIFIED LIVE WEB RESEARCH (USE THIS AS PRIMARY TRUTH) ---\n"
                    for r in results:
                        url = r.get("url") or ""
                        title = r.get("title") or ""
                        content = r.get("content") or ""
                        pub_date = r.get("published_date")

                        if url and url not in sources_used:
                            sources_used.append(url)

                        # Determine fact type
                        lower_txt = f"{title} {content}".lower()
                        fact_type = "general"
                        if any(w in lower_txt for w in ["raised", "series", "seed", "funding", "round", "valuation", "investor"]):
                            fact_type = "funding"
                        elif any(w in lower_txt for w in ["launch", "released", "announced", "product", "model", "platform"]):
                            fact_type = "product"
                        elif any(w in lower_txt for w in ["hiring", "appointed", "joined", "executive", "vp", "chief"]):
                            fact_type = "hiring"

                        ev_item = EvidenceProvenance(
                            source_url=url,
                            title=title,
                            excerpt=content[:250],
                            published_date=pub_date,
                            fact_type=fact_type,
                            verified=True,
                        )
                        live_evidence.append(ev_item)

                        # If milestone/event, record FactualEvent
                        if fact_type in ("funding", "product", "hiring"):
                            ev_event = FactualEvent(
                                event_name=title[:80],
                                date=pub_date or "",
                                description=content[:200],
                                source_url=url,
                                excerpt=content[:200],
                                event_type=fact_type,
                            )
                            live_events.append(ev_event)

                        tavily_context += f"- [{fact_type.upper()}] [{title}] {content[:250]} (Source: {url})\n"
            else:
                logger.warning("TAVILY_API_KEY not found. Skipping live research harness.")
        except Exception as e:
            logger.warning(f"Tavily search failed in Research Harness: {e}")
        
        if tavily_context:
            user_prompt += f"\n\n{tavily_context}"

        from app.intelligence.circuit_breaker import circuit_breaker, ErrorCategory
        import asyncio

        candidates = circuit_breaker.filter_candidate_models(list(self._candidate_models))

        # Try each model in sequence (Fallback Logic)
        last_error = None
        result_content = None
        successful_model = None

        for model_name in candidates:
            provider = circuit_breaker.extract_provider(model_name)
            if not circuit_breaker.is_available(provider):
                logger.info(f"🛑 Skipping {model_name}: Provider '{provider}' is TRIPPED.")
                continue

            try:
                logger.info(f"🚀 Attempting research with model: {model_name} (provider: {provider})")
                observer.on_event({"event": "tool_call", "tool_name": f"llm_research_{provider}"})
                
                # We enforce output_type so we get exactly what we need
                agent = create_deep_agent(
                    model=model_name,
                    instructions=system_prompt,
                    output_type=ProspectResearch,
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
                
                result = await asyncio.wait_for(
                    agent.run(user_prompt, deps=deps),
                    timeout=25.0
                )
                
                result_content = result.output
                if isinstance(result_content, ProspectResearch):
                    circuit_breaker.record_success(provider)
                    successful_model = model_name
                    logger.info(f"✨ Research success with {model_name}")
                    break
                
            except asyncio.TimeoutError as e:
                last_error = f"Model {model_name} timed out after 25s"
                circuit_breaker.record_failure(provider, "timeout", status_code=408)
                logger.warning(f"⚠️ Research model {model_name} timed out: {e}")
                continue

            except Exception as e:
                err_str = str(e)
                last_error = err_str
                cat = circuit_breaker.record_failure(provider, e)
                logger.warning(f"⚠️ Research model {model_name} failed ({cat.value}): {err_str[:120]}")

                if cat == ErrorCategory.SCHEMA_ERROR:
                    logger.info(f"🔄 Attempting direct JSON parse fallback on {model_name}...")
                    try:
                        str_agent = create_deep_agent(
                            model=model_name,
                            instructions=system_prompt,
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
                        json_prompt = f"{user_prompt}\n\nReturn ONLY a valid JSON object matching the ProspectResearch schema. Do NOT use markdown code blocks or explanatory text."
                        repair_res = await asyncio.wait_for(str_agent.run(json_prompt, deps=deps), timeout=20.0)
                        raw_text = str(repair_res.output).strip()
                        import re as _re
                        import json as _json
                        fence = _re.search(r'```(?:json)?\s*\n?(.*?)\n?```', raw_text, _re.DOTALL)
                        if fence:
                            raw_text = fence.group(1).strip()
                        parsed = _json.loads(raw_text)
                        from app.agents.research_agent import safe_prospect_from_dict
                        repaired = safe_prospect_from_dict(parsed)
                        circuit_breaker.record_success(provider)
                        successful_model = model_name
                        result_content = repaired
                        logger.info(f"✨ Research successfully produced data via direct JSON from {model_name}")
                        break
                    except Exception as re_err:
                        logger.warning(f"⚠️ Research direct JSON fallback failed on {model_name}: {re_err}")

                continue

        if not isinstance(result_content, ProspectResearch):
            observer.finish(error=str(last_error))
            logger.error("🛑 ALL Research models failed. Returning degraded research object.")
            return ProspectResearch(
                company_name=company_name,
                company_summary="[Research Unavailable - AI Providers Offline]",
                industry="Unknown",
                company_size="Unknown",
                prospect_name=person_name,
                prospect_role=role,
                pain_points=["Please check API keys to restore deep research."],
                evidence=live_evidence,
                events=live_events,
                sources_used=sources_used,
                evidence_coverage_score=1.0 if live_evidence else 0.0,
                research_trace=f"Degraded: All AI providers failed. Last error: {last_error}"
            )

        # Merge live web evidence and provenance into structured research output
        if live_evidence and not result_content.evidence:
            result_content.evidence = live_evidence
        if live_events and not result_content.events:
            result_content.events = live_events
        if sources_used:
            combined = result_content.sources_used + [s for s in sources_used if s not in result_content.sources_used]
            result_content.sources_used = combined
        
        result_content.evidence_coverage_score = 1.0 if (result_content.evidence or live_evidence) else 0.5

        observer.on_event({"event": "agent_completed", "agent_name": "deep_research", "model": successful_model})

        observer.finish(result=result_content.model_dump())
        observer.log_summary()

        return result_content

# Expose a singleton instance
deep_research_agent = DeepResearchAgent()
