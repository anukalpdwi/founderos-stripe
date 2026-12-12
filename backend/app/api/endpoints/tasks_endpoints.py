"""
Tasks API Endpoints — Phase 3 Persistent Execution Engine & SSE Streaming.

Provides endpoints for:
- Task submission & background dispatch
- Full task inspection & status recovery
- Server-Sent Events (SSE) progress streaming with reconnect support
- In-flight cancellation
- Deliverable editing & ATXP approval execution
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.goal_parser import extract_target_from_goal
from app.core.intent_planner import IntentPlanner
from app.core.task_context import Capability
from app.core.task_manager import (
    PersistentTaskManager,
    TaskStatus,
    TaskEventType,
    task_manager,
)
from app.core.task_runner import mission_runner
from app.agents.protocols import ATXPLedger
from app.intelligence.outreach_validator import OutreachValidationGate
from app.services.email_sender import send_email

logger = logging.getLogger("founderos.tasks_api")

router = APIRouter()


# ============================================================================
# PYDANTIC REQUEST & RESPONSE MODELS
# ============================================================================

class SubmitTaskRequest(BaseModel):
    user_id: str = "default_founder"
    goal: str = Field(description="Natural language goal or objective")
    task_type: str = Field(default="outreach", description="outreach | research | marketing")
    company_name: Optional[str] = None
    person_name: Optional[str] = None
    role: Optional[str] = None
    recipient_email: Optional[str] = None
    tone: str = "professional"
    additional_context: str = ""
    idempotency_key: Optional[str] = None


class TaskResponse(BaseModel):
    id: str
    user_id: str
    goal: str
    task_type: str
    status: str
    is_degraded: bool
    progress: float
    current_step: str
    deliverable: Dict[str, Any]
    error_message: str
    cancellation_requested: bool
    retry_count: int
    idempotency_key: Optional[str] = None
    created_at: str
    updated_at: str
    completed_at: Optional[str] = None
    steps: List[Dict[str, Any]] = []


class CancelTaskResponse(BaseModel):
    task_id: str
    status: str
    message: str


class EditDeliverableRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None
    cta: Optional[str] = None
    recipient_email: Optional[str] = None
    channel: Optional[str] = None


class ReviseDeliverableRequest(BaseModel):
    instruction: str = Field(..., min_length=1, description="Contextual revision instruction for Jarvis")
    channel: Optional[str] = None


class ApproveTaskRequest(BaseModel):
    user_id: str
    idempotency_key: Optional[str] = None
    expected_action_hash: Optional[str] = None


class SuppressRecipientRequest(BaseModel):
    user_id: str = "default_founder"
    email: str
    reason: str = "Unsubscribe / Opt-out"


class ProcessDueFollowupsRequest(BaseModel):
    batch_size: int = 10
    worker_id: Optional[str] = None
    as_of: Optional[str] = None


class ApproveTaskResponse(BaseModel):
    task_id: str
    status: str
    atxp_transaction_id: str
    message: str
    execution_result: Optional[Dict[str, Any]] = None


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/submit", response_model=TaskResponse)
async def submit_task(request: SubmitTaskRequest):
    """
    Submit a goal for execution.
    Creates persistent task in DB, spawns decoupled background execution,
    and returns initial task status immediately.
    """
    try:
        # Resolve semantic plan before creating/dispatching task
        plan = IntentPlanner.plan_deterministic(request.goal)
        cap_to_task_type = {
            Capability.LEAD_DISCOVERY: "lead_discovery",
            Capability.RESEARCH: "research",
            Capability.FUNDRAISING: "research",
            Capability.OUTREACH: "outreach",
        }
        resolved_type = cap_to_task_type.get(plan.capability, request.task_type or "outreach")
        # Respect explicit request.task_type only if caller supplied a valid non-default type AND plan agrees or is general
        if request.task_type in {"lead_discovery", "research"} and plan.capability == Capability.GENERAL:
            resolved_type = request.task_type

        # Create persistent task
        task = task_manager.create_task(
            user_id=request.user_id,
            goal=request.goal,
            task_type=resolved_type,
            idempotency_key=request.idempotency_key,
        )

        task_id = task["id"]

        # Parse company, person, and role from goal if not explicitly provided (never guess invalid tokens)
        extracted = extract_target_from_goal(request.goal, fallback_role=request.role or "Founder")
        company = request.company_name if request.company_name is not None else extracted.get("company_name", "")
        person = request.person_name if request.person_name is not None else extracted.get("person_name", "")
        role = request.role or extracted.get("role", "Founder")
        recipient = request.recipient_email if request.recipient_email is not None else extracted.get("recipient_email", "")

        intent_type = extracted.get("intent_type", "sales")

        payload = {
            "user_id": request.user_id,
            "capability": resolved_type,
            "company_name": company,
            "person_name": person,
            "role": role,
            "campaign_goal": request.goal,
            "intent_type": intent_type,
            "tone": request.tone,
            "additional_context": request.additional_context,
            "recipient_email": recipient,
        }

        # Spawn decoupled background worker routed by capability
        bg_coro = mission_runner.run_task(task_id, payload)
        bg_task = asyncio.create_task(bg_coro)
        task_manager.register_async_task(task_id, bg_task)

        return task_manager.get_task(task_id)
    except Exception as e:
        logger.error(f"Error submitting task: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{task_id}/revise", response_model=TaskResponse)
async def revise_deliverable(task_id: str, revise_req: ReviseDeliverableRequest):
    """
    Contextually revise an outreach deliverable using Jarvis + verified research,
    re-run the Quality Gate, append to version_history, and update the ATXP payload.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") in ("executing", "completed"):
        raise HTTPException(status_code=400, detail=f"Cannot revise task in state '{task.get('status')}'")

    deliverable = task.get("deliverable", {})
    target = deliverable.get("target", {})
    channel = (revise_req.channel or deliverable.get("channel") or "email").lower()
    email_draft = dict(deliverable.get("email_draft") or {})
    current_subject = email_draft.get("subject", "")
    current_body = (
        deliverable.get("channel_draft", {}).get("body")
        if channel != "email" and deliverable.get("channel_draft")
        else email_draft.get("body", "")
    )
    research_summary = deliverable.get("prospect_research", {}).get("company_summary", "")

    channel_rules = {
        "linkedin": "Write a concise LinkedIn connection note/DM under 280 characters. No subject line needed.",
        "x": "Write a punchy X/Twitter DM under 260 characters. No subject line needed.",
        "instagram": "Write a friendly, concise Instagram DM under 300 characters.",
        "contact_page": "Write a clear, concise website contact-form message under 100 words.",
        "email": "Write a crisp cold email under 110 words with a compelling subject line.",
    }.get(channel, "Write a concise, grounded outreach message.")

    prompt = (
        f"Revise this {channel} outreach draft for {target.get('person', 'the prospect')} at {target.get('company', 'their company')}.\n"
        f"Channel constraints: {channel_rules}\n"
        f"Verified research context: {research_summary}\n"
        f"Current Subject: {current_subject}\n"
        f"Current Body:\n{current_body}\n\n"
        f"Founder instruction: {revise_req.instruction}\n\n"
        f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}. "
        f"Never invent unverified facts or use placeholders like [First Name]."
    )

    new_subject = current_subject
    new_body = current_body
    try:
        from app.agents.jarvis import jarvis
        raw = await jarvis._call_ai(prompt)
        import re as _re
        m = _re.search(r"\{.*\}", raw, _re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            if parsed.get("subject"):
                new_subject = str(parsed["subject"]).strip()
            if parsed.get("body"):
                new_body = str(parsed["body"]).strip()
    except Exception as exc:
        logger.warning(f"AI revision fallback triggered for task {task_id}: {exc}")
        raise HTTPException(status_code=503, detail="AI revision temporarily unavailable. Please edit inline or retry.")

    deliverable["channel"] = channel
    email_draft["subject"] = new_subject
    if channel == "email":
        email_draft["body"] = new_body
    else:
        deliverable["channel_draft"] = {
            "channel": channel,
            "subject": new_subject,
            "body": new_body,
            "target_url": deliverable.get("channels", {}).get(channel, {}).get("value", ""),
        }
    deliverable["email_draft"] = email_draft
    deliverable["is_user_edited"] = True

    history = list(deliverable.get("version_history") or [])
    history.append({
        "version": len(history) + 1,
        "channel": channel,
        "subject": new_subject,
        "body": new_body,
        "source": "jarvis_revision",
        "instruction": revise_req.instruction,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    deliverable["version_history"] = history

    from app.intelligence.quality_gate import QualityGate
    qg_report = QualityGate.evaluate(
        prospect_research=deliverable.get("prospect_research", {}),
        draft_subject=new_subject,
        draft_body=new_body,
        followups=deliverable.get("followups", []),
    )
    deliverable["critique"] = qg_report.model_dump()
    if qg_report.verdict.value != "rejected" and qg_report.overall_score >= 5.0:
        deliverable["quality_blocked"] = False
        if deliverable.get("blocker") == "quality_gate_rejected":
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None

    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute("UPDATE persistent_tasks SET deliverable = ? WHERE id = ?", (json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    return task_manager.get_task(task_id)


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(task_id: str):
    """
    Retrieve current task details, step breakdown, and deliverable.
    Enables safe recovery after browser refresh.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
    return task


@router.get("/{task_id}/events")
async def stream_task_events(
    task_id: str,
    request: Request,
    last_event_id: Optional[str] = Query(None, alias="last_event_id"),
    header_last_id: Optional[str] = Header(None, alias="Last-Event-ID"),
):
    """
    Server-Sent Events (SSE) streaming endpoint.
    Streams real-time step progress and terminal state.
    Replays missed events if last_event_id is provided.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    effective_last_id = last_event_id or header_last_id

    async def event_generator():
        try:
            async for ev in task_manager.subscribe_events(task_id, effective_last_id):
                # Check client disconnect
                if await request.is_disconnected():
                    logger.info(f"Client disconnected from SSE stream {task_id}")
                    break

                ev_id = ev.get("id", "")
                ev_type = ev.get("event", "message")
                ev_data = json.dumps(ev.get("data", {}))
                yield f"id: {ev_id}\nevent: {ev_type}\ndata: {ev_data}\n\n"
        except asyncio.CancelledError:
            logger.info(f"SSE stream {task_id} generator cancelled.")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{task_id}/cancel", response_model=CancelTaskResponse)
async def cancel_task(task_id: str):
    """
    Cancel an in-flight task immediately.
    Halts active operations, invalidates pending approvals, and cancels scheduled follow-ups.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    success = task_manager.request_cancellation(task_id)
    if not success:
        return CancelTaskResponse(
            task_id=task_id,
            status=task["status"],
            message=f"Task cannot be cancelled in state '{task['status']}'",
        )

    # Invalidate pending ATXP transaction if any
    deliverable = task.get("deliverable", {})
    atxp_id = deliverable.get("atxp_transaction_id")
    if atxp_id:
        try:
            ATXPLedger.invalidate_approval(atxp_id, reason="Task cancelled by user")
        except Exception:
            pass

    # Cancel any scheduled follow-ups for this task
    try:
        from app.services.followup_scheduler import FollowupScheduler
        FollowupScheduler.cancel_followups_for_task(task_id, reason="Parent task cancelled")
    except Exception:
        pass

    return CancelTaskResponse(
        task_id=task_id,
        status=TaskStatus.CANCELLED.value,
        message="Task cancellation requested successfully. Follow-ups cancelled.",
    )



@router.post("/{task_id}/retry", response_model=TaskResponse)
async def retry_task(task_id: str):
    """
    Bounded retry: restart a failed or cancelled task cleanly.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task["retry_count"] >= 3:
        raise HTTPException(status_code=400, detail="Maximum retry limit (3) exceeded for this task.")

    # Reset task in DB
    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute("""
        UPDATE persistent_tasks
        SET status = 'queued', error_message = '', cancellation_requested = 0,
            retry_count = retry_count + 1, current_step = 'Retrying...'
        WHERE id = ?
    """, (task_id,))
    conn.commit()
    conn.close()

    # Re-dispatch runner
    target = task.get("deliverable", {}).get("target", {})
    payload = {
        "user_id": task["user_id"],
        "company_name": target.get("company", "Target Company"),
        "person_name": target.get("person", "Target Prospect"),
        "role": target.get("role", "Executive"),
        "campaign_goal": task["goal"],
        "tone": "professional",
        "additional_context": "",
        "recipient_email": target.get("recipient_email", ""),
    }
    bg_coro = mission_runner.run_outreach_task(task_id, payload)
    bg_task = asyncio.create_task(bg_coro)
    task_manager.register_async_task(task_id, bg_task)

    return task_manager.get_task(task_id)


@router.post("/{task_id}/revise", response_model=TaskResponse)
async def revise_deliverable(task_id: str, revise_req: ReviseDeliverableRequest):
    """
    Contextually revise an outreach deliverable using Jarvis + verified research,
    re-run the Quality Gate, append to version_history, and update the ATXP payload.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") in ("executing", "completed"):
        raise HTTPException(status_code=400, detail=f"Cannot revise task in state '{task.get('status')}'")

    deliverable = task.get("deliverable", {})
    target = deliverable.get("target", {})
    channel = (revise_req.channel or deliverable.get("channel") or "email").lower()
    email_draft = dict(deliverable.get("email_draft") or {})
    current_subject = email_draft.get("subject", "")
    current_body = (
        deliverable.get("channel_draft", {}).get("body")
        if channel != "email" and deliverable.get("channel_draft")
        else email_draft.get("body", "")
    )
    research_summary = deliverable.get("prospect_research", {}).get("company_summary", "")

    channel_rules = {
        "linkedin": "Write a concise LinkedIn connection note/DM under 280 characters. No subject line needed.",
        "x": "Write a punchy X/Twitter DM under 260 characters. No subject line needed.",
        "instagram": "Write a friendly, concise Instagram DM under 300 characters.",
        "contact_page": "Write a clear, concise website contact-form message under 100 words.",
        "email": "Write a crisp cold email under 110 words with a compelling subject line.",
    }.get(channel, "Write a concise, grounded outreach message.")

    prompt = (
        f"Revise this {channel} outreach draft for {target.get('person', 'the prospect')} at {target.get('company', 'their company')}.\n"
        f"Channel constraints: {channel_rules}\n"
        f"Verified research context: {research_summary}\n"
        f"Current Subject: {current_subject}\n"
        f"Current Body:\n{current_body}\n\n"
        f"Founder instruction: {revise_req.instruction}\n\n"
        f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}. "
        f"Never invent unverified facts or use placeholders like [First Name]."
    )

    new_subject = current_subject
    new_body = current_body
    try:
        from app.agents.jarvis import jarvis
        raw = await jarvis._call_ai(prompt)
        import re as _re
        m = _re.search(r"\{.*\}", raw, _re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            if parsed.get("subject"):
                new_subject = str(parsed["subject"]).strip()
            if parsed.get("body"):
                new_body = str(parsed["body"]).strip()
    except Exception as exc:
        logger.warning(f"AI revision fallback triggered for task {task_id}: {exc}")
        raise HTTPException(status_code=503, detail="AI revision temporarily unavailable. Please edit inline or retry.")

    deliverable["channel"] = channel
    email_draft["subject"] = new_subject
    if channel == "email":
        email_draft["body"] = new_body
    else:
        deliverable["channel_draft"] = {
            "channel": channel,
            "subject": new_subject,
            "body": new_body,
            "target_url": deliverable.get("channels", {}).get(channel, {}).get("value", ""),
        }
    deliverable["email_draft"] = email_draft
    deliverable["is_user_edited"] = True

    history = list(deliverable.get("version_history") or [])
    history.append({
        "version": len(history) + 1,
        "channel": channel,
        "subject": new_subject,
        "body": new_body,
        "source": "jarvis_revision",
        "instruction": revise_req.instruction,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    deliverable["version_history"] = history

    from app.intelligence.quality_gate import QualityGate
    qg_report = QualityGate.evaluate(
        prospect_research=deliverable.get("prospect_research", {}),
        draft_subject=new_subject,
        draft_body=new_body,
        followups=deliverable.get("followups", []),
    )
    deliverable["critique"] = qg_report.model_dump()
    if qg_report.verdict.value != "rejected" and qg_report.overall_score >= 5.0:
        deliverable["quality_blocked"] = False
        if deliverable.get("blocker") == "quality_gate_rejected":
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None

    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute("UPDATE persistent_tasks SET deliverable = ? WHERE id = ?", (json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    return task_manager.get_task(task_id)


@router.patch("/{task_id}/deliverable", response_model=TaskResponse)
async def edit_deliverable(task_id: str, edit_req: EditDeliverableRequest):
    """
    Edit deliverable (subject, body, cta, recipient_email) before approval.
    Updates the persisted deliverable and linked ATXP transaction payload.
    Invalidates any existing approval and requires re-approval.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.get("status") in ("executing", "completed"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot edit deliverable for task in state '{task.get('status')}'"
        )

    deliverable = task.get("deliverable", {})
    email_draft = deliverable.get("email_draft", {})

    if edit_req.subject is not None:
        email_draft["subject"] = edit_req.subject
    if edit_req.body is not None:
        email_draft["body"] = edit_req.body
    if edit_req.cta is not None:
        email_draft["cta"] = edit_req.cta

    if edit_req.recipient_email is not None:
        deliverable["recipient_email"] = edit_req.recipient_email
        target = deliverable.get("target", {})
        target["recipient_email"] = edit_req.recipient_email
        deliverable["target"] = target

        rec_val = OutreachValidationGate.validate_recipient_email(
            edit_req.recipient_email,
            company_name=target.get("company"),
            person_name=target.get("person")
        )
        if rec_val.is_valid:
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None
            deliverable["missing_fields"] = []
            deliverable["contact_discovery"] = {
                "discovered_email": edit_req.recipient_email,
                "target_person": target.get("person", ""),
                "target_company": target.get("company", ""),
                "source_url": "user_provided",
                "discovery_method": "manual_input",
                "verification_status": "manually_supplied",
                "confidence_score": 0.80,
                "is_usable": True,
                "details": "Manually supplied by founder via deliverable edit. Mailbox unverified.",
                "discovered_at": datetime.now(timezone.utc).isoformat(),
            }

    deliverable["email_draft"] = email_draft
    deliverable["is_user_edited"] = True
    if edit_req.channel is not None:
        deliverable["channel"] = edit_req.channel
        if edit_req.channel != "email":
            ch_draft = deliverable.get("channel_draft", {})
            ch_draft["channel"] = edit_req.channel
            ch_draft["body"] = email_draft.get("body", "")
            ch_draft["target_url"] = deliverable.get("channels", {}).get(edit_req.channel, {}).get("value", "")
            deliverable["channel_draft"] = ch_draft

    # Append to version history
    history = list(deliverable.get("version_history") or [])
    history.append({
        "version": len(history) + 1,
        "channel": deliverable.get("channel", "email"),
        "subject": email_draft.get("subject", ""),
        "body": email_draft.get("body", ""),
        "source": "user_edit",
        "instruction": "Manual edit by founder",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    deliverable["version_history"] = history

    # Re-evaluate Quality Gate on edited copy
    from app.intelligence.quality_gate import QualityGate
    qg_report = QualityGate.evaluate(
        prospect_research=deliverable.get("prospect_research", {}),
        draft_subject=email_draft.get("subject", ""),
        draft_body=email_draft.get("body", ""),
        followups=deliverable.get("followups", []),
    )
    deliverable["critique"] = qg_report.model_dump()
    if qg_report.verdict.value != "rejected" and qg_report.overall_score >= 5.0:
        deliverable["quality_blocked"] = False
        if deliverable.get("blocker") == "quality_gate_rejected":
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None

    # Recompute action hash
    target = deliverable.get("target", {})
    effective_recipient = (deliverable.get("recipient_email") or target.get("recipient_email") or "").strip()
    effective_subject = email_draft.get("subject", "")
    effective_body = email_draft.get("body", "")
    sender_account = deliverable.get("sender_account", "")

    from app.agents.protocols import compute_action_hash, ATXPLedger
    action_hash = compute_action_hash(effective_recipient, effective_subject, effective_body, sender_account)
    deliverable["action_hash"] = action_hash

    # Update ATXP transaction payload and invalidate approval if one was already granted
    atxp_id = deliverable.get("atxp_transaction_id")
    if atxp_id:
        txn = ATXPLedger.get_transaction(atxp_id)
        if txn:
            if txn.get("status") == "approved":
                ATXPLedger.invalidate_approval(atxp_id, reason="Deliverable edited after approval")
                deliverable["approval_invalidated"] = True

            payload = txn.get("payload", {})
            if edit_req.subject is not None:
                payload["subject"] = effective_subject
            if edit_req.body is not None:
                payload["body"] = effective_body
            if edit_req.recipient_email is not None:
                payload["to"] = effective_recipient
                txn["description"] = f"Send email (manually supplied, review required) to {target.get('person', '')} ({target.get('company', '')}) — \"{effective_subject}\""

            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                "UPDATE atxp_transactions SET payload = ?, action_hash = ?, description = ? WHERE id = ?",
                (json.dumps(payload), action_hash, txn.get("description", ""), atxp_id)
            )
            conn.commit()
            conn.close()

    # Persist updated deliverable
    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute(
        "UPDATE persistent_tasks SET deliverable = ? WHERE id = ?",
        (json.dumps(deliverable), task_id)
    )
    conn.commit()
    conn.close()

    return task_manager.get_task(task_id)


@router.post("/{task_id}/revise", response_model=TaskResponse)
async def revise_deliverable(task_id: str, revise_req: ReviseDeliverableRequest):
    """
    Contextually revise an outreach deliverable using Jarvis + verified research,
    re-run the Quality Gate, append to version_history, and update the ATXP payload.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") in ("executing", "completed"):
        raise HTTPException(status_code=400, detail=f"Cannot revise task in state '{task.get('status')}'")

    deliverable = task.get("deliverable", {})
    target = deliverable.get("target", {})
    channel = (revise_req.channel or deliverable.get("channel") or "email").lower()
    email_draft = dict(deliverable.get("email_draft") or {})
    current_subject = email_draft.get("subject", "")
    current_body = (
        deliverable.get("channel_draft", {}).get("body")
        if channel != "email" and deliverable.get("channel_draft")
        else email_draft.get("body", "")
    )
    research_summary = deliverable.get("prospect_research", {}).get("company_summary", "")

    channel_rules = {
        "linkedin": "Write a concise LinkedIn connection note/DM under 280 characters. No subject line needed.",
        "x": "Write a punchy X/Twitter DM under 260 characters. No subject line needed.",
        "instagram": "Write a friendly, concise Instagram DM under 300 characters.",
        "contact_page": "Write a clear, concise website contact-form message under 100 words.",
        "email": "Write a crisp cold email under 110 words with a compelling subject line.",
    }.get(channel, "Write a concise, grounded outreach message.")

    prompt = (
        f"Revise this {channel} outreach draft for {target.get('person', 'the prospect')} at {target.get('company', 'their company')}.\n"
        f"Channel constraints: {channel_rules}\n"
        f"Verified research context: {research_summary}\n"
        f"Current Subject: {current_subject}\n"
        f"Current Body:\n{current_body}\n\n"
        f"Founder instruction: {revise_req.instruction}\n\n"
        f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}. "
        f"Never invent unverified facts or use placeholders like [First Name]."
    )

    new_subject = current_subject
    new_body = current_body
    try:
        from app.agents.jarvis import jarvis
        raw = await jarvis._call_ai(prompt)
        import re as _re
        m = _re.search(r"\{.*\}", raw, _re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            if parsed.get("subject"):
                new_subject = str(parsed["subject"]).strip()
            if parsed.get("body"):
                new_body = str(parsed["body"]).strip()
    except Exception as exc:
        logger.warning(f"AI revision fallback triggered for task {task_id}: {exc}")
        raise HTTPException(status_code=503, detail="AI revision temporarily unavailable. Please edit inline or retry.")

    deliverable["channel"] = channel
    email_draft["subject"] = new_subject
    if channel == "email":
        email_draft["body"] = new_body
    else:
        deliverable["channel_draft"] = {
            "channel": channel,
            "subject": new_subject,
            "body": new_body,
            "target_url": deliverable.get("channels", {}).get(channel, {}).get("value", ""),
        }
    deliverable["email_draft"] = email_draft
    deliverable["is_user_edited"] = True

    history = list(deliverable.get("version_history") or [])
    history.append({
        "version": len(history) + 1,
        "channel": channel,
        "subject": new_subject,
        "body": new_body,
        "source": "jarvis_revision",
        "instruction": revise_req.instruction,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    deliverable["version_history"] = history

    from app.intelligence.quality_gate import QualityGate
    qg_report = QualityGate.evaluate(
        prospect_research=deliverable.get("prospect_research", {}),
        draft_subject=new_subject,
        draft_body=new_body,
        followups=deliverable.get("followups", []),
    )
    deliverable["critique"] = qg_report.model_dump()
    if qg_report.verdict.value != "rejected" and qg_report.overall_score >= 5.0:
        deliverable["quality_blocked"] = False
        if deliverable.get("blocker") == "quality_gate_rejected":
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None

    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute("UPDATE persistent_tasks SET deliverable = ? WHERE id = ?", (json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    return task_manager.get_task(task_id)


@router.post("/{task_id}/discover-contact", response_model=TaskResponse)
async def discover_contact_for_task(task_id: str):
    """
    Intelligent contact discovery for a task.
    Runs multi-strategy bounded discovery across research corpus, company domains, and verified sources.
    Unblocks the deliverable only after deterministic checks pass.
    Guards against duplicate tasks and repeated discovery loops.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.get("status") == "completed":
        return task

    deliverable = task.get("deliverable", {})
    target = deliverable.get("target", {})
    existing_email = deliverable.get("recipient_email") or target.get("recipient_email")

    # If already unblocked with a verified recipient, avoid redundant repeated loops
    if existing_email and not deliverable.get("is_blocked"):
        return task

    company_name = target.get("company", "")
    person_name = target.get("person", "")
    role = target.get("role", "")
    research_data = deliverable.get("prospect_research", {})

    from app.intelligence.contact_discovery import ContactDiscoveryEngine
    from app.intelligence.outreach_validator import OutreachValidationGate

    disc_res = await ContactDiscoveryEngine.discover_omnichannel(
        person_name=person_name,
        company_name=company_name,
        role=role,
        research_data=research_data,
        explicit_email=existing_email or "",
    )
    deliverable["contact_discovery"] = disc_res.model_dump()
    deliverable["channels"] = disc_res.channels
    deliverable["recommended_channel"] = disc_res.recommended_channel
    deliverable["unavailable_reasons"] = disc_res.unavailable_reasons

    if disc_res.is_usable and disc_res.discovered_email:
        # Validate deterministically
        val = OutreachValidationGate.validate_recipient_email(
            disc_res.discovered_email,
            company_name=company_name,
            person_name=person_name,
        )
        if val.is_valid:
            deliverable["recipient_email"] = disc_res.discovered_email
            target["recipient_email"] = disc_res.discovered_email
            deliverable["target"] = target
            deliverable["channel"] = "email"
            deliverable["email_missing"] = False
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None
            deliverable["missing_fields"] = []

            # Synchronize linked ATXP transaction payload
            atxp_id = deliverable.get("atxp_transaction_id")
            if atxp_id:
                txn = ATXPLedger.get_transaction(atxp_id)
                if txn:
                    txn["payload"]["to"] = disc_res.discovered_email
                    txn["description"] = f"Send email to {person_name} ({company_name}) — \"{deliverable.get('email_draft', {}).get('subject', '')}\""
    elif disc_res.recommended_channel in {"linkedin", "x", "instagram", "contact_page"}:
        rec_ch = disc_res.recommended_channel
        deliverable["channel"] = rec_ch
        deliverable["email_missing"] = True
        deliverable["is_blocked"] = False
        deliverable["blocker"] = "email_unavailable_alternative_ready"
        deliverable["blocker_reason"] = (
            f"No verified email found for {person_name}. Recommended channel: {rec_ch.upper()} "
            f"({disc_res.channels.get(rec_ch, {}).get('value', '')})."
        )
    else:
        deliverable["is_blocked"] = True
        deliverable["blocker"] = "missing_recipient"
        deliverable["blocker_reason"] = (
            f"No verified email or social/contact channel found for {person_name} at {company_name}. "
            f"Please enter an email address manually via Add Email."
        )

    # Persist updated deliverable
    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute(
        "UPDATE persistent_tasks SET deliverable = ? WHERE id = ?",
        (json.dumps(deliverable), task_id)
    )
    conn.commit()
    conn.close()

    task_manager.record_event(task_id, TaskEventType.STEP_COMPLETED, {
        "step_name": "Intelligent Contact Discovery",
        "output_summary": f"Discovery status: {disc_res.verification_status} ({disc_res.discovered_email or 'not found'})",
        "contact_discovery": disc_res.model_dump(),
    })

    return task_manager.get_task(task_id)


@router.post("/{task_id}/revise", response_model=TaskResponse)
async def revise_deliverable(task_id: str, revise_req: ReviseDeliverableRequest):
    """
    Contextually revise an outreach deliverable using Jarvis + verified research,
    re-run the Quality Gate, append to version_history, and update the ATXP payload.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") in ("executing", "completed"):
        raise HTTPException(status_code=400, detail=f"Cannot revise task in state '{task.get('status')}'")

    deliverable = task.get("deliverable", {})
    target = deliverable.get("target", {})
    channel = (revise_req.channel or deliverable.get("channel") or "email").lower()
    email_draft = dict(deliverable.get("email_draft") or {})
    current_subject = email_draft.get("subject", "")
    current_body = (
        deliverable.get("channel_draft", {}).get("body")
        if channel != "email" and deliverable.get("channel_draft")
        else email_draft.get("body", "")
    )
    research_summary = deliverable.get("prospect_research", {}).get("company_summary", "")

    channel_rules = {
        "linkedin": "Write a concise LinkedIn connection note/DM under 280 characters. No subject line needed.",
        "x": "Write a punchy X/Twitter DM under 260 characters. No subject line needed.",
        "instagram": "Write a friendly, concise Instagram DM under 300 characters.",
        "contact_page": "Write a clear, concise website contact-form message under 100 words.",
        "email": "Write a crisp cold email under 110 words with a compelling subject line.",
    }.get(channel, "Write a concise, grounded outreach message.")

    prompt = (
        f"Revise this {channel} outreach draft for {target.get('person', 'the prospect')} at {target.get('company', 'their company')}.\n"
        f"Channel constraints: {channel_rules}\n"
        f"Verified research context: {research_summary}\n"
        f"Current Subject: {current_subject}\n"
        f"Current Body:\n{current_body}\n\n"
        f"Founder instruction: {revise_req.instruction}\n\n"
        f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}. "
        f"Never invent unverified facts or use placeholders like [First Name]."
    )

    new_subject = current_subject
    new_body = current_body
    try:
        from app.agents.jarvis import jarvis
        raw = await jarvis._call_ai(prompt)
        import re as _re
        m = _re.search(r"\{.*\}", raw, _re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            if parsed.get("subject"):
                new_subject = str(parsed["subject"]).strip()
            if parsed.get("body"):
                new_body = str(parsed["body"]).strip()
    except Exception as exc:
        logger.warning(f"AI revision fallback triggered for task {task_id}: {exc}")
        raise HTTPException(status_code=503, detail="AI revision temporarily unavailable. Please edit inline or retry.")

    deliverable["channel"] = channel
    email_draft["subject"] = new_subject
    if channel == "email":
        email_draft["body"] = new_body
    else:
        deliverable["channel_draft"] = {
            "channel": channel,
            "subject": new_subject,
            "body": new_body,
            "target_url": deliverable.get("channels", {}).get(channel, {}).get("value", ""),
        }
    deliverable["email_draft"] = email_draft
    deliverable["is_user_edited"] = True

    history = list(deliverable.get("version_history") or [])
    history.append({
        "version": len(history) + 1,
        "channel": channel,
        "subject": new_subject,
        "body": new_body,
        "source": "jarvis_revision",
        "instruction": revise_req.instruction,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    deliverable["version_history"] = history

    from app.intelligence.quality_gate import QualityGate
    qg_report = QualityGate.evaluate(
        prospect_research=deliverable.get("prospect_research", {}),
        draft_subject=new_subject,
        draft_body=new_body,
        followups=deliverable.get("followups", []),
    )
    deliverable["critique"] = qg_report.model_dump()
    if qg_report.verdict.value != "rejected" and qg_report.overall_score >= 5.0:
        deliverable["quality_blocked"] = False
        if deliverable.get("blocker") == "quality_gate_rejected":
            deliverable["is_blocked"] = False
            deliverable["blocker"] = None
            deliverable["blocker_reason"] = None

    from app.db.database import get_db_connection
    conn = get_db_connection()
    conn.execute("UPDATE persistent_tasks SET deliverable = ? WHERE id = ?", (json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    return task_manager.get_task(task_id)


def _revert_task_status(task_id: str, status: str = "waiting_for_approval"):
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        conn.execute("UPDATE persistent_tasks SET status = ? WHERE id = ?", (status, task_id))
        conn.commit()
        conn.close()
    except Exception:
        pass


@router.post("/{task_id}/approve", response_model=ApproveTaskResponse)
async def approve_task(task_id: str, approve_req: ApproveTaskRequest):
    """
    Approve pending external action (e.g. Email send via ATXP).
    Guarantees at-most-once execution using atomic DB status locking,
    binds approval to exact action hash, verifies caller authorization,
    truthfully reports provider acceptance status, and schedules follow-ups.
    """
    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # 1. Authorization Gate: Backend independently enforces authorization
    if task.get("user_id") and approve_req.user_id and task.get("user_id") != approve_req.user_id:
        logger.warning(
            f"⛔ Unauthorized approve attempt on task {task_id}: "
            f"task owner={task.get('user_id')}, requester={approve_req.user_id}"
        )
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden: user '{approve_req.user_id}' is not authorized to approve this task"
        )

    # 2. Terminal state checks
    current_status = task.get("status")
    if current_status == "completed":
        deliverable = task.get("deliverable", {})
        atxp_id = deliverable.get("atxp_transaction_id") or ""
        txn = ATXPLedger.get_transaction(atxp_id) if atxp_id else None
        return ApproveTaskResponse(
            task_id=task_id,
            status="completed",
            atxp_transaction_id=atxp_id,
            message="Action was already approved and executed.",
            execution_result=txn.get("result", {}) if txn else deliverable.get("execution_result"),
        )
    elif current_status == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot approve a cancelled task")
    elif current_status == "failed":
        raise HTTPException(status_code=400, detail=f"Cannot approve a failed task: {task.get('error_message')}")

    # 2b. Quality Gate & Deliverable Type Enforcement
    deliverable_pre = task.get("deliverable", {})
    critique_pre = deliverable_pre.get("critique", {}) if isinstance(deliverable_pre, dict) else {}
    verdict_pre = str(critique_pre.get("verdict", "")).lower()
    if deliverable_pre.get("quality_blocked") or verdict_pre == "rejected":
        raise HTTPException(
            status_code=422,
            detail="Cannot approve a deliverable rejected by the Quality Gate. Edit or retry first."
        )
    if deliverable_pre.get("type") and deliverable_pre.get("type") != "email_outreach":
        raise HTTPException(
            status_code=422,
            detail=f"Deliverable type '{deliverable_pre.get('type')}' does not support email approval execution."
        )

    # 3. Atomic transition: waiting_for_approval -> executing
    # Prevents concurrent requests from both executing the external action
    from app.db.database import get_db_connection
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE persistent_tasks
        SET status = 'executing', current_step = 'Executing external action...'
        WHERE id = ? AND status = 'waiting_for_approval'
    """, (task_id,))
    transition_success = (cursor.rowcount > 0)
    conn.commit()
    conn.close()

    if not transition_success:
        # Check current state for truthful diagnostic
        refreshed = task_manager.get_task(task_id)
        if not refreshed:
            raise HTTPException(status_code=404, detail="Task not found")
        if refreshed.get("status") == "completed":
            atxp_id = refreshed.get("deliverable", {}).get("atxp_transaction_id", "")
            txn = ATXPLedger.get_transaction(atxp_id) if atxp_id else None
            return ApproveTaskResponse(
                task_id=task_id,
                status="completed",
                atxp_transaction_id=atxp_id,
                message="Action was already approved and executed.",
                execution_result=txn.get("result", {}) if txn else refreshed.get("deliverable", {}).get("execution_result"),
            )
        elif refreshed.get("status") == "executing":
            raise HTTPException(status_code=409, detail="Action is currently executing. Duplicate request rejected.")
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Task cannot be approved in state '{refreshed.get('status')}' (expected 'waiting_for_approval')"
            )

    deliverable = task.get("deliverable", {})
    atxp_id = deliverable.get("atxp_transaction_id")
    if not atxp_id:
        _revert_task_status(task_id, "waiting_for_approval")
        raise HTTPException(status_code=400, detail="No pending ATXP transaction found for this task.")

    txn = ATXPLedger.get_transaction(atxp_id)
    if not txn:
        _revert_task_status(task_id, "waiting_for_approval")
        raise HTTPException(status_code=404, detail="ATXP transaction not found.")

    # 4. Action Hash Binding Check
    to_email = (
        txn.get("payload", {}).get("to")
        or deliverable.get("recipient_email")
        or deliverable.get("target", {}).get("recipient_email")
        or ""
    ).strip()
    subject = (txn.get("payload", {}).get("subject") or deliverable.get("email_draft", {}).get("subject") or "").strip()
    body = (txn.get("payload", {}).get("body") or deliverable.get("email_draft", {}).get("body") or "").strip()
    sender_account = deliverable.get("sender_account", "")

    from app.agents.protocols import compute_action_hash
    current_action_hash = compute_action_hash(to_email, subject, body, sender_account)

    if approve_req.expected_action_hash and approve_req.expected_action_hash != current_action_hash:
        _revert_task_status(task_id, "waiting_for_approval")
        raise HTTPException(
            status_code=409,
            detail="Action content has changed since it was loaded. Approval rejected. Please refresh and review."
        )

    # 5. Deterministic Validation Gate Check (Channel-Aware)
    active_channel = (deliverable.get("channel") or "email").lower()
    if deliverable.get("is_blocked"):
        _revert_task_status(task_id, "waiting_for_approval")
        blocker_msg = deliverable.get("blocker_reason") or "Recipient contact is missing. Please provide a verified contact."
        raise HTTPException(
            status_code=400,
            detail=f"Cannot execute outreach: {blocker_msg}"
        )

    if active_channel != "email":
        # Non-email authorized channel (LinkedIn / X / Instagram / Contact Page)
        ch_info = deliverable.get("channels", {}).get(active_channel, {})
        target_url = ch_info.get("value") or txn.get("payload", {}).get("target_url", "")
        if not target_url:
            _revert_task_status(task_id, "waiting_for_approval")
            raise HTTPException(status_code=400, detail=f"No verified {active_channel} URL found for execution.")

        ATXPLedger.approve(atxp_id, approved_by=approve_req.user_id, action_hash=current_action_hash)
        exec_result = {
            "status": "ready_for_channel_dispatch",
            "channel": active_channel,
            "target_url": target_url,
            "message": f"Approved for {active_channel.title()} outreach. Open verified profile to send.",
        }
        ATXPLedger.execute(atxp_id, result=exec_result)
        deliverable["execution_result"] = exec_result
        task_manager.complete_task(task_id=task_id, deliverable=deliverable, is_degraded=False, requires_approval=False)
        return ApproveTaskResponse(
            task_id=task_id,
            status="completed",
            atxp_transaction_id=atxp_id,
            message=f"Approved {active_channel.title()} outreach. Ready with verified profile link.",
            execution_result=exec_result,
        )

    target_person = deliverable.get("target", {}).get("person") or ""
    target_company = deliverable.get("target", {}).get("company") or ""
    followups = deliverable.get("followups", [])

    val_res = OutreachValidationGate.validate_send_readiness(
        recipient_email=to_email,
        subject=subject,
        body=body,
        target_person=target_person,
        target_company=target_company,
        followups=followups,
        is_approved_by_user=True,
    )

    if not val_res.is_valid:
        error_summary = "; ".join(val_res.errors)
        logger.warning(f"🛑 ApproveTask: Validation Gate blocked task {task_id}: {error_summary}")
        _revert_task_status(task_id, "waiting_for_approval")
        raise HTTPException(
            status_code=400,
            detail=f"Outreach validation failed: {error_summary}"
        )

    # 6. Bind approval to the exact action in ATXPLedger
    ATXPLedger.approve(atxp_id, approved_by=approve_req.user_id, action_hash=current_action_hash)

    # Verify ledger state before proceeding
    fresh_txn = ATXPLedger.get_transaction(atxp_id)
    if not fresh_txn or fresh_txn.get("status") != "approved" or fresh_txn.get("approved_action_hash") != current_action_hash:
        _revert_task_status(task_id, "waiting_for_approval")
        raise HTTPException(status_code=400, detail="Approval binding verification failed.")

    # 7. Intelligent Spending Control pre-check & reservation
    from app.services.proof_to_pay import ProofToPayEngine
    p2p_reservation_id = None
    try:
        budget_check = ProofToPayEngine.estimate_and_reserve(
            user_id=approve_req.user_id,
            agent_name="EmailOutreachAgent",
            action_type="email_send",
            estimated_units=1,
            correlation_id=task_id,
            bypass_approval_threshold=True,  # User explicitly approved this task
        )
        if not budget_check.get("allowed"):
            _revert_task_status(task_id, "waiting_for_approval")
            raise HTTPException(status_code=402, detail=budget_check.get("reason", "Spending limit exceeded."))
        p2p_reservation_id = budget_check.get("reservation_id")
    except HTTPException:
        raise
    except Exception as p2p_err:
        logger.warning(f"Proof-to-Pay pre-check skipped: {p2p_err}")

    # 8. Execute email send through deterministic provider dispatch
    send_res = send_email(
        user_id=approve_req.user_id,
        to_email=to_email,
        subject=subject,
        body=body,
        correlation_id=task_id,
        atxp_txn_id=atxp_id,
    )

    # 8. Truthful execution outcomes
    is_uncertain = send_res.get("status") == "uncertain" or send_res.get("in_doubt")
    is_success = bool(send_res.get("success"))

    if is_uncertain:
        # Timeout / Uncertain outcome: Do NOT claim delivery or mark completed
        err_msg = send_res.get("error") or "Email provider timed out. Outcome is uncertain (in-doubt)."
        logger.error(f"⚠️ ApproveTask: Uncertain outcome for task {task_id}: {err_msg}")
        ATXPLedger.execute(atxp_id, error=err_msg, in_doubt=True)
        try:
            ProofToPayEngine.record_execution(
                user_id=approve_req.user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description=f"Send email to {to_email}: {subject}",
                success=False,
                authorized=True,
                evidence_reference="",
                idempotency_key=f"p2p_email_{atxp_id}",
                correlation_id=task_id,
                error_reason=err_msg,
                reservation_id=p2p_reservation_id,
            )
        except Exception as p2p_err:
            logger.warning(f"Proof-to-Pay record failed: {p2p_err}")

        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_tasks
            SET status = 'failed', error_message = ?, current_step = 'Provider timeout (outcome uncertain)'
            WHERE id = ?
        """, (f"Outcome uncertain: {err_msg}", task_id))
        conn.commit()
        conn.close()

        task_manager.record_event(task_id, TaskEventType.TASK_FAILED, {
            "task_id": task_id,
            "status": "failed",
            "in_doubt": True,
            "error_message": err_msg,
            "atxp_transaction_id": atxp_id,
        })

        raise HTTPException(
            status_code=504,
            detail=f"Email dispatch timed out: {err_msg}. Outcome is uncertain. Reconcile provider status before retrying."
        )

    if not is_success:
        # Provider rejected or failed
        err_msg = send_res.get("error") or "Email provider rejected message dispatch"
        logger.error(f"❌ ApproveTask: Dispatch failed for task {task_id}: {err_msg}")
        ATXPLedger.execute(atxp_id, error=err_msg, in_doubt=False)
        try:
            ProofToPayEngine.record_execution(
                user_id=approve_req.user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description=f"Send email to {to_email}: {subject}",
                success=False,
                authorized=True,
                evidence_reference="",
                idempotency_key=f"p2p_email_{atxp_id}",
                correlation_id=task_id,
                error_reason=err_msg,
                reservation_id=p2p_reservation_id,
            )
        except Exception as p2p_err:
            logger.warning(f"Proof-to-Pay record failed: {p2p_err}")

        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_tasks
            SET status = 'failed', error_message = ?, current_step = 'Provider dispatch failed'
            WHERE id = ?
        """, (f"Provider dispatch failed: {err_msg}", task_id))
        conn.commit()
        conn.close()

        task_manager.record_event(task_id, TaskEventType.TASK_FAILED, {
            "task_id": task_id,
            "status": "failed",
            "error_message": err_msg,
            "atxp_transaction_id": atxp_id,
        })

        raise HTTPException(
            status_code=502,
            detail=f"Email dispatch failed: {err_msg}"
        )

    # 9. Provider Accepted! Truthful reporting: "accepted_by_provider" (NOT "delivered")
    message_id = send_res.get("message_id") or f"msg_{task_id[:8]}"
    sent_at = send_res.get("sent_at") or datetime.now(timezone.utc).isoformat()
    execution_result = {
        "action": txn.get("type", "email_send"),
        "recipient": to_email,
        "subject": subject,
        "status": "accepted_by_provider",
        "message_id": message_id,
        "accepted_at": sent_at,
        "provider": send_res.get("provider", "email_service"),
        "provider_response": send_res.get("provider_response", {"id": message_id}),
    }
    ATXPLedger.execute(atxp_id, result=execution_result)
    try:
        ProofToPayEngine.record_execution(
            user_id=approve_req.user_id,
            agent_name="EmailOutreachAgent",
            action_type="email_send",
            task_description=f"Send email to {to_email}: {subject}",
            success=True,
            authorized=True,
            evidence_reference=str(message_id),
            idempotency_key=f"p2p_email_{atxp_id}",
            correlation_id=task_id,
            metadata={"recipient": to_email, "provider": send_res.get("provider", "email_service")},
            reservation_id=p2p_reservation_id,
        )
    except Exception as p2p_err:
        logger.warning(f"Proof-to-Pay record failed: {p2p_err}")

    # 10. Schedule follow-ups ONLY after primary email succeeds
    from app.services.followup_scheduler import FollowupScheduler
    scheduled_followups = FollowupScheduler.schedule_followups_for_task(
        task_id=task_id,
        deliverable=deliverable,
        user_id=approve_req.user_id,
        parent_atxp_id=atxp_id,
    )

    first_due = scheduled_followups[0].get("scheduled_for") if scheduled_followups else None
    try:
        FollowupScheduler.sync_initial_send_to_crm(
            task_id=task_id,
            deliverable=deliverable,
            user_id=approve_req.user_id,
            execution_result=execution_result,
            first_followup_date=first_due,
        )
    except Exception as e:
        logger.warning(f"Failed to sync initial send to CRM for task {task_id}: {e}")

    deliverable["execution_result"] = execution_result
    deliverable["scheduled_followups"] = scheduled_followups
    now = datetime.now(timezone.utc).isoformat()

    conn = get_db_connection()
    conn.execute("""
        UPDATE persistent_tasks
        SET status = 'completed', completed_at = ?, deliverable = ?, current_step = 'Completed: Accepted by email provider'
        WHERE id = ?
    """, (now, json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    task_manager.record_event(task_id, TaskEventType.TASK_COMPLETED, {
        "task_id": task_id,
        "status": "completed",
        "atxp_transaction_id": atxp_id,
        "execution_result": execution_result,
        "scheduled_followups_count": len(scheduled_followups),
    })

    return ApproveTaskResponse(
        task_id=task_id,
        status="completed",
        atxp_transaction_id=atxp_id,
        message=f"Approved and accepted by provider: {message_id}",
        execution_result=execution_result,
    )


@router.post("/followups/process-due")
async def process_due_followups(req: ProcessDueFollowupsRequest = ProcessDueFollowupsRequest()):
    """
    Process due follow-ups across tasks.
    Enforces atomic claims, duplicate prevention, reply checks, and suppression.
    """
    from app.services.followup_scheduler import FollowupScheduler
    summary = FollowupScheduler.process_due_followups(
        batch_size=req.batch_size,
        worker_id=req.worker_id,
        as_of=req.as_of,
    )
    return summary


@router.get("/{task_id}/followups")
async def get_task_followups(task_id: str):
    """Retrieve scheduled follow-ups for a task with computed next due action."""
    from app.services.followup_scheduler import FollowupScheduler
    followups = FollowupScheduler.get_followups_for_task(task_id)

    next_scheduled = None
    for fu in followups:
        if fu.get("status") in ("scheduled", "sending"):
            next_scheduled = {
                "step": fu.get("sequence_step"),
                "scheduled_for": fu.get("scheduled_for"),
                "status": fu.get("status"),
                "subject": fu.get("subject"),
            }
            break

    return {
        "task_id": task_id,
        "followups": followups,
        "next_action": next_scheduled,
        "total_steps": len(followups),
    }


@router.post("/{task_id}/suppress")
async def suppress_task_recipient(task_id: str, req: SuppressRecipientRequest):
    """
    Add recipient to suppression list and cancel all pending follow-ups.
    """
    from app.services.followup_scheduler import FollowupScheduler
    success = FollowupScheduler.suppress_recipient(req.user_id, req.email, req.reason)
    return {
        "success": success,
        "email": req.email,
        "message": f"Recipient '{req.email}' suppressed. Future follow-ups cancelled."
    }


@router.get("/user/{user_id}", response_model=List[TaskResponse])
async def list_user_tasks(user_id: str, limit: int = Query(30, ge=1, le=100)):
    """
    List all persistent tasks for a user ordered by recency.
    """
    return task_manager.list_tasks(user_id, limit=limit)
