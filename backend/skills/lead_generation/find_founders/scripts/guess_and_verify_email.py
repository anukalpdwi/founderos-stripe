"""
Multi-Enrichment Email Discovery & Verification Chain
FounderOS-AI V2 Architecture

Chain Order:
1. PRIORITY 1: Prospeo.io API (High confidence verified founder emails)
2. PRIORITY 2: Hunter.io API (Reliable patterns + verification)
3. PRIORITY 3: OSINT Harvesting (theHarvester, MailHunter CLI fallbacks)
4. BACKBONE: Email Verification (Syntax, Domain, MX, Disposable detection imitating umuterturk/email-verifier)
"""

import argparse
import json
import logging
import os
import re
import socket
import subprocess
import sys
from typing import Optional, Dict, Any, List

import httpx

import warnings
warnings.filterwarnings("ignore")

logger = logging.getLogger("multi_enrichment_email")
logging.basicConfig(level=logging.INFO, stream=sys.stderr)

# Domains that should NEVER be used for email guessing/verification.
# These are social media / platform domains — emails like name@linkedin.com are bogus.
BLACKLISTED_EMAIL_DOMAINS = {
    "linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com",
    "github.com", "youtube.com", "tiktok.com", "medium.com", "reddit.com",
    "crunchbase.com", "angellist.com", "wellfound.com", "producthunt.com",
    "google.com", "apple.com", "amazon.com", "microsoft.com",
}

# News, content, and directory sites that are NEVER a company's own email domain.
# If email domain matches here but not the target company, it's a wrong-company email.
NEWS_AND_CONTENT_DOMAINS = {
    # News / media
    "techcrunch.com", "wired.com", "forbes.com", "businessinsider.com",
    "venturebeat.com", "sifted.eu", "theinfo.com", "inc.com", "fastcompany.com",
    "bloomberg.com", "reuters.com", "cnbc.com", "wsj.com", "ft.com",
    "theguardian.com", "nytimes.com", "washingtonpost.com",
    # AI/Tech directories & trackers
    "aifundingtracker.com", "theaiedge.io", "siliconangle.com", "semianalysis.com",
    "stratechery.com", "analyticsindiamag.com", "kdnuggets.com",
    "hnhiring.com", "ycombinator.com", "f6s.com",
    # Content platforms
    "substack.com", "ghost.io", "beehiiv.com", "convertkit.com",
    "mailchimp.com", "hubspot.com",
}

# ============================================================================
# PHASE 4: VERIFICATION BACKBONE (umbuterturk/email-verifier style)
# ============================================================================

class VerificationBackbone:
    """Robust verification without full SMTP blocking."""
    
    DISPOSABLE_DOMAINS = {"mailinator.com", "guerrillamail.com", "yopmail.com", "10minutemail.com"}
    ROLE_ACCOUNTS = {"info@", "sales@", "hello@", "support@", "contact@", "admin@", "marketing@"}
    
    @classmethod
    def check_syntax(cls, email: str) -> bool:
        pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
        return bool(re.match(pattern, email))

    @classmethod
    def check_disposable(cls, email: str) -> bool:
        domain = email.split("@")[-1].lower()
        return domain in cls.DISPOSABLE_DOMAINS

    @classmethod
    def check_role_based(cls, email: str) -> bool:
        local_part = email.split("@")[0].lower() + "@"
        return local_part in cls.ROLE_ACCOUNTS

    @classmethod
    def check_mx_records(cls, domain: str) -> bool:
        try:
            import dns.resolver
            res = dns.resolver.Resolver()
            res.timeout = 2.0
            res.lifetime = 2.0
            answers = res.resolve(domain, "MX")
            return len(answers) > 0
        except Exception as e:
            logger.debug(f"MX lookup failed for {domain}: {e}")
            return False

    @classmethod
    def full_verify(cls, email: str) -> Dict[str, Any]:
        """Run the full verifier chain."""
        if not email or "@" not in email:
            return {"status": "invalid", "reason": "bad_syntax", "email": email}
            
        domain = email.split("@")[1].lower()
        
        if not cls.check_syntax(email):
            return {"status": "invalid", "reason": "bad_syntax", "email": email}
            
        if cls.check_disposable(email):
            return {"status": "risky", "reason": "disposable", "email": email}
            
        if cls.check_role_based(email):
            return {"status": "risky", "reason": "role_account", "email": email}
            
        if not cls.check_mx_records(domain):
            return {"status": "invalid", "reason": "no_mx_records", "email": email}
        
        # ── BUG FIX #3: Domain ownership check ──
        # Reject emails where the domain is a known news/content site.
        # e.g. bret@aifundingtracker.com when target company is Sierra.
        if domain in NEWS_AND_CONTENT_DOMAINS:
            return {"status": "invalid", "reason": "domain_is_news_or_content_site", "email": email}
            
        # If we pass all above, it's structurally and routing valid. 
        # (Full SMTP ping omitted for privacy/speed as requested).
        return {"status": "verified", "reason": "passed_checks", "email": email}

# ============================================================================
# PHASE 1 & 2: HIGH-CONFIDENCE APIs
# ============================================================================

class ProspeoAPI:
    """Prospeo.io - Best starter for verified emails."""
    
    @classmethod
    def find_email(cls, first_name: str, last_name: str, company: str, domain: str) -> Optional[str]:
        api_key = os.getenv("PROSPEO_API_KEY")
        if not api_key:
            logger.debug("PROSPEO_API_KEY missing, skipping Prospeo enrichment.")
            return None
            
        try:
            url = "https://api.prospeo.io/email-finder"
            headers = {"X-KEY": api_key, "Content-Type": "application/json"}
            payload = {"first_name": first_name, "last_name": last_name, "company": company or domain}
            
            with httpx.Client(timeout=10.0) as client:
                res = client.post(url, headers=headers, json=payload)
                if res.status_code == 200:
                    data = res.json()
                    # Prospeo charges only if valid
                    if data.get("email") and data.get("email_status") == "VALID":
                        logger.info(f"Prospeo found verified email: {data['email']}")
                        return data.get("email")
            return None
        except Exception as e:
            logger.warning(f"Prospeo API error: {e}")
            return None

class HunterAPI:
    """Hunter.io - Reliable patterns backup."""
    
    @classmethod
    def find_email(cls, first_name: str, last_name: str, domain: str) -> Optional[str]:
        api_key = os.getenv("HUNTER_API_KEY")
        if not api_key:
            logger.debug("HUNTER_API_KEY missing, skipping Hunter enrichment.")
            return None
            
        try:
            url = f"https://api.hunter.io/v2/email-finder?domain={domain}&first_name={first_name}&last_name={last_name}&api_key={api_key}"
            with httpx.Client(timeout=10.0) as client:
                res = client.get(url)
                if res.status_code == 200:
                    data = res.json().get("data", {})
                    # Ensure confidence is high enough
                    if data.get("email") and data.get("score", 0) > 70:
                        logger.info(f"Hunter found email with {data['score']}% confidence: {data['email']}")
                        return data.get("email")
            return None
        except Exception as e:
            logger.warning(f"Hunter API error: {e}")
            return None

# ============================================================================
# PHASE 3: OSINT HARVESTING (Open Source Fallbacks)
# ============================================================================

class OSINTHarvester:
    """Wrapper calling theHarvester or MailHunter CLI if installed."""
    
    @classmethod
    def run_theharvester(cls, domain: str) -> List[str]:
        """Disabled CLI subprocess call to prevent pipeline hanging on Windows."""
        return []

    @classmethod
    def run_mailhunter(cls, query: str) -> List[str]:
        """Disabled CLI subprocess call to prevent pipeline hanging on Windows."""
        return []

    @classmethod
    def generate_permutations(cls, first: str, last: str, domain: str) -> List[str]:
        """If all tools fail, generate standard B2B permutes to pipe into the Verifier."""
        if first == "unknown" and last == "unknown":
            return []
            
        f, l = first.lower(), last.lower()
        fi, li = f[0] if f else "", l[0] if l else ""
        
        perms = [
            f"{f}@{domain}", f"{f}.{l}@{domain}", f"{f}{l}@{domain}",
            f"{fi}{l}@{domain}", f"{fi}.{l}@{domain}", f"{f}{li}@{domain}"
        ]
        return list(dict.fromkeys(perms)) # Return unique preserving order

# ============================================================================
# ORCHESTRATOR
# ============================================================================

def _find_linkedin_profile(first_name: str, last_name: str, company_name: str) -> Optional[str]:
    from tavily import TavilyClient
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key: return None
    try:
        query = f'site:linkedin.com/in "{first_name} {last_name}" "{company_name}"'
        tavily = TavilyClient(api_key=api_key)
        results = tavily.search(query=query, max_results=3)
        for r in results.get("results", []):
            if "linkedin.com/in/" in r.get("url", ""): return r["url"]
    except Exception: pass
    return None

def guess_and_verify(
    first_name: str,
    last_name: str,
    domain: str,
    company_name: str = ""
) -> Dict[str, Any]:
    """
    Executes the Multi-Enrichment Chain.
    """
    logger.info(f"Starting Multi-Enrichment Chain for {first_name} {last_name} @ {domain}")
    
    result = {
        "verified_email": None,
        "source": None,
        "status": "not_verified",
        "linkedin_url": None # Stubbed, deep_research_leads handles Tavily LinkedIn
    }

    # ── BLACKLIST GUARD: Never generate emails for social/platform domains ──
    if domain and domain.lower() in BLACKLISTED_EMAIL_DOMAINS:
        logger.warning(f"Domain '{domain}' is blacklisted (social/platform). Skipping email discovery.")
        # Still try to find LinkedIn profile, but skip all email generation
        linkedin_url = _find_linkedin_profile(first_name, last_name, company_name)
        result["linkedin_url"] = linkedin_url
        result["status"] = "skipped_blacklisted_domain"
        return result

    # ── NEWS/CONTENT DOMAIN GUARD: Never generate emails for news/media sites ──
    if domain and domain.lower() in NEWS_AND_CONTENT_DOMAINS:
        logger.warning(f"Domain '{domain}' is a news/content site, not a company domain. Skipping email discovery for company '{company_name}'.")
        linkedin_url = _find_linkedin_profile(first_name, last_name, company_name)
        result["linkedin_url"] = linkedin_url
        result["status"] = "skipped_news_site_domain"
        return result

    # Get LinkedIn URL
    linkedin_url = _find_linkedin_profile(first_name, last_name, company_name)
    result["linkedin_url"] = linkedin_url

    # 1. High-Confidence API: Prospeo
    prospeo_email = ProspeoAPI.find_email(first_name, last_name, company_name, domain)
    if prospeo_email:
        verification = VerificationBackbone.full_verify(prospeo_email)
        if verification["status"] == "verified":
            result.update({"verified_email": prospeo_email, "source": "Prospeo API", "status": "verified"})
            return result
            
    # 2. High-Confidence API: Hunter
    hunter_email = HunterAPI.find_email(first_name, last_name, domain)
    if hunter_email:
        verification = VerificationBackbone.full_verify(hunter_email)
        if verification["status"] == "verified":
            result.update({"verified_email": hunter_email, "source": "Hunter API", "status": "verified"})
            return result

    # 3. OSINT Scraper Fallback
    # First see if open-source scrapers pull anything
    osint_emails = OSINTHarvester.run_theharvester(domain)
    if not osint_emails:
        osint_emails = OSINTHarvester.run_mailhunter(f"{first_name} {last_name} {domain} email")
    
    # Check OSINT scraped emails against verifier & name match
    for e in osint_emails:
        if first_name.lower() in e.lower() or last_name.lower() in e.lower():
            if VerificationBackbone.full_verify(e)["status"] == "verified":
                result.update({"verified_email": e, "source": "OSINT Harvesting", "status": "verified"})
                return result

    # 4. Pattern Exhaustion (Last Resort)
    perms = OSINTHarvester.generate_permutations(first_name, last_name, domain)
    for perm in perms:
        ver_status = VerificationBackbone.full_verify(perm)
        # Note: Since we skip aggressive SMTP pinging via umuterturk spec, 
        # MX record validation is the highest we go locally.
        # This prevents blocking but decreases absolute verification.
        if ver_status["status"] == "verified":
            result.update({"verified_email": perm, "source": "Pattern Generation + MX Check", "status": "assumed_valid"})
            # Return first MX-verified pattern, but mark as "assumed_valid" to temper expectations
            return result

    result["status"] = "failed"
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Multi-Enrichment Lead Generation Chain")
    parser.add_argument("--first_name", type=str, required=True)
    parser.add_argument("--last_name", type=str, required=True)
    parser.add_argument("--domain", type=str, required=True)
    parser.add_argument("--company_name", type=str, default="")
    
    args = parser.parse_args()
    res = guess_and_verify(args.first_name, args.last_name, args.domain, args.company_name)
    print(json.dumps(res, indent=2))
