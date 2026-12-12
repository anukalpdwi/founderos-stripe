"""
Dashboard API Endpoints — Stage-aware outcome metrics and live morning brief.
Follows the WOW principle: show results, not process.
"""

from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging
import json

from app.services.auth_service import get_current_user
from app.db.database import get_db_connection

logger = logging.getLogger("dashboard")

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])


# =============================================================================
# STAGE MANAGEMENT
# =============================================================================

VALID_STAGES = ["idea", "pre_revenue", "revenue", "fundraising"]


class UpdateStageRequest(BaseModel):
    stage: str


@router.get("/stage")
async def get_founder_stage(authorization: Optional[str] = Header(None)):
    """Get the current founder stage."""
    user = _auth(authorization)

    conn = get_db_connection()
    row = conn.execute(
        "SELECT founder_stage FROM user_profiles WHERE user_id = ?",
        (user.id,)
    ).fetchone()
    conn.close()

    stage = dict(row).get("founder_stage", "pre_revenue") if row else "pre_revenue"
    return {"stage": stage}


@router.put("/stage")
async def update_founder_stage(
    request: UpdateStageRequest,
    authorization: Optional[str] = Header(None)
):
    """Update the founder's stage (triggers UI reconfiguration)."""
    user = _auth(authorization)

    if request.stage not in VALID_STAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid stage. Must be one of: {', '.join(VALID_STAGES)}"
        )

    conn = get_db_connection()
    conn.execute(
        "UPDATE user_profiles SET founder_stage = ?, updated_at = datetime('now') WHERE user_id = ?",
        (request.stage, user.id)
    )
    conn.commit()
    conn.close()

    logger.info(f"Stage updated to '{request.stage}' for user {user.id}")
    return {"success": True, "stage": request.stage}


# =============================================================================
# OUTCOME METRICS  (replaces "Active Tasks / Agents Running")
# =============================================================================

# Heuristics for "hours saved" until real tracking is in place
MINUTES_PER_LEAD = 20       # researching + finding email manually
MINUTES_PER_EMAIL = 30      # writing a cold email from scratch
MINUTES_PER_POST = 45       # writing + formatting + scheduling a post

# Stage-specific metric labels
STAGE_METRIC_LABELS = {
    "idea": ["leads found", "posts live", "hours saved", "research queries"],
    "pre_revenue": ["leads found", "emails sent", "posts live", "hours saved"],
    "revenue": ["leads found", "emails sent", "MRR tracked", "hours saved"],
    "fundraising": ["investors found", "emails sent", "decks reviewed", "hours saved"],
}


@router.get("/stats")
async def get_dashboard_stats(authorization: Optional[str] = Header(None)):
    """
    Calculate real outcome metrics based on actual DB state.
    Returns stage-appropriate labels + values.
    """
    user = _auth(authorization)
    conn = get_db_connection()

    # Get user stage
    profile_row = conn.execute(
        "SELECT founder_stage FROM user_profiles WHERE user_id = ?",
        (user.id,)
    ).fetchone()
    stage = dict(profile_row).get("founder_stage", "pre_revenue") if profile_row else "pre_revenue"

    # --- Count real outcomes ---
    leads_found = _safe_count(conn,
        "SELECT COUNT(*) FROM outreach_semantic_memory WHERE user_id = ?", (user.id,))

    emails_sent = _safe_count(conn,
        "SELECT COUNT(*) FROM outreach_email_drafts WHERE user_id = ? AND status = 'sent'", (user.id,))

    emails_total = _safe_count(conn,
        "SELECT COUNT(*) FROM outreach_email_drafts WHERE user_id = ?", (user.id,))

    posts_live = _safe_count(conn,
        "SELECT COUNT(*) FROM scheduled_posts WHERE user_id = ? AND status = 'published'", (user.id,))

    posts_total = _safe_count(conn,
        "SELECT COUNT(*) FROM scheduled_posts WHERE user_id = ?", (user.id,))

    pending_actions = _safe_count(conn,
        "SELECT COUNT(*) FROM outreach_email_drafts WHERE user_id = ? AND (status = 'pending_review' OR status = 'review')", (user.id,))

    conn.close()

    # --- Calculate "hours saved" heuristic ---
    minutes_saved = (
        leads_found * MINUTES_PER_LEAD +
        emails_total * MINUTES_PER_EMAIL +
        posts_total * MINUTES_PER_POST
    )
    hours_saved = round(minutes_saved / 60, 1)

    metrics = [
        {"label": "leads found", "value": leads_found, "delta": None, "icon": "search"},
        {"label": "emails sent", "value": emails_sent, "delta": None, "suffix": f"of {emails_total} drafted", "icon": "mail"},
        {"label": "posts live", "value": posts_live, "delta": None, "suffix": f"of {posts_total} created", "icon": "edit"},
        {"label": "hours saved", "value": hours_saved, "delta": None, "suffix": "estimated", "icon": "clock"},
    ]

    return {
        "stage": stage,
        "metrics": metrics,
        "pending_actions": pending_actions,
        "labels": STAGE_METRIC_LABELS.get(stage, STAGE_METRIC_LABELS["pre_revenue"])
    }


# =============================================================================
# LIVE MORNING BRIEF  (proactive signals, updated in real time)
# =============================================================================

@router.get("/brief")
async def get_live_brief(authorization: Optional[str] = Header(None)):
    """
    Fetch the latest proactive brief signals for the dashboard.
    This is a LIVE endpoint  it re-scans signals on every call.
    """
    user = _auth(authorization)

    try:
        from app.services.proactive_engine import (
            CRMScanner, ContentScanner, ProspectScanner,
            rank_signals, ProactiveEngine
        )

        # Run all scanners live
        all_signals = []
        all_signals.extend(CRMScanner.scan(user.id))
        all_signals.extend(ContentScanner.scan(user.id))
        all_signals.extend(ProspectScanner.scan(user.id))

        # Rank by priority
        ranked = rank_signals(all_signals)

        # Format for the UI (MorningBriefItem shape from dashboard-ui skill)
        items = []
        for sig in ranked[:5]:
            priority_num = {"critical": 100, "high": 70, "medium": 40, "low": 10}.get(sig.priority, 40)
            cta_label, cta_prompt = _build_cta(sig)

            items.append({
                "signal_type": sig.type,
                "priority": priority_num,
                "headline": sig.title,
                "subtext": sig.summary,
                "cta_label": cta_label,
                "cta_prompt": cta_prompt,
            })

        return {
            "items": items,
            "count": len(ranked),
            "has_critical": any(s.priority == "critical" for s in ranked),
        }

    except Exception as e:
        logger.error(f"Failed to generate live brief: {e}")
        return {"items": [], "count": 0, "has_critical": False}


# =============================================================================
# AGENT STATUS  (stage-gated agent visibility)
# =============================================================================

# Exact gates from dashboard-ui skill:
# null = active, string = locked message shown in greyed-out card
STAGE_GATES = {
    "idea": {
        "lead_gen": None,
        "marketing": None,
        "investor": "Start fundraising to unlock",
        "ops": "Connect Stripe to unlock",
        "analytics": "Reach revenue stage to unlock",
        "talent": "Add 2+ team members to unlock",
    },
    "pre_revenue": {
        "lead_gen": None,
        "marketing": None,
        "community": None,
        "investor": "Hit $1K MRR to unlock",
        "ops": "Connect Stripe to unlock",
        "analytics": "Reach revenue stage to unlock",
        "talent": "Add 2+ team members to unlock",
    },
    "revenue": {
        "lead_gen": None,
        "marketing": None,
        "community": None,
        "ops": None,
        "analytics": None,
        "investor": "Start a fundraise to unlock",
        "talent": "Add 2+ team members to unlock",
    },
    "fundraising": {
        "lead_gen": None,
        "investor": None,
        "marketing": None,
        "analytics": None,
        "ops": "Connect Stripe to unlock",
        "talent": "Add 2+ team members to unlock",
    },
}

AGENT_DEFINITIONS = [
    {"id": "lead_gen", "name": "Sales Agent", "icon": "target",
     "metrics_when_active": ["leads found", "emails sent"]},
    {"id": "marketing", "name": "Marketing Agent", "icon": "megaphone",
     "metrics_when_active": ["posts live", "impressions"]},
    {"id": "investor", "name": "Investor Agent", "icon": "trending-up",
     "metrics_when_active": ["investors found", "intros made"]},
    {"id": "ops", "name": "Ops Agent", "icon": "settings",
     "metrics_when_active": ["burn tracked", "runway"]},
    {"id": "analytics", "name": "Analytics Agent", "icon": "bar-chart",
     "metrics_when_active": ["reports generated", "insights"]},
    {"id": "talent", "name": "Talent Agent", "icon": "users",
     "metrics_when_active": ["candidates sourced", "roles open"]},
]


@router.get("/agents")
async def get_stage_gated_agents(authorization: Optional[str] = Header(None)):
    """Return the agent list with locked/active status based on founder stage."""
    user = _auth(authorization)

    conn = get_db_connection()
    profile_row = conn.execute(
        "SELECT founder_stage FROM user_profiles WHERE user_id = ?",
        (user.id,)
    ).fetchone()
    conn.close()

    stage = dict(profile_row).get("founder_stage", "pre_revenue") if profile_row else "pre_revenue"
    gates = STAGE_GATES.get(stage, STAGE_GATES["pre_revenue"])

    agents = []
    for defn in AGENT_DEFINITIONS:
        lock_msg = gates.get(defn["id"], "Coming soon")
        agents.append({
            **defn,
            "status": "active" if lock_msg is None else "locked",
            "lock_message": lock_msg,
        })

    return {"agents": agents, "stage": stage}


# =============================================================================
# HELPERS
# =============================================================================

def _auth(authorization: Optional[str]):
    """Extract and validate user from auth header."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid authorization format")
    user = get_current_user(parts[1])
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def _safe_count(conn, sql: str, params: tuple) -> int:
    """Execute a COUNT query safely, returning 0 if the table doesn't exist."""
    try:
        row = conn.execute(sql, params).fetchone()
        return row[0] if row else 0
    except Exception:
        return 0


def _build_cta(signal) -> tuple:
    """Build a CTA label and Jarvis prompt from a ProactiveSignal (from proactive-engine skill)."""
    sig_type = signal.type
    data = signal.data or {}
    name = data.get("person_name", data.get("prospect_name", "them"))

    CTA_MAP = {
        "reply_received": ("Respond", f"Draft a reply to {name} who responded to my outreach."),
        "follow_up_due": ("Follow up", f"Write a short follow-up email to {name}. Keep it under 3 sentences."),
        "pipeline_stale": ("Re-engage", f"Write a gentle re-engagement message to {name} who I haven't heard from in 7+ days."),
        "high_intent_lead": ("Reach out", f"Write cold outreach to {name} at {data.get('company_name', 'their company')} based on recent intent signals."),
        "content_due": ("Review posts", "Show me my upcoming scheduled posts for review."),
        "competitor_news": ("Research", f"Research the latest news about {data.get('company_name', 'this competitor')}."),
    }

    label, prompt = CTA_MAP.get(sig_type, ("View", signal.suggested_action or "Brief me on today's priorities."))
    return label, prompt


# =============================================================================
# PROSPECT COUNT (for onboarding state detection)
# =============================================================================

@router.get("/prospect-count")
async def get_prospect_count(authorization: Optional[str] = Header(None)):
    """Return the total number of prospects for the current user. Used by the UI to decide onboarding vs. populated state."""
    user = _auth(authorization)
    conn = get_db_connection()
    count = _safe_count(conn, "SELECT COUNT(*) FROM outreach_semantic_memory WHERE user_id = ?", (user.id,))
    conn.close()
    return {"count": count}


# =============================================================================
# OPPORTUNITY SCAN (streamed NDJSON for live scanner animation)
# =============================================================================

class ScanRequest(BaseModel):
    """Request body for triggering an opportunity scan."""
    description: str  # What the startup is building
    icp: str  # Ideal customer profile description
    goal: str = "Find qualified leads"


@router.post("/scan")
async def run_opportunity_scan(
    request: ScanRequest,
    authorization: Optional[str] = Header(None)
):
    """
    Trigger a real lead-generation scan and stream progress updates as NDJSON.
    
    The frontend shows a live scanning animation while this runs:
      ● Analyzing startup profile & ICP...
      ● Searching funding events & triggers...
      ● Qualifying prospects...
      
    Each line is a JSON object: {"type": "status"|"result"|"error", ...}
    """
    from fastapi.responses import StreamingResponse
    import asyncio

    user = _auth(authorization)

    async def event_stream():
        try:
            # Step 1: Status - starting
            yield json.dumps({
                "type": "status",
                "step": 1,
                "message": "Analyzing startup profile & ICP..."
            }) + "\n"

            # Build the full search prompt from user input
            search_prompt = (
                f"Find leads matching this ICP: {request.icp}. "
                f"Startup description: {request.description}. "
                f"Goal: {request.goal}."
            )

            # Step 2: Status - searching
            yield json.dumps({
                "type": "status",
                "step": 2,
                "message": "Searching funding events & triggers..."
            }) + "\n"

            # Import and run the real DeepSalesAgent
            from app.deepagents.sales_agent import deep_sales_agent

            status_updates = []
            async def capture_status(msg: str):
                status_updates.append(msg)

            # Step 3: Status - running agentic search
            yield json.dumps({
                "type": "status",
                "step": 3,
                "message": "Running agentic deep research..."
            }) + "\n"

            result = await deep_sales_agent.generate_leads(
                user_id=user.id,
                message=search_prompt,
                max_results=10,
                status_callback=capture_status,
            )

            # Step 4: Status - qualifying
            yield json.dumps({
                "type": "status",
                "step": 4,
                "message": f"Qualifying {result.total_found} prospects..."
            }) + "\n"

            # Small delay so UI can display the qualifying step
            await asyncio.sleep(0.5)

            # Final result
            leads_summary = []
            for pl in result.leads:
                ld = pl.lead_data
                leads_summary.append({
                    "name": ld.name,
                    "company": ld.company,
                    "role": ld.role,
                    "email": ld.email,
                    "score": ld.quality_score,
                    "prospect_id": pl.prospect_id,
                })

            yield json.dumps({
                "type": "result",
                "total_found": result.total_found,
                "total_qualified": result.total_vetted,
                "total_saved": result.total_saved,
                "leads": leads_summary,
                "query": result.query,
            }) + "\n"

        except Exception as e:
            logger.error(f"Opportunity scan failed: {e}")
            yield json.dumps({
                "type": "error",
                "message": str(e)
            }) + "\n"

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"X-Content-Type-Options": "nosniff"}
    )

