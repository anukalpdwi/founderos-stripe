"""
Tests for the FounderOS-AI Stripe Proof-to-Pay Engine,
Verification Rules, Spending Controls, Idempotency, and Billing API.
"""
import uuid
import json
import hashlib
import hmac
import time
from unittest.mock import patch
from fastapi.testclient import TestClient

from main import app
from app.services.proof_to_pay import ProofToPayEngine
from app.services.stripe_billing import StripeBillingService


client = TestClient(app)


def _uid() -> str:
    return f"test_p2p_{uuid.uuid4().hex[:8]}"


def test_verification_rules_and_non_billable_protection():
    user_id = _uid()

    with patch.object(StripeBillingService, "report_meter_event", return_value={"success": True, "identifier": "me_1"}):
        with patch.object(StripeBillingService, "get_or_create_customer", return_value={"user_id": user_id, "stripe_customer_id": "cus_test_1"}):
            # 1. Verified prospect -> 2 credits
            p1 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="ProspectingAgent",
                action_type="prospect_discovery",
                task_description="Found Alice at Acme",
                success=True,
                authorized=True,
                evidence_reference="https://linkedin.com/in/alice-acme",
                dedup_fingerprint="acme:alice",
            )
            assert p1["verification_status"] == "verified"
            assert p1["credits_consumed"] == 2

            # 2. Duplicate prospect -> 0 credits (not billed)
            p2 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="ProspectingAgent",
                action_type="prospect_discovery",
                task_description="Found Alice at Acme again",
                success=True,
                authorized=True,
                evidence_reference="https://linkedin.com/in/alice-acme",
                dedup_fingerprint="acme:alice",
            )
            assert p2["verification_status"] == "duplicate"
            assert p2["credits_consumed"] == 0
            assert p2["billable_amount_cents"] == 0

            # 3. Incomplete prospect (no source) -> 0 credits
            p3 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="ProspectingAgent",
                action_type="prospect_discovery",
                task_description="Missing source",
                success=True,
                authorized=True,
                evidence_reference="",
            )
            assert p3["verification_status"] == "incomplete"
            assert p3["credits_consumed"] == 0

            # 4. Verified email -> 1 credit
            e1 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description="Sent email to alice@acme.com",
                success=True,
                authorized=True,
                evidence_reference="msg_abc123",
            )
            assert e1["verification_status"] == "verified"
            assert e1["credits_consumed"] == 1

            # 5. Failed email -> 0 credits
            e2 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description="Bounced email",
                success=False,
                authorized=True,
                evidence_reference="",
                error_reason="550 bounce",
            )
            assert e2["verification_status"] == "failed"
            assert e2["credits_consumed"] == 0

            # 6. Verified LinkedIn post -> 10 credits
            l1 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="LinkedInMarketingAgent",
                action_type="linkedin_post",
                task_description="Published launch post",
                success=True,
                authorized=True,
                evidence_reference="https://www.linkedin.com/feed/update/urn:li:share:999",
            )
            assert l1["verification_status"] == "verified"
            assert l1["credits_consumed"] == 10

            # 7. Unauthorized LinkedIn post -> 0 credits
            l2 = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="LinkedInMarketingAgent",
                action_type="linkedin_post",
                task_description="Unauthorized post",
                success=True,
                authorized=False,
                evidence_reference="urn:li:share:000",
            )
            assert l2["verification_status"] == "unauthorized"
            assert l2["credits_consumed"] == 0

    summary = ProofToPayEngine.get_usage_summary(user_id)
    assert summary["credits_used"] == 13  # 2 + 1 + 10
    assert summary["remaining_included_credits"] == 87
    assert summary["overage_credits"] == 0
    assert summary["verified_executions"] == 3
    assert summary["non_billable_executions"] == 4


def test_idempotency_prevents_double_billing():
    user_id = _uid()
    idem_key = f"idem_test_{uuid.uuid4().hex[:8]}"

    with patch.object(StripeBillingService, "report_meter_event", return_value={"success": True, "identifier": "me_2"}):
        with patch.object(StripeBillingService, "get_or_create_customer", return_value={"user_id": user_id, "stripe_customer_id": "cus_test_2"}):
            first = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description="Idempotent email",
                success=True,
                authorized=True,
                evidence_reference="msg_idem_1",
                idempotency_key=idem_key,
            )
            second = ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="EmailOutreachAgent",
                action_type="email_send",
                task_description="Idempotent email retry",
                success=True,
                authorized=True,
                evidence_reference="msg_idem_1",
                idempotency_key=idem_key,
            )

    assert first["id"] == second["id"]
    summary = ProofToPayEngine.get_usage_summary(user_id)
    assert summary["credits_used"] == 1


def test_overage_pricing_and_spending_controls():
    user_id = _uid()

    with patch.object(StripeBillingService, "report_meter_event", return_value={"success": True, "identifier": "me_3"}):
        with patch.object(StripeBillingService, "get_or_create_customer", return_value={"user_id": user_id, "stripe_customer_id": "cus_test_3"}):
            # 11 LinkedIn posts = 110 credits -> 10 overage credits = $1.00 overage
            for i in range(11):
                ProofToPayEngine.record_execution(
                    user_id=user_id,
                    agent_name="LinkedInMarketingAgent",
                    action_type="linkedin_post",
                    task_description=f"Post #{i}",
                    success=True,
                    authorized=True,
                    evidence_reference=f"urn:li:share:{i}_{user_id}",
                )

    summary = ProofToPayEngine.get_usage_summary(user_id)
    assert summary["credits_used"] == 110
    assert summary["remaining_included_credits"] == 0
    assert summary["overage_credits"] == 10
    assert summary["overage_charges_cents"] == 100  # $1.00
    assert summary["projected_total_cents"] == 5000  # $49.00 + $1.00

    # Set tight spending limit ($1.00 = 100 cents) and threshold (5 credits)
    ProofToPayEngine.update_spending_controls(
        user_id=user_id,
        spending_limit_cents=100,
        approval_threshold_credits=5,
    )

    # Attempting a 10-credit LinkedIn post should be blocked by spending limit
    blocked = ProofToPayEngine.estimate_and_reserve(
        user_id=user_id,
        agent_name="LinkedInMarketingAgent",
        action_type="linkedin_post",
        estimated_units=1,
    )
    assert blocked["allowed"] is False
    assert "Spending limit reached" in blocked["reason"]

    # Raise limit and check approval threshold (10 credits > 5 threshold -> requires_approval)
    ProofToPayEngine.update_spending_controls(user_id=user_id, spending_limit_cents=5000)
    needs_approval = ProofToPayEngine.estimate_and_reserve(
        user_id=user_id,
        agent_name="LinkedInMarketingAgent",
        action_type="linkedin_post",
        estimated_units=1,
    )
    assert needs_approval["allowed"] is False
    assert needs_approval["requires_approval"] is True


def test_billing_api_endpoints_and_webhook_idempotency():
    user_id = _uid()

    with patch.object(StripeBillingService, "report_meter_event", return_value={"success": True, "identifier": "me_api"}):
        with patch.object(StripeBillingService, "get_or_create_customer", return_value={"user_id": user_id, "stripe_customer_id": "cus_api_1"}):
            demo_res = client.post(f"/api/v1/billing/demo-mission/{user_id}")
            assert demo_res.status_code == 200
            data = demo_res.json()
            assert data["is_simulation"] is True
            assert len(data["executions"]) == 5

    sum_res = client.get(f"/api/v1/billing/summary/{user_id}")
    assert sum_res.status_code == 200
    s_json = sum_res.json()
    assert s_json["credits_used"] == 13  # 2 (prospect) + 1 (email) + 10 (linkedin)
    assert s_json["non_billable_executions"] == 2

    led_res = client.get(f"/api/v1/billing/ledger/{user_id}?status=verified")
    assert led_res.status_code == 200
    assert led_res.json()["count"] == 3

    # Test webhook duplicate suppression
    evt_payload = json.dumps({
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "invoice.paid",
        "data": {"object": {"id": "in_test_1", "customer": "cus_api_1"}},
    }).encode("utf-8")

    secret = "whsec_test_billing"
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), timestamp.encode() + b"." + evt_payload, hashlib.sha256).hexdigest()
    headers = {"Stripe-Signature": f"t={timestamp},v1={signature}"}
    with patch.dict("os.environ", {"STRIPE_WEBHOOK_SECRET": secret}):
        w1 = client.post("/api/v1/billing/webhook", content=evt_payload, headers=headers)
        assert w1.status_code == 200
        assert w1.json()["status"] == "processed"

        w2 = client.post("/api/v1/billing/webhook", content=evt_payload, headers=headers)
        assert w2.status_code == 200
        assert w2.json()["status"] == "duplicate_ignored"
