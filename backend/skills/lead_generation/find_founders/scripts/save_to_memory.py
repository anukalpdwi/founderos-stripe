"""
Save to Memory — Mem0 + ProspectManager Integration

Saves enriched lead data into:
1. ProspectManager (outreach_prospects table) — for campaign tracking
2. Mem0.upsert_semantic_memory — for LLM-accessible relationship context

This ensures the Outreach Agent can pull full context when drafting emails.
"""

import argparse
import json
import sys
import os
import logging

logger = logging.getLogger("save_to_memory")


def save_lead_to_memory(
    user_id: str,
    name: str,
    email: str,
    company: str,
    role: str,
    summary: str = "",
    news: str = "",
    linkedin_url: str = "",
    tech_stack: str = "",
    hiring_signals: str = "",
    market_position: str = "",
    agent_score: int = 0,
    agent_reasoning: str = ""
) -> dict:
    """
    Save a discovered lead into the FounderOS memory systems.

    1. ProspectManager.add_prospect() — creates a prospect record
    2. Mem0.upsert_semantic_memory() — stores facts for LLM context

    Returns the created prospect data.
    """

    # Add to project path for imports
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    # Load environment
    from dotenv import load_dotenv
    from pathlib import Path
    load_dotenv(override=True)
    load_dotenv(Path(backend_dir).parent / ".env", override=True)

    result = {"status": "success", "prospect": None, "memory_saved": False}

    # ─── Step 1: Save to ProspectManager ───
    try:
        from app.services.email_outreach_service import ProspectManager

        notes = f"Summary: {summary}"
        if news and news != "None found":
            notes += f"\nRecent News: {news}"
        if tech_stack:
            notes += f"\nTech Stack: {tech_stack}"
        if hiring_signals:
            notes += f"\nHiring: {hiring_signals}"
        if market_position:
            notes += f"\nMarket Position: {market_position}"
        if linkedin_url:
            notes += f"\nLinkedIn: {linkedin_url}"

        prospect = ProspectManager.add_prospect(
            user_id=user_id,
            name=name,
            company=company,
            role=role,
            linkedin_url=linkedin_url,
            notes=notes
        )
        result["prospect"] = prospect

        # Enrich with additional data
        if prospect.get("id"):
            ProspectManager.update_prospect_enrichment(
                prospect_id=prospect["id"],
                enriched_data={
                    "email": email,
                    "linkedin_url": linkedin_url,
                    "company_description": summary,
                    "recent_news": news,
                    "tech_stack": tech_stack,
                    "hiring_signals": hiring_signals,
                    "market_position": market_position,
                    "source": "lead_generation_agent",
                    "agent_score": agent_score,
                    "agent_reasoning": agent_reasoning
                }
            )

    except Exception as e:
        logger.error(f"Failed to save prospect: {e}")
        result["prospect"] = {"error": str(e)}

    # ─── Step 2: Save to Mem0 Semantic Memory ───
    try:
        from app.services.email_outreach_service import Mem0

        if email:
            Mem0.upsert_semantic_memory(
                user_id=user_id,
                prospect_email=email,
                company_name=company,
                person_name=name,
                extracted_facts={
                    "role": role,
                    "company_description": summary,
                    "recent_news": news,
                    "linkedin_url": linkedin_url,
                    "source": "lead_generation_agent",
                    "discovery_method": "agentic_scraping",
                    "agent_score": agent_score,
                    "agent_reasoning": agent_reasoning
                }
            )
            result["memory_saved"] = True

            # Log episodic event
            Mem0.log_episodic_event(
                user_id=user_id,
                prospect_email=email,
                action="lead_discovered",
                context_data={
                    "name": name,
                    "company": company,
                    "role": role,
                    "linkedin_url": linkedin_url
                }
            )

    except Exception as e:
        logger.error(f"Failed to save to Mem0: {e}")
        result["memory_saved"] = False

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Save an enriched lead to ProspectManager and Mem0 semantic memory."
    )
    parser.add_argument("--user_id", type=str, required=True, help="The user ID who owns this lead")
    parser.add_argument("--name", type=str, required=True, help="Lead's full name")
    parser.add_argument("--email", type=str, default="", help="Verified email address")
    parser.add_argument("--company", type=str, required=True, help="Company name")
    parser.add_argument("--role", type=str, default="Founder", help="Lead's role/title")
    parser.add_argument("--summary", type=str, default="", help="Company/person description")
    parser.add_argument("--news", type=str, default="", help="Recent news or trigger events")
    parser.add_argument("--linkedin_url", type=str, default="", help="LinkedIn profile URL")
    parser.add_argument("--tech_stack", type=str, default="", help="Identified technologies")
    parser.add_argument("--hiring_signals", type=str, default="", help="Hiring signals")
    parser.add_argument("--market_position", type=str, default="", help="Market position")
    parser.add_argument("--agent_score", type=int, default=0, help="Agent-assigned quality score 0-100")
    parser.add_argument("--agent_reasoning", type=str, default="", help="Why the agent selected this lead")

    args = parser.parse_args()
    output = save_lead_to_memory(
        user_id=args.user_id,
        name=args.name,
        email=args.email,
        company=args.company,
        role=args.role,
        summary=args.summary,
        news=args.news,
        linkedin_url=args.linkedin_url,
        tech_stack=args.tech_stack,
        hiring_signals=args.hiring_signals,
        market_position=args.market_position,
        agent_score=args.agent_score,
        agent_reasoning=args.agent_reasoning
    )
    print(json.dumps(output, indent=2))
