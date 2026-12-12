"""
Phase 4 Safe Execution & Approval Integrity Regression Test Suite.

Tests:
1. Exact Action Hash Binding & Invalidation on Material Edits
2. Authorization Enforcement Gate (403 on mismatched user)
3. Stale Action Hash Detection (409 Conflict)
4. Duplicate Request / At-Most-Once Execution Concurrency Control
5. Truthful Outcome on Provider Acceptance (accepted_by_provider, message_id)
6. Truthful Outcome on Provider Rejection (502 Bad Gateway, task failed)
7. Truthful Outcome on Provider Timeout / Uncertainty (504 Gateway Timeout, in-doubt state)
8. Follow-up Lifecycle Protection (scheduled only on success, deduplicated, suppressed on opt-out/cancel/reply)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from main import app
from app.db.database import get_db_connection
from app.core.task_manager import task_manager, TaskStatus
from app.agents.protocols import ATXPLedger, compute_action_hash, TransactionStatus
from app.services.email_sender import (
    send_email,
    set_email_dispatch_handler,
    reset_email_dispatch_handler,
)
from app.services.followup_scheduler import FollowupScheduler

client = TestClient(app)


@pytest.fixture(autouse=True)
def cleanup_after_test():
    """Reset provider overrides and clear test state."""
    reset_email_dispatch_handler()
    try:
        conn = get_db_connection()
        conn.execute("DELETE FROM outreach_suppression_list")
        conn.execute("DELETE FROM scheduled_followups")
        conn.commit()
        conn.close()
    except Exception:
        pass
    yield
    reset_email_dispatch_handler()


def _create_test_waiting_task(user_id="founder_1", recipient="alex@emergent.sh", subject="Partnership Opportunity", body="Hi Alex,\nLet's connect regarding FounderOS."):
    """Helper to create a task in waiting_for_approval state with linked ATXP transaction."""
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Alex at Emergent",
        task_type="outreach",
    )
    task_id = task["id"]
    
    # Propose ATXP transaction
    action_hash = compute_action_hash(recipient, subject, body, sender_account="")
    txn = ATXPLedger.propose(
        agent="outreach_writer",
        action_type="email_send",
        description=f"Send email to {recipient} — \"{subject}\"",
        payload={"to": recipient, "subject": subject, "body": body},
        requires_approval=True,
        correlation_id=task_id,
    )
    atxp_id = txn["id"] if isinstance(txn, dict) else txn.id
    
    deliverable = {
        "recipient_email": recipient,
        "is_blocked": False,
        "action_hash": action_hash,
        "atxp_transaction_id": atxp_id,
        "target": {
            "person": "Alex",
            "company": "Emergent",
            "role": "Founder",
            "recipient_email": recipient,
        },
        "email_draft": {
            "subject": subject,
            "body": body,
            "cta": "Let's connect this Thursday.",
        },
        "followups": [
            {"step": 1, "delay_days": 3, "subject": f"Re: {subject}", "body": "Following up on my note below."},
            {"step": 2, "delay_days": 7, "subject": f"Re: {subject}", "body": "Checking in one last time."},
        ],
    }
    
    conn = get_db_connection()
    conn.execute(
        "UPDATE persistent_tasks SET status = 'waiting_for_approval', deliverable = ? WHERE id = ?",
        (json.dumps(deliverable), task_id)
    )
    conn.commit()
    conn.close()
    
    return task_id, atxp_id, action_hash


# ============================================================================
# 1. EXACT ACTION BINDING & INVALIDATION ON MATERIAL EDITS
# ============================================================================

def test_material_edit_invalidates_prior_approval():
    """If deliverable is edited after approval, approval is invalidated and re-approval required."""
    task_id, atxp_id, action_hash = _create_test_waiting_task()
    
    # 1. User approves the initial draft
    ATXPLedger.approve(atxp_id, approved_by="founder_1", action_hash=action_hash)
    txn = ATXPLedger.get_transaction(atxp_id)
    assert txn["status"] == "approved"
    assert txn["approved_action_hash"] == action_hash
    
    # 2. Founder edits the body
    new_body = "Completely changed message body with different proposition."
    resp = client.patch(f"/api/v1/tasks/{task_id}/deliverable", json={"body": new_body})
    assert resp.status_code == 200
    
    # 3. Check ATXP ledger: prior approval MUST be invalidated!
    refreshed_txn = ATXPLedger.get_transaction(atxp_id)
    assert refreshed_txn["status"] == "pending"
    assert not refreshed_txn.get("approved_action_hash")
    assert not refreshed_txn.get("approved_by")
    
    # 4. Deliverable must flag approval_invalidated and reflect new hash
    refreshed_task = task_manager.get_task(task_id)
    deliv = refreshed_task["deliverable"]
    assert deliv.get("approval_invalidated") is True
    assert deliv.get("action_hash") != action_hash


def test_cannot_edit_deliverable_of_completed_task():
    """Deliverable edits on completed tasks must be rejected."""
    task_id, atxp_id, _ = _create_test_waiting_task()
    
    # Mark completed
    conn = get_db_connection()
    conn.execute("UPDATE persistent_tasks SET status = 'completed' WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()
    
    resp = client.patch(f"/api/v1/tasks/{task_id}/deliverable", json={"subject": "New Subject"})
    assert resp.status_code == 400
    assert "Cannot edit deliverable" in resp.json()["detail"]


# ============================================================================
# 2. AUTHORIZATION ENFORCEMENT GATE
# ============================================================================

def test_unauthorized_user_cannot_approve_task():
    """Backend must enforce that only the task owner can approve."""
    task_id, _, _ = _create_test_waiting_task(user_id="founder_alice")
    
    # Attacker tries to approve task owned by founder_alice
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "malicious_user"})
    assert resp.status_code == 403
    assert "not authorized to approve" in resp.json()["detail"]


# ============================================================================
# 3. STALE ACTION HASH DETECTION
# ============================================================================

def test_stale_expected_action_hash_rejected_with_409():
    """If client sends a stale expected_action_hash that does not match current draft, reject with 409."""
    task_id, atxp_id, original_hash = _create_test_waiting_task()
    
    # Deliverable was modified on server
    client.patch(f"/api/v1/tasks/{task_id}/deliverable", json={"subject": "Updated Subject"})
    
    # Client tries to approve with the old hash it originally loaded
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={
        "user_id": "founder_1",
        "expected_action_hash": original_hash,
    })
    assert resp.status_code == 409
    assert "Action content has changed" in resp.json()["detail"]


# ============================================================================
# 4. DUPLICATE SEND PREVENTION & CONCURRENCY CONTROL
# ============================================================================

def test_concurrent_duplicate_approve_executes_at_most_once():
    """Atomic lock prevents duplicate external execution on repeated or concurrent approval."""
    task_id, atxp_id, action_hash = _create_test_waiting_task()
    
    dispatch_count = 0
    
    def mock_sender(**kwargs):
        nonlocal dispatch_count
        dispatch_count += 1
        return {
            "success": True,
            "status": "accepted_by_provider",
            "message_id": f"msg_dedup_{dispatch_count}",
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "provider": "mock_smtp",
        }
    
    set_email_dispatch_handler(mock_sender)
    
    # First approval
    resp1 = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp1.status_code == 200
    assert resp1.json()["status"] == "completed"
    assert dispatch_count == 1
    
    # Second approval (e.g. double click or replay)
    resp2 = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "completed"
    assert "already approved and executed" in resp2.json()["message"]
    
    # Dispatch MUST remain exactly 1 — no duplicate send!
    assert dispatch_count == 1


# ============================================================================
# 5. TRUTHFUL OUTCOME — PROVIDER ACCEPTANCE
# ============================================================================

def test_truthful_outcome_provider_acceptance_and_followup_scheduling():
    """Provider acceptance truthfully records accepted_by_provider and schedules followups."""
    task_id, atxp_id, _ = _create_test_waiting_task()
    
    set_email_dispatch_handler(lambda **kw: {
        "success": True,
        "status": "accepted_by_provider",
        "message_id": "gmail_msg_xyz987",
        "sent_at": "2026-10-14T10:00:00Z",
        "provider": "gmail_api",
        "provider_response": {"id": "gmail_msg_xyz987", "threadId": "th_123"},
    })
    
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp.status_code == 200
    data = resp.json()
    
    # Status must be accepted_by_provider, NOT false claims of "delivered"
    assert data["execution_result"]["status"] == "accepted_by_provider"
    assert data["execution_result"]["message_id"] == "gmail_msg_xyz987"
    assert data["execution_result"]["provider"] == "gmail_api"
    
    # Check that follow-ups were scheduled in DB
    followups = FollowupScheduler.get_followups_for_task(task_id)
    assert len(followups) == 2
    assert followups[0]["status"] == "scheduled"
    assert followups[0]["sequence_step"] == 1


# ============================================================================
# 6. TRUTHFUL OUTCOME — PROVIDER REJECTION
# ============================================================================

def test_truthful_outcome_provider_rejection():
    """Provider rejection raises 502, marks task failed, and does not schedule follow-ups."""
    task_id, atxp_id, _ = _create_test_waiting_task()
    
    set_email_dispatch_handler(lambda **kw: {
        "success": False,
        "status": "failed",
        "in_doubt": False,
        "message_id": None,
        "sent_at": None,
        "error": "SMTP 550 5.1.1 Recipient mailbox not found",
    })
    
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp.status_code == 502
    assert "SMTP 550" in resp.json()["detail"]
    
    # Verify task state
    task = task_manager.get_task(task_id)
    assert task["status"] == "failed"
    assert "SMTP 550" in task["error_message"]
    
    # Verify ATXP transaction failed
    txn = ATXPLedger.get_transaction(atxp_id)
    assert txn["status"] == "failed"
    
    # Verify no follow-ups were scheduled!
    followups = FollowupScheduler.get_followups_for_task(task_id)
    assert len(followups) == 0


# ============================================================================
# 7. TRUTHFUL OUTCOME — TIMEOUT / UNCERTAINTY (504 GATEWAY TIMEOUT)
# ============================================================================

def test_truthful_outcome_timeout_uncertainty_in_doubt():
    """Provider timeout marks outcome as uncertain (in-doubt), raises 504, does not claim delivery."""
    task_id, atxp_id, _ = _create_test_waiting_task()
    
    set_email_dispatch_handler(lambda **kw: {
        "success": False,
        "status": "uncertain",
        "in_doubt": True,
        "message_id": None,
        "sent_at": None,
        "error": "Gateway connection timed out after 30 seconds",
    })
    
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp.status_code == 504
    assert "timed out" in resp.json()["detail"]
    
    # Task must NOT be completed
    task = task_manager.get_task(task_id)
    assert task["status"] != "completed"
    assert "Outcome uncertain" in task["error_message"]
    
    # ATXP transaction must be uncertain
    txn = ATXPLedger.get_transaction(atxp_id)
    assert txn["status"] == TransactionStatus.UNCERTAIN.value


# ============================================================================
# 8. FOLLOW-UP LIFECYCLE PROTECTION & SUPPRESSION
# ============================================================================

def test_followup_suppression_and_cancellation():
    """Follow-ups must respect cancellation and recipient suppression list."""
    task_id, atxp_id, _ = _create_test_waiting_task(user_id="founder_1", recipient="suppressed@emergent.sh")
    
    # 1. Primary send succeeds
    set_email_dispatch_handler(lambda **kw: {
        "success": True,
        "status": "accepted_by_provider",
        "message_id": "msg_sup_1",
        "sent_at": datetime.now(timezone.utc).isoformat(),
    })
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": "founder_1"})
    assert resp.status_code == 200
    
    followups = FollowupScheduler.get_followups_for_task(task_id)
    assert len(followups) == 2
    f_id = followups[0]["id"]
    
    # 2. Pre-dispatch check succeeds
    can_dispatch, reason, _ = FollowupScheduler.check_can_dispatch_followup(f_id)
    assert can_dispatch is True
    
    # 3. Recipient opts out / suppresses
    FollowupScheduler.suppress_recipient("founder_1", "suppressed@emergent.sh", reason="Unsubscribed")
    
    # 4. Pre-dispatch check MUST now reject because follow-up has been cancelled due to suppression
    can_dispatch_after, reason_after, _ = FollowupScheduler.check_can_dispatch_followup(f_id)
    assert can_dispatch_after is False
    assert "cancelled" in reason_after or "scheduled" in reason_after
    
    # Verify status in DB updated to cancelled with suppression reason
    updated_followups = FollowupScheduler.get_followups_for_task(task_id)
    assert updated_followups[0]["status"] == "cancelled"
    assert "Suppressed" in updated_followups[0]["cancellation_reason"]
