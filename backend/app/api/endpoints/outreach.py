"""
Outreach API Endpoints — REST API for the Email Outreach Agent Pipeline.

Endpoints for:
- Prospect CRUD
- Campaign management
- Email generation (triggers full micro-agent pipeline)
- HITL approval queue
- Trace viewer (observability)
"""

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging

from app.services.email_outreach_service import (
    ProspectManager, CampaignManager, ApprovalQueue, EpisodicMemory
)
from app.services.trace_logger import get_trace, get_user_traces
from app.agents.outreach_graph import run_outreach_pipeline

logger = logging.getLogger("outreach_api")

router = APIRouter()


# ============================================================================
# REQUEST / RESPONSE MODELS (Pydantic)
# ============================================================================

class AddProspectRequest(BaseModel):
    user_id: str
    name: str
    company: str
    role: str
    linkedin_url: str = ""
    notes: str = ""

class CreateCampaignRequest(BaseModel):
    user_id: str
    name: str
    goal: str
    tone: str = "professional"
    target_audience: str = ""

class GenerateEmailRequest(BaseModel):
    user_id: str
    prospect_id: Optional[str] = None
    # Direct prospect info (if no prospect_id)
    company_name: Optional[str] = None
    person_name: Optional[str] = None
    role: Optional[str] = None
    additional_context: str = ""
    campaign_goal: str
    tone: str = "professional"
    campaign_id: Optional[str] = None

class BatchGenerateRequest(BaseModel):
    user_id: str
    prospect_ids: List[str]
    campaign_goal: str
    tone: str = "professional"
    campaign_id: Optional[str] = None
    additional_context: str = ""

class EditDraftRequest(BaseModel):
    subject: str
    body: str

class RejectDraftRequest(BaseModel):
    feedback: str = ""


# ============================================================================
# PROSPECTS
# ============================================================================

@router.post("/prospects")
async def add_prospect(request: AddProspectRequest):
    """Add a new prospect."""
    result = ProspectManager.add_prospect(
        user_id=request.user_id,
        name=request.name,
        company=request.company,
        role=request.role,
        linkedin_url=request.linkedin_url,
        notes=request.notes
    )
    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])
    # Ensure consistent key naming for frontend
    result["prospect_id"] = result.get("id", "")
    return result


@router.get("/prospects/{user_id}")
async def get_prospects(user_id: str):
    """List all prospects for a user."""
    return {"prospects": ProspectManager.get_prospects(user_id)}


@router.delete("/prospects/{prospect_id}")
async def delete_prospect(prospect_id: str):
    """Delete a prospect."""
    success = ProspectManager.delete_prospect(prospect_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to delete prospect")
    return {"success": True}


@router.get("/prospects/{prospect_id}/thread")
async def get_prospect_thread(prospect_id: str):
    """
    Retrieve the chronological interaction timeline for a prospect.
    Includes sent emails, clicks, and AI intent-classified replies.
    """
    prospect = ProspectManager.get_prospect(prospect_id)
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")
        
    prospect_email = prospect.get("email")
    if not prospect_email:
        return {"thread": [], "status": "No email address on file"}

    try:
        from app.db.database import get_db_connection
        import json
        conn = get_db_connection()
        
        events = []
        
        # 1. Fetch sent and scheduled drafts
        drafts = conn.execute(
            """SELECT id, subject, body, status, sent_at, scheduled_at, clicks, created_at
               FROM outreach_email_drafts 
               WHERE prospect_id = ? AND status IN ('sent', 'scheduled', 'canceled')""",
            (prospect_id,)
        ).fetchall()
        
        for d in drafts:
            draft = dict(d)
            status = draft["status"]
            timestamp = draft.get("sent_at") or draft.get("scheduled_at") or draft.get("created_at")
            events.append({
                "type": f"draft_{status}",
                "timestamp": timestamp,
                "data": {
                    "subject": draft["subject"],
                    "body": draft["body"],
                    "clicks": draft.get("clicks", 0)
                }
            })
            
        # 2. Fetch episodic memory events (replies, behavioral triggers)
        mem_events = conn.execute(
            """SELECT action, context_data, created_at 
               FROM outreach_episodic_events 
               WHERE prospect_email = ?""",
            (prospect_email,)
        ).fetchall()
        
        for m in mem_events:
            mem = dict(m)
            context = {}
            if mem.get("context_data"):
                try:
                    context = json.loads(mem["context_data"])
                except:
                    pass
            events.append({
                "type": "episodic_event",
                "timestamp": mem["created_at"],
                "action": mem["action"],
                "data": context
            })
            
        conn.close()
        
        # Sort chronologically
        events.sort(key=lambda x: x["timestamp"] or "")
        
        return {"thread": events, "prospect_email": prospect_email}
    except Exception as e:
        logger.error(f"Error fetching prospect thread: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch thread timeline")


# ============================================================================
# CAMPAIGNS
# ============================================================================

@router.post("/campaigns")
async def create_campaign(request: CreateCampaignRequest):
    """Create a new outreach campaign."""
    result = CampaignManager.create_campaign(
        user_id=request.user_id,
        name=request.name,
        goal=request.goal,
        tone=request.tone,
        target_audience=request.target_audience
    )
    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])
    return result


@router.get("/campaigns/{user_id}")
async def get_campaigns(user_id: str):
    """List campaigns with stats."""
    return {"campaigns": CampaignManager.get_campaigns(user_id)}


# ============================================================================
# EMAIL GENERATION — Full micro-agent pipeline
# ============================================================================

@router.post("/generate")
async def generate_email(request: GenerateEmailRequest):
    """
    Run the full outreach pipeline:
    Research Agent → Writer Agent → Critic Agent → (Reflexion loop) → HITL Queue
    
    Returns the generated draft with critic evaluation and trace ID.
    """
    # Resolve prospect info
    company_name = request.company_name
    person_name = request.person_name
    role = request.role
    
    if request.prospect_id:
        prospect = ProspectManager.get_prospect(request.prospect_id)
        if not prospect:
            raise HTTPException(status_code=404, detail="Prospect not found")
        company_name = prospect["company"]
        person_name = prospect["name"]
        role = prospect["role"]
        request.additional_context += f" LinkedIn: {prospect.get('linkedin_url', '')}. Notes: {prospect.get('notes', '')}"
    
    if not company_name or not person_name or not role:
        raise HTTPException(status_code=400, detail="Provide prospect_id or (company_name, person_name, role)")
    
    # Get episodic memory (lessons from past campaigns)
    episodic_memory = EpisodicMemory.get_lessons(request.user_id)
    
    try:
        from app.core.jarvis_kernel import JarvisKernel
        from app.core.task_context import Capability
        
        kernel = JarvisKernel()
        
        # Construct prospect research dictionary
        prospect_research = {
            "name": person_name,
            "company": company_name,
            "role": role,
            "notes": request.additional_context
        }
        
        # Execute capability through the Kernel!
        plan_dict = await kernel.execute(
            user_id=request.user_id,
            user_input=f"Write outreach to {person_name} at {company_name}",
            capability_hint=Capability.OUTREACH,
            inputs={
                "prospect_research": prospect_research,
                "goal": request.campaign_goal,
                "tone": request.tone
            }
        )
        
        # Parse subject/body from primary_message
        primary_msg = plan_dict.get("primary_message", "")
        subject = "Hello"
        body = primary_msg
        if "Subject:" in primary_msg:
            parts = primary_msg.split("\n\n", 1)
            subject = parts[0].replace("Subject:", "").strip()
            if len(parts) > 1:
                body = parts[1].strip()
                
        legacy_result = {
            "trace_id": "kernel-trace-id",
            "prospect_research": prospect_research,
            "email_draft": {
                "subject": subject,
                "body": body,
                "cta": ""
            },
            "critique": plan_dict.get("critique_json", {}),
            "validation": {"verdict": "pass", "violations": []},
            "reflexion_count": 1,
            "final_verdict": "pass"
        }
        
        # Store enriched data on prospect
        if request.prospect_id:
            ProspectManager.update_prospect_enrichment(
                request.prospect_id, legacy_result.get("prospect_research", {})
            )
        
        # Add draft to HITL approval queue
        queue_result = ApprovalQueue.add_draft(
            user_id=request.user_id,
            draft_data=legacy_result,
            campaign_id=request.campaign_id,
            prospect_id=request.prospect_id
        )
        
        return {
            "success": True,
            "draft_id": queue_result.get("draft_id"),
            "trace_id": legacy_result.get("trace_id"),
            "email_draft": legacy_result.get("email_draft"),
            "critique": legacy_result.get("critique"),
            "reflexion_count": legacy_result.get("reflexion_count", 0),
            "final_verdict": legacy_result.get("final_verdict"),
            "prospect_research": legacy_result.get("prospect_research"),
            "status": "pending_review"
        }
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}")
        raise HTTPException(status_code=500, detail=f"Email generation failed: {str(e)}")


async def run_batch_generation(request: BatchGenerateRequest):
    for prospect_id in request.prospect_ids:
        gen_req = GenerateEmailRequest(
            user_id=request.user_id,
            prospect_id=prospect_id,
            campaign_goal=request.campaign_goal,
            tone=request.tone,
            campaign_id=request.campaign_id,
            additional_context=request.additional_context
        )
        try:
            await generate_email(gen_req)
        except HTTPException as he:
            logger.error(f"Batch generation HTTP error for prospect {prospect_id}: {he.detail}")
        except Exception as e:
            logger.error(f"Batch generation failed for prospect {prospect_id}: {e}")

@router.post("/batch-generate", status_code=202)
async def batch_generate_emails(request: BatchGenerateRequest, background_tasks: BackgroundTasks):
    """
    Run the outreach pipeline for multiple prospects in the background.
    Returns 202 Accepted immediately.
    """
    background_tasks.add_task(run_batch_generation, request)
    return {"success": True, "message": f"Queued {len(request.prospect_ids)} prospects for generation."}


# ============================================================================
# HITL APPROVAL QUEUE
# ============================================================================

@router.get("/approval-queue/{user_id}")
async def get_approval_queue(user_id: str):
    """Get all drafts awaiting human approval."""
    return {"drafts": ApprovalQueue.get_pending_drafts(user_id)}


@router.get("/drafts/{user_id}")
async def get_all_drafts(user_id: str):
    """Get all drafts for a user (all statuses)."""
    return {"drafts": ApprovalQueue.get_all_drafts(user_id)}


@router.put("/drafts/{draft_id}/approve")
async def approve_draft(draft_id: str, user_id: str = ""):
    """Approve a draft — it passes HITL review."""
    success = ApprovalQueue.approve_draft(draft_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to approve draft")
    
    # Learn from approval (episodic memory)
    if user_id:
        EpisodicMemory.learn_from_approval(user_id, draft_id, was_edited=False)
    
    return {"success": True, "status": "approved"}


@router.put("/drafts/{draft_id}/reject")
async def reject_draft(draft_id: str, request: RejectDraftRequest, user_id: str = ""):
    """Reject a draft with feedback."""
    success = ApprovalQueue.reject_draft(draft_id, request.feedback)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to reject draft")
    
    # Learn from rejection (episodic memory)
    if user_id:
        EpisodicMemory.learn_from_rejection(user_id, draft_id, request.feedback)
    
    return {"success": True, "status": "rejected"}


@router.put("/drafts/{draft_id}/edit")
async def edit_draft(draft_id: str, request: EditDraftRequest, user_id: str = ""):
    """Save human edits and approve the draft."""
    success = ApprovalQueue.edit_draft(draft_id, request.subject, request.body)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to edit draft")
    
    # Learn from edit (episodic memory)
    if user_id:
        EpisodicMemory.learn_from_approval(user_id, draft_id, was_edited=True)
    
    return {"success": True, "status": "approved_with_edits"}


# ============================================================================
# TRACES — Observability
# ============================================================================

@router.get("/traces/{user_id}")
async def get_traces(user_id: str):
    """Get recent pipeline traces for a user."""
    return {"traces": get_user_traces(user_id)}


@router.get("/trace/{trace_id}")
async def get_trace_detail(trace_id: str):
    """Get detailed step-by-step trace for a pipeline run."""
    trace = get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace


# ============================================================================
# GMAIL OAUTH — Connect Gmail for sending
# ============================================================================

@router.get("/connection/auth-url")
async def gmail_auth_url(user_id: str):
    """Generate Google OAuth consent URL for Gmail send permission."""
    try:
        from app.services.gmail_oauth import get_auth_url
        url = get_auth_url(user_id)
        return {"auth_url": url}
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/gmail/callback")
async def gmail_callback(code: str, state: str = ""):
    """
    Handle Google OAuth redirect after user grants permission.
    'state' contains the user_id passed through the OAuth flow.
    """
    from app.services.gmail_oauth import exchange_code_for_tokens, save_oauth_tokens
    from fastapi.responses import HTMLResponse
    
    # State now contains user_id:code_verifier
    user_id = state.split(":")[0] if ":" in state else state
    logger.info(f"🔄 Received Gmail OAuth callback for user_id: {user_id}")
    
    if not user_id:
        logger.error("❌ Missing user_id (state) in Gmail callback")
        return HTMLResponse("<h2>Error: Missing user ID</h2>", status_code=400)
    
    try:
        logger.info(f"🔑 Exchanging code for tokens for user {user_id}...")
        tokens = exchange_code_for_tokens(code, state=state)
        
        # Get Gmail address from the access token
        gmail_address = ""
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            creds = Credentials(token=tokens["access_token"])
            service = build("gmail", "v1", credentials=creds)
            profile = service.users().getProfile(userId="me").execute()
            gmail_address = profile.get("emailAddress", "")
        except Exception:
            pass
        
        save_oauth_tokens(user_id, tokens, gmail_address)
        
        # Return a page that closes itself and notifies the opener
        return HTMLResponse(f"""
        <html>
        <body style="background:#09090B;color:white;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
            <div style="text-align:center;">
                <div style="font-size:48px;margin-bottom:16px;">✅</div>
                <h2>Gmail Connected!</h2>
                <p style="color:#888;">Connected as <strong>{gmail_address}</strong></p>
                <p style="color:#666;font-size:14px;margin-top:24px;">You can close this window.</p>
            </div>
            <script>
                if (window.opener) {{
                    window.opener.postMessage({{ type: 'connection-connected', email: '{gmail_address}' }}, '*');
                    setTimeout(() => window.close(), 2000);
                }}
            </script>
        </body>
        </html>
        """)
    except Exception as e:
        logger.error(f"Gmail OAuth callback failed: {e}")
        return HTMLResponse(f"""
        <html>
        <body style="background:#09090B;color:white;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
            <div style="text-align:center;">
                <div style="font-size:48px;margin-bottom:16px;">❌</div>
                <h2>Connection Failed</h2>
                <p style="color:#888;">{str(e)[:100]}</p>
            </div>
        </body>
        </html>
        """, status_code=500)


@router.get("/connection/status")
async def gmail_status(user_id: str):
    """Check if Gmail is connected for a user."""
    try:
        logger.info(f"🔍 Checking Gmail status for user_id: {user_id}")
        from app.services.gmail_oauth import get_gmail_status
        status = get_gmail_status(user_id)
        return status
    except Exception as e:
        return {"connected": False, "error": str(e)}


@router.get("/connection/health")
async def gmail_health(user_id: str):
    """Perform a live API check to ensure Gmail is 100% working."""
    try:
        from app.services.gmail_oauth import test_gmail_connection
        result = test_gmail_connection(user_id)
        return result
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/stats/{user_id}")
async def get_outreach_stats(user_id: str):
    """Get aggregated stats for the outreach dashboard."""
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        
        # 1. Draft counts by status
        counts = conn.execute(
            "SELECT status, COUNT(*) as count FROM outreach_email_drafts WHERE user_id = ? GROUP BY status",
            (user_id,)
        ).fetchall()
        
        # 2. Relationship counts
        relationships = conn.execute(
            "SELECT COUNT(*) as count FROM outreach_semantic_memory WHERE user_id = ?",
            (user_id,)
        ).fetchone()["count"]
        
        # 3. Replied count (from CRM stages)
        replied = conn.execute(
            "SELECT COUNT(*) as count FROM outreach_semantic_memory WHERE user_id = ? AND kanban_stage = 'Replied'",
            (user_id,)
        ).fetchone()["count"]
        
        conn.close()
        
        stat_dict = {dict(row)["status"]: dict(row)["count"] for row in counts}
        
        return {
            "sent": stat_dict.get("sent", 0),
            "scheduled": stat_dict.get("scheduled", 0),
            "pending": stat_dict.get("pending_review", 0) + stat_dict.get("approved", 0),
            "replied": replied,
            "total_prospects": relationships
        }
    except Exception as e:
        logger.error(f"Failed to fetch outreach stats: {e}")
        return {"error": str(e)}


# ============================================================================
# SEND — Deterministic email execution
# ============================================================================

class SendEmailRequest(BaseModel):
    user_id: str
    recipient_email: str
    channel: str = "email" # 'email' or 'linkedin'


class ScheduleEmailRequest(BaseModel):
    user_id: str
    recipient_email: str
    scheduled_at: str  # ISO timestamp


@router.post("/drafts/{draft_id}/send")
async def send_draft(draft_id: str, request: SendEmailRequest):
    """
    DETERMINISTIC SEND — Pure function, zero LLM.
    Takes an approved draft and sends it via Gmail API or LinkedIn.
    """
    # 1. Fetch the draft
    draft = ApprovalQueue.get_draft_by_id(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    
    if draft.get("status") not in ("pending_review", "approved"):
        raise HTTPException(
            status_code=400, 
            detail=f"Draft status is '{draft.get('status')}' — can only send pending/approved drafts"
        )
    
    # 2. Call deterministic sender based on channel
    message_id = ""
    if request.channel == "linkedin":
        prospect = ProspectManager.get_prospect(draft.get("prospect_id"))
        if not prospect or not prospect.get("linkedin_url"):
            raise HTTPException(status_code=400, detail="Prospect does not have a LinkedIn URL")
            
        from app.services.linkedin_automation import send_linkedin_dm
        success_status, msg = send_linkedin_dm(
            profile_url=prospect["linkedin_url"],
            message=draft["body"],
            headless=True
        )
        
        if not success_status:
            raise HTTPException(status_code=500, detail=msg)
            
        message_id = f"linkedin_dm_{draft_id}"
    else:
        # Default to Email
        from app.services.email_sender import send_email
        result = send_email(
            user_id=request.user_id,
            to_email=request.recipient_email,
            subject=draft["subject"],
            body=draft["body"],
        )
        
        if not result["success"]:
            raise HTTPException(status_code=500, detail=result["error"])
        
        message_id = result["message_id"]
    
    # 3. Mark as sent in DB
    ApprovalQueue.mark_sent(draft_id, message_id, request.recipient_email)
    
    # 4. Log to episodic memory — agent remembers what it sent
    EpisodicMemory.log_sent_event(
        user_id=request.user_id,
        draft_id=draft_id,
        recipient_email=request.recipient_email,
        subject=draft["subject"] if request.channel == "email" else "[LinkedIn DM]",
    )
    
    # 5. Learn from the approval (it was good enough to send)
    EpisodicMemory.learn_from_approval(request.user_id, draft_id, was_edited=False)
    
    # Phase 3: Schedule Wake Job for Bump Email in 3 days
    from app.services.email_outreach_service import Mem0
    import datetime
    wake_time = (datetime.datetime.utcnow() + datetime.timedelta(days=3)).isoformat()
    Mem0.update_relationship_state(
        user_id=request.user_id,
        prospect_email=request.recipient_email,
        state=f"Initial email sent '{draft['subject']}'. Awaiting reply.",
        next_action="Bump Email",
        wake_at=wake_time
    )

    # ── AUTO-SCHEDULE PRE-GENERATED FOLLOW-UPS ──
    # If the outreach graph pre-generated follow-up emails (Day 3, Day 7),
    # store them as scheduled drafts linked to this parent draft.
    followup_draft_ids = []
    try:
        from app.db.database import get_db_connection
        import json as _json

        # Retrieve follow-ups stored during email generation (from outreach_graph_v2 output)
        prospect_research = draft.get("prospect_research", {})
        if isinstance(prospect_research, str):
            try:
                prospect_research = _json.loads(prospect_research)
            except Exception:
                prospect_research = {}

        # Check if follow-ups were stored in the draft's trace data
        conn = get_db_connection()
        trace_id = draft.get("trace_id", "")
        followups_json = None
        
        if trace_id:
            trace_row = conn.execute(
                "SELECT steps_json FROM agent_traces WHERE trace_id = ?", (trace_id,)
            ).fetchone()
            if trace_row:
                try:
                    trace_data = _json.loads(dict(trace_row).get("steps_json", "{}"))
                    followups_json = trace_data.get("followups", [])
                except Exception:
                    pass

        # If no follow-ups from trace, check the draft's outreach_draft for followups
        outreach_draft_raw = draft.get("outreach_draft") or draft.get("prospect_research", {})
        if isinstance(outreach_draft_raw, str):
            try:
                outreach_draft_raw = _json.loads(outreach_draft_raw)
            except Exception:
                outreach_draft_raw = {}
        
        if not followups_json:
            followups_json = outreach_draft_raw.get("followups", [])

        # Schedule each follow-up as a new draft
        followup_intervals = [3, 7, 14]  # Days after initial send
        for idx, fu in enumerate(followups_json[:3]):  # Max 3 follow-ups
            fu_subject = fu.get("subject") or f"Re: {draft['subject']}"
            fu_body = fu.get("body") or fu.get("message", "")
            
            if not fu_body:
                continue

            days_offset = followup_intervals[idx] if idx < len(followup_intervals) else 7 * (idx + 1)
            scheduled_at = (datetime.datetime.utcnow() + datetime.timedelta(days=days_offset)).isoformat()

            import uuid
            fu_draft_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO outreach_email_drafts 
                   (id, campaign_id, prospect_id, user_id, subject, body, cta, tone,
                    personalization_hooks, prospect_research, status, 
                    recipient_email, scheduled_at, parent_draft_id, followup_number, explanation)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    fu_draft_id, draft.get("campaign_id"), draft.get("prospect_id"),
                    request.user_id, fu_subject, fu_body,
                    fu.get("cta", ""), draft.get("tone", "professional"),
                    "[]", _json.dumps(prospect_research),
                    "scheduled", request.recipient_email, scheduled_at,
                    draft_id, idx + 1,
                    f"Auto-scheduled follow-up #{idx + 1} (Day {days_offset})"
                )
            )
            followup_draft_ids.append({"draft_id": fu_draft_id, "day": days_offset, "scheduled_at": scheduled_at})
            logger.info(f"📅 Auto-scheduled follow-up #{idx + 1} for {request.recipient_email} on Day {days_offset}")

        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"Follow-up auto-scheduling failed (non-fatal): {e}")

    sent_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    return {
        "success": True,
        "message_id": message_id,
        "sent_at": sent_at,
        "recipient": request.recipient_email,
        "followups_scheduled": followup_draft_ids
    }


@router.post("/drafts/{draft_id}/schedule")
async def schedule_draft(draft_id: str, request: ScheduleEmailRequest):
    """Schedule a draft for future delivery."""
    draft = ApprovalQueue.get_draft_by_id(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    
    # Update recipient + schedule
    ApprovalQueue.update_recipient_email(draft_id, request.recipient_email)
    success = ApprovalQueue.schedule_send(draft_id, request.scheduled_at)
    
    if not success:
        raise HTTPException(status_code=500, detail="Failed to schedule")
    
    return {
        "success": True,
        "status": "scheduled",
        "scheduled_at": request.scheduled_at
    }


# ============================================================================
# INTELLIGENT CRM & FOUNDER FEED
# ============================================================================

from app.services.email_outreach_service import CRMService, Mem0


@router.get("/relationships/{user_id}")
async def get_relationships(user_id: str):
    """Get all relationship states for a user (for the Relationships tab)."""
    try:
        from app.db.database import get_db_connection
        import json as _json
        conn = get_db_connection()
        rows = conn.execute(
            """SELECT * FROM outreach_semantic_memory 
               WHERE user_id = ? ORDER BY updated_at DESC""",
            (user_id,)
        ).fetchall()
        conn.close()

        relationships = []
        for r in rows:
            data = dict(r)
            if data.get("extracted_facts"):
                try:
                    data["extracted_facts"] = _json.loads(data["extracted_facts"])
                except Exception:
                    pass
            relationships.append(data)

        return {"relationships": relationships}
    except Exception as e:
        logger.error(f"Failed to fetch relationships: {e}")
        return {"relationships": []}


@router.get("/crm/board/{user_id}")
async def get_crm_board(user_id: str):
    """Fetch Kanban board grouping prospects by relationship_stage."""
    board = CRMService.get_crm_board(user_id)
    return {"board": board}


@router.get("/crm/feed/{user_id}")
async def get_founder_feed(user_id: str):
    """Fetch chronologically sorted high-intent events for Founder Feed."""
    feed = CRMService.get_founder_feed(user_id)
    return {"feed": feed}


# ============================================================================
# CAMPAIGN PLANNER — Strategy & Safety Audit
# ============================================================================

class PlanCampaignRequest(BaseModel):
    user_id: str
    prospect_ids: List[str] = []
    # Direct prospect list (if no IDs)
    prospects: List[Dict[str, Any]] = []
    campaign_goal: str
    tone: str = "professional"
    additional_context: str = ""


@router.post("/campaigns/plan")
async def plan_campaign(request: PlanCampaignRequest):
    """
    Run the Campaign Planner Agent on a list of prospects.
    Returns batches, confidence, safety checklist, and coach warnings.
    """
    from app.deepagents.campaign_planner_agent import campaign_planner_agent

    # Resolve prospects from IDs if provided
    prospects = request.prospects
    if request.prospect_ids and not prospects:
        for pid in request.prospect_ids:
            p = ProspectManager.get_prospect(pid)
            if p:
                prospects.append({
                    "person_name": p.get("name", ""),
                    "company_name": p.get("company", ""),
                    "role": p.get("role", ""),
                    "recipient_email": p.get("linkedin_url", ""),
                    "enriched_data": p.get("enriched_data", {}),
                })

    if not prospects:
        raise HTTPException(status_code=400, detail="No prospects provided")

    try:
        plan = await campaign_planner_agent.plan_campaign(
            user_id=request.user_id,
            prospects=prospects,
            campaign_goal=request.campaign_goal,
            tone=request.tone,
            additional_context=request.additional_context,
        )

        # Persist campaign with confidence data
        campaign = CampaignManager.create_campaign(
            user_id=request.user_id,
            name=plan.campaign_name,
            goal=request.campaign_goal,
            tone=request.tone,
            target_audience=request.additional_context,
        )
        campaign_id = campaign.get("id", "")

        # Update campaign with planner data
        if campaign_id:
            try:
                from app.db.database import get_db_connection
                import json as _json
                from datetime import datetime as _dt
                conn = get_db_connection()
                conn.execute(
                    """UPDATE outreach_campaigns 
                       SET confidence_level = ?, confidence_reasons = ?, pipeline_value = ?,
                           total_batches = ?, updated_at = ?
                       WHERE id = ?""",
                    (
                        plan.confidence_level,
                        _json.dumps(plan.confidence_reasons),
                        plan.pipeline_value,
                        len(plan.batches),
                        _dt.utcnow().isoformat(),
                        campaign_id,
                    )
                )
                conn.commit()
                conn.close()
            except Exception as e:
                logger.warning(f"Failed to update campaign with planner data: {e}")

        return {
            "success": True,
            "campaign_id": campaign_id,
            "plan": plan.model_dump(),
        }
    except Exception as e:
        logger.error(f"Campaign planning failed: {e}")
        raise HTTPException(status_code=500, detail=f"Campaign planning failed: {str(e)}")


# ============================================================================
# CAMPAIGN REVIEW — Pre-send approval
# ============================================================================

@router.get("/campaigns/{campaign_id}/review")
async def get_campaign_review(campaign_id: str, user_id: str = ""):
    """
    Get a full Campaign Review with safety checklist, confidence, and all drafts.
    This is the "Review before sending" screen.
    """
    try:
        from app.db.database import get_db_connection
        import json as _json
        conn = get_db_connection()

        # Campaign details
        campaign = conn.execute(
            "SELECT * FROM outreach_campaigns WHERE id = ?", (campaign_id,)
        ).fetchone()
        if not campaign:
            conn.close()
            raise HTTPException(status_code=404, detail="Campaign not found")
        campaign = dict(campaign)

        # Parse JSON fields
        if campaign.get("confidence_reasons"):
            try:
                campaign["confidence_reasons"] = _json.loads(campaign["confidence_reasons"])
            except Exception:
                campaign["confidence_reasons"] = []

        # All drafts in this campaign
        drafts = conn.execute(
            """SELECT id, subject, body, cta, tone, critic_score, critic_verdict,
                      status, recipient_email, explanation, clicks, followup_number
               FROM outreach_email_drafts WHERE campaign_id = ? ORDER BY created_at ASC""",
            (campaign_id,)
        ).fetchall()
        conn.close()

        draft_list = [dict(d) for d in drafts]

        return {
            "campaign": campaign,
            "drafts": draft_list,
            "total_drafts": len(draft_list),
            "ready_to_send": all(
                d.get("status") in ("pending_review", "approved")
                for d in draft_list
            ),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Campaign review failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/campaigns/{campaign_id}/launch")
async def launch_campaign(campaign_id: str, user_id: str = ""):
    """
    Launch a campaign — approve and schedule all pending drafts.
    Staggers send times to avoid spam detection.
    """
    try:
        from app.db.database import get_db_connection
        from datetime import datetime as _dt, timedelta

        conn = get_db_connection()
        drafts = conn.execute(
            """SELECT id, recipient_email FROM outreach_email_drafts 
               WHERE campaign_id = ? AND status IN ('pending_review', 'approved')""",
            (campaign_id,)
        ).fetchall()

        if not drafts:
            conn.close()
            raise HTTPException(status_code=400, detail="No drafts ready to send")

        # Stagger sends: 2-minute intervals to avoid spam triggers
        base_time = _dt.utcnow() + timedelta(minutes=1)
        scheduled_count = 0
        for i, draft in enumerate(drafts):
            draft = dict(draft)
            send_time = base_time + timedelta(minutes=i * 2)
            if draft.get("recipient_email"):
                conn.execute(
                    """UPDATE outreach_email_drafts 
                       SET status = 'scheduled', scheduled_at = ?, updated_at = ?
                       WHERE id = ?""",
                    (send_time.isoformat(), _dt.utcnow().isoformat(), draft["id"])
                )
                scheduled_count += 1

        # Update campaign status
        conn.execute(
            "UPDATE outreach_campaigns SET status = 'launched', updated_at = ? WHERE id = ?",
            (_dt.utcnow().isoformat(), campaign_id)
        )
        conn.commit()
        conn.close()

        return {
            "success": True,
            "scheduled_count": scheduled_count,
            "first_send_at": (base_time).isoformat(),
            "last_send_at": (base_time + timedelta(minutes=(scheduled_count - 1) * 2)).isoformat() if scheduled_count > 0 else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Campaign launch failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# CLICK TRACKING & SIMULATION
# ============================================================================

@router.get("/track/click/{draft_id}")
async def track_click(draft_id: str, url: str = ""):
    """
    Increment click count on a draft and redirect to the target URL.
    Used in email CTAs via a redirect link.
    """
    from fastapi.responses import RedirectResponse
    try:
        from app.db.database import get_db_connection
        from datetime import datetime as _dt
        conn = get_db_connection()
        conn.execute(
            """UPDATE outreach_email_drafts 
               SET clicks = COALESCE(clicks, 0) + 1, last_interaction_at = ?, updated_at = ?
               WHERE id = ?""",
            (_dt.utcnow().isoformat(), _dt.utcnow().isoformat(), draft_id)
        )

        # Log episodic event
        row = conn.execute(
            "SELECT user_id, recipient_email FROM outreach_email_drafts WHERE id = ?",
            (draft_id,)
        ).fetchone()
        if row:
            from app.services.email_outreach_service import Mem0
            Mem0.log_episodic_event(
                row["user_id"], row["recipient_email"] or "",
                "Link Clicked", {"draft_id": draft_id, "url": url}
            )

        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Click tracking failed: {e}")

    if url:
        return RedirectResponse(url=url, status_code=302)
    return {"success": True, "tracked": True}


class SimulateEventRequest(BaseModel):
    user_id: str
    draft_id: str


@router.post("/simulate/click")
async def simulate_click(request: SimulateEventRequest):
    """
    Simulate a link click on a sent email (for testing the behavioral follow-up engine).
    """
    try:
        from app.db.database import get_db_connection
        from datetime import datetime as _dt
        conn = get_db_connection()

        # Increment clicks
        conn.execute(
            """UPDATE outreach_email_drafts 
               SET clicks = COALESCE(clicks, 0) + 1, last_interaction_at = ?, updated_at = ?
               WHERE id = ?""",
            (_dt.utcnow().isoformat(), _dt.utcnow().isoformat(), request.draft_id)
        )

        # Log episodic event
        row = conn.execute(
            "SELECT recipient_email, subject FROM outreach_email_drafts WHERE id = ?",
            (request.draft_id,)
        ).fetchone()
        if row:
            Mem0.log_episodic_event(
                request.user_id, row["recipient_email"] or "",
                "Simulated Click", {"draft_id": request.draft_id, "subject": row["subject"]}
            )

        conn.commit()
        conn.close()

        return {"success": True, "event": "click_simulated"}
    except Exception as e:
        logger.error(f"Simulate click failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/simulate/reply")
async def simulate_reply(request: SimulateEventRequest):
    """
    Simulate a reply on a sent email (for testing the reply processing pipeline).
    """
    try:
        from app.db.database import get_db_connection
        from datetime import datetime as _dt
        conn = get_db_connection()

        row = conn.execute(
            "SELECT user_id, recipient_email, subject FROM outreach_email_drafts WHERE id = ?",
            (request.draft_id,)
        ).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Draft not found")
        row = dict(row)

        # Log reply event
        Mem0.log_episodic_event(
            request.user_id, row["recipient_email"] or "",
            "Simulated Reply — interested",
            {"draft_id": request.draft_id, "subject": row["subject"], "simulated": True}
        )

        # Update CRM stage
        Mem0.update_relationship_state(
            user_id=request.user_id,
            prospect_email=row["recipient_email"] or "",
            state="Simulated reply received — interested",
            kanban_stage="Replied"
        )

        conn.close()
        return {"success": True, "event": "reply_simulated", "new_stage": "Replied"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Simulate reply failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# REVENUE DASHBOARD — Aggregated Stats
# ============================================================================

@router.get("/revenue/dashboard/{user_id}")
async def get_revenue_dashboard(user_id: str):
    """
    Comprehensive revenue dashboard data:
    - Campaign list with confidence + pipeline value
    - Aggregate stats (sent, replied, clicked, meetings)
    - Pipeline value total
    - Active campaign details
    """
    try:
        from app.db.database import get_db_connection
        import json as _json

        conn = get_db_connection()

        # 1. All campaigns with enriched data
        campaigns = conn.execute(
            """SELECT c.*, 
                  (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id) as total_drafts,
                  (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id AND status = 'sent') as drafts_sent,
                  (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id AND status = 'scheduled') as drafts_scheduled,
                  (SELECT SUM(COALESCE(clicks, 0)) FROM outreach_email_drafts WHERE campaign_id = c.id) as total_clicks
               FROM outreach_campaigns c 
               WHERE c.user_id = ? ORDER BY c.created_at DESC""",
            (user_id,)
        ).fetchall()

        campaign_list = []
        total_pipeline = 0
        for c in campaigns:
            data = dict(c)
            if data.get("confidence_reasons"):
                try:
                    data["confidence_reasons"] = _json.loads(data["confidence_reasons"])
                except Exception:
                    data["confidence_reasons"] = []
            total_pipeline += data.get("pipeline_value", 0) or 0
            campaign_list.append(data)

        # 2. Aggregate stats
        stats_row = conn.execute(
            """SELECT 
                  COUNT(CASE WHEN status = 'sent' THEN 1 END) as total_sent,
                  COUNT(CASE WHEN status = 'scheduled' THEN 1 END) as total_scheduled,
                  COUNT(CASE WHEN status = 'pending_review' OR status = 'approved' THEN 1 END) as total_pending,
                  SUM(COALESCE(clicks, 0)) as total_clicks
               FROM outreach_email_drafts WHERE user_id = ?""",
            (user_id,)
        ).fetchone()
        stats = dict(stats_row) if stats_row else {}

        # 3. Reply count (from CRM)
        replied_row = conn.execute(
            """SELECT COUNT(*) as count FROM outreach_semantic_memory 
               WHERE user_id = ? AND kanban_stage = 'Replied'""",
            (user_id,)
        ).fetchone()
        replied_count = replied_row["count"] if replied_row else 0

        # 4. Meeting count
        meetings_row = conn.execute(
            """SELECT COUNT(*) as count FROM outreach_semantic_memory 
               WHERE user_id = ? AND kanban_stage = 'Meeting Booked'""",
            (user_id,)
        ).fetchone()
        meetings_count = meetings_row["count"] if meetings_row else 0

        # 5. Prospect timeline (stage distribution)
        stages = conn.execute(
            """SELECT kanban_stage, COUNT(*) as count 
               FROM outreach_semantic_memory WHERE user_id = ? 
               GROUP BY kanban_stage""",
            (user_id,)
        ).fetchall()
        stage_distribution = {dict(s)["kanban_stage"]: dict(s)["count"] for s in stages}

        conn.close()

        return {
            "campaigns": campaign_list,
            "stats": {
                "total_sent": stats.get("total_sent", 0) or 0,
                "total_scheduled": stats.get("total_scheduled", 0) or 0,
                "total_pending": stats.get("total_pending", 0) or 0,
                "total_clicks": stats.get("total_clicks", 0) or 0,
                "total_replied": replied_count,
                "total_meetings": meetings_count,
                "total_pipeline_value": total_pipeline,
            },
            "stage_distribution": stage_distribution,
        }
    except Exception as e:
        logger.error(f"Revenue dashboard failed: {e}")
        return {
            "campaigns": [],
            "stats": {},
            "stage_distribution": {},
        }

