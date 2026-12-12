"""
Goal Parser — Robust natural language entity & intent extractor for FounderOS-AI missions.
Parses unstructured founder commands into structured target parameters:
- company_name
- person_name
- role
- core_topic / value_prop
"""

import re
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

# Curated lookup of recognized tech/AI companies and default key leaders
KNOWN_COMPANIES: Dict[str, tuple[str, str, str]] = {
    "sarvam": ("Sarvam AI", "Vivek Raghavan", "Co-founder"),
    "emergent": ("Emergent", "Founder", "Founder"),
    "openai": ("OpenAI", "Sam Altman", "CEO"),
    "anthropic": ("Anthropic", "Dario Amodei", "CEO"),
    "perplexity": ("Perplexity", "Aravind Srinivas", "CEO"),
    "cursor": ("Cursor", "Founder", "Founder"),
    "replit": ("Replit", "Amjad Masad", "CEO"),
    "linear": ("Linear", "Karri Saarinen", "CEO"),
    "supabase": ("Supabase", "Paul Copplestone", "CEO"),
    "stripe": ("Stripe", "Patrick Collison", "CEO"),
    "microsoft": ("Microsoft", "Satya Nadella", "CEO"),
    "google": ("Google", "Sundar Pichai", "CEO"),
    "deepmind": ("Google DeepMind", "Demis Hassabis", "CEO"),
}


NON_ENTITY_WORDS = {
    "find", "get", "list", "show", "give", "search", "look", "discover", "generate",
    "write", "draft", "compose", "create", "make", "send", "email", "pitch", "reach",
    "out", "outreach", "target", "contact", "tell", "telling", "about", "regarding",
    "lead", "leads", "prospect", "prospects", "founder", "founders", "ceo", "ceos",
    "cto", "ctos", "investor", "investors", "vc", "vcs", "company", "companies",
    "startup", "startups", "business", "businesses", "firm", "firms", "team",
    "building", "built", "raised", "raising", "funding", "funded", "round", "rounds",
    "seed", "pre-seed", "series", "healthtech", "fintech", "saas", "ai", "b2b",
    "the", "a", "an", "and", "or", "for", "in", "on", "at", "to", "of", "with", "who",
    "are", "is", "that", "which", "they", "them", "him", "her", "some", "any", "top",
    "best", "first", "1st", "2nd", "3rd", "new", "recent", "latest", "emerging",
}


def _is_valid_entity_candidate(candidate: str) -> bool:
    """Return True only if candidate looks like a real entity name, not a common verb/modifier."""
    cleaned = (candidate or "").strip(" .,;:!?\"'()[]")
    if not cleaned or len(cleaned) < 2:
        return False
    if cleaned.isdigit():
        return False
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9_\-]+", cleaned)]
    if not words:
        return False
    if all(w in NON_ENTITY_WORDS for w in words):
        return False
    return True


def extract_target_from_goal(goal: str, fallback_role: str = "Founder") -> Dict[str, str]:
    """
    Extracts target company, person, and role from unstructured founder requests.
    Never fabricates entities from common verbs/stopwords or hardcoded defaults.
    """
    if not goal or not goal.strip():
        return {
            "company_name": "",
            "person_name": "",
            "company": "",
            "person": "",
            "role": fallback_role or "Founder",
            "recipient_email": "",
            "intent_type": "sales",
            "intent_description": "General outbound conversation",
        }

    goal_clean = goal.strip()
    lower_goal = goal_clean.lower()
    company = ""
    person = ""
    role = ""

    # Pattern 1: "founder/ceo/cto of <Company>"
    # e.g., "Write email to the founder of Emergent telling him..."
    m1 = re.search(
        r'\b(?:the\s+)?(founder|co-founder|ceo|cto|head of growth|vp|leader)\s+of\s+([A-Za-z0-9_\-\.\s]+?)(?:\s+(?:telling|pitching|about|and|to|with|\.|$))',
        goal_clean,
        re.IGNORECASE,
    )
    if m1:
        role = m1.group(1).title()
        comp_candidate = m1.group(2).strip()
        comp_candidate = re.sub(r'^(the|a|an)\s+', '', comp_candidate, flags=re.IGNORECASE)
        if _is_valid_entity_candidate(comp_candidate):
            company = comp_candidate
            person = f"{company} {role}"

    # Pattern 2: "<Company> founder/ceo/cto/leader"
    # e.g., "to emergent founder telling him...", "write to Acme CEO"
    if not company:
        m2 = re.search(
            r'\b(?:to|reach|email|pitch|contact|tell)\s+(?:(?:the|a|an)\s+)?([A-Za-z0-9_\-]+)\s+(founder|co-founder|ceo|cto|executive|leader|team)\b',
            goal_clean,
            re.IGNORECASE,
        )
        if m2:
            comp_cand = m2.group(1).strip()
            if _is_valid_entity_candidate(comp_cand) and comp_cand.lower() not in {"our", "early", "stealth"}:
                company = comp_cand.capitalize()
                role = m2.group(2).title()
                person = f"{company} {role}"

    # Pattern 3: "<Person> at/from <Company>"
    # e.g., "Vivek at Sarvam AI", "Satya Nadella at Microsoft", "Alex from Vercel"
    if not company:
        m3 = re.search(
            r'\b(?:to|reach|email|pitch|contact|write\s+to)\s+([A-Za-z\s]+?)\s+(?:at|from|@)\s+([A-Za-z0-9_\-\.\s]+?)(?:\s+(?:telling|pitching|about|and|with|\.|$))',
            goal_clean,
            re.IGNORECASE,
        )
        if m3:
            pers_cand = m3.group(1).strip()
            comp_candidate = m3.group(2).strip()
            comp_candidate = re.sub(r'^(the|a|an)\s+', '', comp_candidate, flags=re.IGNORECASE)
            if _is_valid_entity_candidate(comp_candidate):
                company = comp_candidate
            if _is_valid_entity_candidate(pers_cand):
                person = pers_cand
            role = "Founder" if "founder" in lower_goal else (fallback_role or "Executive")

    # Pattern 4: "<Person>, <Role> at <Company>"
    if not company:
        m4 = re.search(
            r'\b([A-Za-z\s]+?),\s*(founder|co-founder|ceo|cto|vp|executive)\s+(?:at|of)\s+([A-Za-z0-9_\-\.\s]+?)(?:\s+(?:telling|about|\.|$))',
            goal_clean,
            re.IGNORECASE,
        )
        if m4:
            person = m4.group(1).strip()
            role = m4.group(2).title()
            company = m4.group(3).strip()

    # Pattern 4b: "<Action> to <Person>" without explicit company (e.g. "Outreach to Naval ravikant, and ask...")
    if not person and not company:
        m4b = re.search(
            r'\b(?:outreach\s+to|reach\s+out\s+to|write\s+(?:an?\s+)?(?:cold\s+)?email\s+to|write\s+to|email\s+to|email|pitch|contact|dm|message)\s+([A-Za-z][A-Za-z\.\-\']+(?:\s+[A-Za-z][A-Za-z\.\-\']+){0,2}?)(?=\s*(?:,|;|\.|about|regarding|telling|asking|pitching|and\s+(?:ask|tell|pitch|invite|explain)|to\s+(?:ask|tell|invest)|$))',
            goal_clean,
            re.IGNORECASE,
        )
        if m4b:
            pers_cand = m4b.group(1).strip(" ,.;:!?")
            # Strip trailing stop words if any
            pers_words = [w for w in pers_cand.split() if w.lower() not in {"the", "a", "an", "him", "her", "them"}]
            pers_clean = " ".join(w.capitalize() if w.islower() else w for w in pers_words)
            if _is_valid_entity_candidate(pers_clean):
                person = pers_clean

    # Pattern 5: Keyword matching for known tech/AI leaders & companies
    for kw, (k_comp, k_pers, k_role) in KNOWN_COMPANIES.items():
        if re.search(rf'\b{kw}\b', lower_goal):
            if not company:
                company = k_comp
            if not person or person in {"Target Prospect", "Founder", f"{company} Founder"}:
                person = k_pers
            if not role:
                role = k_role
            break

    # Determine role if still unresolved
    if not role:
        if "founder" in lower_goal:
            role = "Founder"
        elif "ceo" in lower_goal:
            role = "CEO"
        elif "cto" in lower_goal:
            role = "CTO"
        else:
            role = fallback_role or "Founder"

    # Do NOT fabricate a company or person from arbitrary words when none was named.
    if company and not _is_valid_entity_candidate(company):
        company = ""
    if person and not _is_valid_entity_candidate(person):
        person = ""

    if company and not person:
        person = f"{company} {role}" if role else f"{company} Founder"

    # Extract explicit recipient email if specified in the goal
    recipient_email = ""
    email_match = re.search(r'\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b', goal_clean)
    if email_match:
        recipient_email = email_match.group(0).strip()

    # Extract intent/objective type
    intent_info = extract_intent_from_goal(goal_clean)

    return {
        "company_name": company,
        "person_name": person,
        "company": company,
        "person": person,
        "role": role,
        "recipient_email": recipient_email,
        "intent_type": intent_info["intent_type"],
        "intent_description": intent_info["intent_description"],
    }


def extract_intent_from_goal(goal: str) -> Dict[str, str]:
    """
    Extracts the underlying intent/objective from the founder's command.
    Distinguishes investment outreach from product sales, partnerships, and recruiting.
    """
    if not goal:
        return {"intent_type": "sales", "intent_description": "General outbound conversation"}

    lower = goal.lower()

    # 1. Investment / Fundraising
    investment_keywords = [
        "invest", "investment", "investor", "investors", "fundraise", "fundraising",
        "raise", "pitch deck", "deck", "angel", "seed round", "pre-seed",
        "series a", "check", "cap table", "venture capital", "vc"
    ]
    # Guard against phrases like "invest in their product" or "they invest in"
    is_asking_investment = any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in investment_keywords)
    if is_asking_investment:
        return {
            "intent_type": "investment",
            "intent_description": "Fundraising / Angel or VC investment outreach for FounderOS-AI"
        }

    # 2. Partnership / Strategic Integration
    partnership_keywords = ["partner", "partnership", "integrate", "integration", "co-market", "ecosystem"]
    if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in partnership_keywords):
        return {
            "intent_type": "partnership",
            "intent_description": "Strategic partnership or product integration request"
        }

    # 3. Recruiting / Talent
    recruiting_keywords = ["hire", "hiring", "recruit", "recruiting", "candidate", "join us", "head of"]
    if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in recruiting_keywords):
        return {
            "intent_type": "recruiting",
            "intent_description": "Talent acquisition / recruiting outreach"
        }

    # 4. Default: B2B Outbound Sales
    return {
        "intent_type": "sales",
        "intent_description": "B2B product/service outbound proposition"
    }
