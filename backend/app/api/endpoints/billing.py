"""
Stripe Proof-to-Pay Billing & Auditable Execution Ledger API endpoints.
"""
import os
import uuid
import logging
import stripe
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, Request, Header, Query
from pydantic import BaseModel, Field

from app.services.stripe_billing import StripeBillingService
from app.services.proof_to_pay import ProofToPayEngine
from app.services.auth_service import get_current_user

logger = logging.getLogger("billing_api")
router = APIRouter()


def _verify_billing_access(user_id: str, authorization: Optional[str]) -> None:
    """Enforce JWT ownership check in production or whenever Authorization is supplied."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    require_auth = os.getenv("ENVIRONMENT", "").lower() == "production" or os.getenv("REQUIRE_BILLING_AUTH", "").lower() == "true"
    if not token:
        if require_auth:
            raise HTTPException(status_code=401, detail="Authentication required for billing.")
        return
    user = get_current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid authentication token.")
    if user.id != user_id:
        raise HTTPException(status_code=403, detail="Cannot access another user's billing data.")


def _authenticated_billing_user(authorization: Optional[str]) -> str:
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = get_current_user(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to manage your subscription.")
    return user.id


def _billing_frontend_url() -> str:
    return os.getenv("FOUNDEROS_PUBLIC_URL", "http://localhost:3000").rstrip("/")


# ============================================================================
# PYDANTIC REQUEST & RESPONSE MODELS
# ============================================================================

class CheckoutSessionRequest(BaseModel):
    user_id: str
    success_url: str
    cancel_url: str
    email: Optional[str] = ""
    name: Optional[str] = ""


class CheckoutSessionResponse(BaseModel):
    checkout_url: str
    session_id: str


class CheckoutSyncRequest(BaseModel):
    session_id: str
    user_id: Optional[str] = None


class PortalSessionRequest(BaseModel):
    user_id: str
    return_url: str


class PortalSessionResponse(BaseModel):
    portal_url: str


class SpendingControlsRequest(BaseModel):
    spending_limit_cents: Optional[int] = Field(default=None, ge=0)
    approval_threshold_credits: Optional[int] = Field(default=None, ge=1)


class EstimateBudgetRequest(BaseModel):
    user_id: str
    agent_name: str
    action_type: str
    estimated_units: int = Field(default=1, ge=1)
    correlation_id: Optional[str] = ""


class BillingSummaryResponse(BaseModel):
    user_id: str
    subscription_status: str
    stripe_customer_id: Optional[str] = None
    stripe_subscription_id: Optional[str] = None
    plan_name: str
    monthly_base_cents: int
    included_credits: int
    credits_used: int
    reserved_credits: int
    remaining_included_credits: int
    overage_credits: int
    overage_rate_cents: int
    overage_charges_cents: int
    projected_total_cents: int
    spending_limit_cents: int
    approval_threshold_credits: int
    verified_executions: int
    non_billable_executions: int
    saved_from_non_billable_cents: int
    agent_breakdown: List[Dict[str, Any]]
    stripe_sandbox_configured: bool = True
    stripe_webhook_configured: bool = False
    stripe_mode: str = "test"


class LedgerResponse(BaseModel):
    executions: List[Dict[str, Any]]
    count: int


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.get("/summary/{user_id}", response_model=BillingSummaryResponse)
async def get_billing_summary(user_id: str, authorization: Optional[str] = Header(default=None)):
    """Get subscription status, credit allowance, usage breakdown, and spending controls."""
    _verify_billing_access(user_id, authorization)
    summary = ProofToPayEngine.get_usage_summary(user_id)
    summary["stripe_sandbox_configured"] = StripeBillingService.is_configured()
    summary["stripe_webhook_configured"] = bool(os.getenv("STRIPE_WEBHOOK_SECRET", ""))
    summary["stripe_mode"] = "live" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_live_") else "test"
    return BillingSummaryResponse(**summary)


@router.get("/ledger/{user_id}", response_model=LedgerResponse)
async def get_execution_ledger(
    user_id: str,
    agent: Optional[str] = Query(default="all"),
    status: Optional[str] = Query(default="all"),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    authorization: Optional[str] = Header(default=None),
):
    """Get auditable Proof-of-Work execution ledger with filters."""
    _verify_billing_access(user_id, authorization)
    rows = ProofToPayEngine.get_execution_ledger(
        user_id=user_id,
        agent_filter=agent,
        status_filter=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return LedgerResponse(executions=rows, count=len(rows))


@router.get("/invoice-preview/{user_id}")
async def get_invoice_preview(user_id: str, authorization: Optional[str] = Header(default=None)):
    """Get upcoming Stripe Invoice Preview and reconcile against local Proof-of-Pay ledger."""
    _verify_billing_access(user_id, authorization)
    preview = StripeBillingService.get_upcoming_invoice_preview(user_id)
    reconciliation = ProofToPayEngine.reconcile_ledger_with_stripe(user_id)
    return {
        "invoice_preview": preview,
        "reconciliation": reconciliation,
    }


@router.get("/history/{user_id}")
async def get_billing_history(user_id: str, authorization: Optional[str] = Header(default=None)):
    """List Stripe invoices for the customer."""
    _verify_billing_access(user_id, authorization)
    invoices = StripeBillingService.get_billing_history(user_id)
    return {"invoices": invoices}


@router.post("/checkout", response_model=CheckoutSessionResponse)
async def create_checkout_session(req: CheckoutSessionRequest, authorization: Optional[str] = Header(default=None)):
    """Create a Stripe Checkout Session for the $49/mo + metered Proof-to-Pay plan."""
    user_id = _authenticated_billing_user(authorization)
    if user_id != req.user_id:
        raise HTTPException(status_code=403, detail="Cannot purchase for another user.")
    try:
        res = StripeBillingService.create_checkout_session(
            user_id=user_id,
            success_url=f"{_billing_frontend_url()}/dashboard?checkout_session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{_billing_frontend_url()}/dashboard?checkout_cancelled=1",
            email=req.email or "",
            name=req.name or "",
        )
        return CheckoutSessionResponse(**res)
    except Exception as e:
        logger.error(f"Checkout session creation failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/checkout/sync")
async def sync_checkout_session(req: CheckoutSyncRequest, authorization: Optional[str] = Header(default=None)):
    """Sync Stripe Checkout Session state into local database after redirect."""
    user_id = _authenticated_billing_user(authorization)
    if req.user_id and req.user_id != user_id:
        raise HTTPException(status_code=403, detail="Cannot sync another user's subscription.")
    try:
        res = StripeBillingService.sync_checkout_session(req.session_id, user_id)
        return {"status": "synced", "customer": res}
    except Exception as e:
        logger.error(f"Checkout sync failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/portal", response_model=PortalSessionResponse)
async def create_portal_session(req: PortalSessionRequest, authorization: Optional[str] = Header(default=None)):
    """Create a Stripe Customer Portal session for managing subscription."""
    user_id = _authenticated_billing_user(authorization)
    if user_id != req.user_id:
        raise HTTPException(status_code=403, detail="Cannot manage another user's subscription.")
    try:
        res = StripeBillingService.create_portal_session(user_id, f"{_billing_frontend_url()}/dashboard")
        return PortalSessionResponse(**res)
    except Exception as e:
        logger.error(f"Portal session creation failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/spending-controls/{user_id}", response_model=BillingSummaryResponse)
async def update_spending_controls(user_id: str, req: SpendingControlsRequest, authorization: Optional[str] = Header(default=None)):
    """Update customer-defined spending limit and approval threshold."""
    _verify_billing_access(user_id, authorization)
    summary = ProofToPayEngine.update_spending_controls(
        user_id=user_id,
        spending_limit_cents=req.spending_limit_cents,
        approval_threshold_credits=req.approval_threshold_credits,
    )
    summary["stripe_sandbox_configured"] = StripeBillingService.is_configured()
    summary["stripe_webhook_configured"] = bool(os.getenv("STRIPE_WEBHOOK_SECRET", ""))
    summary["stripe_mode"] = "live" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_live_") else "test"
    return BillingSummaryResponse(**summary)


@router.post("/estimate")
async def estimate_and_reserve_budget(req: EstimateBudgetRequest, authorization: Optional[str] = Header(default=None)):
    """Pre-execution spending control check and credit reservation."""
    _verify_billing_access(req.user_id, authorization)
    return ProofToPayEngine.estimate_and_reserve(
        user_id=req.user_id,
        agent_name=req.agent_name,
        action_type=req.action_type,
        estimated_units=req.estimated_units,
        correlation_id=req.correlation_id or "",
    )


@router.post("/retry-sync/{user_id}")
async def retry_failed_stripe_syncs(user_id: str, authorization: Optional[str] = Header(default=None)):
    """Retry failed Stripe Billing Meter sync events."""
    _verify_billing_access(user_id, authorization)
    return ProofToPayEngine.retry_failed_syncs(user_id)


@router.post("/test-clock-renewal/{user_id}")
async def simulate_test_clock_renewal(user_id: str, authorization: Optional[str] = Header(default=None)):
    """Simulate a 32-day subscription renewal using Stripe Test Clocks in Stripe Sandbox."""
    _verify_billing_access(user_id, authorization)
    try:
        return StripeBillingService.simulate_test_clock_renewal(user_id)
    except Exception as e:
        logger.error(f"Test Clock simulation failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/demo-mission/{user_id}")
async def run_simulated_proof_to_pay_demo(user_id: str, authorization: Optional[str] = Header(default=None)):
    """
    Simulate a multi-agent Proof-to-Pay mission (clearly tagged as simulated demo data):
    - 1 verified prospect (2 credits)
    - 1 verified sent email (1 credit)
    - 1 verified LinkedIn post (10 credits)
    - 1 failed email send (0 credits — not billed)
    - 1 duplicate prospect (0 credits — not billed)
    """
    _verify_billing_access(user_id, authorization)
    if os.getenv("STRIPE_SECRET_KEY", "").strip().startswith("sk_live_"):
        raise HTTPException(status_code=403, detail="Demo simulation is disabled when using live Stripe keys.")
    run_id = uuid.uuid4().hex[:8]
    StripeBillingService.get_or_create_customer(user_id)
    events = [
        ProofToPayEngine.record_execution(
            user_id=user_id,
            agent_name="ProspectingAgent",
            action_type="prospect_discovery",
            task_description="[Demo Simulation] Discovered SaaS founder Jane Doe (Acme AI)",
            success=True,
            authorized=True,
            evidence_reference="https://www.linkedin.com/in/jane-doe-acme-demo",
            idempotency_key=f"demo_{run_id}_prospect_1",
            dedup_fingerprint=f"demo_acme_{run_id}",
            metadata={"is_demo_simulation": True},
        ),
        ProofToPayEngine.record_execution(
            user_id=user_id,
            agent_name="ProspectingAgent",
            action_type="prospect_discovery",
            task_description="[Demo Simulation] Duplicate prospect Jane Doe (Acme AI)",
            success=True,
            authorized=True,
            evidence_reference="https://www.linkedin.com/in/jane-doe-acme-demo",
            idempotency_key=f"demo_{run_id}_prospect_dup",
            dedup_fingerprint=f"demo_acme_{run_id}",
            metadata={"is_demo_simulation": True},
        ),
        ProofToPayEngine.record_execution(
            user_id=user_id,
            agent_name="EmailOutreachAgent",
            action_type="email_send",
            task_description="[Demo Simulation] Sent personalized outreach to jane@acme.ai",
            success=True,
            authorized=True,
            evidence_reference=f"msg_demo_{run_id}",
            idempotency_key=f"demo_{run_id}_email_1",
            metadata={"is_demo_simulation": True},
        ),
        ProofToPayEngine.record_execution(
            user_id=user_id,
            agent_name="EmailOutreachAgent",
            action_type="email_send",
            task_description="[Demo Simulation] Bounced outreach to invalid@nowhere.test",
            success=False,
            authorized=True,
            evidence_reference="",
            idempotency_key=f"demo_{run_id}_email_fail",
            error_reason="550 5.1.1 Mailbox unavailable (not billed)",
            metadata={"is_demo_simulation": True},
        ),
        ProofToPayEngine.record_execution(
            user_id=user_id,
            agent_name="LinkedInMarketingAgent",
            action_type="linkedin_post",
            task_description="[Demo Simulation] Published FounderOS launch post on LinkedIn",
            success=True,
            authorized=True,
            evidence_reference=f"https://www.linkedin.com/feed/update/urn:li:share:{run_id}",
            idempotency_key=f"demo_{run_id}_li_1",
            metadata={"is_demo_simulation": True},
        ),
    ]
    return {
        "is_simulation": True,
        "message": "Simulated Proof-to-Pay mission completed (3 verified executions billed, 2 failed/duplicate executions at $0.00).",
        "executions": events,
    }


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: Optional[str] = Header(default=None, alias="Stripe-Signature"),
):
    """Stripe Webhook endpoint for subscription and payment synchronization."""
    payload = await request.body()
    try:
        return StripeBillingService.handle_webhook(payload, stripe_signature)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature or configuration.") from exc
    except (stripe.StripeError, RuntimeError) as exc:
        logger.error("Stripe webhook processing failed: %s", exc)
        raise HTTPException(status_code=503, detail="Webhook processing failed; Stripe should retry.") from exc
