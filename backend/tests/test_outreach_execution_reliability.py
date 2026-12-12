"""
Regression Test Suite: Outreach Execution Reliability

Covers:
1. Deterministic validation gate checks (syntax, blacklists, placeholders, cross-entity matching, authorization).
2. Task runner with missing recipient: never invents fake emails, preserves research & draft, flags deliverable as blocked, pauses in waiting_for_approval.
3. Approval endpoint guards: blocks send requests missing verified recipient, returns HTTP 400, never marks completed.
4. Deliverable editing: updating recipient_email clears blocker and synchronizes ATXP ledger transaction.
5. Rejection of invalid/platform addresses (e.g. linkedin.com, disposable domains).
6. Cross-entity prospect mismatch rejection.
7. External provider failure: records ATXP as failed, task as failed, returns HTTP 502, never completed.
8. External provider success: records ATXP as success, task as completed, returns HTTP 200.
"""

import pytest
from fastapi.testclient import TestClient

from app.db.database import init_db
from app.core.task_manager import (
    PersistentTaskManager,
    TaskStatus,
    task_manager,
)
from app.agents.protocols import ATXPLedger, ATXPTransaction
from app.intelligence.outreach_validator import OutreachValidationGate
from app.services.email_sender import set_email_dispatch_handler
from main import app


@pytest.fixture(autouse=True)
def setup_environment():
    init_db()
    set_email_dispatch_handler(None)
    yield
    set_email_dispatch_handler(None)


client = TestClient(app)


# ----------------------------------------------------------------------
# 1. OutreachValidationGate direct tests
# ----------------------------------------------------------------------
def test_outreach_validation_gate_syntax_and_domains():
    # Valid
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="alex@emergent.ai",
        subject="Emergent scaling workloads",
        body="Hi Alex, saw your launch and loved the compute engine...",
        target_person="Alex",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is True
    assert len(res.errors) == 0

    # Missing/empty recipient
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="",
        subject="Valid subject",
        body="Valid body content for outreach with sufficient length",
        target_person="Alex",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("Recipient email address is missing or empty" in e for e in res.errors)

    # Blacklisted domain (social/aggregator)
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="mukund@linkedin.com",
        subject="Valid subject",
        body="Valid body content for outreach with sufficient length",
        target_person="Mukund",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("restricted platform/social network" in e for e in res.errors)

    # News domain
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="tips@techcrunch.com",
        subject="Valid subject",
        body="Valid body content for outreach with sufficient length",
        target_person="Mukund",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("media or directory site" in e for e in res.errors)

    # Disposable domain
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="temp@mailinator.com",
        subject="Valid subject",
        body="Valid body content for outreach with sufficient length",
        target_person="Mukund",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("disposable/temporary email" in e for e in res.errors)

    # Placeholder tokens
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="target@placeholder.com",
        subject="Valid subject",
        body="Valid body content for outreach with sufficient length",
        target_person="Mukund",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("unverified placeholder" in e for e in res.errors)


def test_outreach_validation_gate_placeholders_and_mismatch():
    # Unresolved template placeholders
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="alex@emergent.ai",
        subject="Quick question for [Name]",
        body="Hi {{first_name}}, loved your work at {{company}}.",
        target_person="Alex",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("unresolved placeholder" in e or "template placeholder" in e for e in res.errors)

    # Cross-entity domain mismatch
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="alex@microsoft.com",
        subject="Valid subject",
        body="Hi Alex, loved your work at Emergent and following your journey...",
        target_person="Alex",
        target_company="Emergent",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("different organization" in e or "Mismatched recipient" in e for e in res.errors)

    # Missing user authorization
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="alex@emergent.ai",
        subject="Valid subject",
        body="Hi Alex, loved your work at Emergent and following your journey...",
        target_person="Alex",
        target_company="Emergent",
        is_approved_by_user=False,
    )
    # Role descriptor target person (e.g., 'Ramp Founder') with researched personal greeting ('Eric')
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="eric@ramp.com",
        subject="AI spend management",
        body="Hi Eric, saw Ramp's recent funding and wanted to connect...",
        target_person="Ramp Founder",
        target_company="Ramp",
        is_approved_by_user=True,
    )
    assert res.is_valid is True

    # Genuine person mismatch (Target is Satya Nadella, but body greets Vivek)
    res = OutreachValidationGate.validate_send_readiness(
        recipient_email="satya@microsoft.com",
        subject="AI workflows",
        body="Hi Vivek, saw your launch and wanted to connect...",
        target_person="Satya Nadella",
        target_company="Microsoft",
        is_approved_by_user=True,
    )
    assert res.is_valid is False
    assert any("Mismatched prospect identity" in e for e in res.errors)


# ----------------------------------------------------------------------
# 2. Workflow & Task Management Tests
# ----------------------------------------------------------------------
def test_task_creation_with_missing_recipient_blocks_and_preserves_draft():
    user_id = "founder_test_1"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Find emergent founder, write cold email, and send it",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    # Simulate drafting without a discovered recipient
    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Emergent orchestration", "body": "Hi Mukund, saw Emergent's round..."},
        requires_approval=True,
        description="Outreach email to Mukund",
        correlation_id=task_id,
        idempotency_key=f"tx_rel_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "role": "Founder", "recipient_email": ""},
        "email_draft": {"subject": "Emergent orchestration", "body": "Hi Mukund, saw Emergent's round..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "blocker_reason": "Verified recipient email not found.",
        "missing_fields": ["recipient_email"],
        "atxp_transaction_id": p_txn.id,
        "prospect_research": {"sources_used": ["https://news.ycombinator.com/item?id=123"]},
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    task_state = task_manager.get_task(task_id)
    # MUST be waiting_for_approval, NOT completed
    assert task_state["status"] == TaskStatus.WAITING_FOR_APPROVAL.value
    assert task_state["deliverable"]["is_blocked"] is True
    assert task_state["deliverable"]["recipient_email"] == ""
    assert task_state["deliverable"]["email_draft"]["subject"] == "Emergent orchestration"
    assert len(task_state["deliverable"]["prospect_research"]["sources_used"]) == 1


def test_approve_blocked_task_returns_400_and_never_completes():
    user_id = "founder_test_2"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Find emergent founder and send cold email",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Test Sub", "body": "Test Body"},
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_block_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": ""},
        "email_draft": {"subject": "Emergent orchestration", "body": "Hi Mukund, saw your launch..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "missing_fields": ["recipient_email"],
        "atxp_transaction_id": p_txn.id,
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Attempt to approve
    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": user_id})
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "Cannot execute outreach" in detail or "Recipient email address is missing" in detail

    # Verify task status was NOT marked completed
    task_state = task_manager.get_task(task_id)
    assert task_state["status"] == TaskStatus.WAITING_FOR_APPROVAL.value
    assert task_state["status"] != TaskStatus.COMPLETED.value

    # Verify ATXP transaction is still pending
    t = ATXPLedger.get_transaction(p_txn.id)
    assert t["status"] == "pending"


def test_edit_deliverable_clears_blocker_and_syncs_atxp():
    user_id = "founder_test_3"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Email Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Emergent orchestration", "body": "Hi Mukund..."},
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_edit_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": ""},
        "email_draft": {"subject": "Emergent orchestration", "body": "Hi Mukund..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "atxp_transaction_id": p_txn.id,
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Edit deliverable with valid recipient
    edit_resp = client.patch(
        f"/api/v1/tasks/{task_id}/deliverable",
        json={
            "subject": "Emergent compute scaling insights",
            "body": "Hi Mukund, congratulations on Emergent's round and product milestones...",
            "recipient_email": "mukund@emergent.ai",
        },
    )
    assert edit_resp.status_code == 200
    res_data = edit_resp.json()
    assert res_data["deliverable"]["recipient_email"] == "mukund@emergent.ai"
    assert res_data["deliverable"]["is_blocked"] is False
    assert res_data["deliverable"]["blocker"] is None

    # Verify ATXP transaction was synchronized
    t = ATXPLedger.get_transaction(p_txn.id)
    assert t["payload"]["to"] == "mukund@emergent.ai"
    assert t["payload"]["subject"] == "Emergent compute scaling insights"


def test_approve_provider_failure_marks_failed_never_completed():
    user_id = "founder_test_4"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Email Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={
            "to": "mukund@emergent.ai",
            "subject": "Emergent compute scaling insights",
            "body": "Hi Mukund, congratulations on Emergent's round and milestones...",
        },
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_fail_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": "mukund@emergent.ai"},
        "email_draft": {
            "subject": "Emergent compute scaling insights",
            "body": "Hi Mukund, congratulations on Emergent's round and milestones...",
        },
        "recipient_email": "mukund@emergent.ai",
        "is_blocked": False,
        "atxp_transaction_id": p_txn.id,
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Configure mock provider to fail (SMTP 550 Mailbox unavailable)
    set_email_dispatch_handler(lambda **kw: {
        "success": False,
        "error": "SMTP 550 5.1.1 Recipient mailbox not found",
        "status": "failed",
    })

    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": user_id})
    assert resp.status_code == 502
    assert "SMTP 550" in resp.json()["detail"]

    # Verify task is NOT completed, but recorded as failed
    task_state = task_manager.get_task(task_id)
    assert task_state["status"] == TaskStatus.FAILED.value
    assert task_state["status"] != TaskStatus.COMPLETED.value

    # Verify ATXP transaction is failed
    t = ATXPLedger.get_transaction(p_txn.id)
    assert t["status"] == "failed"


def test_approve_provider_success_marks_completed():
    user_id = "founder_test_5"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Email Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={
            "to": "mukund@emergent.ai",
            "subject": "Emergent compute insights",
            "body": "Hi Mukund, saw Emergent's round and loved the product architecture...",
        },
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_succ_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": "mukund@emergent.ai"},
        "email_draft": {
            "subject": "Emergent compute insights",
            "body": "Hi Mukund, saw Emergent's round and loved the product architecture...",
        },
        "recipient_email": "mukund@emergent.ai",
        "is_blocked": False,
        "atxp_transaction_id": p_txn.id,
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Configure mock provider to succeed
    set_email_dispatch_handler(lambda **kw: {
        "success": True,
        "message_id": "msg_success_998877",
        "status": "delivered",
    })

    resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": user_id})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "completed"

    task_state = task_manager.get_task(task_id)
    assert task_state["status"] == TaskStatus.COMPLETED.value

    t = ATXPLedger.get_transaction(p_txn.id)
    assert t["status"] == "success"
    assert t["result"]["message_id"] == "msg_success_998877"
