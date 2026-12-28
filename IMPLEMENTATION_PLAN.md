# Implementation plan

**Goal of the first release:** the paper-trading loop works end to end. Describe a strategy, confirm
its specification, get Pine Script v6, deploy to paper, receive a signal, open and close a simulated
position, and see correct P&L. Everything else ranks below that.

## Principles

1. **Trading logic is plain Python.** Fills, P&L, risk, signal parsing, Pine rendering and Pine checks
   live in `domain.py`-style modules with no FastAPI, SQLAlchemy or network imports.
2. **One database transaction per signal.** Order, fill, position, ledger, risk decision, event status
   and outbox status commit together. A crash rolls all of it back and the retry starts clean.
3. **AI proposes, people confirm, deterministic code trades.** No AI code path can reach an order,
   a risk limit or a deployment.
4. **Say what is simulated and what is unverified,** in the UI and in the docs.

## Order of work

| Phase | Content | Exit test |
|---|---|---|
| 1 Foundation | Config, auth, tenancy, schema, Docker, design system | Sign in, see an empty dashboard |
| 2 Strategy builder | Specification, generation, static checks, versions | The example prompt yields a version |
| 3 TradingView | Tokens, webhook, outbox, workers, logs | A duplicate alert creates one event |
| 4 Paper trading | Orders, positions, ledger, risk, quotes | Entry and exit reconcile to the ledger |
| 5 Analytics | KPIs, charts, tables, CSV, live refresh | Dashboard P&L equals the trades table |
| 6 Testnet | Adapter, encryption, reconciliation | Not started |
| 7 Hardening | Load test, security review, restore drill | Not started |
| 8 Live | Needs its own review | Not started; startup blocks it |

## Decisions

| Decision | Why | Cost |
|---|---|---|
| Deployment IDs go in the TradingView alert box, not in Pine | One immutable script works for any deployment | Two things to paste |
| Positions belong to a deployment, not an account | Strategies stay independent on one symbol | No netting between strategies |
| Cash changes only on fees and realized P&L; open notional is reserved margin at 1x | Same accounting for long and short | Not a spot wallet view |
| Exits skip entry limits | A daily cap must never trap a position | None intended |
| Duplicates increment a counter on the first event | The unique constraint is the guarantee | No separate DUPLICATE row |
| Migrations are handwritten SQL | RLS policies and triggers are explicit | CI must check drift against the models |
