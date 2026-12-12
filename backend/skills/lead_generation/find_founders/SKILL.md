---
name: find_founders
description: Finds highly qualified leads (founders, CXOs, companies, people) using free web search and agentic scraping, verifies contact info, and hands off to the Outreach Agent.
---

# SKILL: find_founders

**Description:** Discovers and qualifies any type of lead — founders, CXOs, companies, or people — matching the user's Ideal Customer Profile (ICP) using zero-cost tools. Uses Tavily's AI-optimized search, agentic web scraping with LLM extraction, SMTP email verification, and LinkedIn profile discovery.

**Workflow:**

1. **Deep Research:** Use `deep_research_leads.py` to find and verify leads.
   - Arguments: `query` (natural language ICP), `max_results`
   - Workflow: Search → Scrape Website → Extract Founder Name/Role → Guess Email → Verify via SMTP → Find LinkedIn.
   - **Quality Assurance:** Only returns leads where a specific person and company context can be verified.

2. **Agentic Scrape:** Use `scrape_company.py` to read the target's website (About Us, Team, homepage).
   - Arguments: `url`
   - Uses BeautifulSoup for HTML extraction + LLM (Gemini/Groq) to intelligently parse the founder/person's name, role, company description, and recent news into structured JSON.
   - Smart text truncation keeps content under LLM token limits.

3. **Verify & Discover:** Use `guess_and_verify_email.py` to find verified email + LinkedIn profile.
   - Arguments: `first_name`, `last_name`, `domain`, `company_name`
   - Generates email permutations and pings SMTP servers. Also searches for LinkedIn profile URLs.
   - Flags catch-all domains where SMTP verification is unreliable.

4. **Memory Update:** Use `save_to_memory.py` to save the enriched lead profile into the Mem0 stateful memory layer.
   - Arguments: `user_id`, `name`, `email`, `company`, `role`, `summary`, `news`, `linkedin_url`
   - Saves to both `ProspectManager` and `Mem0.upsert_semantic_memory`.

5. **A2A Handoff:** Use `handoff_to_outreach.py` to trigger the Email Outreach Agent.
   - Arguments: `user_id`, `prospect_ids` (comma-separated)
   - Delegates: "I found N qualified leads. Draft personalized outreach sequences for them."

## Executable Scripts

- `search_leads.py` — Free web search for leads and LinkedIn profiles
- `scrape_company.py` — Agentic HTML scraper with LLM extraction
- `guess_and_verify_email.py` — Waterfall email finder + LinkedIn discovery
- `save_to_memory.py` — Mem0 memory persistence
- `handoff_to_outreach.py` — Agent-to-Agent outreach trigger
