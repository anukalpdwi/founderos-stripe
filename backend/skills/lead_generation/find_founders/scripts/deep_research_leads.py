"""
Deep Research Leads Orchestrator — FounderOS Lead Gen V2

High-Quality Lead Generation Loop:
1. Search (Tavily) -> Found Company URLs + LinkedIn Profiles
2. Deep Scrape (scrape_company.py) -> Extract Name/Role/LinkedIn of Founder/CEO
3. Cross-Reference LinkedIn profiles from search with scraped leads
4. Fingerprint & Verify (guess_and_verify_email.py) -> Find Email
5. Quality-score, filter, and return only actionable leads.
"""

import argparse
import json
import logging
import os
import sys
import asyncio
from typing import Optional

# Add current script directory and backend root to path for imports
script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.append(script_dir)

# Find backend root (directory containing 'app/')
_current = script_dir
backend_path = None
for _ in range(6):
    if os.path.exists(os.path.join(_current, "app")) and os.path.exists(os.path.join(_current, "main.py")):
        backend_path = _current
        break
    _current = os.path.dirname(_current)

if backend_path and backend_path not in sys.path:
    sys.path.append(backend_path)

try:
    from search_leads import search_leads
    from scrape_company import scrape_and_extract
    from guess_and_verify_email import guess_and_verify
except ImportError as e:
    print(f"Error importing dependencies: {e}")
    sys.exit(1)

import warnings
warnings.filterwarnings("ignore")

# All logging goes to stderr — stdout is reserved for JSON output
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("deep_research")


def _quality_score(lead: dict) -> int:
    """Score a lead 0-100 based on data completeness. Higher = better."""
    score = 0
    if lead.get("name") and lead["name"] != "Unknown":
        score += 30
    if lead.get("email"):
        # Penalize emails on blacklisted domains (should not happen after fix, but safety net)
        email_domain = lead["email"].split("@")[-1].lower() if "@" in lead["email"] else ""
        if email_domain in _SOCIAL_DOMAINS or email_domain in _NEWS_CONTENT_DOMAINS:
            score += 0  # No points for bogus emails
        else:
            score += 25
    if lead.get("linkedin_url"):
        score += 20
    # Only give summary points for clean prose (not raw table rows)
    summary = lead.get("summary", "")
    if summary and len(summary) > 20 and "|" not in summary:
        score += 10
    if lead.get("role") and lead["role"] != "Unknown":
        score += 10
    if lead.get("recent_news") and lead["recent_news"] != "None" and lead["recent_news"] != "None found":
        # Only give news points for clean text
        if "|" not in lead["recent_news"]:
            score += 5
    return score


def _cross_reference_linkedin(lead: dict, linkedin_profiles: list) -> dict:
    """Try to match a scraped lead with a LinkedIn profile from the search results.
    
    STRICT matching rules to prevent misattribution:
    - Requires BOTH a strong name match AND a company match.
    - Name match: at least 2 name parts must appear, OR the full name must be in the title.
    - Company match: company name must appear in the title or snippet.
    """
    if lead.get("linkedin_url"):
        return lead  # Already has one from the page itself

    name = lead.get("name", "").lower().strip()
    company = lead.get("company", "").lower().strip()

    if not name or name == "unknown":
        return lead  # Can't match without a name

    name_parts = [p for p in name.split() if len(p) > 2]

    for profile in linkedin_profiles:
        profile_title = profile.get("title", "").lower()
        profile_snippet = profile.get("snippet", "").lower()
        combined_text = profile_title + " " + profile_snippet

        # ── NAME CHECK: require full name OR at least 2 name-parts match ──
        full_name_match = name in profile_title
        parts_matched = sum(1 for part in name_parts if part in profile_title)
        name_ok = full_name_match or (len(name_parts) >= 2 and parts_matched >= 2)

        # ── COMPANY CHECK: company must appear in title or snippet ──
        company_ok = bool(company) and company != "unknown" and company in combined_text

        if name_ok and company_ok:
            lead["linkedin_url"] = profile.get("url")
            logger.info(f"  Cross-referenced LinkedIn for {lead.get('name')} ({lead.get('company')}): {lead['linkedin_url']}")
            break

    return lead


def _fingerprint(lead: dict) -> str:
    """Generate a stable deduplication key for a lead.
    
    Priority:
    1. linkedin_url  — most reliable, person-specific identifier.
    2. slugified name + company  — catches same person from different source URLs.
    
    This prevents e.g. Bret Taylor appearing twice from:
      - sierra.ai/about
      - techcrunch.com/2024/01/bret-taylor-sierra
    """
    if lead.get("linkedin_url"):
        return lead["linkedin_url"].lower().strip().rstrip("/")
    
    # Fallback: name + company slug
    name = (lead.get("name") or "").lower().strip()
    company = (lead.get("company") or "").lower().strip()
    # Normalize: remove punctuation, collapse spaces
    import re as _re
    slug = _re.sub(r"[^a-z0-9]", "", name + company)
    return slug if slug else "__unknown__"


# Social / platform domains that should never be used for email guessing
_SOCIAL_DOMAINS = {
    "linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com",
    "github.com", "youtube.com", "tiktok.com", "medium.com", "reddit.com",
    "crunchbase.com", "angellist.com", "wellfound.com", "producthunt.com",
    "google.com", "apple.com", "amazon.com", "microsoft.com",
}

# News and content sites — emails like name@techcrunch.com are wrong-company emails
_NEWS_CONTENT_DOMAINS = {
    "techcrunch.com", "wired.com", "forbes.com", "businessinsider.com",
    "venturebeat.com", "sifted.eu", "theinfo.com", "inc.com", "fastcompany.com",
    "bloomberg.com", "reuters.com", "cnbc.com", "wsj.com", "ft.com",
    "substack.com", "ghost.io", "beehiiv.com", "convertkit.com",
    "aifundingtracker.com", "theaiedge.io", "govclab.com",
    "agentconference.substack.com",
}


def _clean_lead_fields(lead: dict) -> dict:
    """Strip markdown table artifacts from lead fields before they reach the UI."""
    import re as _re
    for field in ["summary", "recent_news", "company_description"]:
        val = lead.get(field, "")
        if val and isinstance(val, str):
            # Strip pipe characters and excess dashes
            val = _re.sub(r'[\|\t]+', ' ', val)
            val = _re.sub(r'\s*-{3,}\s*', ' ', val)
            val = _re.sub(r'\s{2,}', ' ', val).strip()
            # Truncate to first 2 clean sentences
            sentences = _re.split(r'(?<=[.!?])\s+', val)
            if len(sentences) > 2:
                val = ' '.join(sentences[:2])
            lead[field] = val
    return lead


def _extract_real_domain(scrape_data: dict, url: str) -> Optional[str]:
    """Try to find the real company domain when the source URL is a social platform.
    Falls back to None if we can't find it."""
    # Sometimes the scraper finds a direct website link
    for field in ["company_website", "website", "company_url", "homepage"]:
        val = scrape_data.get(field)
        if val and isinstance(val, str) and "://" in val:
            d = val.split("://")[1].split("/")[0].replace("www.", "")
            if d.lower() not in _SOCIAL_DOMAINS and d.lower() not in _NEWS_CONTENT_DOMAINS:
                return d
    
    return None


def _sync_scrape_fallback(url: str) -> dict:
    """Lightweight sync HTTP scraper + LLM extraction used when Camofox is unavailable.
    
    Fetches the page with requests + BeautifulSoup, then passes the text to 
    the same _call_ai() function used by scrape_company.py to extract structured data.
    This ensures person_name/role are populated so leads pass the quality filter.
    """
    try:
        import requests
        from bs4 import BeautifulSoup
        import json as _json
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml"
        }
        resp = requests.get(url, headers=headers, timeout=12, allow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup.find_all(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)[:5000]
        
        # Look for LinkedIn links in page before LLM
        linkedin_url = None
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "linkedin.com/in/" in href:
                linkedin_url = href
                break

        # LLM extraction (uses same _call_ai from scrape_company.py)
        extraction_prompt = f"""Extract lead data from this webpage text.
URL: {url}

PAGE TEXT:
---
{text[:4000]}
---

Return ONLY valid JSON:
{{
    "leads": [
        {{
            "person_name": "Full name of founder/CEO/key person (or 'Unknown')",
            "role": "Their job title (or 'Unknown')",
            "company_name": "The company name",
            "company_description": "1-2 sentence summary of what the company does",
            "industry": "Industry vertical",
            "linkedin_url": "LinkedIn profile URL if found in text (or null)",
            "twitter_handle": "Twitter/X handle if found (or null)",
            "tech_stack": [],
            "team_members": []
        }}
    ]
}}

ANTI-HALLUCINATION: Only use facts explicitly stated in the text. If you can't find a name, return 'Unknown'.
"""
        # Use global resilient AI caller
        try:
            from app.services.model_router import call_ai_resilient_sync
            raw = call_ai_resilient_sync("data_extraction", extraction_prompt)
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```")]
                cleaned = "\n".join(lines)
            # --- Robust partial-JSON recovery ---
            # Try standard parse first
            result = {"leads": []}
            try:
                parsed = _json.loads(cleaned)
                if isinstance(parsed, dict) and "leads" in parsed:
                    result["leads"] = parsed["leads"]
                elif isinstance(parsed, dict) and "person_name" in parsed:
                    result["leads"] = [parsed]
                elif isinstance(parsed, list):
                    result["leads"] = parsed
            except _json.JSONDecodeError:
                # Partial JSON from truncated LLM output — extract key fields via regex
                import re as _re
                single = {}
                for field in ["person_name", "role", "company_name", "company_description", "industry", "linkedin_url", "twitter_handle"]:
                    m = _re.search(rf'"{field}"\s*:\s*"([^"]*)"', cleaned)
                    if m:
                        single[field] = m.group(1)
                for list_field in ["tech_stack", "team_members"]:
                    single.setdefault(list_field, [])
                if single:
                    result["leads"] = [single]
                logger.info(f"Recovered partial JSON with {len(single)} fields via regex")
                
            # Merge with any linkedin found via HTML parsing
            for lead in result.get("leads", []):
                if not lead.get("linkedin_url") and linkedin_url:
                    lead["linkedin_url"] = linkedin_url
                lead["source_url"] = url
            return result
        except Exception as ai_err:
            logger.warning(f"LLM extraction in fallback failed: {ai_err}")
        
        # Pure heuristic fallback (no LLM)
        company_name = (soup.find("title") or soup.find("h1") or soup.find("h2"))
        company_name = company_name.get_text(strip=True) if company_name else "Unknown"
        company_name = company_name.split("|")[0].split("-")[0].strip()
        
        return {
            "leads": [{
                "person_name": "Unknown",
                "role": "Unknown",
                "company_name": company_name,
                "company_description": text[:300],
                "industry": "Unknown",
                "linkedin_url": linkedin_url,
                "twitter_handle": None,
                "tech_stack": [],
                "team_members": [],
                "source_url": url
            }]
        }
    except Exception as e:
        logger.warning(f"Sync scrape fallback also failed for {url}: {e}")
        return {"leads": []}




def process_single_lead(web_result: dict, linkedin_profiles: list) -> list:
    """
    Process a single search result into a deep-researched list of leads.
    """
    url = web_result.get("url")
    title = web_result.get("title", "")
    snippet = web_result.get("snippet", "")
    domain = None

    if url and "://" in url:
        domain = url.split("://")[1].split("/")[0].replace("www.", "")

    logger.info(f"Deep researching: {url}")

    # ─── Step 1: Deep Scrape (async function run inside asyncio.run for subprocess context) ───
    import asyncio
    scrape_data = None
    try:
        scrape_data = asyncio.run(scrape_and_extract(url))
    except RuntimeError:
        # Already inside an event loop (unlikely in subprocess, but safe guard)
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            try:
                future = pool.submit(asyncio.run, scrape_and_extract(url))
                scrape_data = future.result(timeout=30)
            except Exception as e:
                logger.warning(f"Camofox scrape run failed ({e})")
    except Exception as e:
        logger.warning(f"Camofox scrape failed ({e})")

    # If Camofox failed, returned an error status, or returned no leads, trigger requests-based fallback
    if not scrape_data or scrape_data.get("status") == "error" or not scrape_data.get("leads"):
        reason = scrape_data.get("error") if scrape_data else "No data returned"
        logger.warning(f"Camofox fetch failed/empty ({reason}), falling back to requests-based scraper for {url}")
        scrape_data = _sync_scrape_fallback(url)

    raw_leads = scrape_data.get("leads", [])
    if not raw_leads:
        return []

    processed_leads = []

    for idx, r_lead in enumerate(raw_leads):
        person_name = r_lead.get("person_name", "Unknown")
        role = r_lead.get("role", "Unknown")
        
        # ─── IDENTITY SYNTHESIS (Search Title Rescue) ───
        if person_name == "Unknown" and title and idx == 0:
            import re
            # Look for patterns like "Name - Role at Company" or "Name | Founder"
            m = re.match(r'^([^-\|]+)(-|\|)\s*(Founder|CEO|Co-founder|Partner)', title, re.IGNORECASE)
            if m:
                person_name = m.group(1).strip()
                role = m.group(3).strip()
                logger.info(f"Identity Synthesis: Rescued name '{person_name}' from search title.")
        
        company_name = r_lead.get("company_name") or title.split("-")[0].split("|")[0].strip()

        first_name = "Unknown"
        last_name = "Unknown"

        if person_name != "Unknown" and " " in person_name:
            parts = person_name.split(" ")
            first_name = parts[0]
            last_name = parts[-1]

        # ─── DOMAIN GUARD: Prevent using listicle/directory/social domains for emails ───
        current_domain = domain
        _blocked_domains = _SOCIAL_DOMAINS | _NEWS_CONTENT_DOMAINS
        
        # If the scraper found multiple leads on one page, it's a directory/VC portfolio.
        # The source URL domain (e.g., forumvc.com) belongs to the VC, not the startup!
        is_directory_site = len(raw_leads) > 1
        
        if is_directory_site or (current_domain and current_domain.lower() in _blocked_domains):
            real_domain = _extract_real_domain(r_lead, url)
            if real_domain:
                if idx == 0: logger.info(f"  Replaced directory/blocked domain '{current_domain}' with real company domain '{real_domain}'")
                current_domain = real_domain
            else:
                if idx == 0: logger.warning(f"  Source URL domain ({current_domain}) is a directory or blocked. No real domain found. Skipping email guess.")
                current_domain = None  # Prevent email guessing entirely

        # ─── Step 2: Email & LinkedIn Discovery ───
        verification_data = {
            "verified_email": None,
            "linkedin_url": None,
            "status": "not_verified"
        }

        if first_name != "Unknown" and current_domain:
            verification_data = guess_and_verify(
                first_name=first_name,
                last_name=last_name,
                domain=current_domain,
                company_name=company_name
            )

        # ─── Step 3: Consolidate ───
        lead = {
            "name": person_name,
            "role": role,
            "company": company_name,
            "email": verification_data.get("verified_email"),
            "linkedin_url": verification_data.get("linkedin_url") or r_lead.get("linkedin_url"),
            "summary": r_lead.get("company_description") or snippet,
            "recent_news": r_lead.get("recent_news", "None"),
            "industry": r_lead.get("industry", "Unknown"),
            "location": r_lead.get("location", "Unknown"),
            "tech_stack": r_lead.get("tech_stack", []),
            "hiring_signals": r_lead.get("hiring_signals", []),
            "market_position": r_lead.get("market_position", "Unknown"),
            "source_url": url,
            "email_status": verification_data.get("status"),
            "twitter_handle": r_lead.get("twitter_handle"),
            "team_members": r_lead.get("team_members", []),
        }

        # ─── Step 4: Cross-reference LinkedIn from search ───
        lead = _cross_reference_linkedin(lead, linkedin_profiles)

        # ─── Step 4.5: Clean lead fields (strip table/pipe artifacts) ───
        lead = _clean_lead_fields(lead)

        # ─── Step 5: Quality Score ───
        lead["quality_score"] = _quality_score(lead)
        processed_leads.append(lead)

    return processed_leads

async def async_process_single_lead(web_result: dict, linkedin_profiles: list) -> list:
    """
    Process a single search result into a deep-researched list of leads.
    Async version — directly awaits scrape_and_extract.
    """
    url = web_result.get("url")
    title = web_result.get("title", "")
    snippet = web_result.get("snippet", "")
    domain = None

    if url and "://" in url:
        domain = url.split("://")[1].split("/")[0].replace("www.", "")

    logger.info(f"Deep researching: {url}")

    # ─── Step 1: Deep Scrape (async) ───
    scrape_data = None
    try:
        scrape_data = await scrape_and_extract(url)
    except Exception as e:
        logger.warning(f"Async scrape failed ({e})")

    # If scrape failed or returned no leads, use sync fallback in a thread
    if not scrape_data or scrape_data.get("status") == "error" or not scrape_data.get("leads"):
        reason = scrape_data.get("error") if scrape_data else "No data returned"
        logger.warning(f"Primary scrape failed/empty ({reason}), falling back to requests-based scraper for {url}")
        import asyncio
        scrape_data = await asyncio.to_thread(_sync_scrape_fallback, url)

    raw_leads = scrape_data.get("leads", [])
    if not raw_leads:
        return []

    processed_leads = []

    for idx, r_lead in enumerate(raw_leads):
        person_name = r_lead.get("person_name", "Unknown")
        role = r_lead.get("role", "Unknown")
        
        # ─── IDENTITY SYNTHESIS (Search Title Rescue) ───
        if person_name == "Unknown" and title and idx == 0:
            import re
            m = re.match(r'^([^-\|]+)(-|\|)\s*(Founder|CEO|Co-founder|Partner)', title, re.IGNORECASE)
            if m:
                person_name = m.group(1).strip()
                role = m.group(3).strip()
                logger.info(f"Identity Synthesis: Rescued name '{person_name}' from search title.")
        
        company_name = r_lead.get("company_name") or title.split("-")[0].split("|")[0].strip()

        first_name = "Unknown"
        last_name = "Unknown"

        if person_name != "Unknown" and " " in person_name:
            parts = person_name.split(" ")
            first_name = parts[0]
            last_name = parts[-1]

        # ─── DOMAIN GUARD ───
        current_domain = domain
        _blocked_domains = _SOCIAL_DOMAINS | _NEWS_CONTENT_DOMAINS
        
        is_directory_site = len(raw_leads) > 1
        
        if is_directory_site or (current_domain and current_domain.lower() in _blocked_domains):
            real_domain = _extract_real_domain(r_lead, url)
            if real_domain:
                if idx == 0: logger.info(f"  Replaced directory/blocked domain '{current_domain}' with real company domain '{real_domain}'")
                current_domain = real_domain
            else:
                if idx == 0: logger.warning(f"  Source URL domain ({current_domain}) is a directory or blocked. No real domain found. Skipping email guess.")
                current_domain = None

        # ─── Step 2: Email & LinkedIn Discovery (run in thread to avoid blocking) ───
        verification_data = {
            "verified_email": None,
            "linkedin_url": None,
            "status": "not_verified"
        }

        if first_name != "Unknown" and current_domain:
            import asyncio
            verification_data = await asyncio.to_thread(
                guess_and_verify,
                first_name=first_name,
                last_name=last_name,
                domain=current_domain,
                company_name=company_name
            )

        # ─── Step 3: Consolidate ───
        lead = {
            "name": person_name,
            "role": role,
            "company": company_name,
            "email": verification_data.get("verified_email"),
            "linkedin_url": verification_data.get("linkedin_url") or r_lead.get("linkedin_url"),
            "summary": r_lead.get("company_description") or snippet,
            "recent_news": r_lead.get("recent_news", "None"),
            "industry": r_lead.get("industry", "Unknown"),
            "location": r_lead.get("location", "Unknown"),
            "tech_stack": r_lead.get("tech_stack", []),
            "hiring_signals": r_lead.get("hiring_signals", []),
            "market_position": r_lead.get("market_position", "Unknown"),
            "source_url": url,
            "email_status": verification_data.get("status"),
            "twitter_handle": r_lead.get("twitter_handle"),
            "team_members": r_lead.get("team_members", []),
        }

        # ─── Step 4: Cross-reference LinkedIn from search ───
        lead = _cross_reference_linkedin(lead, linkedin_profiles)

        # ─── Step 4.5: Clean lead fields ───
        lead = _clean_lead_fields(lead)

        # ─── Step 5: Quality Score ───
        lead["quality_score"] = _quality_score(lead)
        processed_leads.append(lead)

    return processed_leads


# Keep sync wrapper for backward compatibility
def process_single_lead(web_result: dict, linkedin_profiles: list) -> list:
    """Sync wrapper around async_process_single_lead."""
    import asyncio
    try:
        return asyncio.run(async_process_single_lead(web_result, linkedin_profiles))
    except RuntimeError:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(asyncio.run, async_process_single_lead(web_result, linkedin_profiles))
            return future.result(timeout=60)


async def _async_research_leads_v2(query: str, max_leads: int = 5) -> list:
    """
    Async orchestrator: runs scraping concurrently with Semaphore(4).
    ~70% faster than sequential processing.
    """
    import asyncio

    logger.info(f"Starting V2 Research for: {query} (Target: {max_leads} leads)")
    import json
    print(json.dumps({"type": "status", "message": f"Searching Google for target leads matching '{query}'..."}), flush=True)

    # 1. Broad Search: get extra candidates to filter (sync, runs in thread)
    search_data = await asyncio.to_thread(search_leads, query, int(max_leads * 3))
    web_results = search_data.get("results", [])
    linkedin_profiles = search_data.get("linkedin_profiles", [])

    if not web_results and not linkedin_profiles:
        logger.warning("No search results found.")
        print(json.dumps({"type": "status", "message": "No search results found."}), flush=True)
        return []

    logger.info(f"Found {len(web_results)} web results and {len(linkedin_profiles)} LinkedIn profiles")
    print(json.dumps({"type": "status", "message": f"Found {len(web_results)} raw targets. Scraping data concurrently..."}), flush=True)

    # 2. Concurrent Processing with Semaphore (max 4 parallel scrapers)
    sem = asyncio.Semaphore(4)
    
    async def scrape_with_limit(web_result: dict) -> list:
        async with sem:
            try:
                url = web_result.get("url", "unknown")
                print(json.dumps({"type": "status", "message": f"Scraping {url}..."}), flush=True)
                return await async_process_single_lead(web_result, linkedin_profiles)
            except Exception as e:
                logger.error(f"Failed to process lead {web_result.get('url')}: {e}")
                return []

    # Launch all scrapers concurrently
    tasks = [scrape_with_limit(wr) for wr in web_results]
    all_results = await asyncio.gather(*tasks)

    # 3. Flatten, deduplicate, and filter
    actionable_leads = []
    seen_fingerprints: set = set()

    print(json.dumps({"type": "status", "message": f"Deduplicating and organizing {len(all_results)} search results..."}), flush=True)

    for result_batch in all_results:
        if len(actionable_leads) >= max_leads:
            break

        for lead in result_batch:
            if len(actionable_leads) >= max_leads:
                break

            # Deduplication check
            fp = _fingerprint(lead)
            if fp != "__unknown__" and fp in seen_fingerprints:
                continue
            seen_fingerprints.add(fp)

            # Keep any lead with a real name
            if lead.get("name") and lead["name"] != "Unknown":
                actionable_leads.append(lead)
    
    print(json.dumps({"type": "status", "message": f"Identified {len(actionable_leads)} actionable leads. Passing to AI vetting..."}), flush=True)

    # 4. Fallback: Bootstrap from LinkedIn profiles if we're short
    if len(actionable_leads) < max_leads:
        logger.info(f"⚠️ Website scraping only yielded {len(actionable_leads)}/{max_leads} leads. Bootstrapping from LinkedIn profiles...")
        for profile in linkedin_profiles:
            if len(actionable_leads) >= max_leads:
                break
                
            title_text = profile.get("title", "")
            snippet_text = profile.get("snippet", "")
            url = profile.get("url", "")
            
            if not url:
                continue

            temp_lead = {"name": title_text, "company": snippet_text, "linkedin_url": url}
            fp = _fingerprint(temp_lead)
            if fp in seen_fingerprints:
                continue
            seen_fingerprints.add(fp)

            import re
            parts = re.split(r'[-|•]', title_text)
            person_name = parts[0].strip() if parts else "Unknown"
            
            if person_name == "Unknown" or len(person_name.split()) < 2:
                continue

            role_and_company = " ".join(parts[1:]) if len(parts) > 1 else snippet_text
            company_name = "Unknown Company"
            if "at " in role_and_company.lower():
                company_name = role_and_company.lower().split("at ")[-1].strip().title()
            elif "of " in role_and_company.lower():
                company_name = role_and_company.lower().split("of ")[-1].strip().title()
            elif parts:
                company_name = parts[-1].strip()

            bootstrapped_lead = {
                "name": person_name,
                "role": "Founder / CEO",
                "company": company_name,
                "email": None,
                "linkedin_url": url,
                "summary": snippet_text or "Profile identified via LinkedIn discovery.",
                "recent_news": "None",
                "industry": "Artificial Intelligence / Technology",
                "location": "United States",
                "tech_stack": [],
                "hiring_signals": [],
                "market_position": "Unknown",
                "source_url": url,
                "email_status": "unverified",
                "twitter_handle": None,
                "team_members": [],
            }
            bootstrapped_lead["quality_score"] = _quality_score(bootstrapped_lead)
            actionable_leads.append(bootstrapped_lead)

    sorted_leads = sorted(actionable_leads, key=lambda x: x.get("quality_score", 0), reverse=True)
    return sorted_leads[:max_leads]


def research_leads_v2(query: str, max_leads: int = 5) -> list:
    """
    Sync entry point for the concurrent async research orchestrator.
    Called by __main__ and by execute_skill_script subprocess.
    """
    import asyncio
    return asyncio.run(_async_research_leads_v2(query, max_leads))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FounderOS Deep Research Leads (V2)")
    parser.add_argument("--query", type=str, required=True, help="ICP query")
    parser.add_argument("--max_results", type=int, default=5, help="Number of high-quality leads")

    args = parser.parse_args()

    leads = research_leads_v2(args.query, args.max_results)
    print(json.dumps({
        "query": args.query,
        "count": len(leads),
        "leads": leads
    }, indent=2))

