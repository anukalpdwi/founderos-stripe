# FounderOS-AI — Stripe Proof-to-Pay Engine Guide

> **"Every task has proof. Every dollar has a reason. Powered by Stripe."**

This document explains everything built, modified, and cleaned up for the **Stripe Proof-to-Pay Engine** in FounderOS-AI, so you can easily understand and explain the system to judges, teammates, or customers.

---

## 1. The Core Innovation: Proof-to-Pay (Not Pay-per-Prompt)

Traditional AI tools charge for tokens or prompts even when the AI hallucinates, fails, or produces duplicate results.
**FounderOS-AI** charges only for **verified, completed business outcomes** across its AI workforce:

| AI Capability | Verification Rule (Proof Required) | Credits | Effective Price |
| :--- | :--- | :---: | :---: |
| **Prospect Discovery** | Unique prospect matching criteria + valid source URL/domain | 2 credits | \$0.20 |
| **Email Sending** | Authorized send confirmed by provider with a `message_id` | 1 credit | \$0.10 |
| **LinkedIn Publishing** | Authorized publication confirmed with a `post_id` or `post_url` | 10 credits | \$1.00 |
| **Failed / Duplicate / Unauthorized** | Blocked, failed, missing evidence, or duplicate work | **0 credits** | **\$0.00** |

### Hybrid Subscription Pricing
- **Base Subscription**: **\$49.00/month** (includes **100 execution credits/month**).
- **Graduated Overage**: **\$0.10 per credit** after the 100 included monthly credits are used.
- **Multi-Meter Stripe Architecture**: Uses a graduated `founderos_execution_credits` meter (`0–100 = \$0.00`, `101+ = \$0.10/credit`) alongside 3 capability-specific Stripe Billing Meters (`founderos_verified_prospect`, `founderos_sent_email`, `founderos_published_linkedin_post`).

---

## 2. Files Created & What They Do

### Backend Services & API
1. **`backend/app/services/stripe_billing.py`**
   - Connects exclusively to your **Stripe Sandbox** using `STRIPE_SECRET_KEY` from `backend/.env`.
   - Automatically and idempotently provisions the Stripe Product (`FounderOS-AI Workforce`), Base Price (`\$49/mo`), 3 capability Billing Meters, and the Graduated Credits Meter + Price.
   - Handles **Stripe Checkout Sessions**, **Customer Portal**, **Meter Event reporting**, **Upcoming Invoice Previews**, **Invoice History**, **Webhook signature verification + deduplication**, and **Stripe Test Clock** 32-day renewal simulations.

2. **`backend/app/services/proof_to_pay.py`**
   - The centralized, modular **Proof-to-Pay Engine**.
   - **Rule Registry**: Future AI agents can register new `ActionPricingRule`s without changing billing architecture.
   - **Verification & Deduplication**: Inspects execution evidence (`source_url`, `message_id`, `post_id`/`post_url`) and fingerprints duplicates so failed, unauthorized, incomplete, or duplicate executions are logged at `\$0.00`.
   - **Persistent Idempotency**: Uses unique `idempotency_key`s in SQLite so retries never double-charge.
   - **Intelligent Spending Controls**: `estimate_and_reserve()` checks remaining budget, enforces customer-defined spending limits and approval thresholds, reserves credits pre-execution, and settles/releases them post-execution.
   - **Stripe Reconciliation & Retry**: Compares local ledger totals against Stripe's upcoming invoice preview and retries any failed Stripe meter syncs.

3. **`backend/app/api/endpoints/billing.py`**
   - FastAPI router mounted at `/api/v1/billing` with Pydantic request/response models:
     - `GET /summary/{user_id}` — Subscription status, credits, overage, agent breakdown, spending controls.
     - `GET /ledger/{user_id}` — Auditable Proof-of-Work ledger with agent, status, and date filters.
     - `GET /invoice-preview/{user_id}` — Live Stripe Upcoming Invoice Preview + reconciliation status.
     - `GET /history/{user_id}` — Stripe invoice history.
     - `POST /checkout` & `POST /checkout/sync` — Stripe Checkout subscription flow.
     - `POST /portal` — Stripe Customer Portal ("Manage Subscription").
     - `PUT /spending-controls/{user_id}` — Update monthly overage spending limit & approval threshold.
     - `POST /estimate` — Pre-execution credit reservation check.
     - `POST /retry-sync/{user_id}` — Retry failed Stripe meter events.
     - `POST /test-clock-renewal/{user_id}` — Trigger a Stripe Test Clock 32-day renewal simulation.
     - `POST /demo-mission/{user_id}` — Runs a clearly tagged `[SIM]` demonstration mission (3 verified executions billed, 2 failed/duplicate executions at `\$0.00`).
     - `POST /webhook` — Verifies Stripe webhook signatures and syncs subscription/payment events idempotently.

4. **`backend/tests/test_stripe_proof_to_pay.py`**
   - Automated test suite covering verification rules, non-billable protection (`\$0.00`), idempotency, graduated overage math, spending controls, and webhook deduplication.

### Frontend UI
5. **`components/dashboard/BillingScreen.tsx`**
   - New **Billing** screen inside the FounderOS dashboard (`AppShell`).
   - Displays subscription status, monthly credit progress bar, additional usage charges, upcoming Stripe invoice preview with reconciliation badge, per-agent usage breakdown, customer-defined spending controls, Stripe billing history, and the interactive **Auditable Proof-of-Work Execution Ledger** with expandable rows and filters.

---

## 3. Existing Files Modified & Why

- **`backend/app/db/database.py`**: Added 5 SQLite tables (`billing_customers`, `proof_to_pay_executions`, `credit_reservations`, `stripe_webhook_events`, `stripe_catalog_config`).
- **`backend/main.py`**: Registered `/api/v1/billing` router and fixed a hardcoded `a:/FounderOS-AI/tmp/backend_requests.log` path so request logging works cross-platform.
- **`backend/requirements.txt`** & **`backend/.env`**: Added `stripe>=11.0.0` and stored your Stripe Sandbox keys server-side (`STRIPE_SECRET_KEY` is never exposed to the frontend).
- **`backend/app/api/endpoints/tasks_endpoints.py`**: Wired pre-execution spending control checks (`estimate_and_reserve`) and post-execution Proof-to-Pay recording (`record_execution`) into approved email outreach tasks.
- **`backend/app/services/followup_scheduler.py`**: Wired Proof-to-Pay recording into automated follow-up email sends.
- **`backend/app/agents/jarvis.py`**: Wired Proof-to-Pay recording into Prospect Discovery (both standard and DeepSales), direct Email Sending, and LinkedIn Publishing (both OAuth and cookie fallback, plus failure logging at `\$0.00`).
- **`components/dashboard/AppShell.tsx`**: Added the **Billing** tab to the sidebar and automatic Checkout redirect syncing (`?checkout_session_id=...`).
- **`components/Pricing.tsx`**: Replaced the old `\$50/mo Unlimited` placeholder copy with the real **\$49/mo + 100 credits + Proof-to-Pay** pricing.

---

## 4. Unnecessary Files Cleaned Up

- Removed legacy unused `components/Dashboard.tsx` (replaced by `AppShell.tsx`).
- Removed root scratch files `test_fix.py` and `test_results.txt`.
- Removed 33 dead one-off debug scripts and 0-byte orphan `.db` files in `backend/` (e.g., `test2.py`, `test3.py`, `test4.py`, `hex_dump_keys.py`, `diagnose_llms.py`, `app.db`, `founderos.db` 0-byte root copy — while preserving the real database at `backend/app/db/founderos.db`).

---

## 5. How the Complete Journey Works

1. **Subscribe**: Founder clicks **Activate Plan (\$49/mo)** in the Billing tab → redirected to **Stripe Checkout** → upon return, FounderOS syncs the active subscription.
2. **Execute Work**: Founder asks Jarvis to find prospects, send outreach emails, or publish a LinkedIn post.
3. **Spending Control Check**: Before execution, `ProofToPayEngine.estimate_and_reserve()` checks the customer's remaining credits, spending limit, and approval threshold.
4. **Verify Proof**: After execution, `ProofToPayEngine.record_execution()` verifies the proof (`source_url`, `message_id`, or `post_id`/`post_url`). Failed or duplicate runs are logged at **0 credits / \$0.00**.
5. **Meter to Stripe**: Verified runs emit real `MeterEvent`s to Stripe Sandbox (`founderos_execution_credits` + the specific capability meter).
6. **Audit & Reconcile**: The founder inspects every charge and its evidence in the **Auditable Execution Ledger** and sees the **Upcoming Stripe Invoice Preview** match the local ledger.
