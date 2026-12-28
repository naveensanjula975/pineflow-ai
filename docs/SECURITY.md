# Security

This describes what the code does. No external review or penetration test has taken place.

## Controls

| Risk | Control |
|---|---|
| Real orders by mistake | No live or testnet adapter exists. Startup fails if either switch is on |
| Reading another tenant's data | Every query filters on the workspace. Forced row-level security backs it up |
| Forged sessions | Supabase JWTs are verified against its public keys, including issuer, audience and expiry |
| Demo access in production | Startup fails if `DEMO_MODE` is on with `APP_ENV=production` |
| Leaked webhook URL | 256-bit token, stored only as a hash, shown once, replaceable at any time |
| Replayed or late alerts | Unique event IDs, a maximum signal age and an order check |
| Oversized or malformed input | 8 KB body limit, strict parsing, rate limits per token and per address |
| Prompt injection | The model has no tools and cannot reach orders, limits or deployments. Users confirm each step |
| Malicious generated code | Scripts are stored as text and never executed. Static checks look for credential-like strings |
| Secrets in logs | Access logs are off, sensitive keys are redacted, payloads are reduced to known fields |
| Script injection in the browser | Content Security Policy with a nonce; React escapes model output |
| Formulas in exported CSV | Cells that start like a formula are neutralised |
| Tampered history | Triggers block edits to ledger, fills, trades and audit logs |

## Limits you should know

- **TradingView does not sign webhooks** or allow custom headers. The URL is the only secret, so anyone
  who has it can send signals to that deployment. Risk limits still apply. Replace the URL if it leaks.
- The **IP allowlist** is off by default. Turn it on in production, but only behind a proxy that
  replaces `X-Forwarded-For` as `infrastructure/nginx/api.conf` does.
- The browser keeps the session in web storage, as Supabase does by default, so the Content Security
  Policy matters.
- There is no step-up authentication. Live trading would need it.
- Broker credentials are not collected. `broker_connections` exists in the schema but nothing writes to it.

## Handling secrets

Keep them in `.env` locally and in a secret manager in production. Only `NEXT_PUBLIC_*` values reach the
browser. The Supabase service-role key is not used. The passwords in `docker-compose.yml` are for local
use only.

## If a webhook URL leaks

1. Open the strategy, choose **New URL** and update the TradingView alert.
2. Use the account's **Kill switch** if signals are still arriving.
3. Check Webhook Logs for events you do not recognise.
