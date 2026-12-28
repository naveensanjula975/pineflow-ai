# API

Base path `/api/v1`. The API serves its full OpenAPI schema at `/docs` outside production.

## Conventions

- **Auth:** `Authorization: Bearer <JWT>`. Send `X-Workspace-Id` to choose a workspace; the default is your first.
- **Amounts** are decimal strings: `"90000.00000000"`. Never parse them as floats for arithmetic.
- **Lists** return `{"items": [...], "total": n}` and take `limit` (1 to 200) and `offset`. Accounts,
  positions, deployments and versions return plain arrays.
- **Errors** have one shape. Codes are stable; messages are not.

```json
{ "error": { "code": "OPEN_QUESTIONS", "message": "…", "details": null, "correlation_id": "…" } }
```

- Actions that trade or are hard to undo need `"confirm": true` in the body.

## Endpoints

| Method and path | Purpose |
|---|---|
| `POST /auth/demo-login` | Demo token. 404 unless demo mode is on |
| `GET /auth/me` | User, role and workspaces |
| `GET`, `PATCH /users/profile` | Name, timezone, risk disclosure |
| `POST /workspaces` | Create a workspace |
| `GET`, `POST /conversations` · `GET /conversations/{id}` · `…/messages` | Chat history |
| `GET /ai/provider` | Which provider is active and whether it is the mock |
| `POST /ai/chat` | Streamed answer (server-sent events: `delta`, `done`, `error`) |
| `POST /ai/extract-specification` | Text to specification; omit `message` to regenerate |
| `POST /ai/generate-pine` | Confirm a specification and create a version |
| `POST /ai/fix-pine` | New version from compiler errors |
| `GET`, `POST /strategies` · `GET`, `PATCH /strategies/{id}` | Strategies and drafts |
| `POST /strategies/{id}/archive` · `restore` · `duplicate` | Manage a strategy |
| `GET`, `POST /strategies/{id}/versions` · `POST …/{version}/confirm-compiled` | Versions |
| `GET`, `POST /deployments` · `GET /deployments/{id}` | Deploy a version to paper |
| `POST /deployments/{id}/pause` · `resume` · `stop` · `rotate-token` | Control a deployment |
| `POST /deployments/{id}/preflight` · `test-signal` | Setup check and simulated signal |
| `POST /webhooks/tradingview/{token}` | Signal intake |
| `GET /webhook-events` · `GET /webhook-events/{id}` | Signal logs |
| `POST /backtests/import` · `GET /backtests` · `GET /backtests/{id}` | TradingView results |
| `GET`, `POST /accounts` · `PUT /accounts/{id}/costs` | Paper accounts |
| `GET /positions` · `POST /positions/{id}/close` | Open positions |
| `GET /orders` · `POST /orders/{id}/cancel` | Orders |
| `GET /trades` | Closed trades |
| `GET`, `PUT /risk/settings?account_id=` | Risk limits |
| `GET`, `POST /risk/kill-switch` | Halt or allow entries |
| `GET /risk/decisions` | Every approval and rejection |
| `GET /analytics/overview` · `equity` · `drawdown` · `pnl` · `strategies` · `exposure` | Reporting |
| `GET /notifications` · `POST /notifications/read-all` | In-app notifications |
| `GET /brokers` | What can execute orders |
| `GET /health/live` · `GET /health/ready` | Probes |
| `WS /ws/dashboard` | Names of changed resources |

## Webhook event contract

The JSON Schema of the flat shape is `packages/webhook-contract/signal.schema.json`. Samples are in
`examples/webhook-payloads`. Two shapes are accepted.

**From TradingView.** The alert box supplies the identity and the script supplies `signal`:

```json
{
  "schema_version": 1,
  "deployment_id": "11111111-1111-4111-8111-111111111111",
  "strategy_version_id": "22222222-2222-4222-8222-222222222222",
  "symbol": "BINANCE:BTCUSDT",
  "signal_time": "2026-12-28T10:30:00Z",
  "signal_price": "95000.00",
  "signal": { "action": "ENTER_LONG", "event_key": "ENTER_LONG-1798453800000", "reason": "ENTRY" }
}
```

**Flat.** For tests and other senders:

| Field | Required | Notes |
|---|---|---|
| `schema_version` | yes | `1` |
| `deployment_id`, `strategy_version_id` | yes | Must match the token's deployment |
| `event_id` | yes | 1 to 120 of `A-Z a-z 0-9 . _ : -`. The idempotency key |
| `symbol` | yes | `EXCHANGE:TICKER` |
| `action` | yes | `ENTER_LONG`, `EXIT_LONG`, `ENTER_SHORT`, `EXIT_SHORT` |
| `signal_price` | yes | Decimal string above zero |
| `signal_time` | yes | ISO 8601 with a timezone |
| `order_type`, `limit_price` | no | `MARKET` (default), or `LIMIT` with a price; entries only |
| `quantity` | no | Overrides the deployment's size; risk limits still apply |
| `reason` | no | Up to 60 characters |

| Response | Meaning |
|---|---|
| `202`, `status: QUEUED` | Stored and waiting for the worker |
| `202`, `status: DUPLICATE` | Seen before; nothing will run |
| `202`, `status: REJECTED` | Stored with an `error_code`; a retry would not help |
| `404` | Unknown or revoked token |
| `413`, `429` | Over 8 KB, or too many requests |
| `5xx` | Not stored. TradingView retries most of these |

An event moves through `RECEIVED`, `VALIDATED`, `QUEUED`, `PROCESSING` and then `EXECUTED`,
`REJECTED` or `FAILED`.
