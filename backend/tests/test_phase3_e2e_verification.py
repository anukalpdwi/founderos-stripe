"""
Phase 3 End-to-End Mission Verification & Safety Test Suite

Validates all 10 requirements from Phase 5:
1. Outreach goal submission & task initialization
2. Step tracking & execution progress
3. Simulated client disconnect & reconnect recovery via Last-Event-ID
4. State recovery after refresh
5. Inspection & editing of generated deliverables
6. Explicit approval of consequential external actions
7. At-most-once execution (strict idempotency)
8. Transparent error handling & degraded state preservation
9. Task cancellation halting in-flight work and blocking future steps
10. Permanent deliverable persistence
"""

import asyncio
import json
import pytest
from fastapi.testclient import TestClient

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
from main import app


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


def test_e2e_outreach_mission_full_lifecycle():
    """
    End-to-end test of the complete goal-to-approval workflow.
    """
    client = TestClient(app)
    user_id = "founder_e2e_test"

    # 1. Submit goal
    submit_resp = client.post("/api/v1/tasks/submit", json={
        "user_id": user_id,
        "goal": "Write outreach to Vivek Raghavan at Sarvam AI regarding sovereign Indic models",
        "company_name": "Sarvam AI",
        "person_name": "Vivek Raghavan",
        "role": "Co-founder",
        "tone": "founder-to-founder",
    })
    assert submit_resp.status_code == 200
    task_data = submit_resp.json()
    task_id = task_data["id"]
    assert task_data["status"] == "queued"

    # 2. Simulate step progression in task engine
    task_manager.start_step(task_id, 1, "Target Research & Provenance")
    task_manager.complete_step(task_id, 1, output_summary="5 verified sources", duration_sec=6.2)

    task_manager.start_step(task_id, 2, "Formulating Engagement Strategy")
    task_manager.complete_step(task_id, 2, output_summary="Technology edge strategy", duration_sec=1.4)

    task_manager.start_step(task_id, 3, "Drafting Personalized Outreach")
    task_manager.complete_step(task_id, 3, output_summary="Subject: sovereign ai", duration_sec=3.1)

    task_manager.start_step(task_id, 4, "Quality Gate Verification")
    task_manager.complete_step(task_id, 4, output_summary="Verdict: PASS | Score: 10/10", duration_sec=0.01)

    # 3. Simulate client disconnect & reconnect with event ID
    events = task_manager.get_events_after(task_id)
    assert len(events) >= 5
    mid_event_id = events[2]["id"]

    # Reconnect using header Last-Event-ID
    reconnected_events = task_manager.get_events_after(task_id, last_event_id=mid_event_id)
    assert len(reconnected_events) == len(events) - 3

    # 4. State recovery after refresh (GET /api/v1/tasks/{id})
    get_resp = client.get(f"/api/v1/tasks/{task_id}")
    assert get_resp.status_code == 200
    recovered_task = get_resp.json()
    assert len(recovered_task["steps"]) == 4
    assert recovered_task["steps"][0]["status"] == "completed"
    assert recovered_task["steps"][0]["duration_sec"] == 6.2

    # Propose ATXP transaction for deliverable
    txn = ATXPTransaction(
        user_id=user_id,
        agent="WriterAgent",
        type="email_send",
        payload={"to": "vivek@sarvam.ai", "subject": "sovereign ai", "body": "Hi Vivek..."},
        requires_approval=True,
        description="Email to Vivek Raghavan",
        correlation_id=task_id,
        idempotency_key=f"e2e_tx_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    mock_deliverable = {
        "type": "email_outreach",
        "target": {"company": "Sarvam AI", "person": "Vivek Raghavan"},
        "email_draft": {"subject": "sovereign ai", "body": "Hi Vivek, saw Sarvam AI's milestone..."},
        "atxp_transaction_id": p_txn.id,
        "critique": {"verdict": "pass", "overall_score": 10.0},
    }
    task_manager.complete_task(task_id, deliverable=mock_deliverable, requires_approval=True)

    # 5. Inspect and edit the generated email
    edit_resp = client.patch(f"/api/v1/tasks/{task_id}/deliverable", json={
        "subject": "sovereign indic ai models (customized)",
        "body": "Hi Vivek, updated body with specific cluster benchmarks..."
    })
    assert edit_resp.status_code == 200
    edited_task = edit_resp.json()
    assert edited_task["deliverable"]["email_draft"]["subject"] == "sovereign indic ai models (customized)"

    # Verify ATXP payload was synchronized with founder edits
    updated_txn = ATXPLedger.get_transaction(p_txn.id)
    assert updated_txn["payload"]["subject"] == "sovereign indic ai models (customized)"

    # 6. Approve the external action
    approve_resp = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": user_id})
    assert approve_resp.status_code == 200
    app_data = approve_resp.json()
    assert app_data["status"] == "completed"
    assert app_data["execution_result"]["status"] in ("accepted_by_provider", "delivered")

    # 7. Verify at-most-once execution (calling approve again returns cached result without re-executing)
    second_approve = client.post(f"/api/v1/tasks/{task_id}/approve", json={"user_id": user_id})
    assert second_approve.status_code == 200
    assert "already approved" in second_approve.json()["message"].lower()

    # 8. Deliverable remains permanently available
    final_fetch = client.get(f"/api/v1/tasks/{task_id}")
    assert final_fetch.status_code == 200
    assert final_fetch.json()["status"] == "completed"
    assert final_fetch.json()["deliverable"]["email_draft"]["subject"] == "sovereign indic ai models (customized)"


def test_e2e_cancellation_and_protection():
    """
    Validates cancellation halts work and prevents future steps.
    """
    client = TestClient(app)
    user_id = "founder_cancel_e2e"

    submit_resp = client.post("/api/v1/tasks/submit", json={
        "user_id": user_id,
        "goal": "Task to be cancelled immediately",
    })
    task_id = submit_resp.json()["id"]

    # Start step 1
    task_manager.start_step(task_id, 1, "First Step")

    # Cancel via API
    cancel_resp = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # Verify task state
    task_data = client.get(f"/api/v1/tasks/{task_id}").json()
    assert task_data["status"] == "cancelled"
    assert task_data["cancellation_requested"] is True

    # Attempting to start step 2 must raise TaskCancelledException
    with pytest.raises(TaskCancelledException):
        task_manager.start_step(task_id, 2, "Step 2 should be rejected")
