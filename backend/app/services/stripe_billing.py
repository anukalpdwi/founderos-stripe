"""
Stripe Sandbox Billing Service for FounderOS-AI Proof-to-Pay Engine.

Manages:
- Automatic idempotent provisioning of Stripe Product, $49/mo Base Price,
  3 Capability Billing Meters, and Graduated Execution Credits Price (100 free, $0.10/credit).
- Stripe Checkout Sessions & Customer Portal Sessions.
- Real-time Stripe Billing Meter Event reporting.
- Stripe Upcoming Invoice Preview.
- Webhook signature verification & idempotent event synchronization.
- Stripe Test Clocks for subscription renewal simulation.
"""
import os
import json
import uuid
import time
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List

import stripe
from app.db.database import get_db_connection

logger = logging.getLogger("stripe_billing")

# Pricing constants (Hackathon Proof-to-Pay specification)
BASE_SUBSCRIPTION_CENTS = 4900          # $49.00 / month
INCLUDED_MONTHLY_CREDITS = 100          # 100 credits included per month
OVERAGE_RATE_CENTS_PER_CREDIT = 10      # $0.10 / additional credit

# Meter event names
METER_EXECUTION_CREDITS = "founderos_execution_credits"
METER_VERIFIED_PROSPECT = "founderos_verified_prospect"
METER_SENT_EMAIL = "founderos_sent_email"
METER_PUBLISHED_LINKEDIN = "founderos_published_linkedin_post"


def _meta_get(obj: Any, key: str) -> Optional[str]:
    meta = getattr(obj, "metadata", None)
    if meta is None:
        return None
    if hasattr(meta, "to_dict"):
        return meta.to_dict().get(key)
    if isinstance(meta, dict):
        return meta.get(key)
    return None


def _configure_stripe() -> Optional[str]:
    """Ensure stripe.api_key is loaded from server-side environment variables."""
    api_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if api_key:
        stripe.api_key = api_key
    return api_key or None


def _get_catalog_value(key: str) -> Optional[str]:
    mode = "live" if (_configure_stripe() or "").startswith("sk_live_") else "test"
    conn = get_db_connection()
    row = conn.execute("SELECT value FROM stripe_catalog_config WHERE key = ?", (f"{mode}:{key}",)).fetchone()
    if not row and mode == "test":
        # Existing sandbox installations stored unprefixed catalog IDs.
        row = conn.execute("SELECT value FROM stripe_catalog_config WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else None


def _set_catalog_value(key: str, value: str) -> None:
    mode = "live" if (_configure_stripe() or "").startswith("sk_live_") else "test"
    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO stripe_catalog_config (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (f"{mode}:{key}", value, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()


class StripeBillingService:
    """Server-side Stripe Billing integration; mode follows STRIPE_SECRET_KEY."""

    @classmethod
    def is_configured(cls) -> bool:
        return bool(_configure_stripe())

    @classmethod
    def ensure_catalog_provisioned(cls) -> Dict[str, str]:
        """
        Idempotently provision the FounderOS-AI Product, $49/mo Base Price,
        3 Capability Meters, and Graduated Credits Meter + Price in Stripe Sandbox.
        """
        api_key = _configure_stripe()
        if not api_key:
            raise RuntimeError("STRIPE_SECRET_KEY is not configured in server environment.")

        keys = [
            "product_id",
            "base_price_id",
            "credits_meter_id",
            "credits_price_id",
            "prospect_meter_id",
            "prospect_price_id",
            "email_meter_id",
            "email_price_id",
            "linkedin_meter_id",
            "linkedin_price_id",
        ]
        cached = {k: _get_catalog_value(k) for k in keys}
        if all(cached.values()):
            return cached  # type: ignore

        # 1. Product
        product_id = cached.get("product_id")
        if not product_id:
            products = stripe.Product.list(limit=20, active=True)
            existing_prod = next(
                (p for p in products.auto_paging_iter() if _meta_get(p, "founderos_catalog") == "proof_to_pay_v1"),
                None,
            )
            if existing_prod:
                product_id = existing_prod.id
            else:
                prod = stripe.Product.create(
                    name="FounderOS-AI Workforce",
                    description="Agentic AI workforce with Proof-to-Pay verified execution billing ($49/mo + 100 credits included, $0.10/extra credit).",
                    metadata={"founderos_catalog": "proof_to_pay_v1"},
                )
                product_id = prod.id
            _set_catalog_value("product_id", product_id)

        # 2. Base $49/mo recurring price
        base_price_id = cached.get("base_price_id")
        if not base_price_id:
            prices = stripe.Price.list(product=product_id, active=True, limit=20)
            existing_base = next(
                (p for p in prices.data if _meta_get(p, "founderos_tier") == "base_49"),
                None,
            )
            if existing_base:
                base_price_id = existing_base.id
            else:
                bp = stripe.Price.create(
                    product=product_id,
                    currency="usd",
                    unit_amount=BASE_SUBSCRIPTION_CENTS,
                    recurring={"interval": "month"},
                    nickname="FounderOS Base ($49/mo, 100 credits included)",
                    metadata={"founderos_tier": "base_49"},
                )
                base_price_id = bp.id
            _set_catalog_value("base_price_id", base_price_id)

        # Helper to ensure a Stripe Billing Meter exists
        def _ensure_meter(event_name: str, display_name: str, cache_key: str) -> str:
            mid = cached.get(cache_key)
            if mid:
                return mid
            meters = stripe.billing.Meter.list(limit=50, status="active")
            existing_m = next((m for m in meters.data if m.event_name == event_name), None)
            if existing_m:
                mid = existing_m.id
            else:
                m = stripe.billing.Meter.create(
                    display_name=display_name,
                    event_name=event_name,
                    default_aggregation={"formula": "sum"},
                    customer_mapping={"event_payload_key": "stripe_customer_id", "type": "by_id"},
                    value_settings={"event_payload_key": "value"},
                )
                mid = m.id
            _set_catalog_value(cache_key, mid)
            return mid

        # 3. Provision 4 Meters (1 Graduated Credits + 3 Capability Meters)
        credits_meter_id = _ensure_meter(
            METER_EXECUTION_CREDITS, "FounderOS Execution Credits", "credits_meter_id"
        )
        prospect_meter_id = _ensure_meter(
            METER_VERIFIED_PROSPECT, "FounderOS Verified Prospects", "prospect_meter_id"
        )
        email_meter_id = _ensure_meter(
            METER_SENT_EMAIL, "FounderOS Verified Sent Emails", "email_meter_id"
        )
        linkedin_meter_id = _ensure_meter(
            METER_PUBLISHED_LINKEDIN, "FounderOS Published LinkedIn Posts", "linkedin_meter_id"
        )

        # 4. Graduated Metered Price for Execution Credits (0-100 = $0.00, 101+ = $0.10/credit)
        credits_price_id = cached.get("credits_price_id")
        if not credits_price_id:
            prices = stripe.Price.list(product=product_id, active=True, limit=30)
            existing_cp = next(
                (p for p in prices.data if _meta_get(p, "founderos_tier") == "graduated_credits"),
                None,
            )
            if existing_cp:
                credits_price_id = existing_cp.id
            else:
                cp = stripe.Price.create(
                    product=product_id,
                    currency="usd",
                    billing_scheme="tiered",
                    tiers_mode="graduated",
                    tiers=[
                        {"up_to": INCLUDED_MONTHLY_CREDITS, "unit_amount": 0},
                        {"up_to": "inf", "unit_amount": OVERAGE_RATE_CENTS_PER_CREDIT},
                    ],
                    recurring={
                        "interval": "month",
                        "usage_type": "metered",
                        "meter": credits_meter_id,
                    },
                    nickname="Execution Credits (100 included, $0.10/credit overage)",
                    metadata={"founderos_tier": "graduated_credits"},
                )
                credits_price_id = cp.id
            _set_catalog_value("credits_price_id", credits_price_id)

        # 5. $0.00 Metered Prices for the 3 Capability Meters (for multi-meter subscription tracking)
        def _ensure_zero_meter_price(meter_id: str, tier_tag: str, nickname: str, cache_key: str) -> str:
            pid = cached.get(cache_key)
            if pid:
                return pid
            prices = stripe.Price.list(product=product_id, active=True, limit=30)
            existing_p = next(
                (p for p in prices.data if _meta_get(p, "founderos_tier") == tier_tag),
                None,
            )
            if existing_p:
                pid = existing_p.id
            else:
                p = stripe.Price.create(
                    product=product_id,
                    currency="usd",
                    unit_amount=0,
                    recurring={
                        "interval": "month",
                        "usage_type": "metered",
                        "meter": meter_id,
                    },
                    nickname=nickname,
                    metadata={"founderos_tier": tier_tag},
                )
                pid = p.id
            _set_catalog_value(cache_key, pid)
            return pid

        prospect_price_id = _ensure_zero_meter_price(
            prospect_meter_id, "meter_prospect", "Verified Prospects Meter (2 credits each)", "prospect_price_id"
        )
        email_price_id = _ensure_zero_meter_price(
            email_meter_id, "meter_email", "Sent Emails Meter (1 credit each)", "email_price_id"
        )
        linkedin_price_id = _ensure_zero_meter_price(
            linkedin_meter_id, "meter_linkedin", "Published LinkedIn Posts Meter (10 credits each)", "linkedin_price_id"
        )

        return {
            "product_id": product_id,
            "base_price_id": base_price_id,
            "credits_meter_id": credits_meter_id,
            "credits_price_id": credits_price_id,
            "prospect_meter_id": prospect_meter_id,
            "prospect_price_id": prospect_price_id,
            "email_meter_id": email_meter_id,
            "email_price_id": email_price_id,
            "linkedin_meter_id": linkedin_meter_id,
            "linkedin_price_id": linkedin_price_id,
        }

    @classmethod
    def get_billing_customer(cls, user_id: str) -> Optional[Dict[str, Any]]:
        conn = get_db_connection()
        row = conn.execute("SELECT * FROM billing_customers WHERE user_id = ?", (user_id,)).fetchone()
        conn.close()
        if not row:
            return None
        mode = "live" if (_configure_stripe() or "").startswith("sk_live_") else "test"
        return dict(row) if row["stripe_mode"] == mode else None

    @classmethod
    def get_or_create_customer(
        cls, user_id: str, email: str = "", name: str = ""
    ) -> Dict[str, Any]:
        """Ensure a customer exists in the same Stripe mode as the configured key."""
        api_key = _configure_stripe() or ""
        mode = "live" if api_key.startswith("sk_live_") else "test"
        existing = cls.get_billing_customer(user_id)
        if existing and existing.get("stripe_customer_id") and existing.get("stripe_mode", "test") == mode:
            return existing

        # Look up user email/name from users table if not provided
        if not email:
            conn = get_db_connection()
            u = conn.execute("SELECT email, name FROM users WHERE id = ?", (user_id,)).fetchone()
            conn.close()
            if u:
                email = u["email"] or ""
                name = name or u["name"] or ""

        stripe_cust_id = existing.get("stripe_customer_id") if existing and existing.get("stripe_mode", "test") == mode else None
        if not stripe_cust_id and cls.is_configured():
            cust = stripe.Customer.create(
                email=email or None,
                name=name or f"Founder ({user_id[:8]})",
                metadata={"founderos_user_id": user_id},
                idempotency_key=f"founderos_customer_{mode}_{user_id}",
            )
            stripe_cust_id = cust.id

        now_iso = datetime.now(timezone.utc).isoformat()
        conn = get_db_connection()
        conn.execute(
            """
            INSERT INTO billing_customers (
                user_id, stripe_customer_id, stripe_mode, stripe_subscription_status,
                plan_name, monthly_base_cents, included_credits,
                overage_rate_cents, spending_limit_cents, approval_threshold_credits,
                updated_at
            ) VALUES (?, ?, ?, 'inactive', 'FounderOS AI Workforce', ?, ?, ?, 5000, 20, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                stripe_customer_id = excluded.stripe_customer_id,
                stripe_mode = excluded.stripe_mode,
                stripe_subscription_id = CASE WHEN billing_customers.stripe_mode=excluded.stripe_mode THEN billing_customers.stripe_subscription_id ELSE NULL END,
                stripe_subscription_status = CASE WHEN billing_customers.stripe_mode=excluded.stripe_mode THEN billing_customers.stripe_subscription_status ELSE 'inactive' END,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                stripe_cust_id,
                mode,
                BASE_SUBSCRIPTION_CENTS,
                INCLUDED_MONTHLY_CREDITS,
                OVERAGE_RATE_CENTS_PER_CREDIT,
                now_iso,
            ),
        )
        conn.commit()
        conn.close()
        return cls.get_billing_customer(user_id) or {}

    @classmethod
    def create_checkout_session(
        cls,
        user_id: str,
        success_url: str,
        cancel_url: str,
        email: str = "",
        name: str = "",
    ) -> Dict[str, Any]:
        """Create a Stripe Checkout Session for the $49/mo + metered Proof-to-Pay subscription."""
        if not cls.is_configured():
            raise RuntimeError("Stripe secret key is not configured.")

        existing = cls.get_billing_customer(user_id)
        current_mode = "live" if (stripe.api_key or "").startswith("sk_live_") else "test"
        if existing and existing.get("stripe_mode", "test") == current_mode and existing.get("stripe_subscription_status") in {"active", "trialing"}:
            raise ValueError("Your FounderOS subscription is already active. Use Manage Subscription instead.")

        catalog = cls.ensure_catalog_provisioned()
        cust = cls.get_or_create_customer(user_id, email=email, name=name)
        stripe_customer_id = cust["stripe_customer_id"]

        session = stripe.checkout.Session.create(
            customer=stripe_customer_id,
            mode="subscription",
            line_items=[
                {"price": catalog["base_price_id"], "quantity": 1},
                {"price": catalog["credits_price_id"]},
                {"price": catalog["prospect_price_id"]},
                {"price": catalog["email_price_id"]},
                {"price": catalog["linkedin_price_id"]},
            ],
            subscription_data={
                "metadata": {"founderos_user_id": user_id},
            },
            metadata={"founderos_user_id": user_id},
            success_url=success_url,
            cancel_url=cancel_url,
            allow_promotion_codes=True,
            branding_settings={"display_name": os.getenv("FOUNDEROS_PLATFORM_DISPLAY_NAME", "FounderOS AI")},
            idempotency_key=f"founderos_subscription_{user_id}_{uuid.uuid4().hex}",
        )
        return {"checkout_url": session.url, "session_id": session.id}

    @classmethod
    def sync_checkout_session(cls, session_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Sync subscription status immediately after Checkout redirect (or webhook)."""
        if not cls.is_configured():
            raise RuntimeError("Stripe secret key is not configured.")

        session = stripe.checkout.Session.retrieve(session_id, expand=["subscription"]).to_dict()
        session_owner = (session.get("metadata") or {}).get("founderos_user_id")
        if user_id and session_owner != user_id:
            raise ValueError("Checkout Session does not belong to this user.")
        if session.get("mode") != "subscription":
            raise ValueError("Checkout Session is not a subscription.")
        if session.get("status") != "complete":
            raise ValueError("Checkout is not complete yet.")
        sub = session.get("subscription")
        uid = user_id or session_owner
        customer = session.get("customer")
        cust_id = customer if isinstance(customer, str) else (customer or {}).get("id")

        if not uid and cust_id:
            conn = get_db_connection()
            row = conn.execute(
                "SELECT user_id FROM billing_customers WHERE stripe_customer_id = ?", (cust_id,)
            ).fetchone()
            conn.close()
            if row:
                uid = row["user_id"]

        if uid and sub:
            sub_obj = sub if not isinstance(sub, str) else stripe.Subscription.retrieve(sub)
            cls._upsert_subscription_state(uid, cust_id, sub_obj)
            return cls.get_billing_customer(uid) or {}
        raise ValueError("Completed Checkout has no subscription to sync.")

    @classmethod
    def _upsert_subscription_state(cls, user_id: str, customer_id: str, sub: Any) -> None:
        p_start = None
        p_end = None
        # Stripe API >= 2025 puts period on subscription items or subscription
        items = sub.get("items", {}).get("data", []) if isinstance(sub, dict) else getattr(sub.items, "data", [])
        raw_start = sub.get("current_period_start") if isinstance(sub, dict) else getattr(sub, "current_period_start", None)
        raw_end = sub.get("current_period_end") if isinstance(sub, dict) else getattr(sub, "current_period_end", None)
        if not raw_start and items:
            first_item = items[0]
            raw_start = first_item.get("current_period_start") if isinstance(first_item, dict) else getattr(first_item, "current_period_start", None)
            raw_end = first_item.get("current_period_end") if isinstance(first_item, dict) else getattr(first_item, "current_period_end", None)
        if raw_start:
            p_start = datetime.fromtimestamp(raw_start, tz=timezone.utc).isoformat()
        if raw_end:
            p_end = datetime.fromtimestamp(raw_end, tz=timezone.utc).isoformat()

        sub_id = sub.get("id") if isinstance(sub, dict) else sub.id
        sub_status = sub.get("status") if isinstance(sub, dict) else sub.status
        now_iso = datetime.now(timezone.utc).isoformat()

        conn = get_db_connection()
        conn.execute(
            """
            INSERT INTO billing_customers (
                user_id, stripe_customer_id, stripe_mode, stripe_subscription_id,
                stripe_subscription_status, current_period_start, current_period_end, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                stripe_customer_id = excluded.stripe_customer_id,
                stripe_mode = excluded.stripe_mode,
                stripe_subscription_id = excluded.stripe_subscription_id,
                stripe_subscription_status = excluded.stripe_subscription_status,
                current_period_start = COALESCE(excluded.current_period_start, billing_customers.current_period_start),
                current_period_end = COALESCE(excluded.current_period_end, billing_customers.current_period_end),
                updated_at = excluded.updated_at
            """,
            (user_id, customer_id, "live" if (_configure_stripe() or "").startswith("sk_live_") else "test", sub_id, sub_status, p_start, p_end, now_iso),
        )
        conn.commit()
        conn.close()

    @classmethod
    def create_portal_session(cls, user_id: str, return_url: str) -> Dict[str, Any]:
        """Create a Stripe Customer Portal session for managing subscription & payment methods."""
        if not cls.is_configured():
            raise RuntimeError("Stripe secret key is not configured.")
        cust = cls.get_or_create_customer(user_id)
        session = stripe.billing_portal.Session.create(
            customer=cust["stripe_customer_id"],
            return_url=return_url,
        )
        return {"portal_url": session.url}

    @classmethod
    def report_meter_event(
        cls,
        stripe_customer_id: str,
        event_name: str,
        value: int,
        idempotency_key: str,
    ) -> Dict[str, Any]:
        """Send a verified usage event to Stripe Billing Meters."""
        if not cls.is_configured():
            return {"success": False, "error": "STRIPE_SECRET_KEY not configured"}
        if not stripe_customer_id:
            return {"success": False, "error": "Missing stripe_customer_id"}

        try:
            evt = stripe.billing.MeterEvent.create(
                event_name=event_name,
                payload={
                    "stripe_customer_id": stripe_customer_id,
                    "value": str(int(value)),
                },
                identifier=idempotency_key,
                timestamp=int(time.time()),
            )
            return {"success": True, "identifier": getattr(evt, "identifier", idempotency_key)}
        except stripe.StripeError as e:
            logger.error(f"Stripe MeterEvent error ({event_name}): {e}")
            return {"success": False, "error": str(e)}

    @classmethod
    def get_upcoming_invoice_preview(cls, user_id: str) -> Dict[str, Any]:
        """Fetch real upcoming Stripe Invoice Preview if subscription exists, else return structured preview."""
        cust = cls.get_billing_customer(user_id)
        if not cust or not cust.get("stripe_customer_id") or not cust.get("stripe_subscription_id"):
            return {
                "source": "estimated_local",
                "currency": "usd",
                "base_subscription_cents": BASE_SUBSCRIPTION_CENTS,
                "overage_cents": 0,
                "total_due_cents": BASE_SUBSCRIPTION_CENTS,
                "lines": [
                    {
                        "description": "FounderOS Base ($49/mo, 100 credits included)",
                        "amount_cents": BASE_SUBSCRIPTION_CENTS,
                        "quantity": 1,
                    }
                ],
                "note": "Subscribe via Stripe Checkout to view live Stripe Invoice Preview.",
            }

        if not cls.is_configured():
            return {"source": "unavailable", "error": "Stripe not configured"}

        try:
            inv = stripe.Invoice.create_preview(
                customer=cust["stripe_customer_id"],
                subscription=cust["stripe_subscription_id"],
            )
            lines = []
            for line in (inv.lines.data if inv.lines else []):
                lines.append({
                    "description": line.description or "Subscription item",
                    "amount_cents": line.amount,
                    "quantity": line.quantity,
                })
            return {
                "source": "stripe_live" if (stripe.api_key or "").startswith("sk_live_") else "stripe_test",
                "currency": inv.currency,
                "total_due_cents": inv.amount_due,
                "subtotal_cents": inv.subtotal,
                "period_start": datetime.fromtimestamp(inv.period_start, tz=timezone.utc).isoformat() if inv.period_start else None,
                "period_end": datetime.fromtimestamp(inv.period_end, tz=timezone.utc).isoformat() if inv.period_end else None,
                "lines": lines,
            }
        except stripe.StripeError as e:
            logger.warning(f"Stripe Invoice.create_preview fallback: {e}")
            return {
                "source": "estimated_local",
                "currency": "usd",
                "total_due_cents": BASE_SUBSCRIPTION_CENTS,
                "lines": [],
                "error": str(e),
            }

    @classmethod
    def get_billing_history(cls, user_id: str) -> List[Dict[str, Any]]:
        """Retrieve real Stripe Invoices for the customer."""
        cust = cls.get_billing_customer(user_id)
        if not cust or not cust.get("stripe_customer_id") or not cls.is_configured():
            return []
        try:
            invs = stripe.Invoice.list(customer=cust["stripe_customer_id"], limit=12)
            return [
                {
                    "id": inv.id,
                    "number": inv.number,
                    "status": inv.status,
                    "amount_paid_cents": inv.amount_paid,
                    "amount_due_cents": inv.amount_due,
                    "currency": inv.currency,
                    "created_at": datetime.fromtimestamp(inv.created, tz=timezone.utc).isoformat(),
                    "hosted_invoice_url": inv.hosted_invoice_url,
                    "invoice_pdf": inv.invoice_pdf,
                }
                for inv in invs.data
            ]
        except stripe.StripeError as e:
            logger.warning(f"Failed to list Stripe invoices: {e}")
            return []

    @classmethod
    def handle_webhook(cls, payload: bytes, sig_header: Optional[str]) -> Dict[str, Any]:
        """Verify Stripe webhook signature, prevent duplicate processing, and sync state."""
        _configure_stripe()
        webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
        if not webhook_secret:
            raise ValueError("STRIPE_WEBHOOK_SECRET must be configured.")
        if not sig_header:
            raise ValueError("Missing Stripe-Signature header.")
        event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret).to_dict()

        event_id = event["id"]
        event_type = event["type"]

        # Idempotency check
        conn = get_db_connection()
        dup = conn.execute(
            "SELECT event_id FROM stripe_webhook_events WHERE event_id = ?", (event_id,)
        ).fetchone()
        if dup:
            conn.close()
            return {"status": "duplicate_ignored", "event_id": event_id}

        conn.close()

        data_obj = event.get("data", {}).get("object", {})
        if event_type == "checkout.session.completed":
            cls.sync_checkout_session(data_obj.get("id"))
        elif event_type in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
            cust_id = data_obj.get("customer")
            uid = (data_obj.get("metadata") or {}).get("founderos_user_id")
            if not uid and cust_id:
                conn = get_db_connection()
                row = conn.execute(
                    "SELECT user_id FROM billing_customers WHERE stripe_customer_id = ?", (cust_id,)
                ).fetchone()
                conn.close()
                uid = row["user_id"] if row else None
            if uid:
                cls._upsert_subscription_state(uid, cust_id, data_obj)
        elif event_type == "invoice.payment_failed":
            cust_id = data_obj.get("customer")
            if cust_id:
                conn = get_db_connection()
                conn.execute(
                    "UPDATE billing_customers SET stripe_subscription_status = 'past_due', updated_at = ? WHERE stripe_customer_id = ?",
                    (datetime.now(timezone.utc).isoformat(), cust_id),
                )
                conn.commit()
                conn.close()

        conn = get_db_connection()
        conn.execute(
            "INSERT OR IGNORE INTO stripe_webhook_events (event_id, event_type, payload_summary) VALUES (?, ?, ?)",
            (event_id, event_type, str(data_obj.get("id", ""))),
        )
        conn.commit()
        conn.close()

        return {"status": "processed", "event_id": event_id, "event_type": event_type}

    @classmethod
    def simulate_test_clock_renewal(cls, user_id: str) -> Dict[str, Any]:
        """
        Use Stripe Test Clocks in Sandbox to simulate a 32-day subscription renewal
        and return the generated renewal invoice preview.
        """
        if not cls.is_configured():
            raise RuntimeError("Stripe Sandbox secret key is not configured.")
        if (stripe.api_key or "").startswith("sk_live_"):
            raise RuntimeError("Test Clock simulation is only permitted in Stripe Sandbox/test mode.")

        catalog = cls.ensure_catalog_provisioned()
        now_ts = int(time.time())
        clock = stripe.test_helpers.TestClock.create(
            frozen_time=now_ts,
            name=f"FounderOS Renewal Sim ({user_id[:8]})",
        )
        test_cust = stripe.Customer.create(
            email=f"clock-sim-{user_id[:8]}@founderos.test",
            name="FounderOS Test Clock Sim",
            test_clock=clock.id,
            payment_method="pm_card_visa",
            invoice_settings={"default_payment_method": "pm_card_visa"},
            metadata={"founderos_user_id": user_id, "simulation": "test_clock"},
        )
        sub = stripe.Subscription.create(
            customer=test_cust.id,
            items=[
                {"price": catalog["base_price_id"], "quantity": 1},
                {"price": catalog["credits_price_id"]},
            ],
        )
        # Advance clock by 32 days to trigger renewal
        advance_ts = now_ts + (32 * 24 * 60 * 60)
        stripe.test_helpers.TestClock.advance(clock.id, frozen_time=advance_ts)

        conn = get_db_connection()
        conn.execute(
            "UPDATE billing_customers SET test_clock_id = ?, updated_at = ? WHERE user_id = ?",
            (clock.id, datetime.now(timezone.utc).isoformat(), user_id),
        )
        conn.commit()
        conn.close()

        return {
            "status": "test_clock_advanced",
            "test_clock_id": clock.id,
            "test_customer_id": test_cust.id,
            "subscription_id": sub.id,
            "advanced_to": datetime.fromtimestamp(advance_ts, tz=timezone.utc).isoformat(),
            "message": "Stripe Test Clock created and advanced 32 days in Stripe Sandbox to simulate renewal.",
        }
