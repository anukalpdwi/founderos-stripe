"""
Universal Proof-to-Pay Engine for FounderOS-AI.

Centralized, modular billing verification service that processes the execution
results of every AI agent:
- Prospect Discovery: 2 credits ($0.20) — requires unique prospect + valid source
- Email Sending:      1 credit  ($0.10) — requires authorized send + provider message_id
- LinkedIn Post:     10 credits ($1.00) — requires authorized publish + post_id or URL

Only verified, successfully completed executions generate billable usage.
Failed, duplicate, unauthorized, and incomplete executions are logged for auditability
with 0 credits and $0.00 charge.
"""
import json
import uuid
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Callable, Tuple

from app.db.database import get_db_connection
from app.services.stripe_billing import (
    StripeBillingService,
    BASE_SUBSCRIPTION_CENTS,
    INCLUDED_MONTHLY_CREDITS,
    OVERAGE_RATE_CENTS_PER_CREDIT,
    METER_EXECUTION_CREDITS,
    METER_VERIFIED_PROSPECT,
    METER_SENT_EMAIL,
    METER_PUBLISHED_LINKEDIN,
)

logger = logging.getLogger("proof_to_pay")


@dataclass
class ActionPricingRule:
    action_type: str
    agent_display_name: str
    credits_per_unit: int
    unit_value_cents: int
    meter_event_name: str
    evidence_type: str


class ProofToPayEngine:
    """Modular Proof-to-Pay verification, spending control, and Stripe metering engine."""

    _rules: Dict[str, ActionPricingRule] = {
        "prospect_discovery": ActionPricingRule(
            action_type="prospect_discovery",
            agent_display_name="Prospecting Agent",
            credits_per_unit=2,
            unit_value_cents=20,
            meter_event_name=METER_VERIFIED_PROSPECT,
            evidence_type="prospect_source_url",
        ),
        "email_send": ActionPricingRule(
            action_type="email_send",
            agent_display_name="Email Outreach Agent",
            credits_per_unit=1,
            unit_value_cents=10,
            meter_event_name=METER_SENT_EMAIL,
            evidence_type="email_message_id",
        ),
        "linkedin_post": ActionPricingRule(
            action_type="linkedin_post",
            agent_display_name="LinkedIn Marketing Agent",
            credits_per_unit=10,
            unit_value_cents=100,
            meter_event_name=METER_PUBLISHED_LINKEDIN,
            evidence_type="linkedin_post_id",
        ),
    }

    @classmethod
    def register_rule(cls, rule: ActionPricingRule) -> None:
        """Allow future AI agents to register billing rules without changing architecture."""
        cls._rules[rule.action_type] = rule

    @classmethod
    def get_rule(cls, action_type: str) -> ActionPricingRule:
        if action_type in cls._rules:
            return cls._rules[action_type]
        return ActionPricingRule(
            action_type=action_type,
            agent_display_name=action_type.replace("_", " ").title(),
            credits_per_unit=1,
            unit_value_cents=10,
            meter_event_name=METER_EXECUTION_CREDITS,
            evidence_type="execution_receipt",
        )

    # ------------------------------------------------------------------
    # INTELLIGENT SPENDING CONTROLS (Pre-execution estimate & reserve)
    # ------------------------------------------------------------------

    @classmethod
    def estimate_and_reserve(
        cls,
        user_id: str,
        agent_name: str,
        action_type: str,
        estimated_units: int = 1,
        correlation_id: str = "",
        bypass_approval_threshold: bool = False,
    ) -> Dict[str, Any]:
        """
        Before an agent executes a task:
        1. Estimate maximum potential credit consumption.
        2. Check customer's subscription & remaining spending budget.
        3. Request approval if exceeding configured threshold.
        4. Prevent execution if exceeding authorized budget.
        5. Reserve credits for settlement after execution.
        """
        rule = cls.get_rule(action_type)
        estimated_credits = max(1, int(estimated_units)) * rule.credits_per_unit

        summary = cls.get_usage_summary(user_id)
        remaining_included = summary["remaining_included_credits"]
        spending_limit_cents = summary["spending_limit_cents"]
        current_overage_cents = summary["overage_charges_cents"]
        approval_threshold = summary["approval_threshold_credits"]

        # Calculate projected overage if this task runs
        credits_after = summary["credits_used"] + summary["reserved_credits"] + estimated_credits
        projected_overage_credits = max(0, credits_after - summary["included_credits"])
        projected_overage_cents = projected_overage_credits * OVERAGE_RATE_CENTS_PER_CREDIT

        # 1. Check hard spending budget limit (only applies to overage beyond included credits)
        if projected_overage_cents > spending_limit_cents and projected_overage_cents > current_overage_cents:
            res_id = f"res_{uuid.uuid4().hex[:12]}"
            cls._insert_reservation(res_id, user_id, agent_name, action_type, estimated_credits, "blocked", correlation_id)
            return {
                "allowed": False,
                "requires_approval": False,
                "reason": (
                    f"Spending limit reached: estimated {estimated_credits} credits would push "
                    f"overage to ${projected_overage_cents / 100:.2f}, exceeding your "
                    f"${spending_limit_cents / 100:.2f} limit."
                ),
                "estimated_credits": estimated_credits,
                "reservation_id": res_id,
            }

        # 2. Check approval threshold
        if not bypass_approval_threshold and estimated_credits > approval_threshold:
            return {
                "allowed": False,
                "requires_approval": True,
                "reason": (
                    f"Task estimated at {estimated_credits} credits exceeds your "
                    f"{approval_threshold}-credit auto-approval threshold. Founder approval required."
                ),
                "estimated_credits": estimated_credits,
                "reservation_id": None,
            }

        # 3. Create reservation
        res_id = f"res_{uuid.uuid4().hex[:12]}"
        cls._insert_reservation(res_id, user_id, agent_name, action_type, estimated_credits, "reserved", correlation_id)
        return {
            "allowed": True,
            "requires_approval": False,
            "estimated_credits": estimated_credits,
            "remaining_included_after": max(0, remaining_included - estimated_credits),
            "reservation_id": res_id,
        }

    @classmethod
    def _insert_reservation(
        cls,
        res_id: str,
        user_id: str,
        agent_name: str,
        action_type: str,
        estimated_credits: int,
        status: str,
        correlation_id: str,
    ) -> None:
        conn = get_db_connection()
        conn.execute(
            """
            INSERT INTO credit_reservations (
                id, user_id, agent_name, action_type, estimated_credits, status, correlation_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (res_id, user_id, agent_name, action_type, estimated_credits, status, correlation_id, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        conn.close()

    @classmethod
    def settle_reservation(cls, reservation_id: Optional[str], actual_credits: int) -> None:
        if not reservation_id:
            return
        conn = get_db_connection()
        conn.execute(
            """
            UPDATE credit_reservations
            SET settled_credits = ?, status = 'settled', settled_at = ?
            WHERE id = ?
            """,
            (max(0, int(actual_credits)), datetime.now(timezone.utc).isoformat(), reservation_id),
        )
        conn.commit()
        conn.close()

    @classmethod
    def release_reservation(cls, reservation_id: Optional[str]) -> None:
        if not reservation_id:
            return
        conn = get_db_connection()
        conn.execute(
            """
            UPDATE credit_reservations
            SET settled_credits = 0, status = 'released', settled_at = ?
            WHERE id = ? AND status = 'reserved'
            """,
            (datetime.now(timezone.utc).isoformat(), reservation_id),
        )
        conn.commit()
        conn.close()

    # ------------------------------------------------------------------
    # VERIFICATION & EXECUTION RECORDING
    # ------------------------------------------------------------------

    @classmethod
    def record_execution(
        cls,
        user_id: str,
        agent_name: str,
        action_type: str,
        task_description: str,
        success: bool,
        authorized: bool = True,
        evidence_reference: str = "",
        idempotency_key: Optional[str] = None,
        correlation_id: str = "",
        dedup_fingerprint: str = "",
        error_reason: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        reservation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Centralized Proof-to-Pay processor for all AI agents.
        Verifies proof of work, enforces idempotency, calculates credits/charge,
        persists to execution ledger, and syncs verified usage to Stripe Billing Meters.
        """
        rule = cls.get_rule(action_type)
        idem_key = idempotency_key or f"p2p_{user_id}_{action_type}_{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        meta_dict = metadata or {}

        # 1. Persistent Idempotency Check (never double-bill retries)
        conn = get_db_connection()
        existing = conn.execute(
            "SELECT * FROM proof_to_pay_executions WHERE idempotency_key = ?", (idem_key,)
        ).fetchone()
        if existing:
            conn.close()
            logger.info(f"⚡ Proof-to-Pay [IDEMPOTENT HIT] key={idem_key}")
            return dict(existing)

        # 2. Apply Verification Rules
        verification_status = "verified"
        verification_reason = "Verified execution with valid proof of work."

        if not authorized:
            verification_status = "unauthorized"
            verification_reason = error_reason or "Execution was not authorized by user/ATXP."
        elif not success:
            verification_status = "failed"
            verification_reason = error_reason or "Execution failed before completion."
        elif not cls._has_valid_evidence(action_type, evidence_reference, meta_dict):
            verification_status = "incomplete"
            verification_reason = (
                error_reason or f"Missing required verification evidence ({rule.evidence_type})."
            )
        elif dedup_fingerprint:
            # Check for duplicate prospect/action within customer's ledger
            dup_row = conn.execute(
                """
                SELECT id FROM proof_to_pay_executions
                WHERE user_id = ? AND action_type = ? AND verification_status = 'verified'
                  AND json_extract(metadata, '$.dedup_fingerprint') = ?
                LIMIT 1
                """,
                (user_id, action_type, dedup_fingerprint),
            ).fetchone()
            if dup_row:
                verification_status = "duplicate"
                verification_reason = f"Duplicate {action_type} already verified (exec {dup_row['id']}). Not billed."

        if dedup_fingerprint:
            meta_dict["dedup_fingerprint"] = dedup_fingerprint

        # 3. Determine Billable Usage (ONLY verified executions are billed)
        if verification_status == "verified":
            credits_consumed = rule.credits_per_unit
            # Compute incremental billable amount based on remaining included credits
            summary = cls.get_usage_summary(user_id)
            prev_credits = summary["credits_used"]
            included = summary["included_credits"]
            new_total = prev_credits + credits_consumed
            prev_overage = max(0, prev_credits - included)
            new_overage = max(0, new_total - included)
            billable_overage_credits = max(0, new_overage - prev_overage)
            billable_amount_cents = billable_overage_credits * OVERAGE_RATE_CENTS_PER_CREDIT
            stripe_sync_status = "pending"
        else:
            credits_consumed = 0
            billable_amount_cents = 0
            stripe_sync_status = "not_billable"

        exec_id = f"p2p_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO proof_to_pay_executions (
                id, user_id, agent_name, action_type, task_description, executed_at,
                verification_status, verification_reason, evidence_type, evidence_reference,
                credits_consumed, billable_amount_cents, stripe_meter_event_name,
                stripe_sync_status, idempotency_key, correlation_id, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                exec_id,
                user_id,
                agent_name,
                action_type,
                task_description,
                now_iso,
                verification_status,
                verification_reason,
                rule.evidence_type,
                evidence_reference,
                credits_consumed,
                billable_amount_cents,
                rule.meter_event_name,
                stripe_sync_status,
                idem_key,
                correlation_id,
                json.dumps(meta_dict),
            ),
        )
        conn.commit()
        conn.close()

        # Settle or release reservation
        if verification_status == "verified":
            cls.settle_reservation(reservation_id, credits_consumed)
            cls._sync_execution_to_stripe(exec_id, user_id, rule.meter_event_name, credits_consumed, idem_key)
        else:
            cls.release_reservation(reservation_id)

        return cls.get_execution(exec_id) or {}

    @classmethod
    def _has_valid_evidence(cls, action_type: str, evidence_reference: str, meta: Dict[str, Any]) -> bool:
        ref = (evidence_reference or "").strip()
        if not ref:
            return False
        if action_type == "prospect_discovery":
            # Must have a valid source URL or domain
            return ref.startswith("http://") or ref.startswith("https://") or "." in ref
        if action_type == "email_send":
            # Must have a provider message ID
            return len(ref) >= 3
        if action_type == "linkedin_post":
            # Must have a post ID or URL
            return len(ref) >= 3
        return True

    @classmethod
    def _sync_execution_to_stripe(
        cls,
        exec_id: str,
        user_id: str,
        capability_meter_name: str,
        credits_consumed: int,
        idem_key: str,
    ) -> None:
        """Report verified execution to Stripe Billing Meters (capability meter + graduated credits meter)."""
        if not StripeBillingService.is_configured():
            cls._update_stripe_sync(exec_id, "failed", "", "STRIPE_SECRET_KEY not configured")
            return

        cust = StripeBillingService.get_or_create_customer(user_id)
        stripe_cust_id = cust.get("stripe_customer_id")
        if not stripe_cust_id:
            cls._update_stripe_sync(exec_id, "failed", "", "Missing stripe_customer_id")
            return

        # 1. Report to Graduated Credits Meter (drives $0.10/credit overage beyond 100)
        res_credits = StripeBillingService.report_meter_event(
            stripe_customer_id=stripe_cust_id,
            event_name=METER_EXECUTION_CREDITS,
            value=credits_consumed,
            idempotency_key=f"{idem_key}_credits",
        )
        # 2. Report to Capability-Specific Meter (for multi-meter visibility)
        res_cap = {"success": True}
        if capability_meter_name and capability_meter_name != METER_EXECUTION_CREDITS:
            res_cap = StripeBillingService.report_meter_event(
                stripe_customer_id=stripe_cust_id,
                event_name=capability_meter_name,
                value=1,
                idempotency_key=f"{idem_key}_cap",
            )

        if res_credits.get("success") and res_cap.get("success"):
            cls._update_stripe_sync(
                exec_id,
                "synced",
                res_credits.get("identifier", idem_key),
                "",
            )
        else:
            err = res_credits.get("error") or res_cap.get("error") or "Stripe meter sync failed"
            cls._update_stripe_sync(exec_id, "failed", "", err)

    @classmethod
    def _update_stripe_sync(cls, exec_id: str, status: str, meter_event_id: str, error: str) -> None:
        conn = get_db_connection()
        conn.execute(
            """
            UPDATE proof_to_pay_executions
            SET stripe_sync_status = ?, stripe_meter_event_id = ?, stripe_sync_error = ?
            WHERE id = ?
            """,
            (status, meter_event_id, error, exec_id),
        )
        conn.commit()
        conn.close()

    @classmethod
    def retry_failed_syncs(cls, user_id: str) -> Dict[str, int]:
        """Retry all failed Stripe meter sync events for a customer."""
        conn = get_db_connection()
        rows = conn.execute(
            """
            SELECT id, action_type, credits_consumed, idempotency_key
            FROM proof_to_pay_executions
            WHERE user_id = ? AND verification_status = 'verified' AND stripe_sync_status = 'failed'
            """,
            (user_id,),
        ).fetchall()
        conn.close()

        retried = 0
        succeeded = 0
        for row in rows:
            retried += 1
            rule = cls.get_rule(row["action_type"])
            cls._sync_execution_to_stripe(
                row["id"], user_id, rule.meter_event_name, row["credits_consumed"], row["idempotency_key"]
            )
            updated = cls.get_execution(row["id"])
            if updated and updated.get("stripe_sync_status") == "synced":
                succeeded += 1
        return {"retried": retried, "succeeded": succeeded}

    # ------------------------------------------------------------------
    # QUERIES, SUMMARIES & RECONCILIATION
    # ------------------------------------------------------------------

    @classmethod
    def get_execution(cls, exec_id: str) -> Optional[Dict[str, Any]]:
        conn = get_db_connection()
        row = conn.execute("SELECT * FROM proof_to_pay_executions WHERE id = ?", (exec_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    @classmethod
    def get_usage_summary(cls, user_id: str) -> Dict[str, Any]:
        """Compute real-time credit allowance, overage charges, and per-agent breakdown."""
        cust = StripeBillingService.get_billing_customer(user_id)
        included_credits = cust["included_credits"] if cust else INCLUDED_MONTHLY_CREDITS
        base_cents = cust["monthly_base_cents"] if cust else BASE_SUBSCRIPTION_CENTS
        spending_limit_cents = cust["spending_limit_cents"] if cust else 5000
        approval_threshold = cust["approval_threshold_credits"] if cust else 20
        sub_status = cust["stripe_subscription_status"] if cust else "inactive"

        conn = get_db_connection()
        rows = conn.execute(
            """
            SELECT action_type, agent_name, verification_status,
                   COUNT(*) as count,
                   COALESCE(SUM(credits_consumed), 0) as credits,
                   COALESCE(SUM(billable_amount_cents), 0) as billed_cents
            FROM proof_to_pay_executions
            WHERE user_id = ?
            GROUP BY action_type, agent_name, verification_status
            """,
            (user_id,),
        ).fetchall()

        res_row = conn.execute(
            "SELECT COALESCE(SUM(estimated_credits), 0) as reserved FROM credit_reservations WHERE user_id = ? AND status = 'reserved'",
            (user_id,),
        ).fetchone()
        conn.close()

        reserved_credits = res_row["reserved"] if res_row else 0
        total_credits_used = 0
        total_verified = 0
        total_blocked_or_failed = 0
        by_agent: Dict[str, Dict[str, Any]] = {}

        for r in rows:
            atype = r["action_type"]
            if atype not in by_agent:
                rule = cls.get_rule(atype)
                by_agent[atype] = {
                    "action_type": atype,
                    "agent_label": rule.agent_display_name,
                    "credits_per_unit": rule.credits_per_unit,
                    "unit_value_cents": rule.unit_value_cents,
                    "verified_count": 0,
                    "non_billable_count": 0,
                    "credits_consumed": 0,
                    "gross_value_cents": 0,
                }
            if r["verification_status"] == "verified":
                total_credits_used += r["credits"]
                total_verified += r["count"]
                by_agent[atype]["verified_count"] += r["count"]
                by_agent[atype]["credits_consumed"] += r["credits"]
                by_agent[atype]["gross_value_cents"] += r["count"] * by_agent[atype]["unit_value_cents"]
            else:
                total_blocked_or_failed += r["count"]
                by_agent[atype]["non_billable_count"] += r["count"]

        remaining_included = max(0, included_credits - total_credits_used)
        overage_credits = max(0, total_credits_used - included_credits)
        overage_charges_cents = overage_credits * OVERAGE_RATE_CENTS_PER_CREDIT
        projected_total_cents = (base_cents if sub_status in ("active", "trialing") else base_cents) + overage_charges_cents

        return {
            "user_id": user_id,
            "subscription_status": sub_status,
            "stripe_customer_id": cust.get("stripe_customer_id") if cust else None,
            "stripe_subscription_id": cust.get("stripe_subscription_id") if cust else None,
            "plan_name": cust.get("plan_name", "FounderOS AI Workforce") if cust else "FounderOS AI Workforce",
            "monthly_base_cents": base_cents,
            "included_credits": included_credits,
            "credits_used": total_credits_used,
            "reserved_credits": reserved_credits,
            "remaining_included_credits": remaining_included,
            "overage_credits": overage_credits,
            "overage_rate_cents": OVERAGE_RATE_CENTS_PER_CREDIT,
            "overage_charges_cents": overage_charges_cents,
            "projected_total_cents": projected_total_cents,
            "spending_limit_cents": spending_limit_cents,
            "approval_threshold_credits": approval_threshold,
            "verified_executions": total_verified,
            "non_billable_executions": total_blocked_or_failed,
            "saved_from_non_billable_cents": total_blocked_or_failed * 10,
            "agent_breakdown": list(by_agent.values()),
        }

    @classmethod
    def get_execution_ledger(
        cls,
        user_id: str,
        agent_filter: Optional[str] = None,
        status_filter: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM proof_to_pay_executions WHERE user_id = ?"
        params: List[Any] = [user_id]

        if agent_filter and agent_filter != "all":
            query += " AND (action_type = ? OR agent_name = ?)"
            params.extend([agent_filter, agent_filter])
        if status_filter and status_filter != "all":
            query += " AND verification_status = ?"
            params.append(status_filter)
        if date_from:
            query += " AND executed_at >= ?"
            params.append(date_from)
        if date_to:
            query += " AND executed_at <= ?"
            params.append(date_to)

        query += " ORDER BY executed_at DESC LIMIT ?"
        params.append(limit)

        conn = get_db_connection()
        rows = conn.execute(query, tuple(params)).fetchall()
        conn.close()

        results = []
        for r in rows:
            item = dict(r)
            try:
                item["metadata"] = json.loads(item.get("metadata") or "{}")
            except Exception:
                item["metadata"] = {}
            results.append(item)
        return results

    @classmethod
    def update_spending_controls(
        cls,
        user_id: str,
        spending_limit_cents: Optional[int] = None,
        approval_threshold_credits: Optional[int] = None,
    ) -> Dict[str, Any]:
        StripeBillingService.get_or_create_customer(user_id)
        conn = get_db_connection()
        if spending_limit_cents is not None:
            conn.execute(
                "UPDATE billing_customers SET spending_limit_cents = ?, updated_at = ? WHERE user_id = ?",
                (max(0, int(spending_limit_cents)), datetime.now(timezone.utc).isoformat(), user_id),
            )
        if approval_threshold_credits is not None:
            conn.execute(
                "UPDATE billing_customers SET approval_threshold_credits = ?, updated_at = ? WHERE user_id = ?",
                (max(1, int(approval_threshold_credits)), datetime.now(timezone.utc).isoformat(), user_id),
            )
        conn.commit()
        conn.close()
        return cls.get_usage_summary(user_id)

    @classmethod
    def reconcile_ledger_with_stripe(cls, user_id: str) -> Dict[str, Any]:
        """Reconcile local verified ledger totals against Stripe upcoming invoice preview."""
        summary = cls.get_usage_summary(user_id)
        invoice_preview = StripeBillingService.get_upcoming_invoice_preview(user_id)
        stripe_total_cents = invoice_preview.get("total_due_cents", summary["projected_total_cents"])
        local_projected_cents = summary["projected_total_cents"]

        conn = get_db_connection()
        sync_counts = conn.execute(
            """
            SELECT stripe_sync_status, COUNT(*) as cnt
            FROM proof_to_pay_executions
            WHERE user_id = ? AND verification_status = 'verified'
            GROUP BY stripe_sync_status
            """,
            (user_id,),
        ).fetchall()
        conn.close()

        sync_map = {r["stripe_sync_status"]: r["cnt"] for r in sync_counts}
        return {
            "local_credits_used": summary["credits_used"],
            "local_overage_cents": summary["overage_charges_cents"],
            "local_projected_total_cents": local_projected_cents,
            "stripe_invoice_total_cents": stripe_total_cents,
            "variance_cents": stripe_total_cents - local_projected_cents,
            "is_reconciled": abs(stripe_total_cents - local_projected_cents) == 0,
            "invoice_source": invoice_preview.get("source", "estimated_local"),
            "sync_breakdown": sync_map,
        }
