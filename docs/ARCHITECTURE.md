# Architecture

```mermaid
flowchart LR
  Browser[Next.js web app] -->|REST, SSE| API[FastAPI]
  Browser <-->|WebSocket: what changed| API
  TV[TradingView alert] -->|HTTPS POST| API
  API --> PG[(PostgreSQL)]
  API -->|wake-up| Redis[(Redis)]
  Beat[Celery beat] --> Redis --> Worker[Celery worker]
  Worker --> PG
  Worker -->|public quotes| Binance[Binance spot API]
  API -->|specification and code| Claude[Claude API]
```

One FastAPI codebase runs as three processes: the API, a worker and a scheduler. It is a modular
monolith, because a signal must update orders, positions, ledger and logs in one transaction.

## A signal, step by step

```mermaid
sequenceDiagram
  participant T as TradingView
  participant A as API
  participant P as PostgreSQL
  participant W as Worker
  T->>A: POST /webhooks/tradingview/{token}
  A->>A: Size, rate limit, token hash, contract
  A->>P: Insert webhook_event and outbox row (one transaction)
  A-->>T: 202
  A--)W: Wake-up through Redis
  W->>P: Claim the oldest row for each deployment
  W->>W: Fetch a quote if the deployment uses market prices
  W->>P: Lock account, check risk, write order, fill, position, ledger, status
  W--)A: Publish what changed
```

- The API only stores the signal, so it can answer within TradingView's 3-second limit.
- A unique constraint on `(deployment_id, event_id)` makes a repeated alert harmless.
- PostgreSQL is the source of truth. If Redis is down, signals wait and the scheduler picks them up.
- Each deployment's signals run one at a time and in order, so an exit cannot overtake its entry.
- A failed attempt rolls back completely and is retried. After the last retry the event is `FAILED`.

## Backend modules

`domain.py` files hold rules and import only the standard library. `service.py` and `engine.py` do
database work. `routes.py` handles HTTP. Only `trading/engine.py` creates fills, positions, trades or
ledger entries.

## AI

1. **Extract.** The model returns a specification that must match a schema.
2. **Confirm.** Nothing is generated until the user confirms, including any stated assumptions.
3. **Generate.** The model writes Pine Script from the confirmed specification.
4. **Check.** Static rules run on the result, which is stored as data. No generated code is executed.

The AI modules cannot import the trading, risk or deployment modules. The model gets conversation
text, specifications and scripts, never tokens or credentials.

The mock provider replaces the model with a parser and a template renderer. It is always labelled.

## Frontend

TanStack Query owns server data. The WebSocket sends only the names of changed resources, and the
client refetches them, so there is one path for data and one place for authorization. Zustand holds
display preferences and filters. Amounts stay strings until they are displayed.
