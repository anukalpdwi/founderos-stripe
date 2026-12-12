"""
Phase 5: Reliable Autonomous Follow-ups & CRM Synchronization Regression Test Suite.

Tests:
1. Reliable scheduling: Scheduled ONLY after provider acceptance; due times, thread IDs, timezones persisted; duplicate scheduling rejected.
2. Duplicate prevention & concurrent workers: Atomic DB claim ensures at-most-once execution under concurrent workers.
3. Crash recovery: Stale claims from crashed workers (>10 min) are safely reclaimed and reconciled.
4. Reply detection: Provider thread_id and sender/recipient metadata match; cancels pending follow-ups and promotes CRM stage to 'Replied'.
5. Pre-dispatch suppression and cancellation: Re-checks parent task state and opt-outs immediately prior to dispatch; cancels safely.
6. Bounded retries: Transient provider errors retry up to bounded limit before terminal failure.
7. Timeout & uncertain outcome: In-doubt responses prevent blind duplicate retries.
8. CRM synchronization: Actual provider outcomes persisted; drafts never recorded as sent; idempotent event logging.
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import pytest
from fastapi.testclient import TestClient

from main import app
from app.db.database import get_db_connection
from app.core.task_manager import task_manager, TaskStatus
from app.agents.protocols import ATXPLedger, compute_action_hash, TransactionStatus
from app.services.email_sender import (
    send_email,
    set_email_dispatch_handler,
    reset_email_dispatch_handler,
    set_reply_check_handler,
    reset_reply_check_handler,
)
from app.services.followup_scheduler import FollowupScheduler

client = TestClient(app)


@pytest.fixture(autouse=True)
def cleanup_after_test():
    """Reset provider overrides, reply hooks, and clear test state."""
    reset_email_dispatch_handler()
    reset_reply_check_handler()
    try:
        conn = get_db_connection()
        conn.execute("DELETE FROM outreach_suppression_list")
        conn.execute("DELETE FROM scheduled_followups")
        conn.execute("DELETE FROM outreach_semantic_memory WHERE user_id LIKE 'test_%'")
        conn.execute("DELETE FROM outreach_episodic_events WHERE user_id LIKE 'test_%'")
        conn.execute("DELETE FROM outreach_email_drafts WHERE user_id LIKE 'test_%'")
        conn.commit()
        conn.close()
    except Exception:
        pass
    yield
    reset_email_dispatch_handler()
    reset_reply_check_handler()


def _create_approved_task_with_followups(
    user_id="test_founder_p5",
    recipient="sarah@acme.corp",
    subject="FounderOS Partnership",
    body="Hi Sarah,\nQuick note about FounderOS.",
):
    """Helper to simulate a completed task with primary email accepted and followups scheduled."""
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Sarah at Acme",
        task_type="outreach",
    )
    task_id = task["id"]

    action_hash = compute_action_hash(recipient, subject, body, sender_account="")
    txn = ATXPLedger.propose(
        agent="outreach_writer",
        action_type="email_send",
        description=f"Send email to {recipient}",
        payload={"to": recipient, "subject": subject, "body": body},
        requires_approval=True,
        correlation_id=task_id,
    )
    atxp_id = txn["id"] if isinstance(txn, dict) else txn.id
    ATXPLedger.approve(atxp_id, approved_by=user_id, action_hash=action_hash)

    msg_id = f"msg_{task_id[:8]}"
    thread_id = f"thread_{task_id[:8]}"
    exec_result = {
        "action": "email_send",
        "recipient": recipient,
        "subject": subject,
        "status": "accepted_by_provider",
        "message_id": msg_id,
        "thread_id": thread_id,
        "accepted_at": datetime.now(timezone.utc).isoformat(),
        "provider": "gmail_api",
        "provider_response": {"id": msg_id, "threadId": thread_id},
    }
    ATXPLedger.execute(atxp_id, result=exec_result)

    deliverable = {
        "recipient_email": recipient,
        "is_blocked": False,
        "action_hash": action_hash,
        "atxp_transaction_id": atxp_id,
        "execution_result": exec_result,
        "target": {
            "person": "Sarah",
            "company": "Acme Corp",
            "recipient_email": recipient,
        },
        "email_draft": {"subject": subject, "body": body},
        "followups": [
            {"step": 1, "delay_days": 3, "subject": f"Re: {subject}", "body": "Step 1 bump."},
            {"step": 2, "delay_days": 7, "subject": f"Re: {subject}", "body": "Step 2 final check."},
        ],
    }

    # Update persistent task to completed
    conn = get_db_connection()
    conn.execute("""
        UPDATE persistent_tasks
        SET status = 'completed', deliverable = ?, current_step = 'Completed: Accepted by email provider'
        WHERE id = ?
    """, (json.dumps(deliverable), task_id))
    conn.commit()
    conn.close()

    return task_id, atxp_id, deliverable


def test_scheduling_only_after_provider_acceptance():
    """Verify follow-ups are persisted with correct metadata and deduplicated."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()

    # Schedule followups
    scheduled = FollowupScheduler.schedule_followups_for_task(
        task_id=task_id,
        deliverable=deliverable,
        user_id="test_founder_p5",
        parent_atxp_id=atxp_id,
    )
    assert len(scheduled) == 2
    assert scheduled[0]["sequence_step"] == 1
    assert scheduled[1]["sequence_step"] == 2

    # Verify records in DB
    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM scheduled_followups WHERE task_id = ? ORDER BY sequence_step", (task_id,)).fetchall()
    conn.close()

    assert len(rows) == 2
    assert rows[0]["status"] == "scheduled"
    assert rows[0]["thread_id"] == f"thread_{task_id[:8]}"
    assert rows[0]["timezone"] == "UTC"
    assert rows[0]["retry_count"] == 0
    assert "T" in rows[0]["scheduled_for"]

    # Deduplication test: re-calling schedule_followups_for_task must not create duplicates
    second_run = FollowupScheduler.schedule_followups_for_task(
        task_id=task_id,
        deliverable=deliverable,
        user_id="test_founder_p5",
        parent_atxp_id=atxp_id,
    )
    assert len(second_run) == 0

    conn = get_db_connection()
    rows_after = conn.execute("SELECT * FROM scheduled_followups WHERE task_id = ?", (task_id,)).fetchall()
    conn.close()
    assert len(rows_after) == 2


def test_concurrent_worker_atomic_claims():
    """Verify two concurrent workers cannot claim the same follow-up."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Force due times to past so they are immediately due
    conn = get_db_connection()
    past_due = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    conn.execute("UPDATE scheduled_followups SET scheduled_for = ? WHERE task_id = ?", (past_due, task_id))
    conn.commit()
    conn.close()

    # Worker 1 claims due follow-ups
    claims_w1 = FollowupScheduler.claim_due_followups(batch_size=10, worker_id="worker_alpha")
    assert len(claims_w1) == 2
    assert all(c["status"] == "sending" for c in claims_w1)

    # Worker 2 attempts to claim at the same time: must get 0
    claims_w2 = FollowupScheduler.claim_due_followups(batch_size=10, worker_id="worker_beta")
    assert len(claims_w2) == 0


def test_crash_recovery_of_stale_claims():
    """Verify crashed worker's claims older than stale threshold are reclaimed to 'scheduled'."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Simulate crashed worker: status='sending', claimed_at = 15 minutes ago
    stale_time = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    conn = get_db_connection()
    conn.execute("""
        UPDATE scheduled_followups
        SET status = 'sending', claim_token = 'crashed_worker_token', claimed_at = ?
        WHERE task_id = ? AND sequence_step = 1
    """, (stale_time, task_id))
    conn.commit()
    conn.close()

    # Run crash recovery with 10-minute threshold
    recovered_count = FollowupScheduler.recover_stale_claims(stale_threshold_seconds=600)
    assert recovered_count == 1

    # Verify status returned to scheduled and claim token cleared
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM scheduled_followups WHERE task_id = ? AND sequence_step = 1", (task_id,)).fetchone()
    conn.close()
    assert row["status"] == "scheduled"
    assert row["claim_token"] is None
    assert row["claimed_at"] is None


def test_reply_detection_cancels_followup_and_promotes_crm():
    """Verify thread-level reply detection cancels remaining follow-ups and promotes CRM stage to 'Replied'."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Prime CRM with initial send
    FollowupScheduler.sync_initial_send_to_crm(
        task_id=task_id,
        deliverable=deliverable,
        user_id="test_founder_p5",
        execution_result=deliverable["execution_result"],
        first_followup_date="2026-10-20",
    )

    # Make step 1 due now
    conn = get_db_connection()
    conn.execute("UPDATE scheduled_followups SET scheduled_for = ? WHERE task_id = ?", (
        (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), task_id
    ))
    conn.commit()
    conn.close()

    # Mock reply hook to simulate recipient replying
    set_reply_check_handler(lambda uid, email, thread_id=None, *args, **kwargs: {
        "has_reply": True,
        "from": email,
        "snippet": "Thanks for reaching out! Let's schedule a call.",
        "thread_id": thread_id,
        "date": datetime.now(timezone.utc).isoformat(),
    })

    # Process due followups
    summary = FollowupScheduler.process_due_followups(batch_size=10, worker_id="test_worker")
    assert summary["replied_and_cancelled"] >= 1
    assert summary["dispatched"] == 0

    # Verify both follow-ups for this task are cancelled
    conn = get_db_connection()
    followups = conn.execute("SELECT * FROM scheduled_followups WHERE task_id = ?", (task_id,)).fetchall()
    assert all(f["status"] == "cancelled" for f in followups)
    assert "repli" in followups[0]["last_error"].lower()

    # Verify CRM updated to 'Replied'
    crm_row = conn.execute("SELECT * FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?", (
        "test_founder_p5", "sarah@acme.corp"
    )).fetchone()
    assert crm_row is not None
    assert crm_row["kanban_stage"] == "Replied"
    assert crm_row["relationship_state"] == "replied"

    # Verify episodic event recorded
    ev_row = conn.execute("""
        SELECT * FROM outreach_episodic_events
        WHERE user_id = ? AND prospect_email = ? AND action = 'Prospect Reply Received'
    """, ("test_founder_p5", "sarah@acme.corp")).fetchone()
    conn.close()
    assert ev_row is not None


def test_pre_dispatch_suppression_and_task_cancellation():
    """Verify follow-up is not dispatched if recipient was suppressed or parent task cancelled."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Make step 1 due
    conn = get_db_connection()
    conn.execute("UPDATE scheduled_followups SET scheduled_for = ? WHERE task_id = ?", (
        (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), task_id
    ))
    conn.commit()
    conn.close()

    # Claim step 1 first to test pre-dispatch guard
    claims = FollowupScheduler.claim_due_followups(batch_size=1)
    assert len(claims) == 1

    # Suppress recipient after claim
    FollowupScheduler.suppress_recipient("test_founder_p5", "sarah@acme.corp", "User unsubscribed")

    # Dispatch: pre-dispatch check should cancel it
    res = FollowupScheduler.dispatch_claimed_followup(claims[0])
    assert res["status"] == "cancelled"
    assert "suppression" in res["reason"].lower()

    conn = get_db_connection()
    row = conn.execute("SELECT * FROM scheduled_followups WHERE task_id = ? AND sequence_step = 1", (task_id,)).fetchone()
    conn.close()
    assert row["status"] == "cancelled"


def test_transient_failure_bounded_retries():
    """Verify transient error increments retry_count and keeps status scheduled until retry limit."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Mock dispatch to return transient 429 error
    set_email_dispatch_handler(lambda **kw: {
        "success": False,
        "error": "Rate limited by provider (429)",
        "in_doubt": False,
    })

    # Set due time
    conn = get_db_connection()
    conn.execute("UPDATE scheduled_followups SET scheduled_for = ? WHERE task_id = ? AND sequence_step = 1", (
        (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), task_id
    ))
    conn.commit()
    conn.close()

    # Claim and dispatch step 1
    claims = FollowupScheduler.claim_due_followups(batch_size=1)
    assert len(claims) == 1
    claim = claims[0]

    res = FollowupScheduler.dispatch_claimed_followup(claim)
    assert res["status"] == "scheduled"  # Returned to scheduled for retry
    assert res["retry_count"] == 1

    # Simulate 2 more retries to reach limit (MAX_RETRIES = 3) and set scheduled_for to past
    conn = get_db_connection()
    conn.execute("UPDATE scheduled_followups SET retry_count = 2, scheduled_for = ? WHERE id = ?", (
        (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), claim["id"]
    ))
    conn.commit()
    conn.close()

    claims2 = FollowupScheduler.claim_due_followups(batch_size=1)
    assert len(claims2) == 1
    res2 = FollowupScheduler.dispatch_claimed_followup(claims2[0])
    assert res2["status"] == "failed"
    assert res2["retry_count"] == 3


def test_timeout_uncertain_outcome_sets_in_doubt_no_blind_retry():
    """Verify provider timeout transitions to 'uncertain' with in_doubt=1 and avoids blind retry."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Mock dispatch to simulate timeout
    set_email_dispatch_handler(lambda **kw: {
        "success": False,
        "status": "uncertain",
        "in_doubt": True,
        "error": "HTTP 504 Gateway Timeout while awaiting email provider ACK",
    })

    # Set due
    conn = get_db_connection()
    conn.execute("UPDATE scheduled_followups SET scheduled_for = ? WHERE task_id = ? AND sequence_step = 1", (
        (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), task_id
    ))
    conn.commit()
    conn.close()

    claims = FollowupScheduler.claim_due_followups(batch_size=1)
    res = FollowupScheduler.dispatch_claimed_followup(claims[0])

    assert res["status"] == "uncertain"
    assert res["in_doubt"] is True

    # Verify DB state
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM scheduled_followups WHERE id = ?", (claims[0]["id"],)).fetchone()
    conn.close()
    assert row["status"] == "uncertain"
    assert row["in_doubt"] == 1

    # Future runs of claim_due_followups must NEVER claim uncertain records
    subsequent_claims = FollowupScheduler.claim_due_followups(batch_size=10)
    claimed_ids = [c["id"] for c in subsequent_claims]
    assert claims[0]["id"] not in claimed_ids


def test_crm_synchronization_accuracy_and_idempotency():
    """Verify CRM and Mem0 records are accurately written and drafts are never recorded as sent."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()

    # 1. Before approval/send: verify draft is NOT marked as sent in CRM
    conn = get_db_connection()
    draft_sent = conn.execute("""
        SELECT * FROM outreach_email_drafts
        WHERE user_id = 'test_founder_p5' AND status = 'sent'
    """).fetchall()
    conn.close()
    assert len(draft_sent) == 0

    # 2. Sync initial send
    FollowupScheduler.sync_initial_send_to_crm(
        task_id=task_id,
        deliverable=deliverable,
        user_id="test_founder_p5",
        execution_result=deliverable["execution_result"],
        first_followup_date="2026-10-25T10:00:00Z",
    )

    # Verify semantic memory
    conn = get_db_connection()
    mem = conn.execute("""
        SELECT * FROM outreach_semantic_memory
        WHERE user_id = 'test_founder_p5' AND prospect_email = 'sarah@acme.corp'
    """).fetchone()
    assert mem is not None
    assert mem["kanban_stage"] == "Contacted"
    assert "Follow-up 1 due 2026-10-25" in mem["next_action"]

    # Verify episodic event
    events = conn.execute("""
        SELECT * FROM outreach_episodic_events
        WHERE user_id = 'test_founder_p5' AND prospect_email = 'sarah@acme.corp'
    """).fetchall()
    assert len(events) == 1
    assert events[0]["action"] == "Initial Outreach Accepted by Provider"

    # 3. Call sync initial send again: must be idempotent
    FollowupScheduler.sync_initial_send_to_crm(
        task_id=task_id,
        deliverable=deliverable,
        user_id="test_founder_p5",
        execution_result=deliverable["execution_result"],
        first_followup_date="2026-10-25T10:00:00Z",
    )
    events_after = conn.execute("""
        SELECT * FROM outreach_episodic_events
        WHERE user_id = 'test_founder_p5' AND prospect_email = 'sarah@acme.corp'
    """).fetchall()
    conn.close()
    assert len(events_after) == 1  # No duplicate event logged!


def test_api_process_due_and_get_task_followups():
    """Verify /tasks/followups/process-due and /tasks/{task_id}/followups API endpoints."""
    task_id, atxp_id, deliverable = _create_approved_task_with_followups()
    FollowupScheduler.schedule_followups_for_task(task_id, deliverable, "test_founder_p5", atxp_id)

    # Call GET /tasks/{task_id}/followups
    res = client.get(f"/api/v1/tasks/{task_id}/followups")
    assert res.status_code == 200
    data = res.json()
    assert data["task_id"] == task_id
    assert len(data["followups"]) == 2
    assert data["total_steps"] == 2
    assert data["next_action"] is not None
    assert data["next_action"]["step"] == 1

    # Call POST /tasks/followups/process-due
    proc_res = client.post("/api/v1/tasks/followups/process-due", json={"batch_size": 5})
    assert proc_res.status_code == 200
    proc_data = proc_res.json()
    assert "dispatched" in proc_data
    assert "claimed" in proc_data
