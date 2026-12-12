"""
Agentic Scraper — LLM-Powered Web Page Extraction

Fetches raw HTML from a URL, cleans it with BeautifulSoup,
then passes the meaningful text to Gemini/Groq to extract
structured lead data as JSON.

Smart truncation: strips navigation, footer, scripts, and keeps
~4000 chars of relevant content to fit LLM context windows.
"""

import argparse
import json
import sys
import os
import logging
import warnings
from pathlib import Path

# Add backend root to sys.path so 'app' module can be imported
# This script is located at: backend/skills/lead_generation/find_founders/scripts/scrape_company.py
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

# Import resilient AI caller
try:
    from app.services.model_router import call_ai_resilient
except ImportError:
    call_ai_resilient = None

warnings.filterwarnings("ignore")

logger = logging.getLogger("scrape_company")

# Maximum text chars to send to the LLM (keeps token usage low)
MAX_TEXT_CHARS = 6000


def _fetch_html(url: str) -> str:
    """Fetch raw HTML from a URL with a browser-like User-Agent."""
    import requests
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    response = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
    response.raise_for_status()
    return response.text


def _clean_html(raw_html: str) -> str:
    """
    Extract meaningful text from HTML using BeautifulSoup.
    Strips scripts, styles, nav, footer, and other noise.
    Returns truncated clean text.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw_html, "html.parser")

    # Remove non-content elements
    for tag in soup.find_all(["script", "style", "nav", "footer", "header",
                              "noscript", "iframe", "svg", "form"]):
        tag.decompose()

    # Try to find the main content area first
    main_content = (
        soup.find("main") or
        soup.find("article") or
        soup.find(attrs={"role": "main"}) or
        soup.find(id=lambda x: x and "content" in x.lower() if x else False) or
        soup.find(class_=lambda x: x and "content" in " ".join(x).lower() if x else False)
    )

    if main_content:
        text = main_content.get_text(separator="\n", strip=True)
    else:
        text = soup.get_text(separator="\n", strip=True)

    # Clean up: remove excessive whitespace and blank lines
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    clean_text = "\n".join(lines)

    # Smart truncation to stay within LLM token budget
    if len(clean_text) > MAX_TEXT_CHARS:
        clean_text = clean_text[:MAX_TEXT_CHARS] + "\n\n[... content truncated for LLM processing ...]"

    return clean_text


# Combined with natively async call_ai_resilient inside scrape_and_extract

    return "{}"


def _find_about_links(raw_html: str, base_url: str) -> list:
    """Find potential 'About', 'Team', or 'Company' links in the HTML."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin
    
    soup = BeautifulSoup(raw_html, "html.parser")
    about_links = []
    
    # Common keywords for team/about pages
    keywords = ["about", "team", "people", "company", "leadership", "founder", "crew"]
    
    for a in soup.find_all("a", href=True):
        text = a.get_text().lower().strip()
        href = a["href"].lower()
        
        if any(kw in text or kw in href for kw in keywords):
            full_url = urljoin(base_url, a["href"])
            # Ensure it's on the same domain
            if full_url not in about_links and base_url.split("://")[1].split("/")[0] in full_url:
                about_links.append(full_url)
                
    return about_links


async def _fetch_with_camofox(url: str) -> dict:
    """Fetch page content using Camofox BrowserService."""
    from app.services.browser import browser_service
    import uuid
    
    user_id = f"research_{uuid.uuid4().hex[:8]}"
    tab_id = await browser_service.create_tab(user_id, url)
    
    try:
        # Get accessibility snapshot
        snapshot_data = await browser_service.get_snapshot(tab_id, user_id)
        # Also get raw links for depth-crawling if needed
        # (Camofox snapshot often includes links, but we can be explicit)
        return {
            "snapshot": snapshot_data.get("snapshot", ""),
            "url": snapshot_data.get("url", url),
            "user_id": user_id,
            "tab_id": tab_id
        }
    except Exception as e:
        logger.error(f"Camofox fetch failed: {e}")
        await browser_service.close_tab(tab_id, user_id)
        raise


def _scrape_with_tinyfish(url: str) -> dict:
    """Scrape and extract structured lead info using TinyFish REST Agent API."""
    import requests

    api_key = os.getenv("TINYFISH_API_KEY")
    if not api_key:
        raise ValueError("TINYFISH_API_KEY is not set")

    headers = {
        "X-API-Key": api_key,
        "Content-Type": "application/json"
    }

    goal = (
        "Identify the founder or key executive's full name, role/title, company name, "
        "official company website domain, clean 1-2 sentence summary, industry, "
        "LinkedIn profile URL if found, Twitter handle, tech stack, and other key team members."
    )

    payload = {
        "url": url,
        "goal": goal,
        "output_schema": {
            "type": "object",
            "properties": {
                "leads": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "person_name": {"type": "string"},
                            "role": {"type": "string"},
                            "company_name": {"type": "string"},
                            "company_website": {"type": "string"},
                            "company_description": {"type": "string"},
                            "industry": {"type": "string"},
                            "linkedin_url": {"type": "string"},
                            "twitter_handle": {"type": "string"},
                            "tech_stack": {"type": "array", "items": {"type": "string"}},
                            "team_members": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "role": {"type": "string"}
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    resp = requests.post(
        "https://agent.tinyfish.ai/v1/automation/run",
        headers=headers,
        json=payload,
        timeout=45
    )
    resp.raise_for_status()
    data = resp.json()

    if isinstance(data, dict) and "leads" in data:
        return data
    elif isinstance(data, dict) and "result" in data and isinstance(data["result"], dict) and "leads" in data["result"]:
        return data["result"]
    elif isinstance(data, dict) and "output" in data and isinstance(data["output"], dict) and "leads" in data["output"]:
        return data["output"]
    elif isinstance(data, dict) and "person_name" in data:
        return {"leads": [data]}

    return {"leads": []}


async def scrape_and_extract(url: str, depth: int = 1) -> dict:
    """
    Main function: fetch URL via TinyFish / Camofox → extract structured lead data.
    """
    try:
        from app.services.search_cache import cache_get, cache_set
        cached = cache_get(url, "scrape")
        if cached:
            return cached
    except ImportError:
        def cache_set(q, r, s): pass

    # Step 0: Try TinyFish AI Agent if API key is present
    tinyfish_key = os.getenv("TINYFISH_API_KEY")
    if tinyfish_key:
        try:
            logger.info(f"🐟 TinyFish Protocol: Running agentic research for {url}")
            tf_result = _scrape_with_tinyfish(url)
            if tf_result and tf_result.get("leads"):
                for lead in tf_result["leads"]:
                    lead["source_url"] = url
                cache_set(url, tf_result, "scrape")
                return tf_result
        except Exception as tf_err:
            logger.warning(f"TinyFish agent failed ({tf_err}), falling back to Camofox/standard extraction...")

    from app.services.browser import browser_service

    # Step 1: Fetch via Camofox
    try:
        fetch_result = await _fetch_with_camofox(url)
        snapshot = fetch_result["snapshot"]
        user_id = fetch_result["user_id"]
        tab_id = fetch_result["tab_id"]
    except Exception as e:
        return {"leads": [], "status": "error", "error": f"Failed to fetch URL via Camofox: {str(e)}", "url": url}

    try:
        if not snapshot or len(snapshot) < 50:
            await browser_service.close_tab(tab_id, user_id)
            return {"leads": [], "status": "error", "error": "Page content too short or empty", "url": url}

        # Step 2: LLM extraction (Optimized for Accessibility Trees)
        extraction_prompt = f"""You are an expert at extracting structured lead information from web pages.
YOU ARE READING AN ACCESSIBILITY TREE. This is a semantic representation of the page.
Elements like [button e1] or [link e2] indicate interactive elements.

WEBSITE URL: {url}
ACCESSIBILITY TREE CONTENT:
---
{snapshot}
---

IMPORTANT INSTRUCTIONS & ANTI-HALLUCINATION:
- DO NOT HALLUCINATE. Only extract information explicitly written in the tree.
- Look for names attached to roles like "Founder", "CEO", "Owner", "Partner", "Investor".
- If this is a listicle or directory, extract up to the TOP 5 prospects.
- Look for [link] elements that point to LinkedIn or Twitter.
- For company_description, write a clean natural-language summary (1-2 sentences). 
  NEVER include table rows, pipe "|" characters, markdown formatting, or raw data dumps.
  If the page is a list/table, describe each company in your own words.

Extract and return ONLY valid JSON in this exact structure:
{{
    "leads": [
        {{
            "person_name": "Full name of the founder/CEO/key person (or 'Unknown')",
            "role": "Their title",
            "company_name": "The company name",
            "company_website": "The URL of the company website if listed (or null)",
            "company_description": "1-2 sentence summary",
            "industry": "The industry",
            "linkedin_url": "LinkedIn profile URL if found (or null)",
            "twitter_handle": "Twitter/X handle if found (or null)",
            "tech_stack": ["List technologies mentioned"],
            "team_members": [{{"name": "...", "role": "..."}}]
        }}
    ]
}}
"""

        raw_output = await call_ai_resilient("scrape_extraction", extraction_prompt)

        # Parse the LLM response
        result = {"leads": []}
        try:
            cleaned = raw_output.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```")]
                cleaned = "\n".join(lines)
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and "leads" in parsed:
                result["leads"] = parsed["leads"]
            elif isinstance(parsed, dict) and "person_name" in parsed:
                result["leads"] = [parsed]
            elif isinstance(parsed, list):
                result["leads"] = parsed
        except:
            result = {"leads": []}

        # Step 3: Depth Crawling (If no leads found)
        if len(result.get("leads", [])) == 0 and depth > 0:
            # In Camofox, we can find links directly in the snapshot text e.g. [link e5] About Us
            import requests
            try:
                resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
                about_links = _find_about_links(resp.text, url)
                if about_links:
                    logger.info(f"Phantom Investigator: Founder not found on home. Pivoting to {about_links[0]}")
                    deep_result = await scrape_and_extract(about_links[0], depth=0)
                    if deep_result.get("leads"):
                        logger.info("Phantom Protocol SUCCESS - Rescued founder identity from 'About' page.")
                        result["leads"].extend(deep_result["leads"])
            except Exception as e:
                logger.warning(f"Phantom depth crawl failed: {e}")

        for lead in result.get("leads", []):
            lead["source_url"] = url
            
        try:
            cache_set(url, result, "scrape")
        except:
            pass
        return result
    finally:
        # Always cleanup
        await browser_service.close_tab(tab_id, user_id)



if __name__ == "__main__":
    import asyncio
    parser = argparse.ArgumentParser(
        description="Agentic scraper: fetches a URL via Camofox and uses LLM to extract lead data."
    )
    parser.add_argument(
        "--url", type=str, required=True,
        help="URL to scrape"
    )

    args = parser.parse_args()
    output = asyncio.run(scrape_and_extract(args.url))
    print(json.dumps(output, indent=2))

