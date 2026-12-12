"""Customer revenue never marks a deal paid without a matching Connect event."""

import tempfile
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import database
from app.api.endpoints import customer_revenue


@pytest.fixture
def client(monkeypatch):
    with tempfile.TemporaryDirectory() as temp:
        monkeypatch.setattr(database, "DB_PATH", str(Path(temp) / "test.db"))
        database.init_db()
        monkeypatch.setattr(customer_revenue, "user_from_header", lambda _auth: "user-1")
        app = FastAPI()
        app.include_router(customer_revenue.router)
        with TestClient(app) as test_client:
            yield test_client


def create_deal(client):
    response = client.post("/api/v1/customer-revenue/deals", json={
        "company": "Acme", "contact_name": "Alex", "contact_email": "alex@example.com",
        "service": "Growth strategy", "notes": "Interested in a launch plan",
    })
    assert response.status_code == 201
    return response.json()["id"]


def test_offer_requires_approval_and_edit_invalidates_it(client):
    deal_id = create_deal(client)
    base = f"/api/v1/customer-revenue/deals/{deal_id}"
    offer = {"description": "90-day launch plan", "amount_cents": 250000, "currency": "usd"}
    assert client.post(f"{base}/offer", json=offer).status_code == 200
    assert client.post(f"{base}/approve", json={}).json()["approved_version"] == 1
    changed = client.post(f"{base}/offer", json={**offer, "amount_cents": 300000}).json()
    assert changed["offer_version"] == 2
    assert changed["approved_version"] is None


def test_matching_webhook_starts_onboarding_once(client):
    deal_id = create_deal(client)
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO stripe_connected_businesses(user_id,stripe_account_id) VALUES (?,?)", ("user-1", "acct_123"))
        conn.execute("UPDATE sales_deals SET amount_cents=250000,stripe_object_id='cs_123',payment_method='checkout' WHERE id=?", (deal_id,))
        conn.commit()
    finally:
        conn.close()
    event = {"id": "evt_1", "type": "checkout.session.completed", "account": "acct_123",
             "data": {"object": {"id": "cs_123", "payment_status": "paid", "amount_total": 250000, "currency": "usd"}}}
    assert customer_revenue.process_payment_event({**event, "account": "acct_wrong"}) is False
    assert customer_revenue.process_payment_event({**event, "id": "evt_wrong_amount", "data": {"object": {**event["data"]["object"], "amount_total": 1}}}) is False
    assert customer_revenue.process_payment_event(event) is True
    assert customer_revenue.process_payment_event(event) is False
    board = client.get("/api/v1/customer-revenue/deals").json()
    assert board["collected_cents"] == 250000
    assert board["deals"][0]["stage"] == "won"
    assert len(board["onboarding_tasks"]) == 3


def test_unpaid_checkout_and_out_of_band_invoice_do_not_count(client):
    deal_id = create_deal(client)
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO stripe_connected_businesses(user_id,stripe_account_id) VALUES (?,?)", ("user-1", "acct_123"))
        conn.execute("UPDATE sales_deals SET amount_cents=1000,stripe_object_id='cs_123' WHERE id=?", (deal_id,))
        conn.commit()
    finally:
        conn.close()
    unpaid = {"id": "evt_unpaid", "type": "checkout.session.completed", "account": "acct_123",
              "data": {"object": {"id": "cs_123", "payment_status": "unpaid", "amount_total": 1000, "currency": "usd"}}}
    assert customer_revenue.process_payment_event(unpaid) is False
    invoice = {"id": "evt_invoice", "type": "invoice.paid", "account": "acct_123",
               "data": {"object": {"id": "cs_123", "paid": True, "paid_out_of_band": True, "amount_paid": 1000, "currency": "usd"}}}
    assert customer_revenue.process_payment_event(invoice) is False
    assert client.get("/api/v1/customer-revenue/deals").json()["collected_cents"] == 0


def test_approved_checkout_uses_connected_account_and_signed_webhook(client, monkeypatch):
    deal_id = create_deal(client)
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO stripe_connected_businesses(user_id,stripe_account_id) VALUES (?,?)", ("user-1", "acct_business"))
        conn.commit()
    finally:
        conn.close()
    base = f"/api/v1/customer-revenue/deals/{deal_id}"
    assert client.post(f"{base}/offer", json={"description": "Launch plan", "amount_cents": 5000, "currency": "usd"}).status_code == 200
    assert client.post(f"{base}/approve", json={}).status_code == 200
    monkeypatch.setattr(customer_revenue, "stripe_key", lambda: "sk_test_fake")
    monkeypatch.setattr(customer_revenue, "connected_status", lambda _user_id: customer_revenue.ConnectedAccountStatus(
        connected=True, account_id="acct_business", business_name="Acme", charges_enabled=True,
        checkout_ready=True,
    ))
    calls = []

    def fake_stripe_create(deal, account, method):
        calls.append((deal["id"], account, method))
        return "cs_business", "https://checkout.stripe.com/test"

    monkeypatch.setattr(customer_revenue, "create_stripe_request", fake_stripe_create)
    payment = client.post(f"{base}/payment", json={"method": "checkout"})
    assert payment.status_code == 200
    assert calls == [(deal_id, "acct_business", "checkout")]
    assert client.post(f"{base}/payment", json={"method": "checkout"}).status_code == 409

    monkeypatch.setenv("STRIPE_CONNECT_WEBHOOK_SECRET", "whsec_test")
    event = {"id": "evt_paid", "type": "checkout.session.completed", "account": "acct_business",
             "data": {"object": {"id": "cs_business", "payment_status": "paid", "amount_total": 5000, "currency": "usd"}}}
    payload = json.dumps(event).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(b"whsec_test", timestamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    bad = client.post("/api/v1/customer-revenue/webhook", content=payload, headers={"Stripe-Signature": "t=1,v1=bad"})
    assert bad.status_code == 400
    paid = client.post("/api/v1/customer-revenue/webhook", content=payload,
                       headers={"Stripe-Signature": f"t={timestamp},v1={signature}"})
    assert paid.status_code == 200
    board = client.get("/api/v1/customer-revenue/deals").json()
    assert board["collected_cents"] == 5000
    assert len(board["onboarding_tasks"]) == 3


def test_business_setup_is_editable_and_blocks_unready_checkout(client, monkeypatch):
    deal_id = create_deal(client)
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO stripe_connected_businesses(user_id,stripe_account_id) VALUES (?,?)", ("user-1", "acct_business"))
        conn.commit()
    finally:
        conn.close()
    base = f"/api/v1/customer-revenue/deals/{deal_id}"
    client.post(f"{base}/offer", json={"description": "Launch plan", "amount_cents": 5000, "currency": "usd"})
    client.post(f"{base}/approve", json={})
    monkeypatch.setattr(customer_revenue, "stripe_key", lambda: "sk_test_fake")
    monkeypatch.setattr(customer_revenue, "connected_status", lambda _uid: customer_revenue.ConnectedAccountStatus(
        connected=True, account_id="acct_business", business_name="", charges_enabled=False,
    ))
    blocked = client.post(f"{base}/payment", json={"method": "checkout"})
    assert blocked.status_code == 409
    assert "business name" in blocked.json()["detail"]

    edits = []
    monkeypatch.setattr(customer_revenue.stripe.Account, "modify", lambda account, **kwargs: edits.append((account, kwargs)))
    updated = client.put("/api/v1/customer-revenue/connect/business-profile", json={"name": "Acme Studio"})
    assert updated.status_code == 200
    assert edits == [("acct_business", {"business_profile": {"name": "Acme Studio"}})]

    monkeypatch.setattr(customer_revenue.stripe.AccountLink, "create", lambda **kwargs: SimpleNamespace(url="https://connect.stripe.com/setup"))
    link = client.post("/api/v1/customer-revenue/connect/onboarding-link", json={})
    assert link.status_code == 200
    assert link.json()["url"] == "https://connect.stripe.com/setup"
