"""Connected-business sales, payment collection, and onboarding.

FounderOS platform billing lives in billing.py. Every Stripe object here is
created on the business's connected account using direct charges.
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from urllib.parse import urlencode

import httpx
import stripe
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.agents.protocols import ATXPLedger
from app.db.database import get_db_connection
from app.services.auth_service import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/customer-revenue", tags=["Customer revenue"])
STAGES = {"prospect", "contacted", "interested", "proposal", "payment_pending", "won", "lost"}
ONBOARDING_STEPS = ("Send welcome email", "Collect project brief", "Schedule kickoff call")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def user_from_header(authorization: Optional[str]) -> str:
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = get_current_user(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to manage customer revenue")
    return user.id


def deal_for_user(deal_id: str, user_id: str) -> dict:
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT * FROM sales_deals WHERE id=? AND user_id=?", (deal_id, user_id)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Deal not found")
        return dict(row)
    finally:
        conn.close()


def account_for_user(user_id: str) -> str:
    mode = "live" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_live_") else "test"
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT stripe_account_id FROM stripe_connected_businesses WHERE user_id=? AND stripe_mode=?", (user_id, mode)).fetchone()
        if not row:
            raise HTTPException(status_code=409, detail=f"Connect your business Stripe account in {mode} mode first")
        return row["stripe_account_id"]
    finally:
        conn.close()


def stripe_key() -> str:
    key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Stripe is not configured")
    stripe.api_key = key
    return key


def app_base_url() -> str:
    url = os.getenv("FOUNDEROS_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    if os.getenv("ENVIRONMENT", "").lower() == "production" and not url.startswith("https://"):
        raise HTTPException(status_code=503, detail="FOUNDEROS_PUBLIC_URL must be HTTPS in production")
    return url


def callback_url() -> str:
    return os.getenv("STRIPE_CONNECT_REDIRECT_URI", "http://localhost:8000/api/v1/customer-revenue/connect/callback")


class DealCreate(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(default="", max_length=200)
    contact_email: Optional[EmailStr] = None
    service: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=2000)
    prospect_id: Optional[str] = None

    @field_validator("company", "contact_name", "service", "notes", mode="before")
    @classmethod
    def none_safe(cls, value: object) -> str:
        return "" if value is None else str(value).strip()

    @field_validator("contact_email", "prospect_id", mode="before")
    @classmethod
    def empty_to_none(cls, value: object) -> object:
        return None if value is None or str(value).strip() == "" else value


class StageUpdate(BaseModel):
    stage: Literal["prospect", "contacted", "interested", "proposal", "lost"]


class OfferUpdate(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    amount_cents: int = Field(ge=50, le=100_000_000)
    currency: Literal["usd", "gbp"] = "usd"

    @field_validator("description", mode="before")
    @classmethod
    def none_safe(cls, value: object) -> str:
        return "" if value is None else str(value).strip()


class PaymentRequest(BaseModel):
    method: Literal["checkout", "invoice"]


class TaskUpdate(BaseModel):
    completed: bool


class DealResponse(BaseModel):
    id: str
    company: str
    contact_name: str
    contact_email: str
    service: str
    stage: str
    notes: str
    amount_cents: int
    currency: str
    offer_text: str
    offer_version: int
    approved_version: Optional[int]
    payment_method: str
    payment_url: str
    paid_at: Optional[str]
    created_at: str
    updated_at: str


class DealListResponse(BaseModel):
    deals: list[DealResponse]
    connected_account: Optional[str]
    pipeline_cents: int
    collected_cents: int
    onboarding_tasks: list[dict]


class ProspectOption(BaseModel):
    id: str
    name: str
    company: str
    notes: str = ""


class ProspectListResponse(BaseModel):
    prospects: list[ProspectOption]


class ConnectStartResponse(BaseModel):
    url: str


class AccountOnboardingResponse(BaseModel):
    url: str


class ConnectedAccountStatus(BaseModel):
    connected: bool
    account_id: str = ""
    business_name: str = ""
    country: str = ""
    charges_enabled: bool = False
    payouts_enabled: bool = False
    details_submitted: bool = False
    currently_due: list[str] = Field(default_factory=list)
    past_due: list[str] = Field(default_factory=list)
    disabled_reason: str = ""
    checkout_ready: bool = False
    dashboard_url: str = "https://dashboard.stripe.com/settings/account"


class BusinessProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    product_description: str = Field(default="", max_length=500)
    website_url: str = Field(default="", max_length=300)

    @field_validator("name", "product_description", "website_url", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> str:
        return "" if value is None else str(value).strip()


def connected_status(user_id: str) -> ConnectedAccountStatus:
    account_id = account_for_user(user_id)
    stripe_key()
    try:
        account = stripe.Account.retrieve(account_id).to_dict()
    except stripe.StripeError as exc:
        logger.error("Could not inspect connected Stripe account %s: %s", account_id, exc)
        raise HTTPException(status_code=502, detail="Stripe account status is unavailable. Reconnect Stripe or try again.") from exc
    profile = account.get("business_profile") or {}
    company = account.get("company") or {}
    dashboard = (account.get("settings") or {}).get("dashboard") or {}
    name = profile.get("name") or company.get("name") or dashboard.get("display_name") or ""
    requirements = account.get("requirements") or {}
    return ConnectedAccountStatus(
        connected=True, account_id=account_id, business_name=name, country=account.get("country") or "",
        charges_enabled=bool(account.get("charges_enabled")), payouts_enabled=bool(account.get("payouts_enabled")),
        details_submitted=bool(account.get("details_submitted")),
        currently_due=requirements.get("currently_due") or [], past_due=requirements.get("past_due") or [],
        disabled_reason=requirements.get("disabled_reason") or "",
        checkout_ready=bool(name and account.get("charges_enabled")),
        dashboard_url="https://dashboard.stripe.com/test/settings/account" if stripe.api_key.startswith("sk_test_") else "https://dashboard.stripe.com/settings/account",
    )


@router.get("/connect/status", response_model=ConnectedAccountStatus)
async def get_connected_status(authorization: Optional[str] = Header(default=None)) -> ConnectedAccountStatus:
    user_id = user_from_header(authorization)
    try:
        return await asyncio.to_thread(connected_status, user_id)
    except HTTPException as exc:
        if exc.status_code == 409:
            return ConnectedAccountStatus(connected=False)
        raise


@router.post("/connect/onboarding-link", response_model=AccountOnboardingResponse)
async def create_onboarding_link(authorization: Optional[str] = Header(default=None)) -> AccountOnboardingResponse:
    user_id = user_from_header(authorization)
    account_id = account_for_user(user_id)
    stripe_key()
    try:
        link = await asyncio.to_thread(
            stripe.AccountLink.create, account=account_id, type="account_onboarding",
            refresh_url=f"{app_base_url()}/dashboard?connect_onboarding=refresh",
            return_url=f"{app_base_url()}/dashboard?connect_onboarding=returned",
        )
    except stripe.StripeError as exc:
        logger.error("Could not create Stripe onboarding link for %s: %s", account_id, exc)
        raise HTTPException(status_code=502, detail="Stripe account setup is unavailable. Open the Stripe Dashboard to continue.") from exc
    return AccountOnboardingResponse(url=link.url)


@router.put("/connect/business-profile", response_model=ConnectedAccountStatus)
async def update_business_profile(body: BusinessProfileUpdate, authorization: Optional[str] = Header(default=None)) -> ConnectedAccountStatus:
    user_id = user_from_header(authorization)
    account_id = account_for_user(user_id)
    stripe_key()
    profile: dict[str, str] = {"name": body.name}
    if body.product_description:
        profile["product_description"] = body.product_description
    if body.website_url:
        if not body.website_url.startswith("https://"):
            raise HTTPException(status_code=422, detail="Website URL must start with https://")
        profile["url"] = body.website_url
    try:
        await asyncio.to_thread(stripe.Account.modify, account_id, business_profile=profile)
    except stripe.StripeError as exc:
        logger.warning("Stripe rejected business profile update for %s: %s", account_id, exc)
        raise HTTPException(status_code=409, detail="Stripe requires this account holder to update business details in their Stripe Dashboard. Open Stripe setup and complete the requested information there.") from exc
    return await asyncio.to_thread(connected_status, user_id)


class PaymentResponse(BaseModel):
    deal: DealResponse
    payment_url: str


def public_deal(deal: dict) -> DealResponse:
    return DealResponse(**deal)


def offer_tx_key(deal_id: str, version: int) -> str:
    return f"customer_payment_{deal_id}_{version}"


@router.get("/prospects", response_model=ProspectListResponse)
async def list_available_prospects(authorization: Optional[str] = Header(default=None)) -> ProspectListResponse:
    user_id = user_from_header(authorization)
    # The outreach service owns this table and initializes it lazily.
    from app.services.email_outreach_service import _ensure_tables
    _ensure_tables()
    conn = get_db_connection()
    try:
        rows = conn.execute("""SELECT p.id,p.name,p.company,COALESCE(p.notes,'') AS notes
                               FROM outreach_prospects p LEFT JOIN sales_deals d
                               ON d.user_id=p.user_id AND d.prospect_id=p.id
                               WHERE p.user_id=? AND d.id IS NULL ORDER BY p.created_at DESC LIMIT 100""", (user_id,)).fetchall()
        return ProspectListResponse(prospects=[ProspectOption(**dict(row)) for row in rows])
    finally:
        conn.close()


@router.get("/deals", response_model=DealListResponse)
async def list_deals(authorization: Optional[str] = Header(default=None)) -> DealListResponse:
    user_id = user_from_header(authorization)
    conn = get_db_connection()
    try:
        deals = [dict(row) for row in conn.execute("SELECT * FROM sales_deals WHERE user_id=? ORDER BY updated_at DESC", (user_id,))]
        mode = "live" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_live_") else "test"
        account = conn.execute("SELECT stripe_account_id FROM stripe_connected_businesses WHERE user_id=? AND stripe_mode=?", (user_id, mode)).fetchone()
        tasks = [dict(row) for row in conn.execute("SELECT * FROM customer_onboarding_tasks WHERE user_id=? ORDER BY created_at", (user_id,))]
        return DealListResponse(
            deals=[public_deal(deal) for deal in deals],
            connected_account=account["stripe_account_id"] if account else None,
            pipeline_cents=sum(d["amount_cents"] for d in deals if d["stage"] not in ("won", "lost")),
            collected_cents=sum(d["amount_cents"] for d in deals if d["paid_at"]),
            onboarding_tasks=tasks,
        )
    finally:
        conn.close()


@router.post("/deals", response_model=DealResponse, status_code=201)
async def create_deal(body: DealCreate, authorization: Optional[str] = Header(default=None)) -> DealResponse:
    user_id = user_from_header(authorization)
    deal_id = str(uuid.uuid4())
    prospect_id = (body.prospect_id or "").strip() or None
    conn = get_db_connection()
    try:
        if prospect_id:
            from app.services.email_outreach_service import _ensure_tables
            _ensure_tables()
            source = conn.execute("SELECT id FROM outreach_prospects WHERE id=? AND user_id=?", (prospect_id, user_id)).fetchone()
            if not source:
                raise HTTPException(status_code=404, detail="Prospect not found")
            if conn.execute("SELECT id FROM sales_deals WHERE user_id=? AND prospect_id=?", (user_id, prospect_id)).fetchone():
                raise HTTPException(status_code=409, detail="This prospect already has a deal")
        conn.execute("""INSERT INTO sales_deals(id,user_id,prospect_id,company,contact_name,contact_email,service,notes)
                        VALUES (?,?,?,?,?,?,?,?)""", (deal_id, user_id, prospect_id, body.company, body.contact_name,
                                              str(body.contact_email or ""), body.service, body.notes))
        conn.commit()
    finally:
        conn.close()
    return public_deal(deal_for_user(deal_id, user_id))


@router.post("/deals/{deal_id}/stage", response_model=DealResponse)
async def update_stage(deal_id: str, body: StageUpdate, authorization: Optional[str] = Header(default=None)) -> DealResponse:
    user_id = user_from_header(authorization)
    deal = deal_for_user(deal_id, user_id)
    if deal["paid_at"] or deal["payment_url"]:
        raise HTTPException(status_code=409, detail="A payment request is already active")
    conn = get_db_connection()
    try:
        conn.execute("UPDATE sales_deals SET stage=?,updated_at=? WHERE id=? AND user_id=?", (body.stage, utc_now(), deal_id, user_id))
        conn.commit()
    finally:
        conn.close()
    return public_deal(deal_for_user(deal_id, user_id))


@router.post("/deals/{deal_id}/offer", response_model=DealResponse)
async def prepare_offer(deal_id: str, body: OfferUpdate, authorization: Optional[str] = Header(default=None)) -> DealResponse:
    user_id = user_from_header(authorization)
    deal = deal_for_user(deal_id, user_id)
    if deal["payment_url"] or deal["paid_at"]:
        raise HTTPException(status_code=409, detail="A payment request already exists")
    if not deal["contact_email"]:
        raise HTTPException(status_code=422, detail="Add a contact email before preparing an offer")
    version = deal["offer_version"] + 1
    tx = ATXPLedger.propose(
        type="customer_payment_request", agent="sales_agent", user_id=user_id,
        payload={"to": deal["contact_email"], "subject": deal["service"],
                 "body": f"{body.amount_cents}|{body.currency}|{body.description}", "deal_id": deal_id},
        requires_approval=True, description=f"Create payment request for {deal['company']}",
        idempotency_key=offer_tx_key(deal_id, version),
    )
    if not ATXPLedger.get_transaction(tx.id):
        raise HTTPException(status_code=500, detail="Could not record approval transaction")
    conn = get_db_connection()
    try:
        conn.execute("""UPDATE sales_deals SET offer_text=?,amount_cents=?,currency=?,offer_version=?,
                        approved_version=NULL,stage='proposal',updated_at=? WHERE id=? AND user_id=?""",
                     (body.description, body.amount_cents, body.currency, version, utc_now(), deal_id, user_id))
        conn.commit()
    finally:
        conn.close()
    return public_deal(deal_for_user(deal_id, user_id))


@router.post("/deals/{deal_id}/approve", response_model=DealResponse)
async def approve_offer(deal_id: str, authorization: Optional[str] = Header(default=None)) -> DealResponse:
    user_id = user_from_header(authorization)
    deal = deal_for_user(deal_id, user_id)
    if not deal["offer_version"] or deal["payment_url"]:
        raise HTTPException(status_code=409, detail="Prepare an unpaid offer first")
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT id FROM atxp_transactions WHERE idempotency_key=? AND user_id=?",
                           (offer_tx_key(deal_id, deal["offer_version"]), user_id)).fetchone()
    finally:
        conn.close()
    if not row or not ATXPLedger.approve(row["id"], approved_by=user_id):
        raise HTTPException(status_code=500, detail="Could not record offer approval")
    conn = get_db_connection()
    try:
        conn.execute("UPDATE sales_deals SET approved_version=?,updated_at=? WHERE id=? AND user_id=?",
                     (deal["offer_version"], utc_now(), deal_id, user_id))
        conn.commit()
    finally:
        conn.close()
    return public_deal(deal_for_user(deal_id, user_id))


def create_stripe_request(deal: dict, account: str, method: str) -> tuple[str, str]:
    stripe_key()
    key = offer_tx_key(deal["id"], deal["offer_version"])
    if method == "checkout":
        session = stripe.checkout.Session.create(
            mode="payment", customer_email=deal["contact_email"],
            line_items=[{"price_data": {"currency": deal["currency"], "unit_amount": deal["amount_cents"],
                                         "product_data": {"name": deal["service"] or "Client service"}}, "quantity": 1}],
            metadata={"founderos_deal_id": deal["id"]},
            success_url=f"{app_base_url()}/dashboard?customer_payment=success",
            cancel_url=f"{app_base_url()}/dashboard?customer_payment=cancelled",
            stripe_account=account, idempotency_key=f"{key}_checkout",
        )
        return session.id, session.url
    customer = stripe.Customer.create(
        email=deal["contact_email"], name=deal["contact_name"] or deal["company"],
        metadata={"founderos_deal_id": deal["id"]}, stripe_account=account,
        idempotency_key=f"{key}_customer",
    )
    invoice = stripe.Invoice.create(
        customer=customer.id, collection_method="send_invoice", days_until_due=14,
        currency=deal["currency"],
        auto_advance=False, metadata={"founderos_deal_id": deal["id"]},
        stripe_account=account, idempotency_key=f"{key}_invoice",
    )
    stripe.InvoiceItem.create(
        customer=customer.id, invoice=invoice.id, amount=deal["amount_cents"],
        currency=deal["currency"], description=deal["offer_text"],
        stripe_account=account, idempotency_key=f"{key}_item",
    )
    final = stripe.Invoice.finalize_invoice(invoice.id, stripe_account=account, idempotency_key=f"{key}_finalize")
    if not final.hosted_invoice_url:
        raise ValueError("Stripe did not return a hosted invoice URL")
    return final.id, final.hosted_invoice_url


@router.post("/deals/{deal_id}/payment", response_model=PaymentResponse)
async def create_payment(deal_id: str, body: PaymentRequest, authorization: Optional[str] = Header(default=None)) -> PaymentResponse:
    user_id = user_from_header(authorization)
    deal = deal_for_user(deal_id, user_id)
    account = account_for_user(user_id)
    stripe_key()
    status = await asyncio.to_thread(connected_status, user_id)
    if not status.business_name:
        raise HTTPException(status_code=409, detail="Add your business name in Stripe setup before creating a payment request.")
    if not status.charges_enabled:
        raise HTTPException(status_code=409, detail="Stripe has paused payments for this connected account. Complete the actions required in Stripe setup before creating a payment request.")
    if deal["approved_version"] != deal["offer_version"] or not deal["offer_version"]:
        raise HTTPException(status_code=409, detail="Approve the current offer first")
    if deal["payment_url"]:
        raise HTTPException(status_code=409, detail="Payment request already created")
    conn = get_db_connection()
    try:
        tx = conn.execute("SELECT id,status FROM atxp_transactions WHERE idempotency_key=? AND user_id=?",
                          (offer_tx_key(deal_id, deal["offer_version"]), user_id)).fetchone()
        if not tx or tx["status"] != "approved":
            raise HTTPException(status_code=409, detail="Offer approval is missing")
        # Claim this deal before the external call. A retry uses Stripe idempotency keys.
        stale_before = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        updated = conn.execute("""UPDATE sales_deals SET payment_method=?,updated_at=?
                                  WHERE id=? AND user_id=? AND payment_url=''
                                  AND (payment_method='' OR (payment_method=? AND updated_at<?))""",
                               (f"creating_{body.method}", utc_now(), deal_id, user_id,
                                f"creating_{body.method}", stale_before)).rowcount
        conn.commit()
        if not updated:
            raise HTTPException(status_code=409, detail="Payment request is already being created")
    finally:
        conn.close()
    try:
        object_id, url = await asyncio.to_thread(create_stripe_request, deal, account, body.method)
    except (stripe.StripeError, ValueError) as exc:
        logger.error("Stripe customer payment request failed for deal %s: %s", deal_id, exc)
        conn = get_db_connection()
        try:
            conn.execute("UPDATE sales_deals SET payment_method='' WHERE id=? AND user_id=? AND payment_url=''", (deal_id, user_id))
            conn.commit()
        finally:
            conn.close()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    conn = get_db_connection()
    try:
        conn.execute("""UPDATE sales_deals SET payment_method=?,stripe_object_id=?,payment_url=?,
                        stage='payment_pending',updated_at=? WHERE id=? AND user_id=?""",
                     (body.method, object_id, url, utc_now(), deal_id, user_id))
        conn.commit()
    finally:
        conn.close()
    ATXPLedger.execute(tx["id"], result={"stripe_object_id": object_id, "url": url, "account": account})
    updated_deal = deal_for_user(deal_id, user_id)
    return PaymentResponse(deal=public_deal(updated_deal), payment_url=url)


@router.get("/connect/start", response_model=ConnectStartResponse)
async def connect_start(authorization: Optional[str] = Header(default=None)) -> ConnectStartResponse:
    user_id = user_from_header(authorization)
    client_id = os.getenv("STRIPE_CONNECT_CLIENT_ID", "")
    stripe_key()
    if not client_id:
        raise HTTPException(status_code=503, detail="Stripe Connect client ID is not configured")
    state = secrets.token_urlsafe(32)
    conn = get_db_connection()
    try:
        conn.execute("INSERT INTO stripe_connect_states(state,user_id,expires_at) VALUES (?,?,?)",
                     (state, user_id, int(time.time()) + 600))
        conn.commit()
    finally:
        conn.close()
    query = urlencode({"response_type": "code", "client_id": client_id, "scope": "read_write",
                       "redirect_uri": callback_url(), "state": state})
    return ConnectStartResponse(url=f"https://connect.stripe.com/oauth/authorize?{query}")


@router.get("/connect/callback")
async def connect_callback(state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    if error:
        return RedirectResponse(f"{app_base_url()}/dashboard?stripe_connect=cancelled")
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT user_id,expires_at FROM stripe_connect_states WHERE state=?", (state,)).fetchone()
        if not row or row["expires_at"] < int(time.time()) or not code:
            raise HTTPException(status_code=400, detail="Invalid or expired Stripe Connect response")
        conn.execute("DELETE FROM stripe_connect_states WHERE state=?", (state,))
        conn.commit()
        user_id = row["user_id"]
    finally:
        conn.close()
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post("https://connect.stripe.com/oauth/token", data={
            "client_secret": stripe_key(), "grant_type": "authorization_code", "code": code,
        })
    if response.status_code != 200:
        logger.error("Stripe Connect token exchange failed: %s", response.status_code)
        raise HTTPException(status_code=502, detail="Stripe Connect authorization failed")
    account = response.json().get("stripe_user_id", "")
    if not account.startswith("acct_"):
        raise HTTPException(status_code=502, detail="Stripe did not return an account ID")
    conn = get_db_connection()
    try:
        mode = "live" if os.getenv("STRIPE_SECRET_KEY", "").startswith("sk_live_") else "test"
        conn.execute("""INSERT INTO stripe_connected_businesses(user_id,stripe_account_id,stripe_mode) VALUES (?,?,?)
                        ON CONFLICT(user_id) DO UPDATE SET stripe_account_id=excluded.stripe_account_id,
                        stripe_mode=excluded.stripe_mode,connected_at=CURRENT_TIMESTAMP""",
                     (user_id, account, mode))
        conn.commit()
    finally:
        conn.close()
    return RedirectResponse(f"{app_base_url()}/dashboard?stripe_connect=success")


def process_payment_event(event: dict) -> bool:
    event_type = event.get("type", "")
    obj = event.get("data", {}).get("object", {})
    if event_type not in {"checkout.session.completed", "checkout.session.async_payment_succeeded", "invoice.paid"}:
        return False
    if event_type.startswith("checkout") and obj.get("payment_status") != "paid":
        return False
    if event_type == "invoice.paid":
        is_paid = obj.get("paid") is True or obj.get("status") == "paid"
        if not is_paid or obj.get("paid_out_of_band") is True:
            return False
    account = event.get("account", "")
    amount = obj.get("amount_total") if event_type.startswith("checkout") else obj.get("amount_paid")
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM customer_payment_events WHERE event_id=?", (event["id"],)).fetchone():
            conn.rollback()
            return False
        deal = conn.execute("""SELECT d.* FROM sales_deals d JOIN stripe_connected_businesses b ON b.user_id=d.user_id
                               WHERE d.stripe_object_id=? AND b.stripe_account_id=?""", (obj.get("id", ""), account)).fetchone()
        if not deal:
            conn.rollback()
            return False
        if deal["paid_at"] or deal["amount_cents"] != amount or deal["currency"] != obj.get("currency"):
            conn.execute("INSERT INTO customer_payment_events(event_id,event_type) VALUES (?,?)", (event["id"], event_type))
            conn.commit()
            return False
        conn.execute("UPDATE sales_deals SET stage='won',paid_at=?,updated_at=? WHERE id=?", (utc_now(), utc_now(), deal["id"]))
        for title in ONBOARDING_STEPS:
            conn.execute("""INSERT OR IGNORE INTO customer_onboarding_tasks(id,deal_id,user_id,title)
                            VALUES (?,?,?,?)""", (str(uuid.uuid4()), deal["id"], deal["user_id"], title))
        conn.execute("INSERT INTO customer_payment_events(event_id,deal_id,event_type) VALUES (?,?,?)",
                     (event["id"], deal["id"], event_type))
        conn.commit()
        return True
    finally:
        conn.close()


@router.post("/webhook")
async def customer_revenue_webhook(request: Request, stripe_signature: Optional[str] = Header(default=None, alias="Stripe-Signature")) -> dict:
    secret = os.getenv("STRIPE_CONNECT_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(status_code=503, detail="Connect webhook secret is not configured")
    try:
        event = stripe.Webhook.construct_event(await request.body(), stripe_signature or "", secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook") from exc
    event_data = event.to_dict()
    matched = process_payment_event(event_data)
    # Checkout can complete before its Session ID is committed locally.
    # Ask Stripe to retry a known in-flight deal instead of losing the event.
    if not matched:
        obj = event_data.get("data", {}).get("object", {})
        deal_id = (obj.get("metadata") or {}).get("founderos_deal_id")
        if deal_id:
            conn = get_db_connection()
            try:
                pending = conn.execute("""SELECT 1 FROM sales_deals d JOIN stripe_connected_businesses b
                    ON b.user_id=d.user_id WHERE d.id=? AND b.stripe_account_id=?
                    AND d.stripe_object_id='' AND d.payment_method LIKE 'creating_%'""",
                    (deal_id, event_data.get("account", ""))).fetchone()
            finally:
                conn.close()
            if pending:
                raise HTTPException(status_code=503, detail="Payment request is still being recorded")
    return {"received": True}


@router.post("/tasks/{task_id}")
async def update_task(task_id: str, body: TaskUpdate, authorization: Optional[str] = Header(default=None)) -> dict:
    user_id = user_from_header(authorization)
    conn = get_db_connection()
    try:
        updated = conn.execute("UPDATE customer_onboarding_tasks SET completed_at=? WHERE id=? AND user_id=?",
                               (utc_now() if body.completed else None, task_id, user_id)).rowcount
        conn.commit()
        if not updated:
            raise HTTPException(status_code=404, detail="Onboarding task not found")
        return {"updated": True}
    finally:
        conn.close()
