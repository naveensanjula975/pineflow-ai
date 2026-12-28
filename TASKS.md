# Tasks

`[x]` written **and** checked by something that ran. `[~]` written, but never run. `[ ]` not started.

What has run so far, on a machine without the project's dependencies installed:

- 120 backend unit tests of the pure logic, through a small stand-in for pytest on Python 3.9.
- 11 frontend helper tests, through a small stand-in for vitest on Node 24.
- A TypeScript check of the web app with third-party packages stubbed out.
- A static comparison of the SQLAlchemy models with the migration's SQL.

**Nothing that needs FastAPI, PostgreSQL, Redis, React or a browser has been run.**

## Before anything else

- [ ] Run `make setup` and commit `apps/api/uv.lock` and `pnpm-lock.yaml`
- [ ] Run `make format`, then `make lint`, and fix what mypy, ruff and ESLint report
- [ ] Run `docker compose up --build` and `make test-api`
- [ ] Run `make test-web`, then `make test-e2e`
- [ ] Compile the four scripts in `examples/pine-scripts` in TradingView's Pine Editor

## Phase 1: Foundation

- [~] Docker Compose, Dockerfiles, Makefile, GitHub Actions
- [~] Settings with startup checks for unsafe production values
- [~] Schema of 31 tables, row-level security, append-only triggers (compared with the models, not applied)
- [~] Supabase JWT checks, demo sign-in, workspaces
- [~] App shell, theme, sign-in, password reset, landing and legal pages
- [ ] Workspace invitations (the schema and roles exist, there is no screen or endpoint)

## Phase 2: Strategy builder

- [x] Pine Script v6 renderer for the specification
- [x] Static Pine checks
- [x] Mock AI parser
- [~] Claude provider: extraction, generation, fixes, streaming, usage records, daily limit
- [~] Chat, specification card, code panel, versions, comparison, restore
- [ ] Chart screenshots in chat

## Phase 3: TradingView

- [x] Signal contract: parsing and validation
- [~] Webhook endpoint, hashed tokens, rotation, rate limits, optional IP allowlist
- [~] Outbox, Celery worker, retries, dead-letter status
- [~] Webhook logs, test signals, setup check
- [ ] A real alert received from TradingView

## Phase 4: Paper trading

- [x] Fill, P&L, protective level and position rules
- [x] Risk rules
- [~] Engine: orders, fills, positions, ledger, reservations, account locking
- [~] Binance spot quotes and stop monitoring
- [~] Kill switches
- [ ] Partial fills (the rules and schema support them, the simulator always fills in full)
- [ ] Continuous limit-order fills in signal-price mode (checked only when another entry signal arrives)

## Phase 5: Analytics

- [x] Metrics and TradingView CSV parsing
- [~] Dashboard, analytics, strategy comparison, monthly table, CSV export
- [~] Live updates over WebSocket
- [ ] Email, Telegram and Discord notifications

## Phase 6: Broker testnet

- [ ] Binance Spot Testnet adapter
- [ ] Credential encryption
- [ ] Reconciliation of orders and balances

## Phase 7: Hardening

- [ ] Load test of webhook intake
- [ ] External security review
- [ ] Backup and restore drill
- [ ] Metrics and alerting
- [ ] Automated accessibility check

## Phase 8: Live trading

- [ ] Not started. Needs its own design, legal review and step-up authentication.
