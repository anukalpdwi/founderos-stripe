# Stripe launch guide

## What is working in the app

- **FounderOS subscription:** the Billing tab opens Stripe Checkout for the $49/month plan and metered prices. Checkout branding now works when the platform's test account lacks a display name. The Stripe Customer Portal manages an active subscription.
- **Business connection:** the Sales & revenue tab connects a Standard Stripe account, shows its current payment readiness, provides a business name editor, and opens Stripe-hosted onboarding for verification steps.
- **Client collection:** after an offer is approved, Checkout and invoice objects are created on the connected business account. Signed Connect webhooks mark deals paid and create onboarding tasks. The platform subscription and client revenue use separate webhook endpoints.

## Finish the connected test account first

1. In **Sales & revenue**, enter the real business or trading name in **Business profile** and select **Save to Stripe**. If Stripe refuses the API update, select **Complete setup in Stripe**.
2. In Stripe's onboarding flow, complete the requested business details and verification. Return to FounderOS and select **Check status**. The app enables Checkout and invoices only when Stripe reports a business name and `charges_enabled=true`.
3. Use a new approved test deal to generate a Checkout link and an invoice. Pay with a Stripe test payment method and verify that the signed Connect webhook moves the deal to **Won**. Test data never moves to live mode.

## Purchase the FounderOS test subscription

Open **Billing → Activate Plan ($49/mo)**, complete Stripe Checkout with a test card, and return to the dashboard. The app checks that the returned Checkout Session belongs to the signed-in user. Configure the platform webhook below so renewals and payment failures stay in sync after the browser is closed.

## Public deployment

1. Choose a domain, for example `app.example.com` for React and `api.example.com` for FastAPI. Host both over HTTPS. Set `FOUNDEROS_PUBLIC_URL=https://app.example.com` on the backend and `VITE_API_URL=https://api.example.com` when building the frontend.
2. Set `ENVIRONMENT=production` and a long random `JWT_SECRET`. Store Stripe secrets in your hosting provider's secret manager. Keep test and live keys, Connect client IDs, and webhook signing secrets separate.
3. Register `https://api.example.com/api/v1/customer-revenue/connect/callback` as the **live Connect OAuth redirect URI**. Set `STRIPE_CONNECT_REDIRECT_URI` to that exact URL. Reconnect businesses in live mode; a test connected account cannot be reused with a live key.
4. Register **two live Stripe webhook destinations**:
   - Platform billing: `https://api.example.com/api/v1/billing/webhook` for `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, and `invoice.payment_failed`. Put its signing secret in `STRIPE_WEBHOOK_SECRET`.
   - Connect events: `https://api.example.com/api/v1/customer-revenue/webhook`, set to listen to **events on connected accounts**, for `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `invoice.paid`. Put its separate signing secret in `STRIPE_CONNECT_WEBHOOK_SECRET`.
5. Complete your **platform's own live Stripe business verification**, branding, and payout setup in Stripe. Each connected business must complete its own Stripe onboarding before live payment collection. FounderOS cannot supply legal or bank details for them.
6. Perform a live small-value purchase and refund, a live connected-account payment, an invoice, a cancellation, and a failed payment. Verify webhook delivery, local subscription state, collected revenue, onboarding, and receipts.

## Production engineering gate

The current backend still uses a local SQLite database and has other legacy endpoints outside these Stripe flows. Before serving multiple production users or instances, migrate the datastore to a managed database, run a complete authorization review across all routers, add durable background jobs for webhook processing, configure backups and monitoring, and complete the repository's existing TypeScript and test-suite failures. Until then, treat this as a production-oriented integration, not a completed production deployment.

Stripe references: [Standard account onboarding](https://docs.stripe.com/connect/standard-accounts), [Account updates](https://docs.stripe.com/api/accounts/update), [Checkout Sessions](https://docs.stripe.com/api/checkout/sessions/create), [Connect charge types](https://docs.stripe.com/connect/charges), [webhook setup](https://docs.stripe.com/events/set-up-events).
