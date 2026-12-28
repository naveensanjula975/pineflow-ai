# PineFlow AI: project conventions

Monorepo: `apps/api` (FastAPI, Python 3.12+), `apps/web` (Next.js App Router), `packages/*`.

## Rules that protect money and data

- Money, price and quantity are `Decimal` in Python, `NUMERIC` in Postgres and **strings** in JSON.
  Never use `float` for them. The frontend converts only to display or plot.
- Every tenant query filters on `workspace_id`. RLS is the second barrier, not the first.
- Only `modules/trading/engine.py` creates fills, positions, trades or ledger entries.
- Lock the `trading_accounts` row (`FOR UPDATE`) before reading balances or positions to decide on an order.
- No network calls while holding that lock. Fetch quotes first.
- AI modules must not import from `trading`, `risk` or `deployments`.
- A `strategy_versions` row never changes its code or specification. Change means a new version.
- Never log a webhook URL, token, JWT or payload secret. Uvicorn access logs stay off.
- Live trading has no adapter. Do not relax the startup check that rejects `ENABLE_LIVE_TRADING=true`.

## Structure

- `modules/<name>/domain.py`: standard library only, no I/O. Unit test these heavily.
- `modules/<name>/service.py`: database work. `routes.py`: HTTP only, no business rules.
- All models live in `app/database/models.py`. Schema changes need a new Alembic revision; never edit
  a released one. `alembic check` must be clean.
- Raise `AppError(code, message, status)`. Codes are SCREAMING_SNAKE_CASE and stable.
- API types used by the web app live in `packages/api-client/src/types.ts`.

## UI

- Colors come from the tokens in `apps/web/app/globals.css`. No raw hex values in components.
- Profit, loss and status always carry text or a sign as well as color.
- Label simulated numbers as simulated. Never render invented data, including in empty states.

## Commands

`make setup | dev | migrate | seed | test | lint | format | build`. Tests use simulation or mocks only.
