"""
Meeting Scheduler — Closed-Loop CRM Automation (Phase 2)

When a prospect replies with intent "interested" or "meeting_request",
this module automatically:
  1. Generates available time slots (based on user preferences or defaults)
  2. Drafts a meeting-proposal email
  3. Updates the CRM card to "Meeting Proposed"
  4. Schedules a wake job to follow up if no response in 48h

This is the "Last Mile" of sales automation — the part where most SDR
platforms break because they require human intervention. FounderOS does it
autonomously.

$0 Cost: Uses existing LLM infrastructure (no Calendly API needed).
"""

import os
import uuid
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional, List

logger = logging.getLogger("meeting_scheduler")


# =============================================================================
# TIME SLOT GENERATOR
# =============================================================================

def generate_time_slots(
    days_ahead: int = 5,
    slots_per_day: int = 3,
    start_hour: int = 9,
    end_hour: int = 17,
    timezone_label: str = "UTC"
) -> List[Dict[str, str]]:
    """
    Generate available meeting time slots for the next N business days.

    In a full integration this would check Google Calendar.
    For now, it generates sensible defaults that founders can customize.
    """
    slots = []
    current = datetime.now(timezone.utc) + timedelta(days=1)  # Start from tomorrow

    days_generated = 0
    while days_generated < days_ahead:
        # Skip weekends
        if current.weekday() >= 5:
            current += timedelta(days=1)
            continue

        # Generate slots for this day
        slot_hours = []
        interval = max(1, (end_hour - start_hour) // slots_per_day)
        for i in range(slots_per_day):
            hour = start_hour + (i * interval)
            if hour < end_hour:
                slot_hours.append(hour)

        for hour in slot_hours:
            slot_time = current.replace(hour=hour, minute=0, second=0, microsecond=0)
            slots.append({
                "date": slot_time.strftime("%A, %B %d"),
                "time": slot_time.strftime("%I:%M %p"),
                "iso": slot_time.isoformat(),
                "display": f"{slot_time.strftime('%A, %B %d')} at {slot_time.strftime('%I:%M %p')} {timezone_label}"
            })

        days_generated += 1
        current += timedelta(days=1)

    return slots[:9]  # Cap at 9 slots (3 per page in a nice grid)


# =============================================================================
# MEETING PROPOSAL DRAFTER
# =============================================================================

async def draft_meeting_proposal(
    user_id: str,
    prospect_name: str,
    prospect_email: str,
    company_name: str,
    reply_context: str = "",
    booking_link: str = ""
) -> Dict[str, Any]:
    """
    Draft a meeting proposal email using AI.

    If the user has a booking link (Calendly, Cal.com), include it.
    Otherwise, propose 3 specific time slots.
    """
    # Get user context for personalization
    try:
        from app.services.ucp_service import UCPService
        ucp = UCPService.get_user_context(user_id)
    except:
        ucp = ""

    # Get user's booking link from memory if stored
    if not booking_link:
        try:
            from app.services.memory_service import get_memory, MemoryType
            booking_mem = get_memory(user_id, MemoryType.CONTEXT, "booking_link")
            if booking_mem:
                booking_link = booking_mem.get("memory_value", "")
        except:
            pass

    # Generate time slots as fallback
    time_slots = generate_time_slots()
    slot_display = "\n".join([f"  • {s['display']}" for s in time_slots[:3]])

    if booking_link:
        scheduling_block = f"You can pick a time that works best for you here: {booking_link}"
    else:
        scheduling_block = f"Here are a few times that work on my end:\n{slot_display}\n\nLet me know what works for you, or suggest another time!"

    # Build the email using AI
    prompt = f"""You are drafting a meeting proposal email from a founder to a prospect who just expressed interest.

{ucp}

PROSPECT: {prospect_name} at {company_name}
THEIR REPLY CONTEXT: "{reply_context[:300]}"

SCHEDULING INFO:
{scheduling_block}

RULES:
- Keep it SHORT (3-5 sentences max)
- Sound excited but not desperate
- Reference their reply naturally
- Include the scheduling info
- Be warm, human, and founder-like (NOT corporate)
- Subject line should be conversational (e.g. "Let's chat!" or "Quick call?")

Return ONLY a JSON object:
{{
    "subject": "email subject line",
    "body": "full email body",
    "meeting_type": "15-min intro | 30-min demo | 45-min deep dive"
}}"""

    try:
        # Use the Jarvis AI call infrastructure
        from app.agents.jarvis import JarvisOrchestrator
        jarvis = JarvisOrchestrator()
        raw = await jarvis._call_ai(prompt)

        # Parse JSON from response
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:-1])
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]

        result = json.loads(cleaned)

        return {
            "success": True,
            "subject": result.get("subject", f"Quick call, {prospect_name}?"),
            "body": result.get("body", ""),
            "meeting_type": result.get("meeting_type", "15-min intro"),
            "time_slots": time_slots[:3],
            "booking_link": booking_link or None
        }

    except Exception as e:
        logger.error(f"Failed to draft meeting proposal: {e}")
        # Fallback: template-based email
        fallback_body = (
            f"Hi {prospect_name},\n\n"
            f"Great to hear back from you! I'd love to connect and learn more about "
            f"what you're building at {company_name}.\n\n"
            f"{scheduling_block}\n\n"
            f"Looking forward to it!\n"
        )
        return {
            "success": True,
            "subject": f"Let's chat, {prospect_name}!",
            "body": fallback_body,
            "meeting_type": "15-min intro",
            "time_slots": time_slots[:3],
            "booking_link": booking_link or None,
            "used_fallback": True
        }


# =============================================================================
# CLOSED-LOOP: Auto-Propose Meeting on Positive Reply
# =============================================================================

async def handle_positive_reply(
    user_id: str,
    prospect_email: str,
    prospect_name: str,
    company_name: str,
    reply_snippet: str,
    intent: str
) -> Dict[str, Any]:
    """
    Complete closed-loop handler for positive replies.

    Called by the scheduler's wake job or the ReplyClassifierAgent
    when intent is "interested" or "meeting_request".

    Flow:
      1. Draft meeting proposal email
      2. Add to approval queue (HITL safety)
      3. Update CRM → "Meeting Proposed"
      4. Schedule 48h follow-up wake job
    """
    logger.info(f"🤝 Handling positive reply from {prospect_name} ({intent})")

    # 1. Draft the meeting proposal
    proposal = await draft_meeting_proposal(
        user_id=user_id,
        prospect_name=prospect_name,
        prospect_email=prospect_email,
        company_name=company_name,
        reply_context=reply_snippet
    )

    if not proposal.get("success"):
        return {"error": "Failed to draft meeting proposal", "details": proposal}

    # 2. Add to approval queue (founder reviews before sending)
    try:
        from app.services.email_outreach_service import ApprovalQueue
        draft_result = ApprovalQueue.add_draft(
            user_id=user_id,
            draft_data={
                "email_draft": {
                    "subject": proposal["subject"],
                    "body": proposal["body"],
                    "cta": f"Book a {proposal['meeting_type']}",
                    "tone": "warm_founder",
                    "personalization_hooks": [
                        f"Replied to outreach ({intent})",
                        f"Context: {reply_snippet[:100]}..."
                    ]
                },
                "prospect_research": {
                    "company_name": company_name,
                    "person_name": prospect_name,
                    "reply_intent": intent
                },
                "reflexion_count": 0,
            }
        )

        # Set recipient email on the draft
        if draft_result.get("draft_id"):
            ApprovalQueue.update_recipient_email(draft_result["draft_id"], prospect_email)

    except Exception as e:
        logger.error(f"Failed to queue meeting proposal: {e}")
        draft_result = {"error": str(e)}

    # 3. Update CRM stage → "Meeting Proposed"
    try:
        from app.services.email_outreach_service import Mem0
        Mem0.update_relationship_state(
            user_id=user_id,
            prospect_email=prospect_email,
            state=f"Positive reply ({intent}) — meeting proposal drafted",
            next_action="Await meeting confirmation",
            kanban_stage="Meeting Proposed"
        )

        # Log the episodic event
        Mem0.log_episodic_event(
            user_id=user_id,
            prospect_email=prospect_email,
            action="meeting_proposed",
            context_data={
                "intent": intent,
                "reply_snippet": reply_snippet[:200],
                "draft_id": draft_result.get("draft_id"),
                "meeting_type": proposal.get("meeting_type")
            }
        )
    except Exception as e:
        logger.error(f"Failed to update CRM for meeting: {e}")

    # 4. Schedule 48h follow-up wake job (if they don't respond to meeting proposal)
    try:
        from app.services.email_outreach_service import Mem0
        wake_time = (datetime.utcnow() + timedelta(hours=48)).isoformat()
        Mem0.update_relationship_state(
            user_id=user_id,
            prospect_email=prospect_email,
            state=f"Meeting proposed — awaiting response",
            next_action="Gentle Meeting Reminder",
            wake_at=wake_time,
            kanban_stage="Meeting Proposed"
        )
        logger.info(f"⏰ 48h follow-up scheduled for {prospect_name}")
    except Exception as e:
        logger.warning(f"Failed to schedule follow-up: {e}")

    return {
        "success": True,
        "action": "meeting_proposed",
        "prospect": prospect_name,
        "company": company_name,
        "draft_id": draft_result.get("draft_id"),
        "meeting_type": proposal.get("meeting_type"),
        "crm_stage": "Meeting Proposed",
        "follow_up_in": "48 hours"
    }


# =============================================================================
# CRM STAGE PROGRESSION MAP
# =============================================================================

CRM_STAGE_MAP = {
    # intent → (kanban_stage, relationship_state)
    "interested":        ("Meeting Proposed", "Hot — interested"),
    "meeting_request":   ("Meeting Proposed", "Hot — meeting requested"),
    "pricing_question":  ("Engaged",          "Warm — pricing inquiry"),
    "needs_info":        ("Engaged",          "Warm — needs more info"),
    "objection":         ("Engaged",          "Lukewarm — has concerns"),
    "not_interested":    ("Lost",             "Cold — declined"),
    "unsubscribe":       ("Lost",             "Dead — unsubscribed"),
    "auto_reply":        ("Contacted",        "Pending — auto-reply"),
    "other":             ("Contacted",        "Unknown — needs review"),
}


def get_crm_progression(intent: str) -> Dict[str, str]:
    """Get the CRM stage and state for a given reply intent."""
    stage, state = CRM_STAGE_MAP.get(intent, ("Contacted", "Unknown"))
    return {"kanban_stage": stage, "relationship_state": state}
