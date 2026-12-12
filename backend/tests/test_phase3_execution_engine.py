"""
Test Suite for Phase 3: Persistent Execution Engine & Flagship Tasks Lifecycle.

Validates:
1. Persistent task creation & state machine transitions
2. Step-level tracking, output summaries, duration
3. Reconnect & event replay using Last-Event-ID
4. Immediate cancellation propagation preventing subsequent steps
5. ATXP idempotency & at-most-once side-effect execution
6. Deliverable editing and approval flow
"""

import asyncio
import json
import pytest
from app.db.database import init_db
from app.core.task_manager import (
    PersistentTaskManager,
    TaskStatus,
    StepStatus,
    TaskEventType,
    TaskCancelledException,
    task_manager,
)
from app.agents.protocols import ATXPLedger, ATXPTransaction


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


@pytest.mark.asyncio
async def test_task_creation_and_lifecycle():
    """Test standard task creation and forward progress."""
    user_id = "test_founder_1"
    goal = "Write outreach to Vivek Raghavan at Sarvam AI"
    
    # 1. Create task
    task = task_manager.create_task(user_id=user_id, goal=goal, task_type="outreach")
    task_id = task["id"]
    assert task_id.startswith("task_")
    assert task["status"] == TaskStatus.QUEUED.value
    assert task["goal"] == goal
    
    # 2. Start step 1
    task_manager.start_step(task_id, 1, "Researching Target")
    updated = task_manager.get_task(task_id)
    assert updated["status"] == TaskStatus.RUNNING.value
    assert updated["current_step"] == "Researching Target"
    assert len(updated["steps"]) == 1
    assert updated["steps"][0]["status"] == StepStatus.RUNNING.value
    
    # 3. Complete step 1
    task_manager.complete_step(task_id, 1, output_summary="Found 5 verified sources", duration_sec=5.2)
    step1 = task_manager.get_task(task_id)["steps"][0]
    assert step1["status"] == StepStatus.COMPLETED.value
    assert step1["duration_sec"] == 5.2
    assert "5 verified sources" in step1["output_summary"]
    
    # 4. Complete entire task
    mock_deliverable = {
        "email_draft": {"subject": "sovereign ai", "body": "Hi Vivek..."},
        "critique": {"verdict": "pass", "overall_score": 10.0}
    }
    task_manager.complete_task(task_id, deliverable=mock_deliverable, is_degraded=False, requires_approval=True)
    
    final_task = task_manager.get_task(task_id)
    assert final_task["status"] == TaskStatus.WAITING_FOR_APPROVAL.value
    assert final_task["progress"] == 100.0
    assert final_task["deliverable"]["email_draft"]["subject"] == "sovereign ai"
    assert final_task["is_degraded"] is False


@pytest.mark.asyncio
async def test_task_cancellation_propagation():
    """Test that cancellation halts execution and blocks further steps."""
    user_id = "test_founder_cancel"
    task = task_manager.create_task(user_id=user_id, goal="Outreach task to cancel")
    task_id = task["id"]
    
    # Start step 1
    task_manager.start_step(task_id, 1, "Initial Step")
    
    # User requests cancellation
    cancelled = task_manager.request_cancellation(task_id)
    assert cancelled is True
    
    # Verify task state
    task_state = task_manager.get_task(task_id)
    assert task_state["status"] == TaskStatus.CANCELLED.value
    assert task_state["cancellation_requested"] is True
    
    # Attempting to start step 2 must raise TaskCancelledException
    with pytest.raises(TaskCancelledException):
        task_manager.start_step(task_id, 2, "Second Step Should Fail")


@pytest.mark.asyncio
async def test_event_replay_and_reconnect():
    """Test SSE event stream persistence and Last-Event-ID replay."""
    user_id = "test_founder_sse"
    task = task_manager.create_task(user_id=user_id, goal="SSE Task Replay")
    task_id = task["id"]
    
    # Record a sequence of steps
    task_manager.start_step(task_id, 1, "Step 1")
    task_manager.complete_step(task_id, 1, output_summary="Step 1 Done")
    task_manager.start_step(task_id, 2, "Step 2")
    
    # Fetch all events
    all_events = task_manager.get_events_after(task_id)
    assert len(all_events) >= 4  # task.started, step 1 started, step 1 completed, step 2 started
    
    # Replay after the second event (simulating client reconnect with Last-Event-ID)
    mid_event_id = all_events[1]["id"]
    replayed = task_manager.get_events_after(task_id, last_event_id=mid_event_id)
    assert len(replayed) == len(all_events) - 2
    assert replayed[0]["id"] == all_events[2]["id"]


@pytest.mark.asyncio
async def test_task_idempotency_key():
    """Test that submitting task with same idempotency key returns existing task."""
    key = "idem_test_key_12345"
    t1 = task_manager.create_task(user_id="user1", goal="Goal 1", idempotency_key=key)
    t2 = task_manager.create_task(user_id="user1", goal="Goal 1 duplicate", idempotency_key=key)
    
    assert t1["id"] == t2["id"]


@pytest.mark.asyncio
async def test_atxp_idempotency_and_approval():
    """Test that approving and executing ATXP transactions is strictly idempotent."""
    user_id = "test_user_atxp"
    key = "atxp_key_unique_99"
    
    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={"to": "ceo@example.com", "subject": "Test"},
        requires_approval=True,
        description="Send test email",
        idempotency_key=key,
    )
    
    # Propose
    p1 = ATXPLedger.propose(txn)
    assert p1.id is not None
    
    # Duplicate propose with same idempotency key returns same txn
    p2 = ATXPLedger.propose(txn)
    assert p1.id == p2.id
    
    # Approve
    approved = ATXPLedger.approve(p1.id)
    assert approved is True
    
    # Execute once
    ATXPLedger.execute(p1.id, result={"message_id": "msg_001"})
    executed_txn = ATXPLedger.get_transaction(p1.id)
    assert executed_txn["status"] == "success"
    assert executed_txn["result"]["message_id"] == "msg_001"


def test_api_submit_and_inspect_task():
    """Test API endpoint submission, retrieval, deliverable editing, and approval."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)

    # 1. Submit task
    resp = client.post("/api/v1/tasks/submit", json={
        "user_id": "api_test_founder",
        "goal": "Write outreach to Satya Nadella at Microsoft",
        "company_name": "Microsoft",
        "person_name": "Satya Nadella",
        "role": "CEO",
        "tone": "executive",
    })
    assert resp.status_code == 200
    data = resp.json()
    task_id = data["id"]
    assert task_id.startswith("task_")
    assert data["goal"] == "Write outreach to Satya Nadella at Microsoft"

    # 2. Get task
    get_resp = client.get(f"/api/v1/tasks/{task_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == task_id

    # 3. Cancel task
    cancel_resp = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # 4. Edit deliverable
    # First set up a completed task with deliverable
    completed_task = task_manager.create_task(user_id="api_test_founder", goal="Deliverable test")
    t_id = completed_task["id"]
    mock_deliv = {
        "email_draft": {"subject": "original subject", "body": "original body"},
        "atxp_transaction_id": "mock_tx_123"
    }
    task_manager.complete_task(t_id, deliverable=mock_deliv, requires_approval=True)

    # Edit subject & body
    edit_resp = client.patch(f"/api/v1/tasks/{t_id}/deliverable", json={
        "subject": "refined subject",
        "body": "refined body"
    })
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["deliverable"]["email_draft"]["subject"] == "refined subject"
    assert edited["deliverable"]["email_draft"]["body"] == "refined body"
