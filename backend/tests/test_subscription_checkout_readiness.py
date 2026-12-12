"""Regression checks for platform subscription Checkout and webhook gates."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services.stripe_billing import StripeBillingService


def test_live_subscription_checkout_uses_platform_branding(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_test_placeholder")
    catalog = {key: f"price_{key}" for key in (
        "base_price_id", "credits_price_id", "prospect_price_id", "email_price_id", "linkedin_price_id"
    )}
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(url="https://checkout.stripe.com/live", id="cs_live_test")

    with patch.object(StripeBillingService, "get_billing_customer", return_value=None), \
         patch.object(StripeBillingService, "ensure_catalog_provisioned", return_value=catalog), \
         patch.object(StripeBillingService, "get_or_create_customer", return_value={"stripe_customer_id": "cus_live_test"}), \
         patch("stripe.checkout.Session.create", side_effect=fake_create):
        result = StripeBillingService.create_checkout_session(
            "user-1", "https://app.example/success", "https://app.example/cancel"
        )
    assert result["checkout_url"] == "https://checkout.stripe.com/live"
    assert captured["mode"] == "subscription"
    assert captured["branding_settings"]["display_name"] == "FounderOS AI"
    assert len(captured["line_items"]) == 5


def test_checkout_sync_rejects_other_users_session(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_placeholder")
    session = SimpleNamespace(to_dict=lambda: {
        "metadata": {"founderos_user_id": "user-2"}, "mode": "subscription", "status": "complete",
        "subscription": "sub_test", "customer": "cus_test",
    })
    with patch("stripe.checkout.Session.retrieve", return_value=session):
        with pytest.raises(ValueError, match="does not belong"):
            StripeBillingService.sync_checkout_session("cs_test", "user-1")


def test_unsigned_subscription_webhook_is_rejected(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_placeholder")
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    with pytest.raises(ValueError, match="must be configured"):
        StripeBillingService.handle_webhook(b"{}", None)
