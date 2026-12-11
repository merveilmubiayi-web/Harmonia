# Harmonia billing — CinetPay (feature branch)

## Scope
- Currency support: `USD` and `CDF` as separate plan prices. No live FX conversion is performed.
- Country: `CD` (DR Congo). The CinetPay SDK documents `CDF` and `USD` currencies and the `OM_CD`, `AIRTEL_CD`, `MPESA_CD`, `AFRICELL_CD` payment methods.
- Checkout is server-created. The browser only receives the provider's HTTPS checkout URL.
- An organization subscription is activated only after a valid notification token and a server-to-server CinetPay status lookup return `SUCCESS`.
- A browser redirect to the result page never activates a subscription.

## Render environment variables
Set these on the **Harmonia API** service, not in Vercel or client-visible variables:
- `CINETPAY_API_KEY`: CinetPay key. Use a `sk_test_...` key for sandbox.
- `CINETPAY_API_PASSWORD`: CinetPay API password.
- `CINETPAY_WEBHOOK_BASE_URL`: public backend base URL, e.g. `https://harmonia-api-r502.onrender.com`.
- `FRONTEND_URL`: frontend base URL already used by the app.

The SDK chooses sandbox (`api.cinetpay.net`) or production (`api.cinetpay.co`) from the API key prefix. Do not put production keys in the test environment.

## Plan pricing
The migration creates `public.billing_plans`. No plan is activated and no price is invented by this change. Before offering checkout, insert/configure plans with:
- a stable `id`, `name`, `description`;
- `billing_period` = `month` or `year`;
- integer `price_usd` and `price_cdf` (CinetPay amount limits: 100–2,500,000);
- `is_active` = true only after both currency prices have been reviewed.

Prices are stored independently in each currency. There is no automatic exchange-rate conversion. Changing prices affects new checkouts only; existing payment rows retain their amount/currency.

## Database and rollout
1. Review the migration on the PR.
2. Apply it to a **Supabase development/staging branch**, never production as part of this PR.
3. Add sandbox credentials to a non-production Render environment.
4. Configure at least one plan and test success, failure, duplicate webhook, and pending webhook cases.
5. Only after approval, configure production credentials and apply the migration to production separately.

## Important limitations
- No customer card data is stored by Harmonia.
- No payout/withdrawal API is implemented. CinetPay merchant settlement and withdrawal availability, fees, currency settlement and KYC must be confirmed in the merchant account.
- The currently integrated Python SDK exposes the payment status and transaction identifiers, but its typed `PaymentStatus` does not expose the amount or currency returned by the provider. The webhook therefore **fails closed**: a `SUCCESS` response without matching, server-verified amount and currency is rejected and the subscription remains inactive/pending. This guard is implemented in `billing.py`, covered by unit tests (including a webhook-level test proving no subscription is inserted), and intentionally blocks activation until CinetPay exposes verifiable amount/currency data. Do not remove this guard or enable real billing until CinetPay confirms a raw status response contract (or an equivalent provider-supported control) and the comparison is verified end-to-end.
- This PR does not configure prices, credentials, live billing, or production deployment.


## État d'activation

Les paiements réels sont **désactivés par défaut** (CINETPAY_ENABLED=false). L'ajout futur des clés API ne suffit pas à activer les paiements : il faudra explicitement définir CINETPAY_ENABLED=true après validation du compte marchand, des identifiants, des URL de notification et des tests de rapprochement. Tant que ce drapeau reste faux, le checkout répond 503 et le webhook n'active aucun abonnement.
