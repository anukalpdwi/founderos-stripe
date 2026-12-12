"""
Tavily Search — AI-Optimized Lead Discovery

Searches Tavily for company/person websites AND LinkedIn profiles
matching the user's ICP (Ideal Customer Profile).

Uses the `tavily-python` library. Requires TAVILY_API_KEY in .env.
"""

import argparse
import json
import sys
import os
import logging
from pathlib import Path
from dotenv import load_dotenv

# Add backend root to sys.path so 'app' module can be imported
# This script is located at: backend/skills/lead_generation/find_founders/scripts/search_leads.py
_script_dir = Path(__file__).resolve().parent
_current = _script_dir
backend_path = None
for _ in range(6):
    if (_current / "app").exists() and (_current / "main.py").exists():
        backend_path = str(_current)
        break
    _current = _current.parent

if backend_path and backend_path not in sys.path:
    sys.path.append(backend_path)

# Resolve .env from the project root regardless of CWD (subprocess-safe)
# We walk UP from the script dir to find the first .env
_current = _script_dir
for _ in range(7):
    _env_candidate = _current / ".env"
    if _env_candidate.exists():
        load_dotenv(_env_candidate, override=True)
        # Verify Tavily key is loaded
        if os.getenv("TAVILY_API_KEY"):
            break
    _current = _current.parent
else:
    load_dotenv()  # last-resort fallback

# Import resilient AI call (asynchronously if needed)
try:
    from app.services.model_router import call_ai_resilient
except ImportError:
    call_ai_resilient = None

logger = logging.getLogger("tavily_search")


def _sharpen_query_with_ai_sync(query: str) -> str:
    """
    Synchronous version of query sharpening.
    """
    from app.services.model_router import call_ai_resilient_sync
    
    prompt = f"""
    Transform this natural language lead search request into 3-5 high-intent search keywords.
    Remove filler words like "Find me", "Leads of", "who are", etc.
    Focus on: Industry, Role, and Location.
    
    REQUEST: "{query}"
    
    RETURN ONLY THE KEYWORDS.
    """
    
    try:
        sharp_query = call_ai_resilient_sync("data_extraction", prompt)
        if sharp_query and len(sharp_query) > 2:
            logger.info(f"✨ AI Sharpened Query: '{query}' -> '{sharp_query}'")
            return sharp_query
    except Exception as e:
        logger.warning(f"Query sharpening failed: {e}")
    
    return query


def search_leads(query: str, max_results: int = 10) -> dict:
    from app.services.model_router import call_ai_resilient_sync
    
    # ─── Step 0: Sharpen Query ───
    # Use sync wrapper so we don't need asyncio.run here
    sharpened_base = _sharpen_query_with_ai_sync(query)

    try:
        from tavily import TavilyClient
    except ImportError:
        return {
            "error": "tavily-python not installed. Run: pip install tavily-python",
            "results": [],
            "linkedin_profiles": []
        }

    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return {
            "error": "TAVILY_API_KEY not found in environment. Please add it to your .env file.",
            "results": [],
            "linkedin_profiles": []
        }

    tavily = TavilyClient(api_key=api_key)
    results = []
    linkedin_profiles = []

    # --- CACHE LAYER: Check if we already have this data ---
    try:
        from app.services.search_cache import cache_get, cache_set
        _cache_available = True
    except ImportError:
        _cache_available = False

    # ─── Search 1: General Web Results (ICP-sharpened) ───
    # Append leadership keywords so Tavily finds pages with actual people
    web_query = f"{sharpened_base} founder OR CEO OR \"about us\" OR \"our team\""

    cached_web = cache_get(web_query, "tavily_web") if _cache_available else None
    if cached_web:
        results = cached_web
        logger.info(f"💰 Cache hit for web search — saved 1 Tavily API call")
    else:
        try:
            web_search = tavily.search(
                query=web_query,
                search_depth="advanced",
                max_results=max_results
            )
            for r in web_search.get("results", []):
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": r.get("content", "")
                })
            # Cache the results
            if _cache_available and results:
                cache_set(web_query, results, "tavily_web", ttl_hours=24)
        except Exception as e:
            logger.warning(f"Web search failed: {e}")
            results.append({"error": f"Web search failed: {str(e)}"})

    # ─── Search 2: LinkedIn Profile Discovery ───
    linkedin_query = f'site:linkedin.com/in {sharpened_base}'

    cached_li = cache_get(linkedin_query, "tavily_linkedin") if _cache_available else None
    if cached_li:
        linkedin_profiles = cached_li
        logger.info(f"💰 Cache hit for LinkedIn search — saved 1 Tavily API call")
    else:
        try:
            li_search = tavily.search(
                query=linkedin_query,
                search_depth="advanced",
                max_results=max_results
            )
            for r in li_search.get("results", []):
                url = r.get("url", "")
                if "linkedin.com/in" in url.lower():
                    linkedin_profiles.append({
                        "title": r.get("title", ""),
                        "url": url,
                        "snippet": r.get("content", "")
                    })
            # Cache the results
            if _cache_available and linkedin_profiles:
                cache_set(linkedin_query, linkedin_profiles, "tavily_linkedin", ttl_hours=24)
        except Exception as e:
            logger.warning(f"LinkedIn search failed: {e}")

    output = {
        "query": query,
        "sharpened_query": sharpened_base,
        "total_results": len(results),
        "total_linkedin_profiles": len(linkedin_profiles),
        "results": results,
        "linkedin_profiles": linkedin_profiles
    }

    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Search Tavily for leads matching an ICP. Returns web results + LinkedIn profiles."
    )
    parser.add_argument(
        "--query", type=str, required=True,
        help="Natural language ICP description, e.g. 'AI startup founders in San Francisco'"
    )
    parser.add_argument(
        "--max_results", type=int, default=10,
        help="Maximum results per search type (default: 10)"
    )

    args = parser.parse_args()
    output = search_leads(args.query, args.max_results)
    print(json.dumps(output, indent=2))
