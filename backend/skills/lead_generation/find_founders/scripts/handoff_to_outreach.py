"""
Agent-to-Agent Handoff — Trigger Email Outreach Agent

Lightweight A2A interaction: packages discovered prospect IDs
and triggers the Email Outreach pipeline to draft personalized
outreach sequences for each lead.

This is the bridge between Lead Discovery and Outreach Execution.
"""

import argparse
import json
import sys
import os
import asyncio
import logging
import warnings
warnings.filterwarnings("ignore")

# Configure logging to stderr ONLY - stdout is reserved for JSON output to Jarvis
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger("handoff_to_outreach")


async def _trigger_pipeline_for_prospect(user_id: str, prospect: dict) -> dict:
    """Trigger the outreach pipeline for a single prospect."""
    try:
        from app.agents.outreach_graph import run_outreach_pipeline
        from app.services.email_outreach_service import ApprovalQueue

        result = await run_outreach_pipeline(
            user_id=user_id,
            company_name=prospect.get("company", "Unknown"),
            person_name=prospect.get("name", "Unknown"),
            role=prospect.get("role", "Founder"),
            campaign_goal="Personalized outreach to newly discovered lead",
            tone="professional",
            additional_context=prospect.get("notes", ""),
            recipient_email=prospect.get("email", "")
        )

        # Add draft to HITL approval queue
        if result.get("email_draft"):
            queue_result = ApprovalQueue.add_draft(
                user_id=user_id,
                draft_data=result,
                prospect_id=prospect.get("id")
            )
            result["queued_for_approval"] = queue_result

        return {
            "prospect_id": prospect.get("id"),
            "prospect_name": prospect.get("name"),
            "status": "pipeline_complete",
            "trace_id": result.get("trace_id"),
            "verdict": result.get("final_verdict"),
            "subject": result.get("email_draft", {}).get("subject", "")
        }

    except Exception as e:
        logger.error(f"Pipeline failed for prospect {prospect.get('name')}: {e}")
        return {
            "prospect_id": prospect.get("id"),
            "prospect_name": prospect.get("name"),
            "status": "error",
            "error": str(e)
        }


def handoff_to_outreach(user_id: str, prospect_ids: list) -> dict:
    """
    Trigger the Email Outreach Agent for a batch of discovered leads.

    1. Loads each prospect from ProspectManager
    2. Runs the outreach pipeline (Research → Writer → Critic → Validator)
    3. Queues drafted emails for human approval

    Returns summary of all triggered pipelines.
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

    from app.services.email_outreach_service import ProspectManager

    results = []
    prospects_loaded = []

    # Load prospect data
    for pid in prospect_ids:
        prospect = ProspectManager.get_prospect(pid)
        if prospect:
            # Parse enriched data if available
            enriched = {}
            if prospect.get("enriched_data"):
                try:
                    enriched = json.loads(prospect["enriched_data"]) if isinstance(prospect["enriched_data"], str) else prospect["enriched_data"]
                except (json.JSONDecodeError, TypeError):
                    pass

            prospect["email"] = enriched.get("email", "")
            prospects_loaded.append(prospect)
        else:
            results.append({
                "prospect_id": pid,
                "status": "not_found",
                "error": f"Prospect {pid} not found in database"
            })

    # Run pipelines
    if prospects_loaded:
        async def run_all():
            tasks = [
                _trigger_pipeline_for_prospect(user_id, p)
                for p in prospects_loaded
            ]
            return await asyncio.gather(*tasks, return_exceptions=True)

        pipeline_results = asyncio.run(run_all())

        for pr in pipeline_results:
            if isinstance(pr, Exception):
                results.append({"status": "error", "error": str(pr)})
            else:
                results.append(pr)

    output = {
        "user_id": user_id,
        "total_prospects": len(prospect_ids),
        "pipelines_triggered": len(prospects_loaded),
        "message": f"Triggered outreach pipelines for {len(prospects_loaded)} leads. Drafts queued for your approval.",
        "results": results
    }

    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Trigger the Email Outreach Agent for discovered leads (A2A handoff)."
    )
    parser.add_argument("--user_id", type=str, required=True, help="The user ID")
    parser.add_argument(
        "--prospect_ids", type=str, required=True,
        help="Comma-separated prospect IDs to trigger outreach for"
    )

    args = parser.parse_args()
    ids = [pid.strip() for pid in args.prospect_ids.split(",") if pid.strip()]

    output = handoff_to_outreach(args.user_id, ids)
    print(json.dumps(output, indent=2))
