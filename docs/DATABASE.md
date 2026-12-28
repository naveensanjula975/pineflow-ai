# Database

PostgreSQL 17. Models: `apps/api/app/database/models.py`. Schema:
`apps/api/alembic/versions/0001_initial.sql`.

## Rules

- **Money, prices and quantities** are `NUMERIC(28, 8)`; percentages are `NUMERIC(12, 4)`. Never floating point.
- **Times** are `timestamptz` in UTC. The exception is `backtest_trades`, because TradingView exports have no timezone.
- **Tenancy.** Tenant tables have a `workspace_id`. Queries filter on it, and forced row-level security
  is the second barrier. The app connects as a role that is not a superuser, so the policies apply to it.
- **Append-only.** Triggers reject changes to `ledger_entries`, `fills`, `trades`, `order_events`,
  `risk_decisions` and `audit_logs`.
- **Immutable versions.** A trigger protects the code and specification of `strategy_versions`.
- **Idempotency.** `(deployment_id, event_id)` is unique in `webhook_events`.

An account's cash balance always equals the sum of its ledger entries. An integration test checks this.

## Entity relationships

Generated from the models. Links from tenant tables to `workspaces` are left out, except for the main ones.

```mermaid
erDiagram
  users ||--o{ workspaces : created_by
  workspaces ||--o{ workspace_members : workspace_id
  users ||--o{ workspace_members : user_id
  workspaces ||--o{ conversations : workspace_id
  users ||--o{ conversations : user_id
  strategies |o--o{ conversations : strategy_id
  conversations ||--o{ messages : conversation_id
  users ||--o{ ai_generation_requests : user_id
  conversations |o--o{ ai_generation_requests : conversation_id
  ai_generation_requests ||--o{ ai_usage_records : request_id
  workspaces ||--o{ strategies : workspace_id
  users ||--o{ strategies : created_by
  strategies ||--o{ strategy_versions : strategy_id
  strategy_versions |o--o{ strategy_versions : parent_version_id
  users ||--o{ strategy_versions : created_by
  strategies ||--o{ strategy_deployments : strategy_id
  strategy_versions ||--o{ strategy_deployments : strategy_version_id
  trading_accounts ||--o{ strategy_deployments : account_id
  users ||--o{ strategy_deployments : created_by
  strategy_versions ||--o{ backtest_runs : strategy_version_id
  backtest_runs ||--o{ backtest_trades : backtest_run_id
  workspaces ||--o{ trading_accounts : workspace_id
  broker_connections |o--o{ trading_accounts : broker_connection_id
  trading_accounts ||--o{ risk_profiles : account_id
  trading_accounts ||--o{ risk_reservations : account_id
  orders ||--o{ risk_reservations : order_id
  trading_accounts ||--o{ risk_decisions : account_id
  strategy_deployments ||--o{ risk_decisions : deployment_id
  webhook_events |o--o{ risk_decisions : webhook_event_id
  strategy_deployments ||--o{ webhook_endpoints : deployment_id
  strategy_deployments ||--o{ webhook_events : deployment_id
  trading_accounts ||--o{ orders : account_id
  strategy_deployments ||--o{ orders : deployment_id
  webhook_events |o--o{ orders : webhook_event_id
  orders ||--o{ order_events : order_id
  orders ||--o{ fills : order_id
  trading_accounts ||--o{ positions : account_id
  strategy_deployments ||--o{ positions : deployment_id
  trading_accounts ||--o{ trades : account_id
  strategy_deployments ||--o{ trades : deployment_id
  positions ||--o{ trades : position_id
  trading_accounts ||--o{ ledger_entries : account_id
  orders |o--o{ ledger_entries : order_id
  trading_accounts ||--o{ balance_snapshots : account_id
  trading_accounts ||--o{ equity_snapshots : account_id
  users |o--o{ audit_logs : actor_user_id
```

## Tables

`id` and `created_at` are left out, and so is `workspace_id` on tenant tables.

| Table | Columns |
|---|---|
| `users` | email, display_name, timezone, is_platform_admin, risk_disclosure_accepted_at |
| `workspaces` | name, created_by |
| `workspace_members` | user_id, role |
| `conversations` | user_id, strategy_id, title, updated_at |
| `messages` | conversation_id, role, kind, content, payload |
| `ai_generation_requests` | user_id, conversation_id, kind, provider, model, status, error, completed_at |
| `ai_usage_records` | request_id, model, input_tokens, output_tokens, cost_usd |
| `strategies` | created_by, name, description, status, updated_at, archived_at |
| `strategy_versions` | strategy_id, parent_version_id, version_number, specification, pine_script, code_hash, change_summary, ai_provider, ai_model, validation_status, validation_report, user_confirmed_at, created_by |
| `strategy_deployments` | strategy_id, strategy_version_id, account_id, mode, status, symbol, simulation_model, order_percent, fixed_quantity, stop_loss_pct, take_profit_pct, max_additions, last_signal_time, created_by, updated_at |
| `backtest_runs` | strategy_version_id, filename, currency, initial_capital, metrics |
| `backtest_trades` | backtest_run_id, trade_number, direction, entry_time, exit_time, entry_price, exit_price, quantity, net_profit |
| `broker_connections` | provider, label, environment, encrypted_credentials, status |
| `trading_accounts` | broker_connection_id, name, mode, currency, status, entries_frozen, initial_balance, cash_balance, peak_equity, commission_bps, spread_bps, slippage_bps |
| `risk_profiles` | account_id, max_position_notional, max_risk_per_trade_pct, max_daily_trades, max_daily_loss, max_total_exposure, max_open_positions, max_symbol_exposure, max_drawdown_pct, max_signal_age_seconds, allowed_symbols, session_start_utc, session_end_utc, updated_at |
| `risk_reservations` | account_id, order_id, symbol, amount, status, released_at |
| `risk_decisions` | account_id, deployment_id, webhook_event_id, approved, reason_code, detail, snapshot |
| `webhook_endpoints` | deployment_id, token_hash, revoked_at |
| `webhook_events` | deployment_id, event_id, source, status, action, symbol, signal_price, signal_time, payload, timeline, duplicate_count, completed_at, error_code, error_detail |
| `outbox_events` | topic, aggregate_id, ordering_key, status, attempts, available_at, processed_at, last_error |
| `orders` | account_id, deployment_id, webhook_event_id, client_order_id, symbol, side, direction, intent, order_type, quantity, filled_quantity, limit_price, reference_price, average_fill_price, status, reason, updated_at |
| `order_events` | order_id, from_status, to_status, reason |
| `fills` | order_id, price, quantity, fee |
| `positions` | account_id, deployment_id, symbol, direction, quantity, entry_price, entry_fees, additions, mark_price, marked_at, stop_loss, take_profit, status, closed_at |
| `trades` | account_id, deployment_id, position_id, symbol, direction, quantity, entry_price, exit_price, fees, gross_pnl, net_pnl, return_pct, exit_reason, opened_at, closed_at |
| `ledger_entries` | account_id, order_id, kind, amount, balance_after |
| `balance_snapshots` | account_id, cash_balance |
| `equity_snapshots` | account_id, cash_balance, unrealized_pnl, equity |
| `notifications` | kind, severity, title, body, read_at |
| `audit_logs` | actor_user_id, action, target_type, target_id, detail, correlation_id |
| `system_settings` | key, value, updated_at |

## Migrations

```sh
make migrate                                          # apply
docker compose run --rm api alembic check             # do the models match?
```

The first revision refuses to downgrade, because that would delete trading history. Restore a backup instead.

Add a new revision for every change and never edit a released one. New tenant tables need the same
row-level security policy as the existing ones.
