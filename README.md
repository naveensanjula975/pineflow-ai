# PineFlow AI

**Describe it. Build it. Backtest it. Automate it.**

PineFlow AI turns a plain-language trading idea into a structured specification and a Pine Script v6
strategy, then runs TradingView alerts through a paper-trading simulator with risk limits, versioning
and full signal logs.

> Paper trading only. This release has no live or testnet broker connection, and the API refuses to
> start if live trading is enabled. Nothing here is financial advice, and simulated or historical
> results do not predict future ones.

## Status

First release, not yet run as a whole. The trading, risk, webhook, Pine and analytics logic has been
tested on its own. The database, API, worker, browser and Docker parts are written but had not been run when
this file was written. See [TASKS.md](TASKS.md) for what is verified, what is not and what is missing.

## Start it

You need Docker with Compose, and nothing else.

```sh
cp .env.example .env
docker compose up --build
```

Open <http://localhost:3000>, choose **Sign in** and continue with the demo account. API docs are at
<http://localhost:8000/docs>.

For an account that already has a few simulated trades, run `make seed` and sign in as
`demo@example.com`. Its prices are invented and its strategy is labelled "Demo".

## Try the main flow

1. **New Strategy**, then send: `EMA 9 and EMA 21 crossover with RSI above 50, long only above CPR, BINANCE:BTCUSDT, 15 minute chart, 10% of equity, stop loss 2%, take profit 5%`
2. Check the specification and choose **Confirm & generate code**.
3. **Open strategy to deploy**, then **Deploy version 1**. Copy the webhook URL and alert message.
4. Choose **Test signal** and send `Enter long`, then `Exit long` at another price.
5. Look at Positions, Trade History, Dashboard and Webhook Logs.

To connect a real TradingView alert, see [docs/TRADINGVIEW_SETUP.md](docs/TRADINGVIEW_SETUP.md).

## AI provider

`AI_PROVIDER=mock` is the default. It is a small rule-based parser that needs no key, is labelled
"Mock AI" in the interface and understands only common indicators. For Claude, set:

```sh
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=...
ANTHROPIC_MODEL=claude-opus-5-6
```

Claude Opus 5.6 requires 30-day data retention on your Anthropic organization. Requests enable
Anthropic's server-side fallback, so another Claude model may answer if the first declines.

## Working on the code

Host tools are needed for linting, type checks and lockfiles: Python 3.12+ with
[uv](https://docs.astral.sh/uv/), Node 24 and [pnpm](https://pnpm.io/) 10.

| Command | What it does |
|---|---|
| `make setup` | Install dependencies and write the lockfiles |
| `make test-api` | Backend tests in Docker, on a separate test database |
| `make test-web` | Frontend unit tests |
| `make test-e2e` | Browser tests against a running `make dev` |
| `make format`, `make lint` | Format; then lint and type check |
| `make help` | Everything else |

**Lockfiles:** `apps/api/uv.lock` and `pnpm-lock.yaml` do not exist yet. Run `make setup` once and
commit both. CI fails until they are there, and Docker builds are not reproducible without them.

## Layout

```
apps/api                    FastAPI, SQLAlchemy, Celery
  app/modules/*/domain.py   Trading, risk and signal rules; no I/O
  alembic                   Migrations
apps/web                    Next.js interface
packages/api-client         Typed API client shared with the web app
packages/webhook-contract   JSON Schema of a signal
examples                    Pine scripts, webhook payloads, a backtest CSV
```

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [API](docs/API.md) ·
[Security](docs/SECURITY.md) · [TradingView setup](docs/TRADINGVIEW_SETUP.md) ·
[Paper trading](docs/PAPER_TRADING.md) · [Brokers](docs/BROKER_INTEGRATION.md) ·
[Deployment](docs/DEPLOYMENT.md) · [Roadmap](docs/ROADMAP.md) ·
[Implementation plan](IMPLEMENTATION_PLAN.md) · [Changelog](CHANGELOG.md)
