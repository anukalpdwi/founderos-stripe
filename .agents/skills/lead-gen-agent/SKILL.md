---
name: lead-gen-agent
description: >
  Load when working on: lead generation, ProspectResearch model, email discovery,
  company scraping, lead deduplication, quality scoring, the 5-step lead gen loop,
  Tavily search integration, or any validation errors from ProspectResearch.
---

# Lead Gen Agent Skill

## The 5-step pipeline (exact flow)

```
Step 1: Search      → Tavily API → company URLs + LinkedIn profile URLs
Step 2: Scrape      → scrape_company.py → LLM reads page → founder name + role
Step 3: Cross-ref   → match scraped name against LinkedIn search results
Step 4: Email find  → guess_and_verify_email.py (3 tiers below)
Step 5: Score       → quality_score 0-100; gate at 40 (discard below)
```

## Email discovery tiers

Tier 1 — API (highest confidence → email_confidence="verified_api"):
  Prospeo API, Hunter API
  Use first. Skip to Tier 2 only if both return empty.

Tier 2 — OSINT (medium confidence → email_confidence="mx_confirmed"):
  Public record harvesting
  Then MX Record Check: verify email domain exists AND resolves
  CRITICAL: also verify email_domain == company_official_domain
  (Prevents bret@aifundingtracker.com — a news site, not Sierra AI)

Tier 3 — Pattern guess (low confidence → email_confidence="pattern_only"):
  Try: first.last@domain.com, first@domain.com, flast@domain.com
  Only use if Tier 1 + Tier 2 both fail

## Domain ownership verification (required since v1)

After any email is found:
```python
def verify_email_domain_ownership(email: str, company_website: str) -> bool:
    """
    Returns True only if the email's domain matches the company's official domain.
    Prevents assigning news-site emails (siliconangle.com, techcrunch.com) to founders.
    """
    from urllib.parse import urlparse
    email_domain = email.split("@")[1].lower()
    official_domain = urlparse(company_website).netloc.replace("www.", "").lower()
    return email_domain == official_domain
```

## ProspectResearch — THE critical model

ALWAYS use safe_prospect_from_dict(raw_dict) — never ProspectResearch(**data).

```python
from app.models.prospect import ProspectResearch, safe_prospect_from_dict

# WRONG — crashes when company_name is None:
prospect = ProspectResearch(**scraper_output)

# RIGHT — handles None, dict, list, "95/100", anything:
prospect = safe_prospect_from_dict(scraper_output)
if prospect is None:
    logger.warning("Unparseable lead, skipping")
    continue
if not prospect.is_actionable:
    continue  # quality_score < 40 or no email + no LinkedIn
```

Key properties:
  prospect.is_actionable     → bool (email/linkedin present AND score >= 40)
  prospect.display_company   → str (never empty — falls back to founder_name)
  prospect.to_toon()         → TOON string for inter-agent passing
  prospect.email_confidence  → "verified_api" | "mx_confirmed" | "pattern_only" | "not_found"

## Deduplication (required)

Fingerprint every lead before scoring. Deduplicate within and across searches.

```python
def fingerprint(prospect: ProspectResearch) -> str:
    if prospect.linkedin_url:
        # Normalise: strip https://linkedin.com/in/ prefix
        slug = prospect.linkedin_url.split("/in/")[-1].strip("/").lower()
        return f"li:{slug}"
    # Fallback: name+company (case-insensitive, strip spaces)
    name = prospect.founder_name.lower().strip().replace(" ", "")
    company = prospect.company_name.lower().strip().replace(" ", "")
    return f"nc:{name}:{company}"

seen: set[str] = set()
deduped = []
for p in raw_prospects:
    fp = fingerprint(p)
    if fp not in seen:
        seen.add(fp)
        deduped.append(p)
```

## Quality scoring weights

email_confidence:
  verified_api    → +40 pts
  mx_confirmed    → +25 pts
  pattern_only    → +10 pts
  not_found       → +0 pts

linkedin_url      → +20 pts
company_name      → +15 pts
company_description → +10 pts
recent_news       → +10 pts
pain_points       → +5 pts
Max total:          100 pts

Gate: is_actionable = (email OR linkedin) AND quality_score >= 40

## Email confidence tiers (show to founder in UI)

Do NOT discard leads below 40 silently — surface them with their confidence tier:
  verified_api  → show as "Verified" (green badge)
  mx_confirmed  → show as "Likely valid" (amber badge)
  pattern_only  → show as "Unverified" (grey badge)
  not_found     → show as "No email — LinkedIn only" (grey badge)

Let the founder decide their own threshold. They may prefer 20 lower-confidence leads.
